"""Native Hermes with kernel-denied socket creation, fixed HTTPX pipe transport."""
import errno,json,os,pathlib,socket,sys
def main():
    req=json.load(sys.stdin)
    # The guard is applied by the parent before exec of the pinned launcher.
    for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
        try:s=socket.socket(family,socket.SOCK_STREAM)
        except OSError as e:
            if e.errno!=errno.EPERM:raise
        else:s.close();raise RuntimeError('Worker socket unexpectedly allowed')
    print('HERMES_KERNEL_SOCKET_DENIAL_PASS',flush=True)
    from coder7b_pipe_broker import install_httpx
    install_httpx(req['broker'])
    from hermes_cli.config import DEFAULT_CONFIG
    from run_agent import AIAgent
    token=req['token'];profile=pathlib.Path(req['profile'])
    endpoint='http://127.0.0.1:8081/v1';model='pilot-coder7b-trial'
    route={'provider':'custom','base_url':endpoint,'model':model,'api_key':token,'fallback_chain':[]}
    config={'model':{'provider':'lmstudio','default':model,'base_url':endpoint,'context_length':8192,'api_key':token},
            'fallback_providers':[],'mcp_servers':{},'memory':{'enabled':False},
            'auxiliary':{k:route for k,v in DEFAULT_CONFIG.get('auxiliary',{}).items() if isinstance(v,dict)}}
    (profile/'config.yaml').write_text(json.dumps(config))
    agent=AIAgent(base_url=endpoint,api_key=token,provider='lmstudio',api_mode='chat_completions',model=model,
        max_iterations=1,enabled_toolsets=[],skip_context_files=True,load_soul_identity=False,skip_memory=True,
        skip_background_review=True,quiet_mode=True,save_trajectories=False,checkpoints_enabled=False,
        fallback_model={},max_tokens=1024,run_budget_seconds=180,request_overrides=req['overrides'])
    if agent.base_url.rstrip('/')!=endpoint or agent.model!=model or agent.tools or agent.valid_tool_names or agent._fallback_chain:
        raise RuntimeError('Unexpected Hermes route or tool access')
    result=agent.run_conversation(req['prompt'])
    completion=getattr(agent,'session_completion_tokens',None)
    assert result.get('completed') is not False and not result.get('partial') and not result.get('failed')
    assert result.get('turn_exit_reason')=='text_response(finish_reason=stop)'
    assert type(completion) is int and 0<completion<=1024
    pathlib.Path(req['result']).write_text(json.dumps({'final_response':result['final_response'],'completion_tokens':completion}))
main()
