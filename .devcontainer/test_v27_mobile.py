"""HTTP-to-queue-to-worker test. Real inference only in explicit live mode."""
import base64,http.client,json,pathlib,re,sys,tempfile,threading,urllib.parse
import mobile_queue,flexible,live_flexible

class ScriptedPlanner:
    def ask(self,phase,data):
        if phase=="plan":return "Trim and lowercase input; uppercase note."
        if phase=="verify":return '{"satisfied":true,"evidence":[{"file":"input.txt","contains":"hello world"},{"file":"note.txt","contains":"MIXED CASE"}]}'
        return '{"input.txt":[{"op":"strip"},{"op":"lower"}],"note.txt":[{"op":"upper"}]}'

def exercise(root,execute):
    root=pathlib.Path(root)
    server=mobile_queue.Server(("127.0.0.1",0),root,("pilot.test",))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def req(method="GET",path="/",data=None,host="pilot.test"):
        c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
        try:
            c.request(method,path,urllib.parse.urlencode(data) if data else None,{"Host":host,"Content-Type":"application/x-www-form-urlencoded"})
            r=c.getresponse();return r.status,r.read().decode(),r.getheader("Location")
        finally:c.close()
    try:
        status,form,_=req()
        assert status==200 and 'name="goal"' in form and 'name="input"' in form
        assert req(host="unauthorized.test")[0]==403
        def token(name):return re.search('name="'+name+'" value="([^"]+)"',form).group(1)
        payload={"csrf":token("csrf"),"nonce":token("nonce"),"goal":"Trim and lowercase input.txt. Uppercase note.txt.","input":"  HELLO World  ","note":"mixed Case","synthetic":"yes"}
        assert req("POST",data={**payload,"csrf":"bad"})[0]==403
        assert req("POST",data={**payload,"synthetic":"no"})[0]==403
        assert req("POST",data=payload)[::2]==(303,"/status")
        assert req("POST",data=payload)[0]==409
        db=live_flexible.open_queue(root)
        try:
            rows=db.execute("SELECT id,phase FROM flexible").fetchall()
            assert len(rows)==1 and rows[0][1]=="queued"
            tid=rows[0][0]
        finally:db.close()
        assert "queued" in req(path="/status")[1]
        print("V27_HTTP_SUBMITTED_WITHOUT_INFERENCE",flush=True)
        execute(root)
        db=live_flexible.open_queue(root)
        try:assert flexible.status(db,tid)["phase"]=="passed"
        finally:db.close()
        dest=root/"file-runs"/tid
        assert (dest/"input.txt").read_text()=="hello world"
        assert (dest/"note.txt").read_text()=="MIXED CASE"
        page=req(path="/status")[1]
        assert "passed" in page and "hello world" in page and "MIXED CASE" in page
        print("V27_HTTP_QUEUE_OUTPUTS_VERIFIED",flush=True)
    finally:server.shutdown();server.server_close();thread.join(timeout=3)



def exercise_tracked_links(root):
    password = "x" * 32
    authorization = "Basic " + base64.b64encode(("pilot:" + password).encode()).decode()
    server = mobile_queue.Server(("127.0.0.1", 0), root, ("pilot.test",), auth_token=password)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def status(path, method="GET", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {"Host": "pilot.test"})
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    try:
        headers = {"Host": "pilot.test", "Authorization": authorization}
        query = "?utm_source=chatgpt.com"
        assert status("/" + query) == 401
        assert status("/" + query, headers={**headers, "Host": "wrong.test"}) == 403
        for page in ("/", "/workflow", "/memory", "/status"):
            assert status(page + query, headers=headers) == 200, page
        assert status("/missing" + query, headers=headers) == 404
        assert status("/" + query, method="POST", headers=headers) == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        exercise(d,lambda root:mobile_queue.run_worker(root,ScriptedPlanner,limit=1,seconds=10))
    with tempfile.TemporaryDirectory() as d:
        exercise_tracked_links(d)
    print("V27_SCRIPTED_MOBILE_REGRESSION_PASS",flush=True)
