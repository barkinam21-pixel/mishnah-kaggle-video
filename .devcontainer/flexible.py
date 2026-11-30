"""V13 bounded flexible arithmetic-program tasks. No arbitrary code execution."""
import ast,json,operator,sqlite3,uuid,os
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod}
CMP={ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge}
def bounded(v):
    if type(v) not in (int,bool) or abs(v)>10**9:raise ValueError("numeric bound")
    return v
def evaluate(node,x):
    if isinstance(node,ast.Constant) and type(node.value) in (int,bool):return bounded(node.value)
    if isinstance(node,ast.Name) and node.id=="x":return x
    if isinstance(node,ast.BinOp) and type(node.op) in OPS:return bounded(OPS[type(node.op)](evaluate(node.left,x),evaluate(node.right,x)))
    if isinstance(node,ast.Compare) and len(node.ops)==1 and type(node.ops[0]) in CMP:return CMP[type(node.ops[0])](evaluate(node.left,x),evaluate(node.comparators[0],x))
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):return bounded(-evaluate(node.operand,x))
    if isinstance(node,ast.IfExp):return evaluate(node.body if evaluate(node.test,x) else node.orelse,x)
    raise ValueError("unsupported expression")
def validate_expression(code,cases):
    if not isinstance(code,str) or len(code)>300:raise ValueError("expression length")
    tree=ast.parse(code,mode="eval")
    if sum(1 for _ in ast.walk(tree))>60:raise ValueError("expression complexity")
    # Validate all branches, not only branches reached by supplied examples.
    allowed=(ast.Expression,ast.Constant,ast.Name,ast.Load,ast.BinOp,ast.Compare,ast.UnaryOp,ast.IfExp,ast.USub,*OPS,*CMP)
    for node in ast.walk(tree):
        if not isinstance(node,allowed):raise ValueError("node refused")
        if isinstance(node,ast.Name) and node.id!="x":raise ValueError("name refused")
        if isinstance(node,ast.Constant):bounded(node.value)
    failures=[]
    for x,want in cases:
        try:got=evaluate(tree.body,x)
        except (ValueError,ArithmeticError):got=None
        if type(got)!=type(want) or got!=want:failures.append({"x":x,"expected":want,"actual":got})
    return failures
def connect(path):
    db=sqlite3.connect(path,timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS flexible(id TEXT PRIMARY KEY, spec TEXT, phase TEXT, history TEXT)")
    return db
def submit(db,goal,cases):
    if not isinstance(goal,str) or not 1<=len(goal)<=500:raise ValueError("goal length")
    if not 2<=len(cases)<=20:raise ValueError("case count")
    for x,y in cases:
        if type(x)!=int or type(y)!=int or abs(x)>10000 or abs(y)>10**9:raise ValueError("case bounds")
    tid=uuid.uuid4().hex
    with db:db.execute("INSERT INTO flexible VALUES(?,?,?,?)",(tid,json.dumps({"goal":goal,"cases":cases}),"queued","[]"))
    return tid
def status(db,tid):
    row=db.execute("SELECT spec,phase,history FROM flexible WHERE id=?",(tid,)).fetchone()
    if row is None:raise ValueError("unknown task")
    return {"spec":json.loads(row[0]),"phase":row[1],"history":json.loads(row[2])}
def save(db,tid,before,after,history):
    with db:
        if db.execute("UPDATE flexible SET phase=?,history=? WHERE id=? AND phase=?",(after,json.dumps(history),tid,before)).rowcount!=1:raise RuntimeError("reservation denied")
def run(db,tid,ask):
    s=status(db,tid)
    if s["phase"]!="queued":raise RuntimeError("replay refused")
    h=[];save(db,tid,"queued","reserved",h)
    phase="reserved"
    try:
        goal=s["spec"]["goal"];cases=s["spec"]["cases"]
        # User text is data, no tools or credentials supplied to model.
        plan=ask("plan",{"goal":goal,"cases":cases})
        if not isinstance(plan,str) or not 1<=len(plan)<=800:raise ValueError("plan")
        h.append({"plan":plan});save(db,tid,phase,"planned",h);phase="planned"
        for attempt in range(2):
            code=ask("repair" if attempt else "implement",{"goal":goal,"cases":cases,"history":h})
            try:failures=validate_expression(code,cases)
            except (ValueError,SyntaxError,TypeError):failures=[{"error":"invalid or unsafe expression"}]
            h.append({"attempt":attempt+1,"expression":str(code)[:300],"failures":failures})
            next_phase="passed" if not failures else ("failed" if attempt else "repair")
            save(db,tid,phase,next_phase,h);phase=next_phase
            if phase in ("passed","failed"):return status(db,tid)
    except Exception as e:
        h.append({"error":type(e).__name__})
        save(db,tid,phase,"failed",h)
        raise
