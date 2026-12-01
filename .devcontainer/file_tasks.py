"""Resumable, bounded synthetic file edits driven by declarative operations."""
import hashlib, json, os, pathlib, uuid
import flexible
from text_tasks import parse

LIMIT = 32_768

def submit(db, goal, files):
    if type(goal) is not str or not 1 <= len(goal) <= 500: raise ValueError("goal")
    if not isinstance(files, dict) or not 1 <= len(files) <= 8: raise ValueError("files")
    clean = {}
    for name, content in files.items():
        p = pathlib.PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or not p.parts or type(content) is not str or len(content.encode()) > LIMIT: raise ValueError("file bound")
        clean[str(p)] = content
    tid=uuid.uuid4().hex
    with db: db.execute("INSERT INTO flexible VALUES(?,?,?,?)",(tid,json.dumps({"goal":goal,"files":clean,"kind":"files"}),"queued","[]"))
    return tid

def recover(db):
    """Return reserved tasks to queued only when no file has been committed."""
    rows=db.execute("SELECT id,history FROM flexible WHERE phase IN ('reserved','planned','repair')").fetchall()
    recovered=[]
    for tid, raw in rows:
        history=json.loads(raw)
        if any("committed" in item for item in history): continue
        with db: db.execute("UPDATE flexible SET phase='queued',history=? WHERE id=? AND phase IN ('reserved','planned','repair')",(json.dumps(history+[{"recovered":True}]),tid))
        recovered.append(tid)
    return recovered

def run(db, tid, ask, root):
    s=flexible.status(db,tid)
    if s["phase"]!="queued" or s["spec"].get("kind")!="files": raise RuntimeError("task refused")
    phase="reserved"; history=[]; flexible.save(db,tid,"queued",phase,history)
    spec=s["spec"]
    try:
        plan=ask("plan",{"goal":spec["goal"],"files":spec["files"]})
        if type(plan) is not str or not 1<=len(plan)<=800: raise ValueError("plan")
        history.append({"plan":plan}); flexible.save(db,tid,phase,"planned",history); phase="planned"
        for attempt in range(2):
            raw=ask("implement" if attempt==0 else "repair",{"goal":spec["goal"],"files":spec["files"],"history":history})
            try:
                changes=json.loads(raw)
                if not isinstance(changes,dict) or set(changes)-set(spec["files"]): raise ValueError()
                staged={}
                for name, pipeline in changes.items():
                    steps=parse(json.dumps(pipeline))
                    staged[name]=__import__("text_tasks").apply(steps,spec["files"][name])
                if not staged: raise ValueError()
                for name, value in staged.items():
                    if len(value.encode())>LIMIT: raise ValueError()
                base=pathlib.Path(root)/"file-runs"/tid
                base.mkdir(mode=0o700,parents=True,exist_ok=True)
                for name,value in staged.items():
                    dest=base/name;dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                    tmp=dest.with_name(dest.name+".tmp");tmp.write_text(value);os.replace(tmp,dest)
                history.append({"attempt":attempt+1,"files":sorted(staged),"sha256":{n:hashlib.sha256(v.encode()).hexdigest() for n,v in staged.items()},"committed":True})
                flexible.save(db,tid,phase,"passed",history); return flexible.status(db,tid)
            except (ValueError,TypeError,KeyError,json.JSONDecodeError):
                history.append({"attempt":attempt+1,"error":"invalid bounded operation set"})
                nxt="failed" if attempt else "repair"; flexible.save(db,tid,phase,nxt,history);phase=nxt
                if phase=="failed": return flexible.status(db,tid)
    except Exception as e:
        history.append({"error":type(e).__name__});flexible.save(db,tid,phase,"failed",history);raise
