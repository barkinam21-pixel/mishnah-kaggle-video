"""One native Hermes inference on the verified CPU Qwen backend. CI only."""
import json, os, pathlib, socket, subprocess, sys, tempfile, time

import local_cpu, local_planner, live_flexible, hermes_local_gate, text_tasks

PIN="1c995639c17da957365945abb9967d30c7cc0cca"
ENDPOINT="http://127.0.0.1:8081/v1"

def child(token):
    # All dependencies have been installed before entering the network namespace.
    from hermes_cli.config import DEFAULT_CONFIG
    home=pathlib.Path(os.environ["HERMES_HOME"])
    if home.exists() and any(home.iterdir()):raise RuntimeError("Hermes profile is not fresh")
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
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
    print("V23_HERMES_NATIVE_LOCAL_QWEN_PASS",json.dumps({"outputs":got,"seconds":round(time.monotonic()-begin,2)}),flush=True)

def main():
    if os.getuid()==0 or {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Non-root loopback-only namespace required")
    if os.environ.get("PILOT_OFFLINE_REQUIRED")!="1":raise RuntimeError("CI offline gate missing")
    root=pathlib.Path(sys.argv[1]).resolve()
    source=root/"hermes-source"
    local_cpu.ROOT=root/"model"
    if subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()!=PIN:raise RuntimeError("Hermes revision mismatch")
    exe=source/".hermes/bin/python"
    if not exe.is_file():raise RuntimeError("Hermes Python missing")
    # No Hermes or model execution in the network-enabled install step.
    print("HERMES_PIN_VERIFIED",PIN,flush=True)
    sys.path.insert(0,str(source))
    with local_cpu.model_session(65536,"q4_0") as (token,p):
        with tempfile.TemporaryDirectory(prefix="native-hermes-",dir=root) as d:
            base=pathlib.Path(d)
            home=base/"home";home.mkdir(mode=0o700)
            work=base/"work";work.mkdir(mode=0o700)
            env={"HOME":str(home),"HERMES_HOME":str(home/".hermes"),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONNOUSERSITE":"1","PILOT_OFFLINE_REQUIRED":"1","HF_HUB_OFFLINE":"1"}
            # Use stdin for the ephemeral local key (not argv, logs or Git).
            subprocess.run([str(exe),str(pathlib.Path(__file__).resolve()),"--child",str(source)],input=token,text=True,env=env,cwd=work,check=True,timeout=420)

if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="--child":
        if os.getuid()==0 or {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Offline non-root child required")
        sys.path.insert(0,sys.argv[2])
        token=sys.stdin.read()
        if len(token)!=64:raise RuntimeError("Invalid ephemeral key")
        child(token)
    else:main()
