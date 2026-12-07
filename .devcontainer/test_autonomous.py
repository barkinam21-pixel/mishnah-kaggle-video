"""Mobile workflow integration and actual worker-process interruption tests."""
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse

import autonomous
import coding_tasks
import live_flexible
import mobile_queue
import workflow_state
import hermes_task_bridge


class FixturePlanner:
    def __init__(self, root, stop):
        self.root, self.stop = Path(root), stop

    def ask(self, phase, data):
        if phase == "workflow_plan":
            assert data["memory"][0]["value"] == "csv style original"
            return '{"steps":[{"goal":"First CSV stage"},{"goal":"Second CSV stage"}]}'
        if phase == "plan":
            assert data["memory"][0]["value"] == "csv style original"
            assert data["workflow_goal"] == "CSV pipeline"
            if self.stop:
                (self.root / "interrupted").write_text("reserved")
                time.sleep(120)
            return "Process the input and retain the note."
        if phase == "verify":
            result = data["files"]["input.txt"]
            return json.dumps({"satisfied": True, "evidence": [{"file": "input.txt", "contains": result}]})
        if data["goal"].startswith("First"):
            source = "from pathlib import Path\np=Path('input.txt')\np.write_text(p.read_text()+'|first')\n"
            edits = {"first.py": source, "helper.py": "def suffix(): return '|second'\n"}
            steps = ["first.py"]
        else:
            assert "helper.py" in data["files"]
            source = ("from pathlib import Path\nfrom helper import suffix\np=Path('input.txt')\n"
                      "value=p.read_text()\n"
                      "p.write_text(value+('' if value.endswith('|first') else '|first')+suffix())\n")
            edits = {"main.py": source}
            steps = ["main.py"]
        return json.dumps({"edits": edits, "steps": steps,
                           "outputs": ["input.txt", "note.txt", "helper.py"]})


def worker(root, stop):
    mobile_queue.run_worker(root, lambda: FixturePlanner(root, stop), limit=2, seconds=100,
                            coding_executor=coding_tasks.execute)


@unittest.skipUnless(os.environ.get(coding_tasks.WASI_ROOT), "pinned WASI archives required")
class MobileRecovery(unittest.TestCase):
    def test_wasi_host_exits_when_worker_is_killed(self):
        with tempfile.TemporaryDirectory() as directory:
            code = ("import sys\n"
                    f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
                    "import coding_tasks\n"
                    "coding_tasks.execute({'main.py':'while True: pass'}, ['main.py'], ['main.py'], 20)\n")
            env = dict(os.environ, TMPDIR=directory, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.Popen([sys.executable, "-c", code], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            host_pid = None
            try:
                children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children")
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and proc.poll() is None:
                    pids = children.read_text().split()
                    if pids:
                        host_pid = int(pids[0])
                        break
                    time.sleep(.05)
                self.assertIsNotNone(host_pid, "WASI host did not start")
                time.sleep(1)
                self.assertIsNone(proc.poll(), "worker exited before interruption")
                proc.terminate()
                proc.communicate(timeout=10)
                deadline = time.monotonic() + 5
                status = Path(f"/proc/{host_pid}/status")
                while status.exists() and time.monotonic() < deadline:
                    if "\nState:\tZ" in status.read_text():
                        break
                    time.sleep(.05)
                if status.exists():
                    self.assertIn("\nState:\tZ", status.read_text(), "orphan WASI host still running")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.communicate(timeout=10)

    def test_mobile_memory_workflow_and_real_process_interruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = mobile_queue.Server(("127.0.0.1", 0), root, ("pilot.test",))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def request(method="GET", path="/", data=None):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    body = urllib.parse.urlencode(data) if data is not None else None
                    conn.request(method, path, body, {"Host": "pilot.test",
                                 "Content-Type": "application/x-www-form-urlencoded"})
                    response = conn.getresponse()
                    return response.status, response.read().decode()
                finally:
                    conn.close()

            def tokens(path):
                status, page = request(path=path)
                self.assertEqual(status, 200)
                return {name: re.search('name="' + name + '" value="([^"]+)"', page).group(1)
                        for name in ("csrf", "nonce")}

            proc = None
            try:
                note = {**tokens("/memory"), "scope": "project", "key": "csv",
                        "value": "csv style original", "revision": "", "action": "save", "synthetic": "yes"}
                self.assertEqual(request("POST", "/memory", note)[0], 303)
                payload = {**tokens("/workflow"), "goal": "CSV pipeline", "input": "start",
                           "note": "note", "scope": "project", "synthetic": "yes",
                           "cases": json.dumps([{"input":"new","note":"?","expected_input":"new|first|second","expected_note":"?"}])}
                self.assertEqual(request("POST", "/workflow", payload)[0], 303)
                self.assertEqual(request("POST", "/workflow", payload)[0], 409)
                db = live_flexible.open_queue(root)
                job = db.execute("SELECT id FROM autonomous_jobs").fetchone()[0]
                revision = workflow_state.memory_page(db, "project")["notes"][0]["revision"]
                workflow_state.remember(db, "project", "csv", "csv newer", user_confirmed=True,
                                        expected_revision=revision)
                self.assertEqual(autonomous.status(db, job)["context"][0]["value"], "csv style original")
                db.close()
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                proc = subprocess.Popen([sys.executable, __file__, "--worker-stop", str(root)],
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 30
                while not (root / "interrupted").exists() and proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue((root / "interrupted").exists(), "worker did not reserve child")
                proc.terminate()
                proc.communicate(timeout=10)
                self.assertNotEqual(proc.returncode, 0)
                proc = None
                db = live_flexible.open_queue(root)
                before = autonomous.status(db, job)
                self.assertEqual(before["phase"], "running")
                first = before["steps"][0]["task"]
                self.assertEqual(db.execute("SELECT phase FROM flexible WHERE id=?", (first,)).fetchone()[0], "reserved")
                db.close()
                completed = subprocess.run([sys.executable, __file__, "--worker-resume", str(root)],
                                           env=env, capture_output=True, text=True, timeout=100)
                self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
                db = live_flexible.open_queue(root)
                after = autonomous.status(db, job)
                self.assertEqual(after["phase"], "complete")
                self.assertEqual(after["steps"][0]["task"], first)
                self.assertEqual(db.execute("SELECT count(*) FROM flexible").fetchone()[0], 2)
                history = json.loads(db.execute("SELECT history FROM flexible WHERE id=?", (first,)).fetchone()[0])
                self.assertTrue(any(event.get("recovered") for event in history))
                self.assertEqual(workflow_state.recall(db, "project"), {"csv": "csv newer"})
                db.close()
                status, page = request(path="/status")
                self.assertEqual(status, 200)
                self.assertIn("start|first|second", page)
                self.assertIn("helper.py", page)
                self.assertIn("workflow: complete", page)
                self.assertIn("עבר בדיקות קבלה", page)
                (root / "file-runs" / first / "input.txt").write_text("tampered")
                status, page = request(path="/status")
                self.assertEqual(status, 200)
                self.assertIn("שגיאת שלמות בתוצרים", page)
                self.assertNotIn("עבר בדיקות קבלה", page)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    proc.communicate(timeout=10)
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


class MemoryAndPlan(unittest.TestCase):
    def test_mobile_can_resume_failed_planning_once_per_submission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = mobile_queue.Server(("127.0.0.1", 0), root, ("pilot.test",))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True)
            with db:
                db.execute("UPDATE autonomous_jobs SET phase='failed',error='plan failed' WHERE id=?", (job,))
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                payload = urllib.parse.urlencode({"csrf": server.csrf, "nonce": server.nonce, "job": job})
                conn.request("POST", "/resume", payload, {"Host": "pilot.test",
                             "Content-Type": "application/x-www-form-urlencoded"})
                response = conn.getresponse()
                self.assertEqual(response.status, 303)
                response.read()
                conn.close()
                self.assertEqual(autonomous.status(db, job)["phase"], "queued")
                self.assertEqual(db.execute("SELECT count(*) FROM autonomous_jobs").fetchone()[0], 1)
            finally:
                db.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_workflows_do_not_run_without_coding_executor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True)
            db.close()
            def unavailable():
                raise AssertionError("Workflow must not use a text-only worker")
            self.assertEqual(mobile_queue.run_worker(root, unavailable, limit=1, seconds=1), [])
            db = live_flexible.open_queue(root)
            self.assertEqual(autonomous.status(db, job)["phase"], "queued")
            db.close()

    def test_expired_worker_budget_leaves_plan_for_next_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True)
            db.close()

            class SlowPlanner:
                def ask(self, phase, data):
                    time.sleep(1.1)
                    return '{"steps":[{"goal":"first"}]}'

            self.assertEqual(mobile_queue.run_worker(root, SlowPlanner, limit=1, seconds=1,
                                                     coding_executor=lambda *_: None), [])
            db = live_flexible.open_queue(root)
            self.assertEqual(autonomous.status(db, job)["phase"], "running")
            self.assertEqual(db.execute("SELECT count(*) FROM flexible").fetchone()[0], 0)
            db.close()

    def test_hermes_adapter_routes_workflow_plan_with_no_tools(self):
        requests = []

        class Agent:
            def __init__(self, **kwargs):
                requests.append(kwargs)
                self.base_url = kwargs["base_url"]
                self.model = kwargs["model"]
                self.tools = []
                self.valid_tool_names = []
                self._fallback_chain = []
                self.session_completion_tokens = 20

            def run_conversation(self, prompt):
                requests.append(prompt)
                return {"final_response": '{"steps":[{"goal":"first"}]}',
                        "turn_exit_reason": "text_response(finish_reason=stop)"}

        planner = hermes_task_bridge.HermesPlanner.__new__(hermes_task_bridge.HermesPlanner)
        planner.token = "0" * 64
        planner.agent_class = Agent
        planner.calls = 0
        planner.metrics = []
        data = {"kind": "workflow", "goal": "CSV", "files": {"input.txt": "a", "note.txt": "b"},
                "memory": [{"key": "csv", "value": "csv formatting", "revision": 1}]}
        self.assertEqual(autonomous.parse_plan(planner.ask("workflow_plan", data)), ["first"])
        self.assertEqual(requests[0]["enabled_toolsets"], [])
        self.assertEqual(requests[0]["base_url"], "http://127.0.0.1:8081/v1")
        self.assertIn("response_format", requests[0]["request_overrides"])
        self.assertIn("csv formatting", requests[1])

    def test_relevance_scope_snapshot_and_invalid_plans(self):
        with tempfile.TemporaryDirectory() as directory:
            db = live_flexible.open_queue(Path(directory))
            workflow_state.remember(db, "project", "csv", "csv formatting", user_confirmed=True)
            workflow_state.remember(db, "project", "other", "unrelated", user_confirmed=True)
            workflow_state.remember(db, "other", "csv", "csv private scope", user_confirmed=True)
            job = autonomous.submit(db, "CSV task", {"input.txt": "a", "note.txt": "b"},
                                    "project", synthetic_confirmed=True)
            self.assertEqual([x["value"] for x in autonomous.status(db, job)["context"]], ["csv formatting"])
            for raw in ('{"steps":[]}', '{"steps":[{"goal":"x"},{"goal":"x"}]}',
                        '{"steps":[{"goal":"x","tools":"all"}]}'):
                with self.assertRaises(ValueError):
                    autonomous.parse_plan(raw)
            db.close()

    def test_failed_child_requires_explicit_bounded_resume_and_keeps_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True)
            class Planner:
                def ask(self, phase, data):
                    return '{"steps":[{"goal":"first"}]}'
            self.assertTrue(autonomous.plan_one(db, Planner))
            self.assertEqual(autonomous.advance(db, root, job), "submitted")
            first = autonomous.status(db, job)["steps"][0]["task"]
            with db:
                db.execute("UPDATE flexible SET phase='failed',history=? WHERE id=?",
                           ('[{"error":"fixture"}]', first))
            self.assertEqual(autonomous.advance(db, root, job), "failed")
            autonomous.resume(db, root, job)
            self.assertEqual(db.execute("SELECT count(*) FROM autonomous_attempts WHERE task=?", (first,)).fetchone()[0], 1)
            self.assertEqual(autonomous.advance(db, root, job), "submitted")
            second = autonomous.status(db, job)["steps"][0]["task"]
            self.assertNotEqual(first, second)
            self.assertEqual(db.execute("SELECT history FROM flexible WHERE id=?", (first,)).fetchone()[0], '[{"error":"fixture"}]')
            with db:
                db.execute("UPDATE flexible SET phase='failed' WHERE id=?", (second,))
            self.assertEqual(autonomous.advance(db, root, job), "failed")
            with self.assertRaisesRegex(ValueError, "Retry limit"):
                autonomous.resume(db, root, job)
            db.close()

    def test_tampered_child_is_blocked_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = live_flexible.open_queue(root)
            job = autonomous.submit(db, "task", {"input.txt": "a", "note.txt": "b"},
                                    synthetic_confirmed=True)
            class Planner:
                def ask(self, phase, data):
                    return '{"steps":[{"goal":"first"}]}'
            autonomous.plan_one(db, Planner)
            autonomous.advance(db, root, job)
            task = autonomous.status(db, job)["steps"][0]["task"]
            with db:
                db.execute("UPDATE flexible SET spec=? WHERE id=?", ('{}', task))
            self.assertEqual(autonomous.advance(db, root, job), "failed")
            with self.assertRaisesRegex(ValueError, "manual investigation"):
                autonomous.resume(db, root, job)
            db.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("--worker-stop", "--worker-resume"):
        worker(Path(sys.argv[2]), sys.argv[1] == "--worker-stop")
    else:
        unittest.main()
