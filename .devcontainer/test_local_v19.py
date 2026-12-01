"""New V19 transport checks. No model downloads or inference."""
import http.server,json,pathlib,tempfile,threading
import flexible,file_tasks,local_planner,live_flexible
TOKEN="synthetic-local-token-"+"x"*40
RESPONSES=[
    ("stop","Convert both files to uppercase."),
    ("stop",'{"one.txt":[{"op":"upper"}],"two.txt":[{"op":"upper"}]}'),
    ("stop",'{"satisfied":true,"evidence":[{"file":"one.txt","contains":"ALPHA"},{"file":"two.txt","contains":"BETA"}]}')
]
class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path=="/v1/chat/completions"
        assert self.headers["Authorization"]=="Bearer "+TOKEN
        q=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert q["model"]==local_planner.MODEL and q["stream"] is False and "tools" not in q
        assert "Synthetic multi-file text transformation task" in q["messages"][1]["content"]
        if self.server.redirect:
            self.send_response(302);self.send_header("Location","https://example.invalid/");self.end_headers();return
        finish,content=RESPONSES.pop(0)
        raw=json.dumps({"model":local_planner.MODEL,"choices":[{"finish_reason":finish,"message":{"content":content}}]}).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def log_message(self,*args):pass
s=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler);s.redirect=False
t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
try:
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);db=live_flexible.open_queue(root)
        task=file_tasks.submit(db,"Uppercase both synthetic files",{"one.txt":"alpha","two.txt":"beta"})
        planner=local_planner.LocalPlanner(TOKEN,s.server_port)
        result=file_tasks.run(db,task,planner.ask,root,"test-owner")
        assert result["phase"]=="passed" and planner.calls==3 and not RESPONSES
        assert (root/"file-runs"/task/"one.txt").read_text()=="ALPHA"
        assert (root/"file-runs"/task/"two.txt").read_text()=="BETA"
        s.redirect=True
        try:planner.ask("plan",{"kind":"files","goal":"redirect test","files":{"one.txt":"alpha"}})
        except RuntimeError:pass
        else:raise AssertionError("redirect accepted")
        assert planner.calls==4
        planner.calls=5
        try:planner.ask("plan",{"kind":"files","goal":"budget test","files":{"one.txt":"alpha"}})
        except RuntimeError:pass
        else:raise AssertionError("call budget bypassed")
        db.close()
        print("V19_LOOPBACK_FILE_TASK_REDIRECT_AND_CALL_BUDGET_PASS")
        print("SCRIPTED_HTTP_ONLY_NO_MODEL_INFERENCE")
finally:s.shutdown();s.server_close();t.join(timeout=3)
