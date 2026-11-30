"""Agent Cloud Pilot V11: fixed synthetic tasks only, no general-purpose agent."""
import argparse
import ast
import hashlib
import json
import os
import pathlib
import sqlite3
import subprocess
import tempfile
import tomllib
import uuid

MODEL = "opencode/deepseek-v4.1-flash-free"
PRICE_URL = "https://raw.githubusercontent.com/anomalyco/models.dev/dev/providers/opencode/models/deepseek-v4.1-flash-free.toml"
PRICE_BLOB = "52b5ae61d0617d1125e30e7ea16328800667fe96"
EXPECTED = "sum(x for x in values if x > 0)"
DEFAULT_ROOT = pathlib.Path.home() / ".agent-cloud-pilot-v11"

def open_db(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(root / "tasks.sqlite3", timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, state TEXT NOT NULL, result TEXT)")
    db.commit()
    return db

def create(db):
    tid = uuid.uuid4().hex
    with db:
        db.execute("INSERT INTO tasks VALUES (?, 'queued', NULL)", (tid,))
    return tid

def reserve(db, tid):
    with db:
        n = db.execute("UPDATE tasks SET state='reserved' WHERE id=? AND state='queued'", (tid,)).rowcount
    return n == 1

def finish(db, tid, state, result):
    assert state in ("passed", "failed")
    with db:
        n = db.execute("UPDATE tasks SET state=?,result=? WHERE id=? AND state='reserved'",
                       (state, json.dumps(result), tid)).rowcount
        assert n == 1

def rows(db):
    return [{"id": t, "state": s, "result": json.loads(r) if r else None}
            for t, s, r in db.execute("SELECT id,state,result FROM tasks ORDER BY rowid")]

def validate_price(raw):
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != PRICE_BLOB:
        raise ValueError("Price metadata changed")
    d = tomllib.loads(raw.decode())
    if d.get("schema") != 2 or d.get("status") == "deprecated" or d.get("cost") != {
        "text": {"input": {"price": 0, "cache": {"read": 0}}, "output": {"price": 0}}
    }:
        raise ValueError("Zero-price metadata not verified")

def invoke(root):
    if os.environ.get("CODESPACES") != "true" or os.getuid() == 0:
        raise RuntimeError("Live dispatch requires non-root Codespaces")
    cli = root / "runtime/node_modules/.bin/opencode"
    if not cli.is_file():
        raise RuntimeError("Pinned CLI is not installed")
    with tempfile.TemporaryDirectory(prefix="pilot-task-", dir=root) as t:
        base = pathlib.Path(t)
        home = base / "home"
        home.mkdir()
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8",
               "XDG_CONFIG_HOME": str(home / "config"), "XDG_DATA_HOME": str(home / "data"),
               "XDG_CACHE_HOME": str(home / "cache"), "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
               "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_PROJECT_CONFIG": "1"}
        raw = subprocess.check_output(["curl","-fsSL","--max-time","25",PRICE_URL],
                                      env=env, stdin=subprocess.DEVNULL, timeout=30)
        validate_price(raw)
        catalog = subprocess.check_output([str(cli),"models"], env=env, cwd=base,
                                          stdin=subprocess.DEVNULL, text=True, timeout=45)
        if MODEL not in catalog.splitlines():
            raise RuntimeError("Free model unavailable")
        config = base / "config.json"
        config.write_text(json.dumps({"model":MODEL,"agents":{"title":{"model":MODEL}},
          "policies":[{"action":"provider.use","resource":"*","effect":"deny"},
                      {"action":"provider.use","resource":"opencode","effect":"allow"},
                      {"action":"tool.use","resource":"*","effect":"deny"}]}))
        env["OPENCODE_CONFIG"] = str(config)
        prompt = "Synthetic programming exercise: replace sum(values) with an expression that sums only strictly positive numbers. Return exactly sum(x for x in values if x > 0), no markdown, tools or explanation."
        output = subprocess.check_output([str(cli),"run","--model",MODEL,"--agent","plan","--format","json",prompt],
                                        env=env,cwd=base,stdin=subprocess.DEVNULL,text=True,timeout=90)
        events = [json.loads(x) for x in output.splitlines() if x.strip()]
        if any(e.get("type") in ("error","tool_use","tool_call") for e in events):
            raise RuntimeError("Model error or tool use")
        text = "".join(e.get("part",{}).get("text","") for e in events if e.get("type")=="text").strip()
        if not 0 < len(text) < 300 or ast.dump(ast.parse(text,mode="eval")) != ast.dump(ast.parse(EXPECTED,mode="eval")):
            raise ValueError("Unexpected response")
        for values, expected in [([],0),([-3,2,5],7),([-1,-2],0),([4,1],5)]:
            assert sum(x for x in values if x > 0) == expected
        return {"model":MODEL,"cases_passed":4}

def run(db, root, tid, executor=invoke):
    if not reserve(db, tid):
        raise RuntimeError("Task not queued; replay refused")
    try:
        result = executor(root)
    except Exception as exc:
        finish(db, tid, "failed", {"error_type":type(exc).__name__})
        raise
    finish(db, tid, "passed", result)
    return result

def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("new")
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("task_id")
    a = p.parse_args()
    with open_db(DEFAULT_ROOT) as db:
        if a.command == "new":
            print(create(db))
        elif a.command == "status":
            print(json.dumps(rows(db), indent=2))
        else:
            print(json.dumps(run(db, DEFAULT_ROOT, a.task_id)))

if __name__ == "__main__":
    main()
