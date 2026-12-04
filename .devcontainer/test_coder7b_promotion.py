import pathlib,tempfile,unittest
import coder7b_promotion as p

class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
        for name in p.SOURCES:(self.root/name).write_text(name)
        self.path=self.root/'receipt.json'
        self.receipt={'kind':'user_cases_v1','count':3,'cases_sha256':'a'*64}
    def tearDown(self):self.tmp.cleanup()
    def write(self):p.write_receipt(self.path,'space',self.root,'b'*32,self.receipt,5446384)
    def test_missing_receipt_refused(self):
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'space',self.root)
    def test_valid_receipt(self):
        self.write();self.assertEqual(p.require_receipt(self.path,'space',self.root)['acceptance'],self.receipt)
    def test_changed_source_and_host_refused(self):
        self.write()
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'other',self.root)
        (self.root/'mobile_queue.py').write_text('changed')
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'space',self.root)
    def test_wrong_memory_or_incomplete_acceptance(self):
        with self.assertRaises(ValueError):p.write_receipt(self.path,'space',self.root,'b'*32,self.receipt,8*1024**2)
        with self.assertRaises(ValueError):p.write_receipt(self.path,'space',self.root,'b'*32,dict(self.receipt,count=2),5446384)
        self.assertFalse(self.path.exists())
    def test_public_receipt_refused(self):
        self.write();self.path.chmod(0o644)
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'space',self.root)
    def test_rootless_receipt_requires_exact_transport_and_broker(self):
        for name in p.ROOTLESS_SOURCES:(self.root/name).write_text(name)
        p.write_receipt(self.path,'space',self.root,'b'*32,self.receipt,5446384,transport='seccomp-pipe')
        p.require_receipt(self.path,'space',self.root,transport='seccomp-pipe')
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'space',self.root)
        (self.root/'coder7b_pipe_broker.py').write_text('changed')
        with self.assertRaises(RuntimeError):p.require_receipt(self.path,'space',self.root,transport='seccomp-pipe')

if __name__=='__main__':unittest.main(verbosity=2)
