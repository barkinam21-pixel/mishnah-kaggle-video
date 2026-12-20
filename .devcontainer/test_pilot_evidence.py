"""Offline fixtures for the verified public repository -> Office path."""
import json, os, pathlib, sqlite3, tempfile, unittest, zipfile
from unittest.mock import Mock,patch
import pilot_chat as p

URL='https://github.com/demo/build'
ASK='חפש ב-GitHub את demo/build והכן מסמך Word בשם review.docx'
class Evidence(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(folder.name)
        self.lookup=Mock(return_value=json.dumps([['demo/build',URL,'metadata']]))
        for obj,key,replacement in [(p,'phase',Mock()),(p.subprocess,'check_output',self.lookup)]:
            m=patch.object(obj,key,replacement)
            m.start()
            self.addCleanup(m.stop)
        self.agent=Mock()
        self.agent.run_conversation.return_value={'final_response':json.dumps({'pages':[{'title':'סקירה','text':'תיאור המאגר'}]})}

    def run_task(self,prompt=ASK):
        return p.execute_request(dict(prompt=prompt,job=7,history=['private'],notes=['private']),self.agent)

    def test_evidence_first(self):
        state,text=self.run_task()
        self.assertEqual(state,'done',text)
        self.lookup.assert_called_once()
        args,kwargs=self.lookup.call_args
        self.assertEqual(args[0][-2:],['github','repo:demo/build'])
        self.assertEqual(set(kwargs['env']),{'PATH','LANG',*p.public_transport()})
        self.agent.run_conversation.assert_called_once()
        self.assertNotIn('private',str(self.agent.run_conversation.call_args))
        self.assertIn('metadata',str(self.agent.run_conversation.call_args))
        self.assertIn(URL,text)
        with zipfile.ZipFile('review.docx') as doc:
            self.assertIn(URL,doc.read('word/footer1.xml').decode())

    def test_no_search_no_success(self):
        for response in ('[]','malformed',json.dumps([['demo/build',URL+'-other','x']])):
            self.lookup.return_value=response
            self.assertEqual(self.run_task()[0],'paused')
        self.agent.run_conversation.assert_not_called()
        self.assertFalse(list(pathlib.Path.cwd().glob('*.docx')))

    def test_no_implicit_disclosure(self):
        for prompt in (ASK+' קובץ מצורף: notes.txt',ASK+' and demo/other',ASK+' בלי לשלוח מידע',ASK.replace('demo/build',''),ASK.replace('demo/build','local/path/file')):
            self.assertEqual(self.run_task(prompt)[0],'paused',prompt)
        self.lookup.assert_not_called()
        self.agent.run_conversation.assert_not_called()

    def test_bad_citations(self):
        self.agent.run_conversation.return_value={'final_response':json.dumps({'pages':[{'title':'סקירה','text':'https://invalid.example/fake'}]})}
        self.assertEqual(self.run_task()[0],'paused')
        self.assertFalse(list(pathlib.Path.cwd().glob('*.docx')))

    def test_batched_outputs(self):
        self.agent.run_conversation.return_value={'final_response':json.dumps({
            'pptx':{'pages':[{'title':'מאגר','text':'תיאור'}]},
            'xlsx':{'rows':[['פריט'],['מאגר']]}})}
        state,reply=self.run_task('חפש ב-GitHub את demo/build והכן מצגת PowerPoint וגיליון Excel')
        self.assertEqual(state,'done',reply)
        self.lookup.assert_called_once()
        self.agent.run_conversation.assert_called_once()
        for name in ['hermes-pptx.pptx','hermes-xlsx.xlsx']:
            with zipfile.ZipFile(name) as out:
                self.assertIsNone(out.testzip())
                self.assertTrue(any(URL.encode() in out.read(f) for f in out.namelist()))
    def test_natural_constraints(self):
        self.assertIsNone(p.repository_brief('הכן מצגת על GitHub בלי חיפוש'))
        self.assertEqual(p.repository_brief('Verify https://github.com/Example/Hello and prepare a Word document'),'example/hello')
        self.assertEqual(p.repository_brief('חפש ב-GitHub את demo/build. צור מסמך Word'),'demo/build')
    def test_first_visible_chunk(self):
        import time
        with patch.object(p,'DB',pathlib.Path('pilot.sqlite')):
            with p.db() as c:
                p.init_recovery(c)
                c.execute('insert into pilot_latency(job,started) values(7,?)',(time.monotonic()-.25,))
            s=p.ReplyStream(7)
            s('שלום וברכה למשתמש');s.flush()
            s(' תוספת');s.flush()
            with p.db() as c:
                self.assertGreaterEqual(c.execute('select first_ms from pilot_latency').fetchone()[0],250)
                self.assertEqual(c.execute('select count(*) from pilot_events').fetchone()[0],2)

    def test_cancel_snapshot(self):
        with sqlite3.connect(':memory:') as c:
            p.init_recovery(c)
            c.execute("create table jobs(id integer primary key,chat text,reply text,state text)")
            c.execute("insert into jobs values(7,'mine',null,'running')")
            c.execute("insert into pilot_streams values(7,'טיוטה',0)")
            self.assertFalse(p.pause_job(c,'wrong',7))
            self.assertTrue(p.pause_job(c,'mine',7))
            self.assertIn('טיוטה',c.execute('select reply from jobs').fetchone()[0])
            self.assertFalse(p.pause_job(c,'mine',7))
if __name__=='__main__':unittest.main()
