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

class Imports(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def test_document_text_only(self):
        import docx, io, json
        from unittest.mock import Mock,patch
        doc=docx.Document()
        doc.add_paragraph('טקסט בגוף המסמך')
        doc.add_table(rows=1,cols=1).cell(0,0).text='עוד פסקה'
        doc.core_properties.author='DO-NOT-INCLUDE'
        data=io.BytesIO()
        doc.save(data)
        saved=p.import_upload(self.root,'docx',data.getvalue())
        self.assertEqual((self.root/saved).read_text(),'טקסט בגוף המסמך\nעוד פסקה')
        self.assertEqual(len(p.files(self.root)),1)
        req=dict(prompt='תמצת\nקובץ מצורף: '+saved,history=[],notes=[],job=1)
        self.assertEqual(p.referenced_input(req['prompt']),saved)
        with patch.object(Path,'cwd',return_value=self.root),patch.object(p,'phase'):
            agent=Mock()
            agent.run_conversation.return_value={'final_response':json.dumps(dict(action='write',name='unexpected.txt',text='bad'))}
            self.assertEqual(p.execute_request(req,agent)[0],'paused')
            self.assertIn('עוד פסקה',agent.run_conversation.call_args.args[0])
            self.assertNotIn('DO-NOT-INCLUDE',agent.run_conversation.call_args.args[0])
        self.assertEqual(p.files(self.root),[saved])

    def test_document_guard(self):
        import io,zipfile,docx
        def archive(replace):
            src=io.BytesIO()
            d=docx.Document()
            d.add_paragraph('שלום')
            d.save(src)
            out=io.BytesIO()
            with zipfile.ZipFile(src) as original,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as result:
                pieces={name:original.read(name) for name in original.namelist()}
                pieces.update(replace)
                for name,value in pieces.items():result.writestr(name,value)
            return out.getvalue()
        for item in [{'../foo':b'x'},{'word/vbaProject.bin':b'any'},
                     {'word/document.xml':b'<!DOCTYPE doc><doc/>'},
                     {'WORD/document.xml':b'other'},
                     {'word/document.xml':b'A'*3000000},
                     {'word/hidden':b'A'*9000000}]:
            with self.subTest(parts=list(item)),self.assertRaises(ValueError):
                p.import_upload(self.root,'docx',archive(item))
        d=docx.Document()
        d.add_paragraph('token=do-not-import')
        data=io.BytesIO()
        d.save(data)
        with self.assertRaises(ValueError):p.import_upload(self.root,'docx',data.getvalue())
        self.assertFalse(p.files(self.root))

    def test_picture_metadata_and_limits(self):
        import io
        from PIL import Image,PngImagePlugin
        from unittest.mock import patch
        def png(size):
            text=PngImagePlugin.PngInfo()
            text.add_text('name','DO-NOT-INCLUDE')
            data=io.BytesIO()
            Image.new('RGB',size,(123,80,78)).save(data,'PNG',pnginfo=text)
            return data.getvalue()
        for raw in [b'wrong',png((1500,1)),png((16,16))[:32]]:
            with self.assertRaises(ValueError):p.import_upload(self.root,'png',raw)
        saved=p.import_upload(self.root,'png',png((17,8)))
        with Image.open(self.root/saved) as pic:
            self.assertEqual(pic.getpixel((0,0)),(123,80,78,255))
            self.assertNotIn('name',pic.info)
        self.assertNotIn(b'DO-NOT-INCLUDE',(self.root/saved).read_bytes())
        with self.assertRaises(ValueError):p.artifact(self.root,dict(action='read',name=saved))
        with patch.object(Path,'cwd',return_value=self.root):
            self.assertNotIn(saved,p.tool_prompt(dict(prompt='קבצים',notes=[]),False))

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
