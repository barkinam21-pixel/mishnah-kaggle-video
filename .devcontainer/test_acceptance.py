"""Independent acceptance, fail-closed launch and prompt-bound regressions."""
import base64
import json
import http.client
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import acceptance
import autonomous
import file_tasks
import flexible
import hermes_mobile_runtime
import live_flexible
import mobile_queue

CASES = [{"input": "unseen", "note": "n", "expected_input": "UNSEEN", "expected_note": "n"}]


class AcceptanceTests(unittest.TestCase):
    def test_model_verdict_cannot_bypass_independent_checks_and_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            tid = file_tasks.submit(db, "uppercase", {"input.txt": "sample", "note.txt": "?"})
            state = flexible.status(db, tid)
            spec = {**state["spec"], "acceptance": CASES}
            with db:
                db.execute("UPDATE flexible SET spec=? WHERE id=?", (json.dumps(spec), tid))
            calls = []

            def ask(phase, data):
                self.assertNotIn("acceptance", data)
                self.assertNotIn("unseen", json.dumps(data))
                calls.append(phase)
                if phase == "plan":
                    return "uppercase"
                if phase == "verify":
                    return '{"satisfied":true,"evidence":[{"file":"input.txt","contains":"SAMPLE"}]}'
                code = "bad" if phase == "implement" else "good"
                return json.dumps({"edits": {"main.py": code}, "steps": ["main.py"],
                                   "outputs": ["input.txt", "note.txt"]})

            def execute(files, steps, outputs, timeout):
                value = files["input.txt"]
                result = value.upper() if files["main.py"] == "good" or value == "sample" else "WRONG"
                return {name: {"input.txt": result, "note.txt": files["note.txt"],
                               "main.py": files["main.py"]}[name] for name in outputs}

            result = file_tasks.run(db, tid, ask, root, "test", coding_executor=execute,
                                    acceptance_check=lambda outputs: acceptance.check(CASES, outputs, execute))
            self.assertEqual(result["phase"], "passed")
            self.assertEqual(calls, ["plan", "implement", "verify", "repair", "verify"])
            self.assertIn("Independent acceptance case 1 failed", result["history"][1]["error"])
            manifest = json.loads((root / "file-runs" / tid / ".manifest.json").read_text())
            self.assertEqual(manifest["independent_acceptance"], acceptance.receipt(CASES))
            db.close()

    def test_rejects_missing_entry_and_wrong_output(self):
        with self.assertRaisesRegex(ValueError, "requires main.py"):
            acceptance.check(CASES, {"other.py": ""}, lambda *_: {})
        with self.assertRaisesRegex(ValueError, "case 1 failed"):
            acceptance.check(CASES, {"main.py": ""}, lambda *_: {"input.txt": "wrong", "note.txt": "n"})

    def test_missing_acceptance_receipt_blocks_completed_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True, cases=CASES)
            class Planner:
                def ask(self, *_):
                    return '{"steps":[{"goal":"first"}]}'
            autonomous.plan_one(db, Planner)
            autonomous.advance(db, root, job)
            task = autonomous.status(db, job)["steps"][0]["task"]
            dest = root / "file-runs" / task
            dest.mkdir(parents=True)
            files = {"input.txt": "a", "note.txt": "b"}
            import hashlib
            hashes = {}
            for name, value in files.items():
                (dest / name).write_text(value)
                hashes[name] = hashlib.sha256(value.encode()).hexdigest()
            (dest / ".manifest.json").write_text(json.dumps({"files": list(files), "sha256": hashes}))
            with db:
                db.execute("UPDATE flexible SET phase='passed' WHERE id=?", (task,))
            self.assertEqual(autonomous.advance(db, root, job), "failed")
            self.assertIn("acceptance receipt", autonomous.status(db, job)["error"])
            db.close()

    def test_publication_recovery_requires_and_preserves_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "uppercase", {"input.txt": "sample", "note.txt": "?"},
                                    synthetic_confirmed=True, cases=CASES)
            class Planner:
                def ask(self, phase, data):
                    if phase == "workflow_plan":return '{"steps":[{"goal":"uppercase"}]}'
                    if phase == "plan":return "uppercase"
                    if phase == "verify":return '{"satisfied":true,"evidence":[{"file":"input.txt","contains":"SAMPLE"}]}'
                    return '{"edits":{"main.py":"fixture"},"steps":["main.py"],"outputs":["input.txt","note.txt"]}'
            autonomous.plan_one(db, Planner)
            autonomous.advance(db, root, job)
            task = autonomous.status(db, job)["steps"][0]["task"]
            def execute(files, steps, outputs, timeout):
                result = {**files, "input.txt": files["input.txt"].upper()}
                return {name: result[name] for name in outputs}
            file_tasks.run(db, task, Planner().ask, root, "old", coding_executor=execute,
                           acceptance_check=lambda outputs: acceptance.check(CASES, outputs, execute))
            with db:
                db.execute("UPDATE flexible SET phase='planned' WHERE id=?", (task,))
            self.assertEqual(file_tasks.recover(db, root, "new"), [task])
            self.assertEqual(autonomous.advance(db, root, job), "complete")
            self.assertEqual(autonomous.status(db, job)["steps"][0]["receipt"]["verification"], "user_cases_v1")
            self.assertEqual(autonomous.completed_outputs(db, root, job)["input.txt"], "SAMPLE")
            db.close()

    def test_next_step_rejects_oversized_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"}, synthetic_confirmed=True)
            class Planner:
                def ask(self, *_):
                    return '{"steps":[{"goal":"first"},{"goal":"second"}]}'
            autonomous.plan_one(db, Planner)
            autonomous.advance(db, root, job)
            task = autonomous.status(db, job)["steps"][0]["task"]
            dest = root / "file-runs" / task
            dest.mkdir(parents=True)
            files = {"input.txt": "x" * 5100, "note.txt": "b"}
            import hashlib
            hashes = {}
            for name, value in files.items():
                (dest / name).write_text(value)
                hashes[name] = hashlib.sha256(value.encode()).hexdigest()
            (dest / ".manifest.json").write_text(json.dumps({"files": list(files), "sha256": hashes}))
            with db:
                db.execute("UPDATE flexible SET phase='passed' WHERE id=?", (task,))
            self.assertEqual(autonomous.advance(db, root, job), "failed")
            self.assertIn("prompt limit", autonomous.status(db, job)["error"])
            self.assertEqual(db.execute("SELECT count(*) FROM flexible").fetchone()[0], 1)
            db.close()


class PrivatePortTests(unittest.TestCase):
    @patch.dict(os.environ, {"CODESPACE_NAME": "test-space"})
    def test_requires_exact_private_port_and_fails_closed(self):
        with patch.object(hermes_mobile_runtime.subprocess, "check_output") as command:
            command.return_value = b'[{"sourcePort":8765,"visibility":"private"}]'
            hermes_mobile_runtime.require_private_port()
            for payload in (b'[]', b'[{"sourcePort":8765,"visibility":"public"}]', b'invalid'):
                command.return_value = payload
                with self.assertRaises(RuntimeError):
                    hermes_mobile_runtime.require_private_port()
            command.side_effect = subprocess.TimeoutExpired("gh", 10)
            with self.assertRaises(RuntimeError):
                hermes_mobile_runtime.require_private_port()

    def test_mobile_denies_access_when_private_port_check_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            def unavailable():
                raise RuntimeError("Port is public")
            server = mobile_queue.Server(("127.0.0.1", 0), Path(directory), ("pilot.test",),
                                         access_check=unavailable)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                conn.request("GET", "/memory", headers={"Host": "pilot.test"})
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_mobile_requires_session_password_even_if_visibility_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            private = [True]
            def verify_port():
                if not private[0]:raise RuntimeError("Port is public")
            token = "test-session-token-" + "x" * 32
            server = mobile_queue.Server(("127.0.0.1", 0), Path(directory), ("pilot.test",),
                                         access_check=verify_port, auth_token=token)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def request(auth=None, method="GET"):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    headers = {"Host": "pilot.test"}
                    if auth is not None:headers["Authorization"] = auth
                    conn.request(method, "/memory", headers=headers)
                    response = conn.getresponse()
                    result = response.status, response.getheader("WWW-Authenticate"), response.read()
                    return result
                finally:
                    conn.close()
            try:
                status, challenge, _ = request()
                self.assertEqual(status, 401)
                self.assertIn("Basic", challenge)
                self.assertEqual(request("Basic invalid")[0], 401)
                bad = base64.b64encode(b"pilot:wrong").decode()
                self.assertEqual(request("Basic " + bad)[0], 401)
                self.assertEqual(request(method="POST")[0], 401)
                good = base64.b64encode(("pilot:" + token).encode()).decode()
                self.assertEqual(request("Basic " + good)[0], 200)
                private[0] = False
                self.assertEqual(request("Basic " + good)[0], 403)
                self.assertEqual(request()[0], 401)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_acceptance_launcher_refuses_unconfirmed_budget(self):
        with patch.dict(os.environ, {"CODESPACES": "true"}, clear=True):
            with patch.object(hermes_mobile_runtime.local_cpu.os, "getuid", return_value=1000):
                with self.assertRaises(SystemExit):
                    hermes_mobile_runtime.accept()

    def test_one_shot_acceptance_uses_isolated_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "existing-queue"
            existing.write_bytes(b"untouched")
            class Planner:
                def ask(self, phase, data):
                    if phase == "workflow_plan":return '{"steps":[{"goal":"uppercase"}]}'
                    if phase == "plan":return "uppercase"
                    if phase == "verify":return '{"satisfied":true,"evidence":[{"file":"input.txt","contains":"HELLO"}]}'
                    return '{"edits":{"main.py":"fixture"},"steps":["main.py"],"outputs":["input.txt","note.txt"]}'
            def execute(files, steps, outputs, timeout):
                result = {**files, "input.txt": files["input.txt"].upper()}
                return {name: result[name] for name in outputs}
            def command(install, model, queue, limit, seconds, *, stop_when_idle):
                self.assertTrue(stop_when_idle)
                self.assertNotEqual(queue, existing)
                return [str(queue)]
            def run(args, **kwargs):
                self.assertTrue(kwargs["check"])
                mobile_queue.run_worker(Path(args[0]), Planner, limit=4, seconds=10,
                                        coding_executor=execute, stop_when_idle=True)
            with patch.object(hermes_mobile_runtime, "INSTALL", root), \
                 patch.object(hermes_mobile_runtime, "QUEUE", existing), \
                 patch.object(hermes_mobile_runtime.local_cpu, "gates"), \
                 patch.object(hermes_mobile_runtime, "installed"), \
                 patch.object(hermes_mobile_runtime, "require_private_port"), \
                 patch.object(hermes_mobile_runtime, "isolated_command", side_effect=command), \
                 patch.object(hermes_mobile_runtime.subprocess, "run", side_effect=run), \
                 patch.dict(os.environ, {"PILOT_CODING_WASI_ROOT": str(root)}):
                hermes_mobile_runtime.accept()
            self.assertEqual(existing.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()
