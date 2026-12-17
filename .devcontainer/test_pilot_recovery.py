import unittest, tempfile, uuid, json, sqlite3
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.chat=str(uuid.uuid4())
        self.folder=root/self.chat
        self.folder.mkdir()
        self.q='צור מצגת pptx וטבלה xlsx על עונות השנה'
        for key,v in [('DB',root/'test.db'),('W',root)]:
            obj=patch.object(p,key,v)
            obj.start()
            self.addCleanup(obj.stop)
        with p.db() as c:
            c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            c.execute('create table notes(id integer primary key,note,active)')
            c.execute('create table pilot_phase(job integer primary key,label)')
            c.execute("insert into jobs values(1,?,?,NULL,'running')",(self.chat,self.q))
            p.init_recovery(c)

    def simulate(self,i,responses):
        class Agent:
            def run_conversation(self,*args,**kw):
                return {'final_response':responses.pop(0)}
        with patch.object(Path,'cwd',return_value=self.folder):
            return p.execute_request(dict(job=i,prompt=self.q,notes=[],history=[],_guard=True),Agent())

    def partial(self):
        state,reply=self.simulate(1,['{"pages":[{"title":"חורף","text":"גשם"}]}'])
        self.assertEqual(state,'partial')
        with p.db() as c:c.execute('update jobs set state=?,reply=? where id=1',(state,reply))

    def test_resume(self):
        self.partial()
        with p.db() as c:
            with self.assertRaises(ValueError):p.resume_job(c,'wrong',1)
        with p.db() as c:i=p.resume_job(c,self.chat,1)
        with p.db() as c:
            self.assertEqual(i,p.resume_job(c,self.chat,1))
            c.execute("update jobs set state='running' where id=?",(i,))
        state,reply=self.simulate(i,['{"rows":[["תקופה","כמות"],["חורף",1]]}'])
        self.assertEqual(state,'done')
        self.assertIn('.pptx',reply)
        self.assertIn('.xlsx',reply)
        self.assertEqual(len(p.files(self.folder)),2)

    def test_tamper(self):
        self.partial()
        next(self.folder.glob('*.pptx')).write_bytes(b'changed')
        with p.db() as c:i=p.resume_job(c,self.chat,1)
        with p.db() as c:c.execute("update jobs set state='running' where id=?",(i,))
        self.assertEqual(self.simulate(i,[])[0],'paused')

    def test_notes(self):
        with p.db() as c:
            c.execute("insert into notes values(1,'old',1)")
            p.change_note(c,1,'edit','new')
            self.assertEqual(c.execute('select note,active from notes order by id').fetchall(),[('old',0),('new',1)])
            with self.assertRaises(ValueError):p.change_note(c,1,'edit','stale')
            p.change_note(c,2,'disable','')
            p.change_note(c,1,'enable','')
            self.assertEqual(c.execute('select note from notes where active=1').fetchall(),[('old',)])

    def test_sources(self):
        url='https://github.com/example/project'
        self.assertEqual(p.evidence('github',json.dumps([['name',url,'https://fake.invalid']])) ,[url])
        self.assertFalse(p.evidence('code','https://raw.githubusercontent.com@example.org/foo\nhttps://attacker.net'))
        self.assertFalse(p.evidence('web','[["x","javascript:alert(0)"]]'))
        self.assertEqual(p.evidence('wiki',json.dumps(['query',['x'],['https://fake.org'],['https://en.wikipedia.org/wiki/Book']])),['https://en.wikipedia.org/wiki/Book'])
if __name__=='__main__':unittest.main()
