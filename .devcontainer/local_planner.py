"""V19: bounded task planner using only a fixed loopback llama-server.

No provider credentials, redirects, environment proxy or remote fallback.
"""
import http.client
import json
import time
import coding_tasks
import live_flexible

HOST="127.0.0.1"
PORT=8081
MODEL="pilot-qwen-local"
MAX_RESPONSE=128*1024

def _object(properties,required=None):
    return {"type":"object","properties":properties,"required":list(properties) if required is None else required,"additionalProperties":False}

def response_schema(phase,data):
    """Constrain syntax without encoding the answer; deterministic checks still apply."""
    if phase=="plan" and data.get("kind")=="coding":
        return _object({"plan":{"type":"string","minLength":1,"maxLength":400}})
    if phase=="workflow_plan" and data.get("kind")=="workflow":
        return _object({"steps":{"type":"array","minItems":1,"maxItems":4,
                                 "items":_object({"goal":{"type":"string","minLength":1,"maxLength":350}})}})
    if data.get("kind") not in ("files","coding") or phase=="plan":return None
    if data["kind"]=="coding" and phase!="verify":
        path={"type":"string","minLength":1,"maxLength":96}
        edits={"type":"object","additionalProperties":{"type":"string"}}
        return _object({"edits":edits,
                        "steps":{"type":"array","items":path,"maxItems":2},
                        "outputs":{"type":"array","items":path,"minItems":1,"maxItems":8}})
    names=list(data["files"])
    if not names or len(names)>8:raise ValueError("file names")
    if phase=="verify":
        # Ground syntactic citations in actual artifacts; this does not judge correctness.
        pairs=[_object({"file":{"const":name},"contains":{"const":value[:80]}})
               for name,value in data["files"].items() if isinstance(value,str) and value]
        evidence={"anyOf":pairs} if pairs else _object({"file":{"type":"string","enum":names},"contains":{"type":"string","minLength":1,"maxLength":100}})
        return _object({"satisfied":{"type":"boolean"},"evidence":{"type":"array","items":evidence,"maxItems":8}})
    short={"type":"string","maxLength":80}
    op={"anyOf":[
        _object({"op":{"type":"string","enum":["strip","lower","upper","collapse_whitespace"]}}),
        _object({"op":{"type":"string","enum":["prefix","suffix"]},"value":short}),
        _object({"op":{"const":"replace"},"old":{"type":"string","minLength":1,"maxLength":80},"new":short})
    ]}
    return _object({name:{"type":"array","items":op,"minItems":1,"maxItems":8} for name in names},required=[])

def plan_text(phase,data,raw):
    if phase!="plan" or data.get("kind")!="coding":
        return raw
    parsed=json.loads(raw)
    if not isinstance(parsed,dict) or set(parsed)!={"plan"}:
        raise ValueError("Coding plan schema")
    value=parsed["plan"]
    if type(value) is not str or not 1<=len(value)<=400:
        raise ValueError("Coding plan bound")
    return value

class LocalPlanner:
    def __init__(self,token,port=PORT,*,coding_tokens=coding_tasks.CODING_TOKENS):
        if type(token) is not str or len(token)<32 or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError("Local server token required")
        if type(port) is not int or not 1<=port<=65535:raise ValueError("port")
        if coding_tokens not in (coding_tasks.STANDARD_TOKENS,coding_tasks.CODING_TOKENS):
            raise ValueError("Unsupported coding token cap")
        self.coding_tokens=coding_tokens
        self.token=token
        self.port=port
        self.calls=0
        self.metrics=[]

    def ask(self,phase,data):
        if self.calls>=5:raise RuntimeError("Local call budget exhausted")
        prompt=live_flexible.build_prompt(phase,data)
        generating=coding_tasks.coding_generation(phase,data)
        cap=self.coding_tokens if generating else (coding_tasks.STANDARD_TOKENS if data.get("kind")=="coding" else 768)
        request={"model":MODEL,"messages":[{"role":"system","content":"You are a bounded synthetic task planner. Do not call tools. Follow the required response format."},{"role":"user","content":prompt}],"stream":False,"temperature":0.1,"max_tokens":cap}
        schema=response_schema(phase,data)
        if schema is not None:
            request["response_format"]={"type":"json_schema","json_schema":{"name":"bounded_file_task","strict":True,"schema":schema}}
        body=json.dumps(request,ensure_ascii=False).encode()
        self.calls+=1
        started=time.monotonic()
        conn=http.client.HTTPConnection(HOST,self.port,timeout=180)
        try:
            conn.request("POST","/v1/chat/completions",body,{"Content-Type":"application/json","Authorization":"Bearer "+self.token})
            r=conn.getresponse()
            if r.status!=200:raise RuntimeError("Local model rejected request")
            raw=r.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:raise ValueError("response size")
            data=json.loads(raw)
            if data.get("model")!=MODEL:raise ValueError("unexpected model")
            choices=data.get("choices")
            if not isinstance(choices,list) or len(choices)!=1:raise ValueError("choices")
            choice=choices[0];msg=choice.get("message",{})
            finish=choice.get("finish_reason")
            usage=data.get('usage',{})
            timings=data.get('timings',{})
            self.metrics.append({'phase':phase,'finish_reason':finish,'token_cap':cap,'seconds':round(time.monotonic()-started,3),**{k:usage[k] for k in ('prompt_tokens','completion_tokens','total_tokens') if type(usage.get(k)) is int},**{k:timings[k] for k in ('predicted_per_second','prompt_per_second') if type(timings.get(k)) in (int,float)}})
            if finish!="stop" or msg.get("tool_calls"):
                reason="length" if finish=="length" else "unexpected response"
                raise ValueError("Local generation incomplete: "+reason)
            result=plan_text(phase,data,msg.get("content"))
            limit=coding_tasks.MAX_REPLY if generating else 800
            if not isinstance(result,str) or not 0<len(result.strip())<=limit:raise ValueError("response bound")
            return result.strip()
        finally:
            conn.close()
