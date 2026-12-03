"""Durable, bounded sequential workflows for the existing offline worker."""
import hashlib
import json
import re
import time
import uuid

import acceptance
import coding_tasks
import flexible
import workflow_state

FILES = ("input.txt", "note.txt")
MAX_STEPS = 4
MAX_WORKFLOWS = 20
MAX_PENDING = 5
MAX_PROMPT_FILES = 5000


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def initialize(db):
    workflow_state.initialize(db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS autonomous_jobs(
            id TEXT PRIMARY KEY, goal TEXT NOT NULL, files TEXT NOT NULL,
            context TEXT NOT NULL, phase TEXT NOT NULL, error TEXT, created REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS autonomous_steps(
            job TEXT NOT NULL, position INTEGER NOT NULL, goal TEXT NOT NULL,
            task TEXT UNIQUE, phase TEXT NOT NULL, receipt TEXT,
            PRIMARY KEY(job, position))""")
        db.execute("""CREATE TABLE IF NOT EXISTS autonomous_attempts(
            job TEXT NOT NULL, position INTEGER NOT NULL, task TEXT NOT NULL,
            receipt TEXT, error TEXT NOT NULL, created REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS autonomous_acceptance(
            job TEXT PRIMARY KEY, cases TEXT NOT NULL)""")


def relevant_memory(db, scope, goal):
    if not scope:
        return []
    workflow_state._identity(scope)
    terms = set(re.findall(r"\w+", goal.casefold()))
    rows = db.execute("SELECT key,value,revision FROM v30_memory WHERE scope=?",
                      (scope,)).fetchall()
    scored = []
    for key, value, revision in rows:
        words = set(re.findall(r"\w+", (key + " " + value).casefold()))
        score = len(terms & words)
        if score:
            scored.append((score, key, value, revision))
    result = []
    for _, key, value, revision in sorted(scored, key=lambda row: (-row[0], row[1])):
        note = {"key": key, "value": value, "revision": revision}
        if len(dump(result + [note]).encode()) > 1200:
            continue
        result.append(note)
        if len(result) == 3:
            break
    return result


def submit(db, goal, files, scope="", *, synthetic_confirmed=False, cases=None):
    if synthetic_confirmed is not True:
        raise ValueError("Synthetic confirmation required")
    if type(goal) is not str or not 1 <= len(goal.encode()) <= 500:
        raise ValueError("Goal bound")
    if set(files) != set(FILES) or any(type(v) is not str or not 1 <= len(v.encode()) <= 1000 for v in files.values()):
        raise ValueError("Input bound")
    if cases is not None:
        cases = json.loads(dump(acceptance.validate(cases)))
    initialize(db)
    job = uuid.uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT count(*) FROM autonomous_jobs").fetchone()[0] >= MAX_WORKFLOWS:
            raise ValueError("Workflow storage limit")
        if db.execute("SELECT count(*) FROM autonomous_jobs WHERE phase IN ('queued','planning','running')").fetchone()[0] >= MAX_PENDING:
            raise ValueError("Workflow queue full")
        context = relevant_memory(db, scope, goal)
        db.execute("INSERT INTO autonomous_jobs VALUES(?,?,?,?,?,?,?)",
                   (job, goal, dump(files), dump(context), "queued", None, time.time()))
        if cases is not None:
            db.execute("INSERT INTO autonomous_acceptance VALUES(?,?)", (job, dump(cases)))
    return job


def status(db, job):
    row = db.execute("SELECT goal,files,context,phase,error FROM autonomous_jobs WHERE id=?", (job,)).fetchone()
    if row is None:
        raise ValueError("Unknown workflow")
    steps = [{"position": pos, "goal": goal, "task": task, "phase": phase,
              "receipt": json.loads(receipt) if receipt else None}
             for pos, goal, task, phase, receipt in db.execute(
                 "SELECT position,goal,task,phase,receipt FROM autonomous_steps WHERE job=? ORDER BY position", (job,))]
    attempts = [{"position": pos, "task": task, "error": error}
                for pos, task, error in db.execute(
                    "SELECT position,task,error FROM autonomous_attempts WHERE job=? ORDER BY created", (job,))]
    checks = db.execute("SELECT cases FROM autonomous_acceptance WHERE job=?", (job,)).fetchone()
    return {"id": job, "goal": row[0], "files": json.loads(row[1]),
            "context": json.loads(row[2]), "phase": row[3], "error": row[4], "steps": steps,
            "attempts": attempts, "acceptance": json.loads(checks[0]) if checks else None}


def _check_acceptance(root, task, cases):
    manifest = json.loads((root / "file-runs" / task / ".manifest.json").read_text())
    if manifest.get("independent_acceptance") != acceptance.receipt(cases):
        raise ValueError("Independent acceptance receipt missing or changed")


def completed_outputs(db, root, job):
    state = status(db, job)
    if state["phase"] != "complete" or not state["steps"]:
        raise ValueError("Workflow is not complete")
    outputs = None
    for step in state["steps"]:
        child = db.execute("SELECT spec,phase FROM flexible WHERE id=?", (step["task"],)).fetchone()
        receipt = step["receipt"]
        if (step["phase"] != "complete" or child is None or child[1] != "passed"
                or not isinstance(receipt, dict) or digest(json.loads(child[0])) != receipt.get("spec_sha256")):
            raise ValueError("Workflow child identity changed")
        outputs, hashes = workflow_state.read_verified_artifacts(root, step["task"])
        if hashes != receipt.get("sha256") or not set(FILES) <= set(outputs):
            raise ValueError("Workflow artifact receipt changed")
    if state["acceptance"] is not None:
        _check_acceptance(root, state["steps"][-1]["task"], state["acceptance"])
    return outputs


def recover(db):
    with db:
        db.execute("UPDATE autonomous_jobs SET phase='queued' WHERE phase='planning'")


def resume(db, root, job):
    """Explicit, one-time retry of a failed child; preserve its original row."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        state = status(db, job)
        if state["phase"] != "failed":
            raise ValueError("Only failed workflows can be resumed")
        if not state["steps"]:
            db.execute("UPDATE autonomous_jobs SET phase='queued',error=NULL WHERE id=?", (job,))
            return
        step = next((step for step in state["steps"] if step["phase"] == "submitted"), None)
        if step is None or state["error"] != "Child task failed: " + step["task"]:
            raise ValueError("Workflow failure requires manual investigation")
        child = db.execute("SELECT phase FROM flexible WHERE id=?", (step["task"],)).fetchone()
        if child is None or child[0] != "failed" or (root / "file-runs" / step["task"]).exists():
            raise ValueError("Failed child is not safe to retry")
        if db.execute("SELECT count(*) FROM autonomous_attempts WHERE job=? AND position=?",
                      (job, step["position"])).fetchone()[0] >= 1:
            raise ValueError("Retry limit reached")
        db.execute("INSERT INTO autonomous_attempts VALUES(?,?,?,?,?,?)",
                   (job, step["position"], step["task"], dump(step["receipt"]), state["error"], time.time()))
        db.execute("UPDATE autonomous_steps SET task=NULL,phase='waiting',receipt=NULL WHERE job=? AND position=?",
                   (job, step["position"]))
        db.execute("UPDATE autonomous_jobs SET phase='running',error=NULL WHERE id=?", (job,))


def parse_plan(raw):
    if type(raw) is not str or len(raw.encode()) > 3000:
        raise ValueError("Plan response bound")
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {"steps"}:
        raise ValueError("Plan schema")
    steps = data["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError("Plan step count")
    goals = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"goal"}:
            raise ValueError("Plan step schema")
        goal = step["goal"]
        if type(goal) is not str or not 1 <= len(goal.encode()) <= 350:
            raise ValueError("Plan step goal bound")
        if goal in goals:
            raise ValueError("Duplicate plan step")
        goals.append(goal)
    return goals


def plan_one(db, planner_factory):
    row = db.execute("SELECT id FROM autonomous_jobs WHERE phase='queued' ORDER BY created,id LIMIT 1").fetchone()
    if row is None:
        return False
    job = row[0]
    with db:
        if db.execute("UPDATE autonomous_jobs SET phase='planning' WHERE id=? AND phase='queued'", (job,)).rowcount != 1:
            return False
    state = status(db, job)
    try:
        planner = planner_factory()
        raw = planner.ask("workflow_plan", {"kind": "workflow", "goal": state["goal"],
                                            "files": state["files"], "memory": state["context"]})
        goals = parse_plan(raw)
        with db:
            for position, goal in enumerate(goals):
                db.execute("INSERT INTO autonomous_steps VALUES(?,?,?,NULL,'waiting',NULL)",
                           (job, position, goal))
            if db.execute("UPDATE autonomous_jobs SET phase='running' WHERE id=? AND phase='planning'", (job,)).rowcount != 1:
                raise RuntimeError("Workflow planning state changed")
    except Exception as exc:
        with db:
            db.execute("UPDATE autonomous_jobs SET phase='failed',error=? WHERE id=? AND phase='planning'",
                       ((type(exc).__name__ + ": " + str(exc))[:500], job))
        print("WORKFLOW_PLANNING_FAILED", job, type(exc).__name__, str(exc)[:500], flush=True)
    return True


def _fail(db, job, reason):
    db.execute("UPDATE autonomous_jobs SET phase='failed',error=? WHERE id=?", (reason[:500], job))


def advance(db, root, job):
    """Reconcile receipts and atomically admit at most one sequential child."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        state = status(db, job)
        if state["phase"] != "running":
            return state["phase"]
        if not state["steps"]:
            _fail(db, job, "Missing workflow plan")
            return "failed"
        files = state["files"]
        for step in state["steps"]:
            if step["phase"] not in ("submitted", "complete"):
                break
            child = db.execute("SELECT spec,phase FROM flexible WHERE id=?", (step["task"],)).fetchone()
            receipt = step["receipt"]
            try:
                valid_child = child is not None and receipt and digest(json.loads(child[0])) == receipt.get("spec_sha256")
            except (TypeError, ValueError):
                valid_child = False
            if not valid_child:
                _fail(db, job, "Child specification or identity changed")
                return "failed"
            if child[1] in workflow_state.ACTIVE:
                return "waiting"
            if child[1] != "passed":
                _fail(db, job, "Child task failed: " + step["task"])
                return "failed"
            try:
                outputs, hashes = workflow_state.read_verified_artifacts(root, step["task"])
                if step["position"] == state["steps"][-1]["position"] and state["acceptance"] is not None:
                    _check_acceptance(root, step["task"], state["acceptance"])
                if not set(FILES) <= set(outputs):
                    raise ValueError("Missing required workspace files")
                files = outputs
                if step["phase"] == "complete" and hashes != receipt.get("sha256"):
                    raise ValueError("Artifact receipt changed")
                if sum(len(value.encode()) for value in files.values()) > coding_tasks.WASI_FILE_BUDGET:
                    raise ValueError("Artifact bound")
            except (ValueError, KeyError, TypeError, OSError) as exc:
                _fail(db, job, "Child artifacts invalid: " + str(exc))
                return "failed"
            if step["phase"] == "submitted":
                receipt["sha256"] = hashes
                receipt["verification"] = ("user_cases_v1" if step["position"] == state["steps"][-1]["position"]
                                            and state["acceptance"] is not None else "model_verdict_and_integrity_only")
                db.execute("UPDATE autonomous_steps SET phase='complete',receipt=? WHERE job=? AND position=?",
                           (dump(receipt), job, step["position"]))
        waiting = next((step for step in state["steps"] if step["phase"] == "waiting"), None)
        if waiting is None:
            db.execute("UPDATE autonomous_jobs SET phase='complete' WHERE id=?", (job,))
            return "complete"
        if len(dump(files)) > MAX_PROMPT_FILES:
            _fail(db, job, "Workspace exceeds next-step prompt limit")
            return "failed"
        if (db.execute("SELECT count(*) FROM flexible").fetchone()[0] >= 100 or
                db.execute("SELECT count(*) FROM flexible WHERE phase IN (?,?,?,?)", workflow_state.ACTIVE).fetchone()[0] >= MAX_PENDING):
            return "queue_full"
        task = uuid.uuid4().hex
        spec = {"kind": "files", "goal": waiting["goal"] + " Output input.txt, note.txt and files needed by later steps.",
                "files": files, "workflow_goal": state["goal"], "memory": state["context"]}
        prior = db.execute("SELECT error FROM autonomous_attempts WHERE job=? AND position=? ORDER BY created DESC LIMIT 1",
                           (job, waiting["position"])).fetchone()
        if prior:
            spec["retry_feedback"] = prior[0][:500]
        if waiting["position"] == state["steps"][-1]["position"] and state["acceptance"] is not None:
            spec["acceptance"] = state["acceptance"]
        db.execute("INSERT INTO flexible VALUES(?,?,?,?)", (task, dump(spec), "queued", "[]"))
        db.execute("UPDATE autonomous_steps SET task=?,phase='submitted',receipt=? WHERE job=? AND position=?",
                   (task, dump({"spec_sha256": digest(spec)}), job, waiting["position"]))
        return "submitted"
