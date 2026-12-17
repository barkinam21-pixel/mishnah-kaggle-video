from pathlib import Path
import tempfile, unittest, uuid
import pilot_chat as p

class Entry(unittest.TestCase):
    def test_wake(self):
        self.assertIn("location.pathname==='/home'",p.HTML)
        self.assertIn("u.pathname!=='/home'",p.WORKER)
        self.assertIn('location.reload()',p.WAKE)
        self.assertIn("r.status===401||r.status===403)return wake()",p.WORKER)
        self.assertRegex(p.SOURCE_SHA256,r'^[0-9a-f]{64}$')
    def test_attachments(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for file,text in [('../file.py','pass'),('.env','pass'),('a.txt','token=abcd'),('a.js','abc\x00'),('x.jpg','abc'),('x.js','x'*33000)]:
                with self.assertRaises(ValueError):p.attach(root,file,text)
            saved=p.attach(root,'demo.py','raise Exception()')
            self.assertEqual(saved,'input-demo.py.txt')
            self.assertNotEqual(saved,p.attach(root,'demo.py','new'))
            self.assertEqual((root/saved).read_text(),'raise Exception()')
            with self.assertRaises(ValueError):p.attachment_context(root,'../input-demo.py.txt')
            self.assertIn('raise Exception()',p.attachment_context(root,saved))
    def test_private(self):
        self.assertEqual(p.referenced_input('/research read input-demo.py.txt'),None)
        self.assertEqual(p.referenced_input('קובץ מצורף: input-demo.py.txt'),'input-demo.py.txt')

class Release(unittest.TestCase):
    def test_no_incomplete_bundle(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            files=['pilot_chat.py','pilot_game.py','pilot_quota.py','pilot_media.py','pilot_video.py','coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py']
            for f in files:(root/f).write_text(f)
            with self.assertRaises(RuntimeError):p.check_bundle(root)
            (root/'SHA256SUMS').write_text(''.join(hashlib.sha256(f.encode()).hexdigest()+'  '+f+'\n' for f in files))
            p.check_bundle(root)
            (root/'pilot_game.py').write_text('different')
            with self.assertRaises(RuntimeError):p.check_bundle(root)
if __name__=='__main__':unittest.main()
