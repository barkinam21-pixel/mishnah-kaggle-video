import base64
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from coder7b_pipe_broker import Broker, line_read, line_write


class BoundedBrokerTest(unittest.TestCase):
    def test_accepts_two_requests_and_refuses_the_third(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            forwarded = []

            def model_request(path, token, method, route, body):
                self.assertEqual((path, token, method, route),
                                 (root / "model.sock", "test", "POST", "/v1/chat/completions"))
                message = json.loads(body)["messages"][0]["content"]
                forwarded.append(message)
                return 200, "application/json", json.dumps({"received": message}).encode()

            with patch("coder7b_pipe_broker.local_request", model_request):
                broker = Broker(root / "ipc", root / "model.sock", "test", post_limit=2)
                broker.start()
                with broker.req.open("wb") as req, broker.res.open("rb") as res:
                    for message in ("plan", "repair", "overflow"):
                        body = json.dumps({
                            "model": "pilot-coder7b-trial", "max_tokens": 128,
                            "messages": [{"role": "user", "content": message}],
                        }).encode()
                        line_write(req, {"method": "POST", "route": "/v1/chat/completions",
                                         "body": base64.b64encode(body).decode()})
                        result = line_read(res, 4096)
                        if message == "overflow":
                            self.assertEqual(result, {"error": "Broker rejected request"})
                        else:
                            self.assertEqual(result["status"], 200)
                            self.assertEqual(json.loads(base64.b64decode(result["body"])),
                                             {"received": message})
                broker.thread.join(timeout=2)
                self.assertFalse(broker.thread.is_alive())
                broker.inp.close()
                broker.out.close()
                self.assertEqual(forwarded, ["plan", "repair"])
                self.assertEqual(broker.posts, 2)



if __name__ == "__main__":
    unittest.main()
