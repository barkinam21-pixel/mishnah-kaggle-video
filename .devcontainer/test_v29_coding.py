"""Focused queue and kernel-isolation checks for the coding worker."""
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

import coding_tasks
import file_tasks
import live_flexible

PROGRAM = """import pathlib
p = pathlib.Path('input.txt')
values = [int(s) for s in p.read_text().split(',') if s.strip().lstrip('-').isdigit()]
p.write_text(','.join(map(str, sorted(set(values)))))
pathlib.Path('note.txt').write_text(str(len(set(values))))
"""


class CodingTests(unittest.TestCase):
    def test_failed_test_guides_repair_and_manifest_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            with live_flexible.open_queue(root) as db:
                tid = file_tasks.submit(db, "Sort unique numbers", {"input.txt": "4,-2,4,bad", "note.txt": "?"})
                with db:
                    db.execute("UPDATE flexible SET history=? WHERE id=?",
                               (json.dumps([{"recovered": True}]), tid))
                calls = []

                def ask(phase, data):
                    calls.append(phase)
                    if phase == "plan":
                        return "Parse and sort integers."
                    if phase == "repair":
                        self.assertIn("NameError", data["previous"]["error"])
                    if phase == "verify":
                        self.assertEqual(data["files"]["input.txt"], "-2,4")
                        return '{"satisfied":true,"evidence":[{"file":"input.txt","contains":"-2,4"}]}'
                    return json.dumps({
                        "edits": [{"path": "main.py", "content": "bad()" if phase == "implement" else PROGRAM}],
                        "steps": ["main.py"], "outputs": ["input.txt", "note.txt"],
                    })

                snapshots = []

                def executor(files, steps, outputs, timeout):
                    snapshots.append(files)
                    if files["main.py"] == "bad()":
                        raise ValueError("step main.py: NameError")
                    return {**files, "input.txt": "-2,4", "note.txt": "2"}

                result = file_tasks.run(db, tid, ask, root, "boot", coding_executor=executor)
                self.assertEqual(result["phase"], "passed")
                self.assertEqual(result["history"][0], {"recovered": True})
                self.assertEqual(snapshots[1]["input.txt"], "4,-2,4,bad")
                self.assertEqual(calls, ["plan", "implement", "repair", "verify"])
                final = root / "file-runs" / tid
                manifest = json.loads((final / ".manifest.json").read_text())
                self.assertEqual(set(manifest["files"]), {"main.py", "input.txt", "note.txt"})
                for path, digest in manifest["sha256"].items():
                    self.assertEqual(hashlib.sha256((final / path).read_bytes()).hexdigest(), digest)

    def test_candidate_rejects_paths_and_unknown_steps(self):
        for path in ("../escape.py", "/tmp/escape.py", ".manifest.json", "a/../b.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                coding_tasks.candidate(json.dumps({"edits": [{"path": path, "content": ""}],
                                                   "steps": [path], "outputs": ["a"]}), {"a": ""})
        with self.assertRaises(ValueError):
            coding_tasks.candidate('{"edits":[],"steps":["missing.py"],"outputs":["a"]}', {"a": ""})


class KernelTests(unittest.TestCase):
    def test_isolation_and_independent_unseen_inputs(self):
        coding_tasks.preflight()
        for value, expected in {"7,-1,oops,7,-8": "-8,-1,7", "11,0,-9,0,?": "-9,0,11"}.items():
            result = coding_tasks.execute({"main.py": PROGRAM, "input.txt": value}, ["main.py"],
                                          ["input.txt", "note.txt"], 10)
            self.assertEqual(result["input.txt"], expected)
            self.assertEqual(result["note.txt"], "3")
        result = coding_tasks.execute(
            {"main.py": "from pathlib import Path\nPath('result').write_text(str(sum(n*n for n in range(5))))",
             "test.py": "from pathlib import Path\nassert Path('result').read_text() == '30'"},
            ["main.py", "test.py"], ["result"], 10)
        self.assertEqual(result["result"], "30")

    def test_refuses_symlinks_fifos_and_bad_commands(self):
        for source in ("import os; os.symlink('/usr/bin/python3', 'result')",
                       "import os; os.mkfifo('result')", "raise ValueError('test failed')"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                coding_tasks.execute({"main.py": source}, ["main.py"], ["result"], 10)


if __name__ == "__main__":
    if "--unit-only" in sys.argv:
        sys.argv.remove("--unit-only")
        unittest.main(defaultTest="CodingTests")
    unittest.main()
