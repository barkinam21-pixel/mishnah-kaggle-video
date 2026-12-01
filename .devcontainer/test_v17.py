"""Deterministic V17 recovery and multi-file task checks. Never calls a model."""
import pathlib, tempfile, json, sys
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import file_tasks, flexible

class Planner:
    def ask(self,phase,data):
        if phase=="plan": return "uppercase synthetic labels and add a prefix to the note"
        if phase=="verify": return json.dumps({"satisfied":True,"evidence":[{"file":"labels.txt","contains":"ALPHA"},{"file":"notes/note.txt","contains":"OK:"}]})
        return json.dumps({"labels.txt":[{"op":"upper"}],"notes/note.txt":[{"op":"prefix","value":"OK: "}]})

with tempfile.TemporaryDirectory() as temp:
    root=pathlib.Path(temp); db=flexible.connect(root/"queue.sqlite")
    tid=file_tasks.submit(db,"Normalize sample files",{"labels.txt":"alpha\nbeta","notes/note.txt":"checked"})
    assert file_tasks.recover(db,root,"boot")==[]
    result=file_tasks.run(db,tid,Planner().ask,root,"boot")
    assert result["phase"]=="passed"
    out=root/"file-runs"/tid
    assert (out/"labels.txt").read_text()=="ALPHA\nBETA"
    assert (out/"notes/note.txt").read_text()=="OK: checked"
    hashes=result["history"][-1]["sha256"]
    import hashlib
    for name,digest in hashes.items(): assert hashlib.sha256((out/name).read_bytes()).hexdigest()==digest
    assert file_tasks.recover(db,root,"boot")==[]
    # Interrupted pre-commit work resumes once from the queue.
    tid2=file_tasks.submit(db,"recover",{"x.txt":"a"})
    flexible.save(db,tid2,"queued","reserved",[])
    assert file_tasks.recover(db,root,"new-boot")==[tid2]
    assert flexible.status(db,tid2)["phase"]=="queued"
    # Path traversal and unsupported shell-like operations are rejected.
    for files in ({"../bad":"x"},{"/absolute":"x"}):
        try:file_tasks.submit(db,"bad",files)
        except ValueError:pass
        else:raise AssertionError("unsafe path accepted")
    db.close()
print("V17_SYNTHETIC_MULTISTEP_FILES_RECOVERY_HASHES_PASS")
