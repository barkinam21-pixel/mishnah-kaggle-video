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
MAX_PENDING = 5
ACTIVE = ("queued", "reserved", "planned", "repair")
ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")
TASK_ID = re.compile(r"[0-9a-f]{32}")


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _bounded(value, limit):
    if type(value) is not str or not 1 <= len(value.encode()) <= limit:
        raise ValueError("Text bound")
    return value


def initialize(db):
    if db.in_transaction:
        raise RuntimeError("Initialize outside a transaction")
    with db:
        db.execute("BEGIN IMMEDIATE")
        _initialize(db)


def _initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS v30_workflows(
        id TEXT PRIMARY KEY, goal TEXT NOT NULL, created REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS v30_steps(
        workflow TEXT NOT NULL, name TEXT NOT NULL, position INTEGER NOT NULL,
        spec TEXT NOT NULL, task TEXT UNIQUE, phase TEXT NOT NULL,
        receipt TEXT, PRIMARY KEY(workflow,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS v30_memory(
        scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
        source TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(scope,key))""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(v30_memory)")}
    if "revision" not in columns:
        db.execute("ALTER TABLE v30_memory ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
    db.execute("CREATE TABLE IF NOT EXISTS v31_memory_clock(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO v31_memory_clock VALUES(1,0)")
    db.execute("UPDATE v31_memory_clock SET revision=max(revision,(SELECT coalesce(max(revision),0) FROM v30_memory)) WHERE id=1")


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
                if type(value["step"]) is not str or value["step"] not in deps:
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
    plan = json.loads(_dump(validate_plan(plan)))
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
    if not isinstance(data, dict):
        raise ValueError("Invalid manifest object")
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
        if len(raw) > 32768 or hashlib.sha256(raw).hexdigest() != hashes[name]:
            raise ValueError("Artifact hash mismatch")
        outputs[name] = raw.decode()
    coding_tasks.check_files(outputs)
    if sum(len(v.encode()) for v in outputs.values()) > 65536:
        raise ValueError("Aggregate artifact bound")
    return outputs, hashes


def _spec_digest(spec):
    return hashlib.sha256(_dump(spec).encode()).hexdigest()


def _block(db, wid, row, reason):
    receipt = dict(row["receipt"] or {})
    receipt["blocked_reason"] = reason
    db.execute("UPDATE v30_steps SET phase='blocked',receipt=? WHERE workflow=? AND name=?",
               (_dump(receipt), wid, row["name"]))
    return "blocked"


def _child_spec(db, row):
    child = db.execute("SELECT spec,phase FROM flexible WHERE id=?", (row["task"],)).fetchone()
    if child is None:
        raise ValueError("Missing child")
    spec = json.loads(child[0])
    if (not row["receipt"] or row["receipt"].get("spec_sha256") != _spec_digest(spec)):
        raise ValueError("Child specification changed or missing receipt")
    return spec, child[1]


def _verified(db, root, row):
    _, phase = _child_spec(db, row)
    if phase != "passed" or row["receipt"].get("independently_verified") is not True:
        raise ValueError("Invalid verified child state")
    outputs, hashes = read_verified_artifacts(root, row["task"])
    if hashes != row["receipt"].get("sha256"):
        raise ValueError("Verified artifact changed")
    return outputs


def advance(db, root, wid, verifier):
    """Reconcile one child or admit one, atomically.

    The verifier is trusted, bounded, deterministic, and must not call network,
    models or this database. The caller must use a private trusted artifact root.
    No retry of a failed child or claim of semantic correctness from hashes alone.
    """
    if not callable(verifier) or db.in_transaction:
        raise ValueError("Independent verifier and idle connection required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = status(db, wid)
        by_name = {row["name"]: row for row in rows}
        if any(row["phase"] == "blocked" for row in rows):
            return "blocked"
        # Recheck all verified children, even on a completed workflow and even
        # when a dependency is ordering-only rather than an input binding.
        verified = {}
        for row in rows:
            if row["phase"] == "verified":
                try:
                    verified[row["name"]] = _verified(db, root, row)
                except (ValueError, OSError, KeyError, TypeError):
                    return _block(db, wid, row, "verified_child_integrity")
        for row in rows:
            if row["phase"] != "submitted":
                continue
            try:
                spec, phase = _child_spec(db, row)
            except (ValueError, KeyError, TypeError):
                return _block(db, wid, row, "child_identity")
            if phase in ACTIVE:
                return "waiting"
            if phase != "passed":
                return _block(db, wid, row, "child_not_passed")
            try:
                outputs, hashes = read_verified_artifacts(root, row["task"])
                if verifier(row["spec"], spec["files"], outputs) is not True:
                    return _block(db, wid, row, "semantic_rejection")
            except (ValueError, OSError, KeyError, TypeError):
                return _block(db, wid, row, "artifact_or_verifier_error")
            receipt = {**row["receipt"], "sha256": hashes, "independently_verified": True}
            db.execute("UPDATE v30_steps SET phase='verified',receipt=? WHERE workflow=? AND name=?",
                       (_dump(receipt), wid, row["name"]))
            return "verified"
        for row in rows:
            if row["phase"] != "waiting":
                continue
            node = row["spec"]
            if any(by_name[d]["phase"] != "verified" for d in node["after"]):
                return "waiting"
            inputs = {}
            try:
                for name, value in node["inputs"].items():
                    inputs[name] = value if isinstance(value, str) else verified[value["step"]][value["file"]]
                    if len(inputs[name].encode()) > MAX_INPUT:
                        raise ValueError("Bound input exceeds queue limit")
            except (ValueError, KeyError, TypeError):
                return _block(db, wid, row, "dependency_binding")
            if (db.execute("SELECT count(*) FROM flexible").fetchone()[0] >= 100
                    or db.execute("SELECT count(*) FROM flexible WHERE phase IN (?,?,?,?)",
                                  ACTIVE).fetchone()[0] >= MAX_PENDING):
                return "queue_full"
            task = uuid.uuid4().hex
            spec = {"kind": "files", "goal": node["goal"], "files": inputs}
            receipt = {"spec_sha256": _spec_digest(spec)}
            db.execute("INSERT INTO flexible VALUES(?,?,?,?)",
                       (task, _dump(spec), "queued", "[]"))
            db.execute("UPDATE v30_steps SET phase='submitted',task=?,receipt=? WHERE workflow=? AND name=?",
                       (task, _dump(receipt), wid, row["name"]))
            return "submitted"
        if all(row["phase"] == "verified" for row in rows):
            return "complete"
        raise RuntimeError("Unknown workflow state")


def _identity(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Memory identity")
    return value


def _next_revision(db):
    # A deleted and recreated key must never reuse a stale revision.
    db.execute("UPDATE v31_memory_clock SET revision=revision+1 WHERE id=1")
    return db.execute("SELECT revision FROM v31_memory_clock WHERE id=1").fetchone()[0]


def remember(db, scope, key, value, *, user_confirmed=False, expected_revision=None):
    """Create or compare-and-swap an explicitly approved local note."""
    if user_confirmed is not True:
        raise ValueError("Explicit note confirmation required")
    _identity(scope)
    _identity(key)
    _bounded(value, 1000)
    initialize(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revision FROM v30_memory WHERE scope=? AND key=?", (scope,key)).fetchone()
        if row is None:
            if expected_revision is not None:
                raise ValueError("Memory revision conflict")
            if db.execute("SELECT count(*) FROM v30_memory").fetchone()[0] >= MAX_NOTES:
                raise ValueError("Memory limit")
            revision = _next_revision(db)
            db.execute("INSERT INTO v30_memory(scope,key,value,source,created,revision) VALUES(?,?,?,?,?,?)",
                       (scope,key,value,"user_confirmed",time.time(),revision))
            return revision
        if type(expected_revision) is not int or expected_revision != row[0]:
            raise ValueError("Memory revision conflict")
        revision = _next_revision(db)
        db.execute("UPDATE v30_memory SET value=?,source=?,created=?,revision=? WHERE scope=? AND key=?",
                   (value,"user_confirmed",time.time(),revision,scope,key))
        return revision


def memory_page(db, scope, *, after=None):
    """Stable key pagination; explicit local reads only, no prompt injection."""
    _identity(scope)
    if after is not None:
        _identity(after)
    rows = db.execute("SELECT key,value,revision FROM v30_memory WHERE scope=? AND key>? ORDER BY key LIMIT 9",
                      (scope,after or "")).fetchall()
    return {"notes":[{"key":key,"value":value,"revision":rev} for key,value,rev in rows[:8]],
            "next":rows[7][0] if len(rows)>8 else None}


def recall(db, scope):
    """Compatibility helper: first page only."""
    return {note["key"]:note["value"] for note in memory_page(db,scope)["notes"]}


def forget(db, scope, key, *, expected_revision):
    _identity(scope)
    _identity(key)
    if type(expected_revision) is not int or expected_revision < 1:
        raise ValueError("Memory revision required")
    with db:
        return db.execute("DELETE FROM v30_memory WHERE scope=? AND key=? AND revision=?",
                          (scope,key,expected_revision)).rowcount == 1
