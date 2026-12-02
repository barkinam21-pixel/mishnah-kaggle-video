"""V26 offline native Hermes durable queue integration test."""
import json, os, pathlib, socket, subprocess, sys, tempfile, time

import local_cpu, local_planner, live_flexible, hermes_local_gate, text_tasks

PIN="1c995639c17da957365945abb9967d30c7cc0cca"
ENDPOINT="http://127.0.0.1:8081/v1"

def child(token):
    import hashlib, secrets
    import flexible, file_tasks, hermes_task_bridge
    work=pathlib.Path.cwd()
    root=work/"queue"
    state=work/"test-state.json"
    phase=os.environ.get("PILOT_V26_PHASE")
    planner=hermes_task_bridge.HermesPlanner(token)
    db=live_flexible.open_queue(root)
    goal="Trim and lowercase status.txt. Uppercase note.txt. On repair follow any additional suffix requirement reported by the verifier. Keep both file names."
    if phase=="interrupt":
        if state.exists():raise RuntimeError("Unexpected pre-existing task")
        tid=file_tasks.submit(db,goal,{"status.txt":"  READY  ","note.txt":"mixed Case"})
        suffix="!"+secrets.token_hex(2)
        state.write_text(json.dumps({"task_id":tid,"suffix":suffix,"first_pid":os.getpid()}))
        def interrupted(phase,data):
            if phase=="implement":
                if flexible.status(db,tid)["phase"]!="planned" or planner.calls!=1:
                    raise RuntimeError("Expected a committed real plan")
                print("V26_REAL_PLAN_SAVED_INTERRUPTING_PROCESS",flush=True)
                os._exit(75)
            return planner.ask(phase,data)
        file_tasks.run(db,tid,interrupted,root,"v26-before-interrupt")
        raise RuntimeError("Intentional interruption not reached")
    if phase!="resume":raise RuntimeError("Unknown test phase")
    saved=json.loads(state.read_text())
    tid=saved["task_id"];suffix=saved["suffix"]
    if saved["first_pid"]==os.getpid():raise RuntimeError("Expected a new process")
    before=flexible.status(db,tid)
    if before["phase"]!="planned" or not before["history"][0].get("plan"):
        raise RuntimeError("Durable real plan missing after restart")
    if file_tasks.recover(db,root,"v26-after-restart")!=[tid]:
        raise RuntimeError("Interrupted task not recovered")
    if flexible.status(db,tid)["phase"]!="queued":raise RuntimeError("Recovery failed")
    print("V26_INTERRUPTED_TASK_REQUEUED",flush=True)
    expected={"status.txt":"ready"+suffix,"note.txt":"MIXED CASE"}
    rejected=[]
    updated_goal="Trim outer whitespace in status.txt, lowercase it, then append the literal suffix "+suffix+". Uppercase note.txt. Preserve both file names."
    def checked_ask(stage,data):
        if stage=="repair":
            # The verifier supplied a new acceptance requirement. Promote it to the current task goal.
            # The model still chooses all operations; no candidate is patched by the harness.
            data={**data,"goal":updated_goal}
            print("V26_REPAIR_INPUT",json.dumps(data),flush=True)
        if stage=="verify":
            # Independent, deliberately late acceptance requirement. No model response is fabricated.
            if data["files"]!=expected:
                rejected.append(stage)
                print("V26_INDEPENDENT_ACCEPTANCE_REJECTED",json.dumps({"observed":data["files"],"updated_goal":updated_goal}),flush=True)
                raise ValueError("Acceptance update: append "+suffix+" to trimmed lowercase status.txt; uppercase note.txt.")
            data={**data,"goal":updated_goal}
        raw=planner.ask(stage,data)
        if stage in ("implement","repair"):
            print("V26_MODEL_CANDIDATE",stage,raw,flush=True)
        return raw
    result=file_tasks.run(db,tid,checked_ask,root,"v26-after-restart")
    print("V26_QUEUE_RESULT",json.dumps({"phase":result["phase"],"history":result["history"],"metrics":planner.metrics,"independent_rejections":len(rejected)}),flush=True)
    if result["phase"]!="passed":raise RuntimeError("Native Hermes queue task failed")
    if not rejected or not any(m["phase"]=="repair" for m in planner.metrics):
        raise RuntimeError("Independent rejection and real repair not both exercised")
    dest=root/"file-runs"/tid
    manifest=json.loads((dest/".manifest.json").read_text())
    if manifest["files"]!=sorted(expected) or set(manifest["sha256"])!=set(expected):
        raise RuntimeError("Manifest mismatch")
    for name,value in expected.items():
        if (dest/name).read_text()!=value or manifest["sha256"][name]!=hashlib.sha256(value.encode()).hexdigest():
            raise RuntimeError("Independent persisted output mismatch")
    db.close()
    with live_flexible.open_queue(root) as reopened:
        if flexible.status(reopened,tid)!=result:raise RuntimeError("Persisted state mismatch")
    print("V26_NATIVE_HERMES_DURABLE_FILE_REPAIR_PASS",json.dumps({"model_calls_after_restart":planner.calls,"files":sorted(expected),"recovery":"requeued from committed plan"}),flush=True)

def main():
    if os.getuid()==0 or {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Non-root loopback-only namespace required")
    if os.environ.get("PILOT_OFFLINE_REQUIRED")!="1":raise RuntimeError("CI offline gate missing")
    root=pathlib.Path(sys.argv[1]).resolve()
    install_home=root/"install-home"/".hermes"
    source=install_home/"hermes-agent"
    local_cpu.ROOT=root/"model"
    if subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()!=PIN:raise RuntimeError("Hermes revision mismatch")
    launcher=source/".hermes/bin/hermes"
    if not launcher.is_file() or not os.access(launcher,os.X_OK):raise RuntimeError("Published Hermes launcher missing")
    print("HERMES_OFFLINE_LAUNCHER_FOUND",flush=True)
    shim=source/"pilot_v26_entry.py"
    if shim.exists():raise RuntimeError("Unexpected entry module collision")
    shim.write_text("import pathlib, runpy, sys\nprobe=pathlib.Path(sys.argv[1]).resolve()\nsys.path.insert(0,str(probe.parent))\nsys.argv=[str(probe),'--child',sys.argv[2]]\nrunpy.run_path(str(probe),run_name='__main__')\n")
    # No Hermes or model execution in the network-enabled install step.
    print("HERMES_PIN_VERIFIED",PIN,flush=True)
    sys.path.insert(0,str(source))
    with local_cpu.model_session(65536,"q4_0") as (token,p):
        with tempfile.TemporaryDirectory(prefix="native-hermes-",dir=root) as d:
            base=pathlib.Path(d)
            home=base/"home";home.mkdir(mode=0o700)
            work=base/"work";work.mkdir(mode=0o700)
            profile=install_home/"profiles"/base.name
            profile.mkdir(mode=0o700,parents=True,exist_ok=False)
            (profile/"pilot-fresh-profile").touch(mode=0o600)
            cfg={"model":{"provider":"custom","default":local_planner.MODEL,"base_url":ENDPOINT,"context_length":65536},"fallback_providers":[],"mcp_servers":{},"memory":{"enabled":False}}
            (profile/"config.yaml").write_text(json.dumps(cfg))
            env={"HOME":str(home),"HERMES_HOME":str(profile),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONNOUSERSITE":"1","PILOT_OFFLINE_REQUIRED":"1","HF_HUB_OFFLINE":"1"}
            runtime=json.loads(subprocess.check_output([str(launcher),"--print-runtime-command"],env=env,cwd=work,text=True,timeout=30))
            if not isinstance(runtime,list) or not runtime or not pathlib.Path(runtime[0]).resolve().is_relative_to(install_home.resolve()):raise RuntimeError("Unexpected PM interpreter ownership")
            print("HERMES_PM_RUNTIME_VERIFIED",subprocess.check_output([runtime[0],"--version"],env=env,text=True,timeout=10).strip(),flush=True)
            # Use stdin for the ephemeral local key (not argv, logs or Git).
            command=[str(launcher),"--run-module","pilot_v26_entry",str(pathlib.Path(__file__).resolve()),str(source)]
            first=subprocess.run(command,input=token,text=True,env={**env,"PILOT_V26_PHASE":"interrupt"},cwd=work,timeout=210)
            if first.returncode!=75:raise RuntimeError("Expected deliberate interrupted process (75)")
            subprocess.run(command,input=token,text=True,env={**env,"PILOT_V26_PHASE":"resume"},cwd=work,check=True,timeout=800)

if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="--child":
        if os.getuid()==0 or {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Offline non-root child required")
        sys.path.insert(0,sys.argv[2])
        token=sys.stdin.read()
        if len(token)!=64:raise RuntimeError("Invalid ephemeral key")
        child(token)
    else:main()
