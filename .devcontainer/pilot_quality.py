"""Offline behavioral checks. Run from a checkout with python-pptx. No saved prompts, keys or network."""
import io, json, sys, tempfile, unittest, contextlib, zipfile
from pathlib import Path
from unittest.mock import patch
import pilot_chat as app

# Fixed acceptance cases, reviewed alongside changes. No inference about model quality.
CASES=[
 ('צור מצגת של 3 שקופיות','pptx'),
 ('תכין מצגת PDF על מזג אוויר','pdf'),
 ('בנה מסמך Word עם טבלה','docx'),
 ('הכן טבלת אקסל','xlsx'),
 ('כתוב לי הסבר על אקסל',''),
 ('מה זה PowerPoint?',''),
 ('תסביר איך ליצור מצגת',''),
 ('אל תכין מצגת',''),
 ('make a PowerPoint presentation','pptx'),
 ('create an excel spreadsheet','xlsx'),
 ('make a word document','docx'),
 ('create a word game',''),
 ('create a png diagram','png'),
 ('/research create a presentation',''),
 ('צור קובץ PPTX וגם PDF','pptx pdf'),
 ('/review צור מצגת',''),
 ('צור סרטון mp4','mp4'),
 ('תכין GIF','gif'),
 ('create a deck','pptx'),
 ('calculate 2+2',''),
 ("תכין לי מסמך על ההיסטוריה","docx"),
 ("כתוב לי מסמך עם המלצות","docx"),
 ("תוכל להכין לי מסמך על הנושא","docx"),
 ("תכין מסמך שמסביר איך ליצור מצגת","docx"),
 ("please create a document about history","docx"),
 ("create a document in PDF","pdf"),
 ("תכתוב לי מסמך PDF","pdf"),
 ("תכתוב לי הסבר על מסמך",""),
 ("איך ליצור מסמך",""),
 ("אל תכין מסמך",""),
 ("תכין לי מסמך וורד","docx"),
 ("תכין לי טבלה של מחירים",""),
 ("write a document about presentation skills","docx"),
 ("write a story about a document",""),
 ("תכין מסמך על אקסל","docx"),
 ("כתוב לי מסמך בנושא PDF","docx"),
 ("הכן מסמך שמסביר איך ליצור PNG","docx"),
 ("צור מסמך אודות PowerPoint","docx"),
 ("create a document about Excel","docx"),
 ("write a document on PDF conversion","docx"),
 ("prepare a document explaining GIF and PNG","docx"),
 ("make a document describing Microsoft Word","docx"),
 ("תכין מסמך PDF על אקסל","pdf"),
 ("create a document in PDF about Excel","pdf"),
 ("תכין מסמך וורד על PDF","docx"),
 ("create a document DOCX and PDF about PNG","docx pdf"),
 ("create a document about Excel, as PDF","pdf"),
 ("תכין מסמך על אקסל, בפורמט PDF","pdf"),
 ("write a document about how to export as PDF","docx"),
 ("create a document about Excel; output format: PDF","pdf"),
 ("create a document about Excel, in PDF and DOCX","pdf docx"),
 ("create a document about Excel, as PDF and explain PNG","docx"),
 ("create a document about Excel, as Word","docx"),
 ("create a document about Excel, as Word and PDF","docx pdf"),
 ("תכין מסמך על PDF; בפורמט וורד וגם PDF","docx pdf"),
 ("make a document in Word about Excel","docx"),
]
class Quality(unittest.TestCase):
    def test_routes(self):
        for request,expected in CASES:
            with self.subTest(prompt=request):
                self.assertEqual(' '.join(app.requested(request)),expected)

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def simulate(self,prompt,replies):
        class Fake:
            def run_conversation(inner,guide,conversation_history):
                self.calls+=1
                return {'final_response':next(stream)}
        self.calls=0
        stream=iter(replies)
        req=dict(prompt=prompt,history=[],notes=[],job=1)
        with patch.object(app,'phase'),patch.object(Path,'cwd',return_value=self.root):
            return app.execute_request(req,Fake())

    def test_partial_no_duplicate(self):
        body='{"pages":[{"title":"אור","text":"צבע"}]}'
        state,reply=self.simulate('צור מצגת PPTX וגם XLSX',[body,'no','no'])
        self.assertEqual(state,'partial')
        self.assertEqual(len(list(self.root.glob('*'))),1)
        self.assertTrue(zipfile.is_zipfile(self.root/'hermes-pptx.pptx'))
        self.assertIn('hermes-pptx.pptx',reply)
        self.assertNotIn('hermes-xlsx.xlsx',reply)

    def test_no_search_leak(self):
        with patch.object(app.subprocess,'check_output',side_effect=AssertionError):
            state,_=self.simulate('שלום',['{"action":"search","source":"github","query":"private"}'])
            self.assertEqual(state,'paused')
            state,_=self.simulate('/research sources',['{"action":"write","name":"unwanted.txt","text":"oops"}'])
            self.assertEqual(state,'paused')
            self.assertEqual(app.files(self.root),[])

    def test_unreturned_url(self):
        with patch.object(app.subprocess,'check_output',return_value='[["A","https://doi.org/10.1000/test"]]'):
            state,result=self.simulate('/research find paper',['{"action":"search","source":"papers","query":"test"}','https://example.org/fake'])
            self.assertEqual(state,'done')
            self.assertNotIn('example.org',result)
            self.assertIn('https://doi.org/10.1000/test',result)
            self.assertIn('מקור עצמאי יחיד',result)

    def test_github_url_variants_are_one_source(self):
        self.assertEqual(app.source_identity('https://github.com/owner/repo/blob/main/a.txt'),'github:owner/repo')
        self.assertEqual(app.source_identity('https://github.com/owner/repo.git'),'github:owner/repo')
        self.assertEqual(app.source_identity('https://raw.githubusercontent.com/owner/repo/main/a.txt'),'github:owner/repo')
        self.assertNotEqual(app.source_identity('https://github.com/other/repo'),'github:owner/repo')

    def test_refuses_unconfirmed_success(self):
        state,_=self.simulate('צור מצגת PowerPoint',['יצרתי את המצגת','הקובץ מוכן'])
        self.assertEqual((state,self.calls),('paused',2))
        self.assertFalse(app.files(self.root))

    def test_immutable(self):
        (self.root/'guide.pptx').write_bytes(b'keep')
        state,reply=self.simulate('צור מצגת guide.pptx',['{"pages":[{"title":"פרק","text":"נקודה"}]}'])
        self.assertEqual((state,self.calls),('done',1))
        self.assertEqual((self.root/'guide.pptx').read_bytes(),b'keep')
        self.assertRegex(reply,r'[0-9a-f]{8}-guide.pptx')

if __name__=='__main__':unittest.main()
