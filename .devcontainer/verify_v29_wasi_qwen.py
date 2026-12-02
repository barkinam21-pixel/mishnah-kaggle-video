"""Real, authenticated local Qwen acceptance in a synthetic throwaway queue."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import coding_tasks
import file_tasks
import live_flexible
import local_cpu
import local_planner

INPUT = '9,-2,9,broken\n3,0\n"10",?'
UNSEEN = ('3,11,3,oops\n"-10",4', '0, -7, -7,bad\n"8",+1,0')
GOAL = ("Create reusable main.py, run it, and export it, input.txt and note.txt. "
        "Read every CSV field of input.txt, ignore non-integer fields, remove duplicate integers "
        "and overwrite input.txt with ascending comma-separated integers (no spaces). "
        "Write just the distinct count to note.txt. Use Python's csv module.")
REPAIR = "Independent acceptance failed: note.txt must use the changed exact format count=N, where N is the distinct count. Keep the other requirements."


def expected(text, repair):
    numbers = set()
    for row in csv.reader(text.splitlines()):
        for token in row:
            try:
                numbers.add(int(token))
            except ValueError:
                pass
    return ",".join(map(str, sorted(numbers))), ("count=" if repair else "") + str(len(numbers))


def check(files, text, repair):
    want_numbers, want_count = expected(text, repair)
    if files["input.txt"].strip() != want_numbers or files["note.txt"].strip() != want_count:
        raise ValueError(f"Independent CSV oracle mismatch: expected input.txt={want_numbers!r}, note.txt={want_count!r}")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--port", type=int, required=True)
    args.add_argument("--token-file", type=Path, required=True)
    args.add_argument("--replay-initial", type=Path, help="Reuse this synthetic run's real initial plan and candidate")
    options = args.parse_args()
    if not os.environ.get(coding_tasks.WASI_ROOT):
        raise RuntimeError("Explicit WASI backend required")
    local_planner.PORT = options.port
    token = options.token_file.read_text().strip()
    local_cpu.verify_local_identity(token)
    coding_tasks.preflight()
    planner = local_planner.LocalPlanner(token, options.port)
    repaired = changed = False
    replay = json.loads(options.replay_initial.read_text()) if options.replay_initial else None
    if replay is not None and replay["spec"] != {"kind": "files", "goal": GOAL,
                                                 "files": {"input.txt": INPUT, "note.txt": "?"}}:
        raise ValueError("Replay does not match the synthetic task")

    def verify_unseen(files, changed):
        source = {name: value for name, value in files.items() if name.endswith(".py")}
        for text in UNSEEN:
            fresh = coding_tasks.execute({**source, "input.txt": text, "note.txt": "?"},
                                         ["main.py"], ["input.txt", "note.txt"], 20)
            try:
                check(fresh, text, changed)
            except ValueError as exc:
                raise ValueError(f"{exc}. Counterexample CSV: {text!r}. Handle a leading plus sign.") from exc

    def ask(phase, data):
        nonlocal repaired, changed
        if replay is not None and phase in ("plan", "implement"):
            print("V29_QWEN_REPLAY_INITIAL",phase,flush=True)
            return replay["history"][0]["plan"] if phase=="plan" else replay["history"][1]["candidate"]
        if phase == "repair":
            repaired = True
            changed = "changed exact format" in data["previous"]["error"]
            if not changed:
                data = {**data, "goal": GOAL + " Repair only main.py, with only main.py in the edits mapping. "
                        "Run main.py to update the two output files. Use try/int/except ValueError for each token."}
        if changed:
            data = {**data, "goal": GOAL.replace("Write just the distinct count to note.txt.", REPAIR)}
        if phase == "verify":
            if not repaired:
                check(data["files"], INPUT, False)
                print("V29_QWEN_INITIAL_ORACLE_PASS", flush=True)
                verify_unseen(data["files"], False)
                raise ValueError(REPAIR)
            check(data["files"], INPUT, changed)
            verify_unseen(data["files"], changed)
            print("V29_QWEN_INDEPENDENT_UNSEEN_PASS", len(UNSEEN), flush=True)
        try:
            return planner.ask(phase, data)
        finally:
            if planner.metrics:
                print("V29_QWEN_PHASE", json.dumps(planner.metrics[-1]), flush=True)

    with tempfile.TemporaryDirectory(prefix="v29-wasi-qwen-") as directory:
        root = Path(directory)
        db = live_flexible.open_queue(root)
        try:
            tid = file_tasks.submit(db, GOAL, {"input.txt": INPUT, "note.txt": "?"})

            task = file_tasks.run(db, tid, ask, root, "synthetic-wasi-qwen",
                                  coding_executor=coding_tasks.execute, deadline=time.monotonic()+500)
            print("V29_QWEN_SYNTHETIC_PHASE", task["phase"], flush=True)
            if not repaired or task["phase"] != "passed":
                for entry in task["history"]:
                    if "error" in entry:
                        print("V29_QWEN_SYNTHETIC_ERROR", entry["error"], flush=True)
                        if "candidate" in entry:
                            print("V29_QWEN_SYNTHETIC_REJECTED_CANDIDATE", entry["candidate"], flush=True)
                raise SystemExit("Synthetic queue did not pass after real model repair")
            destination = root / "file-runs" / tid
            manifest = json.loads((destination / ".manifest.json").read_text())
            for name, digest in manifest["sha256"].items():
                if hashlib.sha256((destination / name).read_bytes()).hexdigest() != digest:
                    raise RuntimeError("Artifact checksum mismatch")
            print("V29_QWEN_SHA256_PASS", sorted(manifest["files"]), flush=True)
        finally:
            db.close()


if __name__ == "__main__":
    main()
