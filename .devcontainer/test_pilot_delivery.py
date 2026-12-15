import unittest, tempfile, json, zipfile
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

class Delivery(unittest.TestCase):
    def test_contract(self):
        for q,fmt in [('תכין לי מצגת על אנרגיה','pptx'),('בנה מצגת PDF על אור','pdf'),('צור קובץ Word','docx'),('make a spreadsheet','xlsx'),('צור שני קבצים x.pdf ו y.pptx','pdf pptx'),('מה זו מצגת?',''),('אל תיצור מצגת',''),('תסביר איך לבנות מצגת',''),('create a deck with 4 slides','pptx')]:
            self.assertEqual(' '.join(p.requested(q)),fmt,q)
    def test_limits(self):
        self.assertLess(p.budget('שלום'),4)
        self.assertEqual(p.budget('פרויקט מורכב עם כמה קבצים'),6)
    def test_map(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p.project(root,dict(action='project',name='proj',files={'foo.py':'import bar\ndef f(): pass','bar.py':'class Thing: pass'}))
            summary=p.project(root,dict(action='inspect',base='proj.zip'))
            self.assertIn('Thing',summary)
            self.assertIn('bar',summary)
    def run_fake(self,replies):
        with tempfile.TemporaryDirectory() as d, patch.object(p,'phase'), patch.object(Path,'cwd',return_value=Path(d)):
            class A:
                def run_conversation(self,guide,conversation_history):
                    return dict(final_response=replies.pop(0))
            return p.execute_request(dict(prompt='צור מצגת של 3 שקופיות בשם tips.pptx על אור',job=1,history=[],notes=[]),A())
    def test_lie(self):
        self.assertEqual(self.run_fake(['Saved tips.pptx']*2)[0],'paused')
    def test_repair(self):
        pages=[dict(title=str(i),text='light') for i in range(3)]
        result=self.run_fake([json.dumps(dict(pages=pages[:1])),json.dumps(dict(pages=pages))])
        self.assertEqual(result[0],'done')
        self.assertIn('tips.pptx',result[1])
    def test_wrong_format(self):
        self.assertEqual(self.run_fake(['{"action":"write","name":"tips.pptx","text":"fake"}']*2)[0],'paused')
if __name__=='__main__':unittest.main()
