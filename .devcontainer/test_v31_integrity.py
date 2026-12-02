"""Offline regressions for the V31 review; synthetic fixtures only."""
import hashlib
import json
import concurrent.futures
import threading
import unittest
import test_v30_foundations as fixtures
from test_v30_foundations import node
import flexible
import workflow_state as w


class Integrity(unittest.TestCase):
    setUp = fixtures.Foundations.setUp
    reopen = fixtures.Foundations.reopen
    publish = fixtures.Foundations.publish

    def workflow(self, plan=None):
        return w.create(self.db,"synthetic",plan or [node("first")],synthetic_confirmed=True)

    def verify(self, spec, inputs, outputs):
        return outputs == {"result.txt":inputs["input.txt"].upper()}

    def test_missing_child_blocks(self):
        wid = self.workflow()
        w.advance(self.db,self.root,wid,self.verify)
        with self.db:
            self.db.execute("DELETE FROM flexible")
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"blocked")
        self.assertEqual(w.status(self.db,wid)[0]["receipt"]["blocked_reason"],"child_identity")

    def test_changed_spec_blocks(self):
        wid = self.workflow()
        w.advance(self.db,self.root,wid,self.verify)
        task = w.status(self.db,wid)[0]["task"]
        with self.db:
            self.db.execute("UPDATE flexible SET spec=? WHERE id=?", ('{"files":{"input.txt":"other"}}',task))
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"blocked")

    def test_completed_artifact_rechecked(self):
        wid = self.workflow()
        w.advance(self.db,self.root,wid,self.verify)
        task = w.status(self.db,wid)[0]["task"]
        self.publish(task,"ABC")
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"verified")
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"complete")
        path = self.root/"file-runs"/task
        (path/"result.txt").write_text("NEW")
        (path/".manifest.json").write_text(json.dumps({"files":["result.txt"],
            "sha256":{"result.txt":hashlib.sha256(b"NEW").hexdigest()}}))
        self.reopen()
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"blocked")

    def test_missing_dependency_binding_blocks(self):
        wid = self.workflow([node("first"),node("second",["first"],{"step":"first","file":"absent.txt"})])
        w.advance(self.db,self.root,wid,self.verify)
        self.publish(w.status(self.db,wid)[0]["task"],"ABC")
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"verified")
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"blocked")

    def test_queue_limit_and_resume(self):
        wid = self.workflow()
        ids = [flexible.submit(self.db,"fixture",[(1,1),(2,2)]) for _ in range(5)]
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"queue_full")
        with self.db:
            self.db.execute("UPDATE flexible SET phase='failed' WHERE id=?",(ids[0],))
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"submitted")
        self.reopen()
        self.assertEqual(w.advance(self.db,self.root,wid,self.verify),"waiting")

    def test_memory_revision_and_pagination(self):
        self.assertEqual(w.remember(self.db,"project","style","old",user_confirmed=True),1)
        with self.assertRaises(ValueError):
            w.remember(self.db,"project","style","new",user_confirmed=True)
        self.assertEqual(w.remember(self.db,"project","style","new",user_confirmed=True,expected_revision=1),2)
        self.assertFalse(w.forget(self.db,"project","style",expected_revision=1))
        for i in range(9):
            w.remember(self.db,"project","k"+str(i),"fixture",user_confirmed=True)
        self.reopen()
        page = w.memory_page(self.db,"project")
        self.assertEqual(len(page["notes"]),8)
        self.assertEqual(len(w.memory_page(self.db,"project",after=page["next"])["notes"]),2)
        self.assertTrue(w.forget(self.db,"project","style",expected_revision=2))

    def test_memory_recreate_never_reuses_revision(self):
        old = w.remember(self.db,"project","style","old",user_confirmed=True)
        self.assertTrue(w.forget(self.db,"project","style",expected_revision=old))
        self.reopen()
        new = w.remember(self.db,"project","style","new",user_confirmed=True)
        self.assertGreater(new,old)
        self.assertFalse(w.forget(self.db,"project","style",expected_revision=old))
        with self.assertRaises(ValueError):
            w.remember(self.db,"project","style","stale",user_confirmed=True,expected_revision=old)

    def test_concurrent_scheduler_admission(self):
        wid = self.workflow()
        barrier = threading.Barrier(2)
        def submit():
            db = flexible.connect(self.root/"queue.sqlite3")
            try:
                barrier.wait(timeout=5)
                return w.advance(db,self.root,wid,self.verify)
            finally:
                db.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(submit)
            second = pool.submit(submit)
            self.assertCountEqual([first.result(timeout=15),second.result(timeout=15)],["submitted","waiting"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM flexible").fetchone()[0],1)

    def test_initialize_does_not_commit_callers_transaction(self):
        self.db.execute("BEGIN")
        with self.assertRaises(RuntimeError):
            w.initialize(self.db)
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()


if __name__ == "__main__":
    unittest.main()
