"""V18 regressions: mobile JSON, ownership, atomic recovery and goal verification."""
import hashlib,http.client,json,pathlib,sys,tempfile,threading,time,urllib.parse
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import file_tasks,flex_dashboard,flexible,live_flexible

class Planner:
    def ask(self,phase,data):
        if phase=="plan":return "uppercase both files and mark the report complete"
        if phase=="verify":return json.dumps({"satisfied":True,"evidence":[{"file":"a.txt","contains":"ALPHA"},{"file":"report.txt","contains":"COMPLETE"}]})
        return json.dumps({"a.txt":[{"op":"upper"}],"report.txt":[{"op":"upper"}]})

def wait(server):
    for _ in range(200):
        if not server.worker.locked():return
        time.sleep(.01)
    raise AssertionError("worker stuck")

with tempfile.TemporaryDirectory() as temp:
    root=pathlib.Path(temp)
    server=flex_dashboard.Server(("127.0.0.1",0),root,("pilot.test",),planner_factory=Planner)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def request(method="GET",data=None):
        conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
        conn.request(method,"/",urllib.parse.urlencode(data) if data else None,{"Host":"pilot.test","Content-Type":"application/x-www-form-urlencoded"})
        response=conn.getresponse();result=(response.status,response.read().decode());conn.close();return result
    try:
        payload={"a.txt":"alpha","report.txt":"complete"}
        form={"csrf":server.csrf,"nonce":server.nonce,"goal":"Make labels uppercase and mark report COMPLETE","cases":json.dumps(payload),"synthetic":"yes","kind":"files"}
        assert request("POST",form)[0]==303
        wait(server)
        db=live_flexible.open_queue(root)
        tid=db.execute("SELECT id FROM flexible").fetchone()[0]
        assert flexible.status(db,tid)["phase"]=="passed"
        assert (root/"file-runs"/tid/"a.txt").read_text()=="ALPHA"
        assert (root/"file-runs"/tid/"report.txt").read_text()=="COMPLETE"
        # Refresh is read-only and cannot reset an active task owned by this server.
        active=file_tasks.submit(db,"active",{"x.txt":"x"})
        flexible.save(db,active,"queued","planned",[])
        file_tasks._tables(db)
        with db:db.execute("INSERT INTO file_leases VALUES(?,?,?)",(active,server.owner,time.time()))
        assert request()[0]==200
        assert flexible.status(db,active)["phase"]=="planned"
        # A partial staging directory never appears as a completed result.
        interrupted=file_tasks.submit(db,"recover partial",{"x.txt":"x"})
        flexible.save(db,interrupted,"queued","planned",[])
        with db:db.execute("INSERT INTO file_leases VALUES(?,?,?)",(interrupted,"old-boot",time.time()))
        stage=root/"file-runs"/(".stage-"+interrupted+"-partial");stage.mkdir(parents=True);(stage/"x.txt").write_text("partial")
        assert file_tasks.recover(db,root,server.owner)==[interrupted]
        assert flexible.status(db,interrupted)["phase"]=="queued"
        assert not (root/"file-runs"/interrupted).exists()
        # A completed atomic rename is recovered as passed after a process crash.
        committed=file_tasks.submit(db,"recover commit",{"x.txt":"x"})
        flexible.save(db,committed,"queued","planned",[])
        with db:db.execute("INSERT INTO file_leases VALUES(?,?,?)",(committed,"old-boot",time.time()))
        final=root/"file-runs"/committed;final.mkdir();(final/"x.txt").write_text("X")
        digest=hashlib.sha256(b"X").hexdigest()
        (final/".manifest.json").write_text(json.dumps({"files":["x.txt"],"sha256":{"x.txt":digest},"goal_verified":[{"file":"x.txt","contains":"X"}]}))
        assert file_tasks.recover(db,root,server.owner)==[committed]
        assert flexible.status(db,committed)["phase"]=="passed"
        # A corrupt published directory is not accepted as completed.
        corrupt=file_tasks.submit(db,"corrupt",{"x.txt":"x"})
        flexible.save(db,corrupt,"queued","planned",[])
        with db:db.execute("INSERT INTO file_leases VALUES(?,?,?)",(corrupt,"old-boot",time.time()))
        bad=root/"file-runs"/corrupt;bad.mkdir();(bad/"x.txt").write_text("tampered")
        (bad/".manifest.json").write_text(json.dumps({"files":["x.txt"],"sha256":{"x.txt":digest},"goal_verified":[{"file":"x.txt","contains":"X"}]}))
        assert file_tasks.recover(db,root,server.owner)==[corrupt]
        assert flexible.status(db,corrupt)["phase"]=="queued"
        db.close()
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)

# A structurally valid edit fails when the verifier cannot prove the requested goal.
with tempfile.TemporaryDirectory() as temp:
    root=pathlib.Path(temp);db=flexible.connect(root/"q.sqlite")
    tid=file_tasks.submit(db,"Must contain DONE",{"x.txt":"waiting"})
    def reject(phase,data):
        if phase=="plan":return "try"
        if phase=="verify":return '{"satisfied":false,"evidence":[]}'
        return '{"x.txt":[{"op":"upper"}]}'
    assert file_tasks.run(db,tid,reject,root,"boot")["phase"]=="failed"
    assert not (root/"file-runs"/tid).exists()
    db.close()
print("V18_MOBILE_LEASE_ATOMIC_RECOVERY_GOAL_VERIFICATION_PASS")
