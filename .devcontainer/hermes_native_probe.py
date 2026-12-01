"""One native Hermes inference on the verified CPU Qwen backend. CI only."""
import json, os, pathlib, socket, subprocess, sys, tempfile, time

import local_cpu, local_planner, live_flexible, hermes_local_gate, text_tasks

PIN="1c995639c17da957365945abb9967d30c7cc0cca"
ENDPOINT="http://127.0.0.1:8081/v1"

def child(token):
    # All dependencies have been installed before entering the network namespace.
    home=pathlib.Path(os.environ["HERMES_HOME"])
    # Bootstrap may create runtime metadata. The parent exclusively created this profile.
    if not home.is_dir() or not (home/"pilot-fresh-profile").is_file():raise RuntimeError("Hermes profile is not isolated")
    if (home/".env").is_file() and (home/".env").read_text().strip():raise RuntimeError("Unexpected profile credentials")
    from hermes_cli.config import DEFAULT_CONFIG
    catalog=local_cpu.verify_local_identity(token)
    cfg=hermes_local_gate.config_candidate(catalog)
    cfg["model"]["api_key"]=token
    cfg["model"].pop("key_env",None)
    # Pin declared auxiliary lanes too. The namespace is the independent hard egress guard.
    defaults=DEFAULT_CONFIG.get("auxiliary",{})
    if not isinstance(defaults,dict):raise RuntimeError("Unexpected auxiliary config")
    cfg["auxiliary"]={name:{"provider":"custom","base_url":ENDPOINT,"model":local_planner.MODEL,"api_key":token,"fallback_chain":[]} for name,settings in defaults.items() if isinstance(settings,dict)}
    cfg["mcp_servers"]={}
    cfg["memory"]={"enabled":False}
    cfg["fallback_providers"]=[]
    (home/"config.yaml").write_text(json.dumps(cfg))
    # Import the actual agent, not a fake OpenAI client.
    from run_agent import AIAgent
    spec={"kind":"files","goal":"Trim outer whitespace from status.txt, replace READY with ready, and append !. Uppercase note.txt. Preserve both file names.","files":{"status.txt":"  READY  ","note.txt":"mixed Case"}}
    schema=local_planner.response_schema("implement",spec)
    agent=AIAgent(base_url=ENDPOINT,api_key=token,provider="custom",api_mode="chat_completions",model=local_planner.MODEL,
        max_iterations=2,enabled_toolsets=[],skip_context_files=True,load_soul_identity=False,skip_memory=True,
        skip_background_review=True,quiet_mode=True,save_trajectories=False,checkpoints_enabled=False,
        fallback_model={},max_tokens=512,run_budget_seconds=300,
        request_overrides={"response_format":{"type":"json_schema","json_schema":{"name":"bounded_file_task","strict":True,"schema":schema}}})
    if agent.base_url.rstrip("/")!=ENDPOINT or agent.model!=local_planner.MODEL or agent.tools or agent.valid_tool_names or agent._fallback_chain:
        raise RuntimeError("Hermes route, tool or fallback isolation not verified")
    print("HERMES_NATIVE_AGENT_READY_NO_TOOLS_OR_FALLBACK",flush=True)
    begin=time.monotonic()
    result=agent.run_conversation(live_flexible.build_prompt("implement",spec))
    raw=result.get("final_response")
    if not isinstance(raw,str) or not 1<=len(raw)<=800:raise RuntimeError("Unexpected Hermes final response")
    changes=json.loads(raw)
    if not isinstance(changes,dict) or set(changes)!=set(spec["files"]):raise RuntimeError("Hermes file operation keys")
    got={name:text_tasks.apply(text_tasks.parse(json.dumps(changes[name])),value) for name,value in spec["files"].items()}
    if got!={"status.txt":"ready!","note.txt":"MIXED CASE"}:
        raise RuntimeError("Hermes native response did not meet independent expected content")
    print("V24_HERMES_NATIVE_LOCAL_QWEN_PASS",json.dumps({"outputs":got,"seconds":round(time.monotonic()-begin,2)}),flush=True)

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
    shim=source/"pilot_v24_entry.py"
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
            subprocess.run([str(launcher),"--run-module","pilot_v24_entry",str(pathlib.Path(__file__).resolve()),str(source)],input=token,text=True,env=env,cwd=work,check=True,timeout=420)

if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="--child":
        if os.getuid()==0 or {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Offline non-root child required")
        sys.path.insert(0,sys.argv[2])
        token=sys.stdin.read()
        if len(token)!=64:raise RuntimeError("Invalid ephemeral key")
        child(token)
    else:main()
