"""Resumable bounded synthetic file edits with leases and atomic publication."""
import hashlib, json, os, pathlib, time, uuid
import coding_tasks, flexible, text_tasks

LIMIT=32_768

def _tables(db):
    db.execute("CREATE TABLE IF NOT EXISTS file_leases(task_id TEXT PRIMARY KEY,owner TEXT NOT NULL,updated REAL NOT NULL)")

def submit(db,goal,files):
    if type(goal) is not str or not 1<=len(goal)<=500:raise ValueError("goal")
    if not isinstance(files,dict) or not 1<=len(files)<=8:raise ValueError("files")
    clean={}
    for name,content in files.items():
        p=pathlib.PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or not p.parts or type(content) is not str or len(content.encode())>LIMIT:raise ValueError("file bound")
        clean[str(p)]=content
    tid=uuid.uuid4().hex
    with db:db.execute("INSERT INTO flexible VALUES(?,?,?,?)",(tid,json.dumps({"goal":goal,"files":clean,"kind":"files"}),"queued","[]"))
    return tid

def recover(db,root,owner):
    """Recover work owned by an earlier server, never work active in this server."""
    _tables(db);recovered=[]
    rows=db.execute("SELECT f.id,f.history,l.owner FROM flexible f LEFT JOIN file_leases l ON l.task_id=f.id WHERE f.phase IN ('reserved','planned','repair')").fetchall()
    for tid,raw,lease_owner in rows:
        if lease_owner==owner:continue
        final=pathlib.Path(root)/"file-runs"/tid
        manifest=final/".manifest.json"
        history=json.loads(raw)
        data=None
        if manifest.is_file():
            candidate=json.loads(manifest.read_text())
            names=candidate.get("files") if isinstance(candidate,dict) else None
            hashes=candidate.get("sha256") if isinstance(candidate,dict) else None
            evidence=candidate.get("goal_verified") if isinstance(candidate,dict) else None
            if isinstance(names,list) and isinstance(hashes,dict) and isinstance(evidence,list) and set(names)==set(hashes):
                if all((final/name).is_file() and hashlib.sha256((final/name).read_bytes()).hexdigest()==hashes[name] for name in names):
                    data=candidate
        if data is not None:
            history.append({"recovered_commit":True,"files":data["files"],"sha256":data["sha256"],"goal_verified":data["goal_verified"]})
            with db:
                db.execute("UPDATE flexible SET phase='passed',history=? WHERE id=?",(json.dumps(history),tid))
                db.execute("DELETE FROM file_leases WHERE task_id=?",(tid,))
        else:
            if final.exists():
                os.replace(final,final.parent/(".corrupt-"+tid+"-"+uuid.uuid4().hex))
            history.append({"recovered":True})
            with db:
                db.execute("UPDATE flexible SET phase='queued',history=? WHERE id=?",(json.dumps(history),tid))
                db.execute("DELETE FROM file_leases WHERE task_id=?",(tid,))
        recovered.append(tid)
    return recovered

def _verify(raw,outputs):
    verdict=json.loads(raw)
    if not isinstance(verdict,dict) or set(verdict)!={"satisfied","evidence"} or verdict["satisfied"] is not True:raise ValueError("goal not satisfied")
    evidence=verdict["evidence"]
    if not isinstance(evidence,list) or not evidence:raise ValueError("evidence")
    for item in evidence:
        if not isinstance(item,dict) or set(item)!={"file","contains"}:raise ValueError("evidence")
        if item["file"] not in outputs or type(item["contains"]) is not str or not item["contains"] or item["contains"] not in outputs[item["file"]]:raise ValueError("false evidence")
    return evidence

def run(db,tid,ask,root,owner,*,coding_executor=None,deadline=None,acceptance_check=None):
    _tables(db);s=flexible.status(db,tid)
    if s["phase"]!="queued" or s["spec"].get("kind")!="files":raise RuntimeError("task refused")
    history=list(s["history"]) if coding_executor else []
    with db:
        if db.execute("UPDATE flexible SET phase='reserved',history=? WHERE id=? AND phase='queued'",(json.dumps(history),tid)).rowcount!=1:raise RuntimeError("reservation denied")
        db.execute("INSERT OR REPLACE INTO file_leases VALUES(?,?,?)",(tid,owner,time.time()))
    phase="reserved";spec=s["spec"]
    task={**{key:value for key,value in spec.items() if key!="acceptance"},"kind":"coding"} if coding_executor else spec
    def request(stage,data):
        if deadline is not None and time.monotonic()>=deadline:
            raise RuntimeError("Worker budget exhausted")
        answer=ask(stage,data)
        if deadline is not None and time.monotonic()>=deadline:
            raise RuntimeError("Worker budget exhausted")
        return answer
    try:
        plan=request("plan",task)
        if type(plan) is not str or not 1<=len(plan)<=800:raise ValueError("plan")
        history.append({"plan":plan});flexible.save(db,tid,phase,"planned",history);phase="planned"
        for attempt in range(2):
            raw=None;outputs=None
            try:
                stage_name="repair" if attempt else "implement"
                if coding_executor:
                    context={**task,"plan":plan}
                    if attempt:context["previous"]=history[-1]
                    raw=request(stage_name,context)
                    files,steps,exports=coding_tasks.candidate(raw,spec["files"])
                    remaining=20 if deadline is None else deadline-time.monotonic()
                    outputs=coding_executor(files,steps,exports,remaining)
                    if set(coding_tasks.check_files(outputs))!=set(exports):
                        raise ValueError("Unexpected artifact names")
                else:
                    raw=request(stage_name,{**spec,"history":history})
                    changes=json.loads(raw)
                    if not isinstance(changes,dict) or not changes or set(changes)-set(spec["files"]):raise ValueError("changes")
                    outputs=dict(spec["files"])
                    for name,pipeline in changes.items():outputs[name]=text_tasks.apply(text_tasks.parse(json.dumps(pipeline)),outputs[name])
                    if any(len(value.encode())>LIMIT for value in outputs.values()):raise ValueError("output bound")
                independent=acceptance_check(outputs) if acceptance_check is not None else None
                # Explicit input/output cases are the acceptance contract. Model
                # review is used for steps without an independent proof.
                evidence=[]
                if independent is None:
                    evidence=_verify(request("verify",{**task,"files":outputs,"inputs":spec["files"]} if coding_executor else
                                             {"kind":"files","goal":spec["goal"],"files":outputs}),outputs)
                base=pathlib.Path(root)/"file-runs";base.mkdir(mode=0o700,parents=True,exist_ok=True)
                stage=base/(".stage-"+tid+"-"+uuid.uuid4().hex);stage.mkdir(mode=0o700)
                hashes={}
                for name,value in outputs.items():
                    dest=stage/name;dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True);dest.write_bytes(value.encode())
                    hashes[name]=hashlib.sha256(value.encode()).hexdigest()
                manifest={"files":sorted(outputs),"sha256":hashes,"goal_verified":evidence}
                if independent is not None:manifest["independent_acceptance"]=independent
                (stage/".manifest.json").write_text(json.dumps(manifest))
                os.replace(stage,base/tid)
                history.append({"attempt":attempt+1,"files":sorted(outputs),"sha256":hashes,"goal_verified":evidence,"committed":True})
                if independent is not None:history[-1]["independent_acceptance"]=independent
                flexible.save(db,tid,phase,"passed",history)
                with db:db.execute("DELETE FROM file_leases WHERE task_id=?",(tid,))
                return flexible.status(db,tid)
            except (ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:
                # Give the next model attempt the failed candidate and what actually
                # happened, not just a generic error. Bound persisted feedback.
                failure={"attempt":attempt+1,"error":str(exc)[:500]}
                if (coding_executor and attempt and failure["error"].startswith("SyntaxError:")
                        and history[-1].get("error")==failure["error"]):
                    failure["repeated_syntax_diagnostic"]=True
                if isinstance(raw,str):failure["candidate"]=raw[:coding_tasks.MAX_REPLY if coding_executor else 800]
                if outputs is not None:
                    failure["observed_outputs"]={name:value[:160] for name,value in outputs.items()}
                    if any(len(value)>160 for value in outputs.values()):
                        failure["observed_outputs_truncated"]=True
                history.append(failure)
                nxt="failed" if attempt else "repair";flexible.save(db,tid,phase,nxt,history);phase=nxt
                if phase=="failed":
                    with db:db.execute("DELETE FROM file_leases WHERE task_id=?",(tid,))
                    return flexible.status(db,tid)
    except Exception as exc:
        history.append({"error":type(exc).__name__,"detail":str(exc)[:500]});flexible.save(db,tid,phase,"failed",history)
        with db:db.execute("DELETE FROM file_leases WHERE task_id=?",(tid,))
        raise
