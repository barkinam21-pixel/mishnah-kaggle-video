"""V15 text pipeline: bounded JSON operations, no model-generated code execution."""
import json
import flexible

def submit(db,goal,cases):
    if not isinstance(goal,str) or not 1<=len(goal)<=500:raise ValueError("goal")
    if not isinstance(cases,list) or not 2<=len(cases)<=20:raise ValueError("cases")
    for c in cases:
        if not isinstance(c,list) or len(c)!=2 or any(type(v)!=str or len(v)>300 for v in c):raise ValueError("case")
    import uuid
    tid=uuid.uuid4().hex
    with db:db.execute("INSERT INTO flexible VALUES(?,?,?,?)",(tid,json.dumps({"goal":goal,"cases":cases,"kind":"text"}),"queued","[]"))
    return tid

def parse(raw):
    if not isinstance(raw,str) or len(raw)>800:raise ValueError("length")
    steps=json.loads(raw)
    if not isinstance(steps,list) or not 1<=len(steps)<=8:raise ValueError("steps")
    for s in steps:
        if not isinstance(s,dict):raise ValueError("step")
        op=s.get("op")
        if op in ("strip","lower","upper","collapse_whitespace"):
            if set(s)!={"op"}:raise ValueError("fields")
        elif op in ("prefix","suffix"):
            if set(s)!={"op","value"} or type(s["value"])!=str or len(s["value"])>80:raise ValueError("fields")
        elif op=="replace":
            if set(s)!={"op","old","new"} or any(type(s[k])!=str or len(s[k])>80 for k in ("old","new")) or not s["old"]:raise ValueError("fields")
        else:raise ValueError("operation refused")
    return steps

def apply(steps,value):
    for s in steps:
        op=s["op"]
        if op=="strip":value=value.strip()
        elif op=="lower":value=value.lower()
        elif op=="upper":value=value.upper()
        elif op=="collapse_whitespace":value=" ".join(value.split())
        elif op=="prefix":value=s["value"]+value
        elif op=="suffix":value+=s["value"]
        elif op=="replace":value=value.replace(s["old"],s["new"])
        if len(value)>4096:raise ValueError("output bound")
    return value

def run(db,tid,ask):
    s=flexible.status(db,tid)
    if s["phase"]!="queued" or s["spec"].get("kind")!="text":raise RuntimeError("task refused")
    h=[];phase="reserved";flexible.save(db,tid,"queued",phase,h)
    try:
        spec=s["spec"]
        plan=ask("plan",spec)
        if not isinstance(plan,str) or not 1<=len(plan)<=800:raise ValueError("plan")
        h.append({"plan":plan});flexible.save(db,tid,phase,"planned",h);phase="planned"
        for attempt in range(2):
            raw=ask("implement" if not attempt else "repair",{**spec,"history":h})
            try:
                steps=parse(raw)
                failures=[]
                for x,want in spec["cases"]:
                    got=apply(steps,x)
                    if got!=want:failures.append({"input":x,"expected":want,"actual":got})
            except (ValueError,TypeError):failures=[{"error":"invalid or unsafe pipeline"}]
            h.append({"attempt":attempt+1,"pipeline":str(raw)[:800],"failures":failures})
            nxt="passed" if not failures else ("failed" if attempt else "repair")
            flexible.save(db,tid,phase,nxt,h);phase=nxt
            if phase in ("passed","failed"):return flexible.status(db,tid)
    except Exception as e:
        h.append({"error":type(e).__name__});flexible.save(db,tid,phase,"failed",h);raise
