"""Native Hermes as the bounded, offline planner for the durable file queue.

The planner has no native tools. The queue executes generated Python separately.
"""
import errno, os, json, pathlib, socket, time
import coding_tasks, model_readiness, local_planner, live_flexible, hermes_local_gate

MODEL = 'pilot-coder7b-trial'

ENDPOINT="http://127.0.0.1:8081/v1"

def require_socket_filter():
    status=pathlib.Path('/proc/self/status').read_text().splitlines()
    if os.getuid()==0 or 'Seccomp:\t2' not in status or 'NoNewPrivs:\t1' not in status:
        raise RuntimeError('Non-root Seccomp worker required')
    for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
        try:
            probe=socket.socket(family,socket.SOCK_STREAM)
        except OSError as exc:
            if exc.errno!=errno.EPERM:raise
        else:
            probe.close()
            raise RuntimeError('Unexpected worker socket access')


class Coder7BPlanner:
    def __init__(self, token, *, broker=None):
        if os.environ.get("PILOT_OFFLINE_REQUIRED")!="1":
            raise RuntimeError("Offline gate missing")
        profile=os.environ.get("PILOT_BOUNDED_CONTEXT")
        if profile not in (None,"8192","65536"):raise RuntimeError("Unexpected bounded context profile")
        expected_context=int(profile) if profile is not None else None
        if expected_context!=8192:raise RuntimeError('Explicit Coder 7B 8192 context required')
        if len(token)!=64 or any(c not in "0123456789abcdef" for c in token):
            raise ValueError("Ephemeral local key required")
        home=pathlib.Path(os.environ["HERMES_HOME"])
        if not (home/"pilot-fresh-profile").is_file():
            raise RuntimeError("Isolated profile required")
        if (home/".env").is_file() and (home/".env").read_text().strip():
            raise RuntimeError("Unexpected profile credentials")
        self.call_limit=5
        if broker is None:
            mode=hermes_local_gate.require_network_gate(allow_guard=False)
            catalog=model_readiness.verify(token,MODEL,8081)
        else:
            require_socket_filter()
            from coder7b_pipe_broker import QUEUE_POST_LIMIT, install_httpx
            import httpx
            install_httpx(broker)
            catalog=httpx.get(ENDPOINT+'/models',trust_env=False).raise_for_status().json()
            mode='seccomp-pipe'
            self.call_limit=QUEUE_POST_LIMIT
        if [entry.get('id') for entry in catalog.get('data',[])]!=[MODEL]:
            raise RuntimeError('Unexpected Coder model')
        print("V29_NETWORK_GATE",mode,flush=True)
        from hermes_cli.config import DEFAULT_CONFIG
        from run_agent import AIAgent
        if catalog['data'][0].get('meta',{}).get('n_ctx')!=8192:raise RuntimeError('Unexpected Coder context')
        cfg={'model':{'provider':'lmstudio','default':MODEL,'base_url':ENDPOINT,'context_length':8192},'fallback_providers':[]}
        # Match Hermes' documented local explicit-context route so its own
        # minimum-context gate sees the verified 8192 value from this profile.
        cfg["model"]["provider"]="lmstudio"
        print("V29_VERIFIED_CONTEXT",cfg["model"]["context_length"],flush=True)
        cfg["model"]["api_key"]=token
        cfg["model"].pop("key_env",None)
        defaults=DEFAULT_CONFIG.get("auxiliary",{})
        if not isinstance(defaults,dict):raise RuntimeError("Auxiliary configuration")
        cfg["auxiliary"]={n:{"provider":"custom","base_url":ENDPOINT,"model":MODEL,"api_key":token,"fallback_chain":[]} for n,v in defaults.items() if isinstance(v,dict)}
        cfg["mcp_servers"]={}
        cfg["memory"]={"enabled":False}
        cfg["fallback_providers"]=[]
        (home/"config.yaml").write_text(json.dumps(cfg))
        self.token=token
        self.agent_class=AIAgent
        self.calls=0
        self.metrics=[]

    def ask(self, phase, data):
        if self.calls>=self.call_limit:raise RuntimeError("Hermes inference call limit")
        if data.get("kind") not in ("files","coding","workflow"):raise ValueError("Only bounded tasks")
        if data.get("kind")=="workflow" and phase!="workflow_plan":raise ValueError("Invalid workflow phase")
        generating=coding_tasks.coding_generation(phase,data) or phase=="workflow_plan"
        cap=coding_tasks.CODING_TOKENS if generating else coding_tasks.STANDARD_TOKENS
        prompt=live_flexible.build_prompt(phase,data)
        schema=local_planner.response_schema(phase,data)
        overrides={} if schema is None else {"response_format":{"type":"json_schema","json_schema":{"name":"bounded_file_task","strict":True,"schema":schema}}}
        agent=self.agent_class(base_url=ENDPOINT,api_key=self.token,provider="lmstudio",api_mode="chat_completions",model=MODEL,
            max_iterations=1 if generating else 2,enabled_toolsets=[],skip_context_files=True,load_soul_identity=False,skip_memory=True,
            skip_background_review=True,quiet_mode=True,save_trajectories=False,checkpoints_enabled=False,
            fallback_model={},max_tokens=cap,run_budget_seconds=180,request_overrides=overrides)
        if agent.base_url.rstrip("/")!=ENDPOINT or agent.model!=MODEL or agent.tools or agent.valid_tool_names or agent._fallback_chain:
            raise RuntimeError("Hermes route, tool or fallback isolation failed")
        self.calls+=1
        start=time.monotonic()
        print("V25_NATIVE_PHASE_BEGIN",phase,flush=True)
        result=agent.run_conversation(prompt)
        raw=result.get("final_response")
        raw=local_planner.plan_text(phase,data,raw)
        tokens=getattr(agent,"session_completion_tokens",None)
        complete=result.get("completed") is not False and not result.get("partial") and not result.get("failed")
        status="complete" if complete else "incomplete"
        exit_reason=result.get("turn_exit_reason")
        finish={"text_response(finish_reason=stop)":"stop","text_response(finish_reason=length)":"length"}.get(
            exit_reason if isinstance(exit_reason,str) else None, "unreported")
        metric={"phase":phase,"finish_reason":finish,"seconds":round(time.monotonic()-start,2),"token_cap":cap,
                "completion_tokens":tokens if type(tokens) is int else None,"status":status}
        self.metrics.append(metric)
        if data["kind"] in ("coding","workflow"):
            print("V29_CODING_GENERATION",json.dumps(metric),flush=True)
            if not complete or finish!='stop' or type(tokens) is not int or not 0<tokens<=cap:
                raise ValueError("Hermes incomplete or over-budget generation")
        limit=3000 if phase=="workflow_plan" else (coding_tasks.MAX_REPLY if generating else 800)
        if not isinstance(raw,str) or not 1<=len(raw.strip())<=limit:raise ValueError("Hermes response bound")
        print("V25_NATIVE_PHASE_COMPLETE",phase,flush=True)
        return raw.strip()
