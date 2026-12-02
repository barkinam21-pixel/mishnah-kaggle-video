"""Opt-in durable synthetic DAG scheduler on the existing SQLite queue.

No inference, network, subprocess, automatic retries, or model-written memory.
A trusted caller supplies an independent verifier. No mobile integration yet.
"""
import hashlib
import json
import pathlib
import re
import time
import uuid

import coding_tasks

NAMES = {"input.txt", "note.txt"}
MAX_STEPS = 6
MAX_INPUT = 1000
MAX_WORKFLOWS = 20
MAX_NOTES = 100
ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")
TASK_ID = re.compile(r"[0-9a-f]{32}")


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _bounded(value, limit):
    if type(value) is not str or not 1 <= len(value.encode()) <= limit:
        raise ValueError("Text bound")
    return value


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS v30_workflows(
        id TEXT PRIMARY KEY, goal TEXT NOT NULL, created REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS v30_steps(
        workflow TEXT NOT NULL, name TEXT NOT NULL, position INTEGER NOT NULL,
        spec TEXT NOT NULL, task TEXT UNIQUE, phase TEXT NOT NULL,
        receipt TEXT, PRIMARY KEY(workflow,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS v30_memory(
        scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
        source TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(scope,key))""")
    db.commit()


def validate_plan(plan):
    """Validate a proposed plan as data; dependencies must precede consumers."""
    if not isinstance(plan, list) or not 1 <= len(plan) <= MAX_STEPS:
        raise ValueError("Step count")
    seen = set()
    for node in plan:
        if not isinstance(node, dict) or set(node) != {"id", "goal", "after", "inputs"}:
            raise ValueError("Step schema")
        name = node["id"]
        if not isinstance(name, str) or not ID.fullmatch(name) or name in seen:
            raise ValueError("Step identity")
        _bounded(node["goal"], 500)
        deps = node["after"]
        if (not isinstance(deps, list) or any(type(d) is not str for d in deps)
                or len(set(deps)) != len(deps) or not set(deps) <= seen):
            raise ValueError("Dependency must precede consumer")
        inputs = node["inputs"]
        if not isinstance(inputs, dict) or set(inputs) != NAMES:
            raise ValueError("Existing queue input names required")
        for value in inputs.values():
            if isinstance(value, str):
                if len(value.encode()) > MAX_INPUT:
                    raise ValueError("Input bound")
            elif isinstance(value, dict) and set(value) == {"step", "file"}:
                if value["step"] not in deps:
                    raise ValueError("Undeclared artifact dependency")
                coding_tasks.file_name(value["file"])
            else:
                raise ValueError("Input binding")
        seen.add(name)
    return plan


def create(db, goal, plan, *, synthetic_confirmed=False):
    if synthetic_confirmed is not True:
        raise ValueError("Synthetic public data confirmation required")
    _bounded(goal, 500)
    validate_plan(plan)
    initialize(db)
    wid = uuid.uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT count(*) FROM v30_workflows").fetchone()[0] >= MAX_WORKFLOWS:
            raise ValueError("Workflow limit")
        db.execute("INSERT INTO v30_workflows VALUES(?,?,?)", (wid, goal, time.time()))
        for pos, node in enumerate(plan):
            db.execute("INSERT INTO v30_steps VALUES(?,?,?,?,NULL,'waiting',NULL)",
                       (wid, node["id"], pos, _dump(node)))
    return wid


def status(db, wid):
    if db.execute("SELECT 1 FROM v30_workflows WHERE id=?", (wid,)).fetchone() is None:
        raise ValueError("Unknown workflow")
    return [{"name": name, "spec": json.loads(spec), "task": task, "phase": phase,
             "receipt": json.loads(receipt) if receipt else None}
            for name, spec, task, phase, receipt in db.execute(
                "SELECT name,spec,task,phase,receipt FROM v30_steps WHERE workflow=? ORDER BY position",
                (wid,))]


def read_verified_artifacts(root, task):
    """Recheck exact published bytes; a hash is integrity, not correctness."""
    if not isinstance(task, str) or not TASK_ID.fullmatch(task):
        raise ValueError("Invalid task identity")
    directory = pathlib.Path(root) / "file-runs" / task
    if directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("Symlink artifact directory")
    manifest = directory / ".manifest.json"
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 65536:
        raise ValueError("Invalid manifest")
    data = json.loads(manifest.read_text())
    names, hashes = data["files"], data["sha256"]
    if (not isinstance(names, list) or not 1 <= len(names) <= 8
            or any(type(n) is not str for n in names)
            or len(set(names)) != len(names) or not isinstance(hashes, dict)
            or set(names) != set(hashes)):
        raise ValueError("Manifest names")
    outputs = {}
    for name in names:
        coding_tasks.file_name(name)
        path = directory / name
        if any(p.is_symlink() for p in [path, *path.parents] if p != directory.parent.parent):
            raise ValueError("Symlink artifact")
        if not path.is_file() or path.stat().st_size > 32768:
            raise ValueError("Artifact bound")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != hashes[name]:
            raise ValueError("Artifact hash mismatch")
        outputs[name] = raw.decode()
    coding_tasks.check_files(outputs)
    if sum(len(v.encode()) for v in outputs.values()) > 65536:
        raise ValueError("Aggregate artifact bound")
    return outputs, hashes


def advance(db, root, wid, verifier):
    """One atomic reconciliation or admission. Existing worker executes child.

    verifier(node_spec, original_inputs, outputs) must be a trusted, independent
    deterministic check returning exactly True. Never use model verdict alone.
    No new child is admitted if a prior child failed or has not been verified.
    """
    if not callable(verifier):
        raise ValueError("Independent verifier required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = status(db, wid)
        by_name = {row["name"]: row for row in rows}
        if any(row["phase"] == "blocked" for row in rows):
            return "blocked"
        for row in rows:
            if row["phase"] == "submitted":
                child = db.execute("SELECT spec,phase FROM flexible WHERE id=?", (row["task"],)).fetchone()
                if child is None:
                    raise RuntimeError("Missing child task")
                if child[1] not in ("passed", "failed"):
                    return "waiting"
                receipt = None
                phase = "blocked"
                if child[1] == "passed":
                    try:
                        outputs, hashes = read_verified_artifacts(root, row["task"])
                        if verifier(row["spec"], json.loads(child[0])["files"], outputs) is True:
                            receipt = _dump({"sha256": hashes, "independently_verified": True})
                            phase = "verified"
                    except (ValueError, OSError, KeyError, TypeError):
                        pass
                db.execute("UPDATE v30_steps SET phase=?,receipt=? WHERE workflow=? AND name=?",
                           (phase, receipt, wid, row["name"]))
                return phase
        for row in rows:
            if row["phase"] != "waiting":
                continue
            node = row["spec"]
            if any(by_name[d]["phase"] != "verified" for d in node["after"]):
                return "waiting"
            inputs = {}
            for name, value in node["inputs"].items():
                if isinstance(value, str):
                    inputs[name] = value
                else:
                    source = by_name[value["step"]]
                    outputs, hashes = read_verified_artifacts(root, source["task"])
                    if hashes != source["receipt"]["sha256"]:
                        raise ValueError("Dependency receipt mismatch")
                    inputs[name] = outputs[value["file"]]
                if len(inputs[name].encode()) > MAX_INPUT:
                    raise ValueError("Bound input exceeds queue limit")
            if db.execute("SELECT count(*) FROM flexible").fetchone()[0] >= 100:
                raise RuntimeError("Queue full")
            task = uuid.uuid4().hex
            db.execute("INSERT INTO flexible VALUES(?,?,?,?)",
                       (task, _dump({"kind": "files", "goal": node["goal"], "files": inputs}), "queued", "[]"))
            db.execute("UPDATE v30_steps SET phase='submitted',task=? WHERE workflow=? AND name=?",
                       (task, wid, row["name"]))
            return "submitted"
        return "complete"


def remember(db, scope, key, value, *, user_confirmed=False):
    """Explicit local note; never auto-store model output, credentials or prompts."""
    if user_confirmed is not True:
        raise ValueError("Explicit note confirmation required")
    for name in (scope, key):
        if not isinstance(name, str) or not ID.fullmatch(name):
            raise ValueError("Memory identity")
    _bounded(value, 1000)
    initialize(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        exists = db.execute("SELECT 1 FROM v30_memory WHERE scope=? AND key=?", (scope,key)).fetchone()
        if not exists and db.execute("SELECT count(*) FROM v30_memory").fetchone()[0] >= MAX_NOTES:
            raise ValueError("Memory limit")
        db.execute("INSERT OR REPLACE INTO v30_memory VALUES(?,?,?,?,?)",
                   (scope,key,value,"user_confirmed",time.time()))


def recall(db, scope):
    """Local explicit retrieval; no automatic injection into any model prompt."""
    return dict(db.execute("SELECT key,value FROM v30_memory WHERE scope=? ORDER BY key LIMIT 8", (scope,)))


def forget(db, scope, key):
    with db:
        return db.execute("DELETE FROM v30_memory WHERE scope=? AND key=?", (scope,key)).rowcount == 1
