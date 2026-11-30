"""Stdio MCP adapter to the same durable, fixed-fixture queue."""
import json, os, pathlib, sys, uuid
import pilot

def dispatch(req,root,executor=pilot.invoke):
    i=req.get("id")
    if i is None:return None
    def ok(result):return {"jsonrpc":"2.0","id":i,"result":result}
    def err(code,msg):return {"jsonrpc":"2.0","id":i,"error":{"code":code,"message":msg}}
    method=req.get("method");p=req.get("params") or {}
    if not isinstance(p,dict):return err(-32602,"Invalid params")
    if method=="initialize":
        return ok({"protocolVersion":"2025-03-26","capabilities":{"tools":{}},"serverInfo":{"name":"pilot-queue","version":"12"}})
    if method=="ping":return ok({})
    if method=="tools/list":
        return ok({"tools":[{"name":"pilot_status","description":"Read synthetic task states","inputSchema":{"type":"object","properties":{},"additionalProperties":False}},
            {"name":"pilot_run_task","description":"Run one already queued synthetic task, only if explicitly requested by owner. Never retries.","inputSchema":{"type":"object","properties":{"task_id":{"type":"string","pattern":"^[a-f0-9]{32}$"}},"required":["task_id"],"additionalProperties":False}}]})
    if method!="tools/call":return err(-32601,"Unknown method")
    name=p.get("name");args=p.get("arguments",{})
    if not isinstance(args,dict):return err(-32602,"Invalid arguments")
    db=None
    try:
        if name=="pilot_status" and not args:
            db=pilot.open_db(root); result=pilot.rows(db)[-30:]
        elif name=="pilot_run_task" and set(args)=={"task_id"}:
            tid=args["task_id"]
            if not isinstance(tid,str) or uuid.UUID(tid).hex!=tid:return err(-32602,"Invalid task id")
            db=pilot.open_db(root)
            result=pilot.run(db,root,tid,executor=executor)
        else:return err(-32602,"Tool or arguments refused")
        return ok({"content":[{"type":"text","text":json.dumps(result)}],"isError":False})
    except Exception as exc:
        return err(-32603,type(exc).__name__)
    finally:
        if db is not None:db.close()

if __name__=="__main__":
    os.umask(0o077)
    if os.environ.get("CODESPACES")!="true" or os.getuid()==0:
        raise SystemExit("Requires non-root Codespaces")
    for line in sys.stdin:
        try:
            q=json.loads(line)
            response=dispatch(q,pilot.DEFAULT_ROOT)
            if response is not None:print(json.dumps(response),flush=True)
        except Exception:
            print(json.dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Invalid request"}}),flush=True)
