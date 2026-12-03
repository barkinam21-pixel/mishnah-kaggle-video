"""Synthetic, scripted-planner integration through the real bounded WASI runner."""
import json
import os
import pathlib
import tempfile
import unittest

import coding_tasks
import file_tasks
import flexible
import live_flexible
import workflow_state as workflows


NORMALIZE = """import csv
from pathlib import Path
values = set()
for row in csv.reader(Path("input.txt").read_text().splitlines()):
    for token in row:
        try:
            value = int(token)
            if value > 0:
                values.add(value)
        except ValueError:
            pass
Path("input.txt").write_text(",".join(map(str, sorted(values))))
Path("note.txt").write_text(str(len(values)))
"""

NORMALIZE_REPAIR = NORMALIZE.replace("            if value > 0:\n                values.add(value)\n", "            values.add(value)\n")

SUMMARY = """from pathlib import Path
values = [int(value) for value in Path("input.txt").read_text().split(",")]
count = Path("note.txt").read_text()
Path("note.txt").write_text(f"count={count}; min={min(values)}; max={max(values)}")
"""


@unittest.skipUnless(os.environ.get(coding_tasks.WASI_ROOT), "pinned WASI archives are required")
class WorkflowWasiAcceptance(unittest.TestCase):
    def test_multistep_csv_task_repair_restart_memory_and_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            db = live_flexible.open_queue(root)
            plan = [
                {"id": "normalize", "goal": "Parse CSV integers, ignore invalid tokens, deduplicate and sort.",
                 "after": [], "inputs": {"input.txt": '7,"-1",oops\n7,-8', "note.txt": "count"}},
                {"id": "summary", "goal": "Summarize the normalized integers with count, minimum and maximum.",
                 "after": ["normalize"],
                 "inputs": {"input.txt": {"step": "normalize", "file": "input.txt"},
                            "note.txt": {"step": "normalize", "file": "note.txt"}}},
            ]
            workflow = workflows.create(db, "Normalize a noisy CSV then summarize its unique integers.",
                                        plan, synthetic_confirmed=True)
            expected = {
                "normalize": {"input.txt": "-8,-1,7", "note.txt": "3"},
                "summary": {"input.txt": "-8,-1,7", "note.txt": "count=3; min=-8; max=7"},
            }

            def verify(spec, inputs, outputs):
                return all(outputs.get(name) == value
                           for name, value in expected[spec["id"]].items())

            self.assertEqual(workflows.advance(db, root, workflow, verify), "submitted")
            first = workflows.status(db, workflow)[0]["task"]
            db.close()
            db = live_flexible.open_queue(root)
            self.assertEqual(workflows.advance(db, root, workflow, verify), "waiting")
            self.assertEqual(db.execute("SELECT count(*) FROM flexible").fetchone()[0], 1)

            def planner_for(step):
                def ask(phase, data):
                    if phase == "plan":
                        return "Transform and validate the bounded synthetic input."
                    if phase == "implement":
                        source = NORMALIZE if step == "normalize" else SUMMARY
                    elif phase == "repair":
                        self.assertEqual(step, "normalize")
                        self.assertIn("goal not satisfied", data["previous"]["error"])
                        source = NORMALIZE_REPAIR
                    elif phase == "verify":
                        passed = all(data["files"].get(name) == value
                                     for name, value in expected[step].items())
                        if passed:
                            return json.dumps({"satisfied": True, "evidence": [
                                {"file": "input.txt", "contains": expected[step]["input.txt"]},
                                {"file": "note.txt", "contains": expected[step]["note.txt"]},
                            ]})
                        return '{"satisfied":false,"evidence":[]}'
                    else:
                        raise AssertionError("Unexpected planner phase")
                    return json.dumps({"edits": {"main.py": source}, "steps": ["main.py"],
                                       "outputs": ["input.txt", "note.txt"]})

                return ask

            first_spec = flexible.status(db, first)["spec"]
            self.assertEqual(first_spec["files"]["input.txt"], '7,"-1",oops\n7,-8')
            first_result = file_tasks.run(db, first, planner_for("normalize"), root, "e2e",
                                          coding_executor=coding_tasks.execute)
            self.assertEqual(first_result["phase"], "passed")
            self.assertEqual(first_result["history"][-2]["attempt"], 1)
            self.assertEqual(first_result["history"][-1]["attempt"], 2)
            self.assertEqual(workflows.advance(db, root, workflow, verify), "verified")

            self.assertEqual(workflows.advance(db, root, workflow, verify), "submitted")
            second = workflows.status(db, workflow)[1]["task"]
            self.assertEqual(flexible.status(db, second)["spec"]["files"]["input.txt"], "-8,-1,7")
            second_result = file_tasks.run(db, second, planner_for("summary"), root, "e2e",
                                           coding_executor=coding_tasks.execute)
            self.assertEqual(second_result["phase"], "passed")
            self.assertEqual(workflows.advance(db, root, workflow, verify), "verified")
            self.assertEqual(workflows.advance(db, root, workflow, verify), "complete")
            self.assertEqual(workflows.status(db, workflow)[1]["phase"], "verified")
            self.assertEqual(flexible.status(db, second)["phase"], "passed")
            self.assertEqual(db.execute("SELECT count(*) FROM flexible").fetchone()[0], 2)
            with self.assertRaisesRegex(RuntimeError, "task refused"):
                file_tasks.run(db, first, planner_for("normalize"), root, "e2e",
                               coding_executor=coding_tasks.execute)

            revision = workflows.remember(db, "acceptance", "csv", "synthetic test checkpoint",
                                          user_confirmed=True)
            db.close()
            db = live_flexible.open_queue(root)
            self.assertEqual(workflows.status(db, workflow)[1]["phase"], "verified")
            self.assertEqual(workflows.recall(db, "acceptance"), {"csv": "synthetic test checkpoint"})
            self.assertGreaterEqual(revision, 1)
            self.assertEqual((root / "file-runs" / second / "note.txt").read_text(),
                             "count=3; min=-8; max=7")
            db.close()


if __name__ == "__main__":
    unittest.main()
