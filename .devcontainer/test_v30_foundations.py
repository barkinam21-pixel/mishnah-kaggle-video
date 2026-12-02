"""Focused offline tests. No model calls, CI trigger, or cloud startup."""
import hashlib
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import flexible
import free_models
import workflow_state as w


def node(name, after=(), binding=None):
    return {"id":name,"goal":"Synthetic test "+name,"after":list(after),
            "inputs":{"input.txt":binding or "abc","note.txt":"note"}}


class Foundations(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.db = flexible.connect(self.root/"queue.sqlite3")
        self.addCleanup(lambda: self.db.close())

    def reopen(self):
        self.db.close()
        self.db = flexible.connect(self.root/"queue.sqlite3")

    def publish(self, task, text):
        path = self.root/"file-runs"/task
        path.mkdir(parents=True)
        (path/"result.txt").write_text(text)
        hashes = {"result.txt":hashlib.sha256(text.encode()).hexdigest()}
        (path/".manifest.json").write_text(json.dumps({"files":["result.txt"],"sha256":hashes}))
        with self.db:
            self.db.execute("UPDATE flexible SET phase='passed' WHERE id=?", (task,))

    def test_durable_dependency_and_no_duplicate(self):
        wid = w.create(self.db,"two steps",[node("first"),node("second",["first"],
                       {"step":"first","file":"result.txt"})],synthetic_confirmed=True)
        verify = lambda spec, inputs, outputs: outputs == {"result.txt":inputs["input.txt"].upper()}
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"submitted")
        task = w.status(self.db,wid)[0]["task"]
        self.reopen()
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"waiting")
        self.assertEqual(self.db.execute("SELECT count(*) FROM flexible").fetchone()[0],1)
        self.publish(task,"ABC")
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"verified")
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"submitted")
        child = w.status(self.db,wid)[1]["task"]
        self.assertEqual(flexible.status(self.db,child)["spec"]["files"]["input.txt"],"ABC")
        self.publish(child,"ABC")
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"verified")
        self.reopen()
        self.assertEqual(w.advance(self.db,self.root,wid,verify),"complete")

    def test_hash_mismatch_blocks(self):
        wid = w.create(self.db,"test",[node("first"),node("second",["first"])],synthetic_confirmed=True)
        w.advance(self.db,self.root,wid,lambda *_:True)
        task = w.status(self.db,wid)[0]["task"]
        self.publish(task,"ABC")
        (self.root/"file-runs"/task/"result.txt").write_text("tampered")
        self.assertEqual(w.advance(self.db,self.root,wid,lambda *_:True),"blocked")
        self.assertEqual(w.advance(self.db,self.root,wid,lambda *_:True),"blocked")
        self.assertEqual(self.db.execute("SELECT count(*) FROM flexible").fetchone()[0],1)

    def test_semantic_rejection_blocks(self):
        wid = w.create(self.db,"test",[node("first")],synthetic_confirmed=True)
        w.advance(self.db,self.root,wid,lambda *_:False)
        self.publish(w.status(self.db,wid)[0]["task"],"wrong")
        self.assertEqual(w.advance(self.db,self.root,wid,lambda *_:False),"blocked")

    def test_invalid_plan_and_memory(self):
        with self.assertRaises(ValueError):
            w.create(self.db,"test",[node("first",["first"])],synthetic_confirmed=True)
        with self.assertRaises(ValueError):
            w.create(self.db,"test",[node("first")])
        with self.assertRaises(ValueError):
            w.remember(self.db,"project","style","note")
        w.remember(self.db,"project","style","synthetic note",user_confirmed=True)
        self.reopen()
        self.assertEqual(w.recall(self.db,"project"),{"style":"synthetic note"})
        self.assertEqual(w.recall(self.db,"other"),{})
        self.assertTrue(w.forget(self.db,"project","style",expected_revision=1))
        self.assertEqual(w.recall(self.db,"project"),{})

    def test_price_gate(self):
        raw = b'''schema=2
[api.chat-completions]
base_url="https://opencode.ai/inference/openai/v1"
[cost.text.input]
price=0
cache={read=0}
[cost.text.output]
price=0
'''
        model = free_models.DEFAULT
        digest = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        with patch.dict(free_models.PINS,{model:digest}):
            self.assertEqual(free_models.validate(model,raw,model+"\n"),model)
            with self.assertRaises(ValueError):
                free_models.validate(model,raw+b"\n",model)
            with self.assertRaises(ValueError):
                free_models.validate(model,raw,"opencode/paid")
        with self.assertRaises(ValueError):
            free_models.metadata_url("opencode/paid")


if __name__ == "__main__":
    unittest.main()
