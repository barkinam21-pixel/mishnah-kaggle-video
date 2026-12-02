"""Repair feedback regression, real queue/files, scripted inference only."""
import importlib.util, json, pathlib, sys, tempfile
import flexible, file_tasks

if len(sys.argv)==2:
    spec=importlib.util.spec_from_file_location("base_file_tasks",sys.argv[1])
    file_tasks=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(file_tasks)

class MissingFeedback(AssertionError):
    pass

def check():
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        db=flexible.connect(root/"queue.sqlite")
        task=file_tasks.submit(db,"Normalize status.txt and append the marker from verifier feedback.",{"status.txt":"  READY  "})
        calls=[]
        def ask(phase,data):
            calls.append(phase)
            if phase=="plan":return "Normalize status.txt."
            if phase=="implement":return '{"status.txt":[{"op":"strip"},{"op":"lower"}]}'
            if phase=="verify":
                if data["files"]!={"status.txt":"ready!a1"}:
                    assert data["files"]=={"status.txt":"ready"}
                    raise ValueError("Append literal marker !a1.")
                return '{"satisfied":true,"evidence":[{"file":"status.txt","contains":"ready!a1"}]}'
            if phase=="repair":
                latest=data["history"][-1]
                if "candidate" not in latest or "observed_outputs" not in latest:
                    raise MissingFeedback("No previous candidate or observed result in repair request")
                assert json.loads(latest["candidate"])=={"status.txt":[{"op":"strip"},{"op":"lower"}]}
                assert latest["observed_outputs"]=={"status.txt":"ready"}
                assert latest["error"]=="Append literal marker !a1."
                assert data["files"]=={"status.txt":"  READY  "}
                return '{"status.txt":[{"op":"strip"},{"op":"lower"},{"op":"suffix","value":"!a1"}]}'
            raise AssertionError(phase)
        try:
            result=file_tasks.run(db,task,ask,root,"test")
            assert result["phase"]=="passed"
            assert calls==["plan","implement","verify","repair","verify"]
            assert (root/"file-runs"/task/"status.txt").read_text()=="ready!a1"
            assert result["history"][1]["observed_outputs"]=={"status.txt":"ready"}
        finally:db.close()
try:check()
except MissingFeedback as exc:
    print("V26_EXPECTED_BASE_RED",str(exc),flush=True)
    raise SystemExit(17)
print("V26_REPAIR_FEEDBACK_REGRESSION_PASS_SCRIPTED_MODEL_ONLY",flush=True)
