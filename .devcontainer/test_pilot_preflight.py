"""Exercise actual work() with temporary state and injected subprocess boundaries."""
import json,sqlite3,unittest,tempfile,uuid,pathlib,subprocess
from unittest.mock import patch
import pilot_chat as p
import pilot_quota as q
class Preflight(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        root=pathlib.Path(d.name)
        for k,v in dict(py='python',W=root,DB=root/'db.sqlite',verify_port=lambda:True,repo_retry_after=0).items():
            m=patch.object(p,k,v,create=True);m.start();self.addCleanup(m.stop)
        with p.db() as c:
            p.init_recovery(c)
            c.execute('create table jobs(id integer primary key,chat text,prompt text,reply text,state text)')
            c.execute('create table notes(id integer primary key,note text,active integer)')
            c.execute('insert into notes values(1,"sensitive",1)')
            c.execute('create table pilot_phase(job integer primary key,label text)')
            for job in range(1,3):
                c.execute("insert into jobs values(?,?,?,null,'queued')",(job,str(uuid.uuid4()),'חפש ב-GitHub את python/cpython וצור מסמך Word'))
        m=patch.dict(p.os.environ,OPENCODE_GO_API_KEY='dummy');m.start();self.addCleanup(m.stop)
        m=patch.object(q,'permitted',return_value=True);m.start();self.addCleanup(m.stop)
    def run_test(self,output):
        calls=[]
        def run(job,args,stdin,env,cwd,**kw):
            calls.append((args,env,stdin))
            text=output if 'lookup' in args else 'PILOT_RESULT='+json.dumps(dict(state='done',reply='accepted'))
            return subprocess.CompletedProcess(args,0,text,'')
        with patch.object(p,'run_worker',side_effect=run):
            p.work(1)
            if 'rate_limit' in output:p.work(2)
        with p.db() as c:
            rows=c.execute('select state,reply from jobs order by id').fetchall()
            timings=c.execute('select calls,tools_ms from pilot_timing order by job').fetchall()
        return calls,rows,timings
    def test_rate_limit(self):
        calls,rows,timings=self.run_test('{"pilot_status":"rate_limit"}')
        self.assertEqual([r[0] for r in rows],['paused','paused'])
        self.assertEqual(len(calls),1)
        self.assertEqual(set(calls[0][1]),{'PATH','LANG',*p.public_transport()})
        self.assertEqual(timings[0][0],0)
        self.assertIn('GitHub',rows[0][1])
    def test_wrong_repo(self):
        calls,rows,_=self.run_test('[["python/cpython","https://github.com/foo/bar","bad"]]')
        self.assertEqual(rows[0][0],'paused')
        self.assertEqual(len(calls),1)
    def test_once(self):
        raw='[["python/cpython","https://github.com/python/cpython","The Python language"]]'
        calls,rows,_=self.run_test(raw)
        self.assertEqual(rows[0][0],'done')
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0][0][-3:],['lookup','github','repo:python/cpython'])
        self.assertEqual(json.loads(calls[1][2])['verified_lookup'],raw)
        self.assertNotIn('sensitive',calls[1][2])
        with patch.object(p,'public_lookup',side_effect=AssertionError):
            self.assertIn('Python language',p.verify_repo('python/cpython',raw)[1])

class PublicTransport(unittest.TestCase):
    def test_no_credentials_or_ambient_configuration(self):
        for proxy in ('https://token@proxy.invalid','http://name:key@proxy.invalid',
                      'http://proxy.invalid/?key=test','http://proxy.invalid/sensitive','file:///tmp/config'):
            with patch.dict(p.os.environ,{'HTTPS_PROXY':proxy,'GH_TOKEN':'x','OPENCODE_GO_API_KEY':'x'},clear=True):
                with self.assertRaises(ValueError):p.public_transport()
        with patch.dict(p.os.environ,{'HTTPS_PROXY':'http://proxy.invalid:8888','GH_TOKEN':'x'},clear=True):
            self.assertEqual(p.public_transport(),{'HTTPS_PROXY':'http://proxy.invalid:8888'})
        with patch.dict(p.os.environ,{},clear=True):
            self.assertEqual(p.public_transport(),{})
