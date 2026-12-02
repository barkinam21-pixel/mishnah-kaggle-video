"""Actual local HTTP fixture, no inference or external services."""
import http.server,json,threading,unittest
from unittest.mock import patch,Mock
import model_readiness as m

TOKEN="a"*64
MODEL="pilot-qwen-local"
LOADING=json.dumps({"error":{"message":"Loading model","type":"unavailable_error","code":503}}).encode()
OK=json.dumps({"data":[{"id":MODEL,"meta":{"n_ctx":8192}}]}).encode()
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!="/v1/models":self.send_error(404);return
        status,raw,valid=self.server.responses.pop(0)
        if (self.headers.get("Authorization")=="Bearer "+TOKEN)!=valid:
            self.send_error(400);return
        self.send_response(status);self.send_header("Content-Length",str(len(raw)))
        self.end_headers();self.wfile.write(raw)
    def log_message(self,*args):pass

class Readiness(unittest.TestCase):
    def setUp(self):
        self.server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)
    def check(self,responses,timeout=3,process=None):
        self.server.responses=list(responses)
        return m.verify(TOKEN,MODEL,self.server.server_port,timeout,process)
    def test_loading_then_auth(self):
        got=self.check([(503,LOADING,False),(401,b"",False),(503,LOADING,True),(403,b"",False),(200,OK,True)])
        self.assertEqual(got["data"][0]["meta"]["n_ctx"],8192)
        self.assertEqual(self.server.responses,[])
    def test_wrong_key_accepted(self):
        with self.assertRaisesRegex(RuntimeError,"does not reject wrong key"):
            self.check([(200,OK,False)])
    def test_valid_key_rejected_no_retry(self):
        with self.assertRaisesRegex(RuntimeError,"valid_key_http_401"):
            self.check([(401,b"",False),(401,b"",True)])
        self.assertEqual(self.server.responses,[])
    def test_wrong_model(self):
        with self.assertRaisesRegex(RuntimeError,"Unexpected model identity"):
            self.check([(401,b"",False),(200,b'{"data":[{"id":"other"}]}',True)])
    def test_timeout(self):
        with self.assertRaisesRegex(RuntimeError,"readiness timeout"):
            self.check([(503,LOADING,False)]*10,timeout=.15)
    def test_owned_process_exit(self):
        p=Mock();p.poll.return_value=1;p.returncode=1
        with self.assertRaisesRegex(RuntimeError,"Owned model server exited"):
            self.check([],process=p)
    def test_redirect_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"valid_key_http_302"):
            self.check([(401,b"",False),(302,b"",True)])
    def test_temporary_connection_error(self):
        with patch.object(m,"_get",side_effect=[ConnectionRefusedError(),(401,b""),(200,OK)]):
            self.assertEqual(m.verify(TOKEN,MODEL,1,2)["data"][0]["id"],MODEL)
    def test_permissions_not_retried(self):
        with patch.object(m,"_get",side_effect=PermissionError("blocked")) as request:
            with self.assertRaises(PermissionError):m.verify(TOKEN,MODEL,1,2)
            self.assertEqual(request.call_count,1)

if __name__=="__main__":unittest.main(verbosity=2)
