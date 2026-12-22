import datetime as dt
import tempfile, time, unittest, uuid, os, sys
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

class Profile(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        for key,value in dict(W=self.root,DB=self.root/'jobs.sqlite',py=sys.executable).items():
            m=patch.object(p,key,value,create=True)
            m.start()
            self.addCleanup(m.stop)
        with p.db() as c:
            c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            c.execute('create table notes(id integer primary key,note,active)')
            c.execute('create table pilot_phase(job integer primary key,label)')
            p.init_recovery(c)
            c.execute("insert into jobs values(1,?,'שלום',null,'running')",(str(uuid.uuid4()),))
    def test_stream_keeps_history(self):
        feed=p.JobFeed()
        tag=feed.get(None,True)[0]
        self.addCleanup(feed.connection.close)
        stream=p.ReplyStream(1)
        stream('new text for this chat')
        with p.db() as c:self.assertIsNotNone(c.execute("select text from pilot_streams").fetchone())
        stream.flush()
        self.assertIsNone(feed.get(tag,True)[1])
        p.phase(1,'working')
        self.assertIsNotNone(feed.get(tag,True)[1])
    def test_simulated_queue_metrics(self):
        with p.db() as c:
            c.execute("update jobs set state='queued',prompt='תמונת שקיעה'")
            c.execute("insert into pilot_timing(job,submitted) values(1,?)",(time.time()-.15,))
        with patch.dict(os.environ,HOME=str(self.root),OPENCODE_GO_API_KEY="test-only"),patch.object(p,"verify_port",return_value=True):
            with patch.object(p,"run_worker",return_value=__import__("subprocess").CompletedProcess([],0,'PILOT_RESULT="ok"',"")):
                p.work(1)
        with p.db() as c:
            wait,context,port,worker=c.execute("select queue_ms,context_ms,port_ms,worker_ms from pilot_timing where job=1").fetchone()
            self.assertGreaterEqual(wait,140)
            self.assertGreaterEqual(min(context,port,worker),0)
    def test_profile(self):
        class Agent:
            def run_conversation(self,*args,stream_callback=None,**kwargs):
                time.sleep(.02)
                stream_callback('a verified plain answer')
                return dict(final_response='a verified plain answer')
        p.execute_request(dict(job=1,prompt='שלום',history=[],notes=[],_guard=True),Agent())
        with p.db() as c:
            model,first=c.execute('select model_ms,delta_ms from pilot_timing where job=1').fetchone()
            self.assertTrue(18<=first<=model)

    def test_unverified_quota_pauses_before_worker(self):
        for prompt in ('hello','/review hello','/research solar'):
            with p.db() as c:c.execute("update jobs set state='queued',prompt=?,reply=null",(prompt,))
            with patch.object(p,'verify_port',return_value=True),patch.object(p,'run_worker') as worker,patch.dict(os.environ,OPENCODE_GO_API_KEY='test'):
                with patch('pilot_quota.permitted',return_value=False):
                    p.work(1)
                worker.assert_not_called()
            with p.db() as c:
                state,reply=c.execute('select state,reply from jobs').fetchone()
                self.assertEqual(state,'paused')
                self.assertIn('מכסות',reply)

    def test_expiry_while_worker_running(self):
        now=dt.datetime.now(dt.timezone.utc)
        reset=(now+dt.timedelta(seconds=.25)).isoformat()
        snapshot=dict(eligible=True,observed=now.timestamp(),
                      go={key:dict(reset=reset) for key in ('rolling','weekly','monthly')})
        with patch('pilot_quota.status',return_value=snapshot) as status:
            with self.assertRaisesRegex(p.QuotaExpired,'quota window ended'):
                p.run_worker(1,[sys.executable,'-c','import time;time.sleep(.8)'],'',{'OPENCODE_GO_API_KEY':'fixture'},self.root)
            status.assert_called_once_with()
            self.assertNotIn(1,p.worker_processes)

class NativeUsage(unittest.TestCase):
    setUp=Profile.setUp

    def test_do_not_warm(self):
        from types import SimpleNamespace
        ctor=SimpleNamespace(AIAgent=lambda **kwargs:SimpleNamespace(tools=['todo']))
        with patch.dict(sys.modules,run_agent=ctor),patch.object(sys,'path',list(sys.path)),patch.dict(os.environ,OPENCODE_GO_API_KEY='fixture'):
            a=p.restricted_agent()
            self.assertTrue(a._skip_prompt_cache_warming)
            self.assertEqual(a.tools,[])

    def test_cumulative_and_missing(self):
        class Agent:
            session_input_tokens=800
            session_output_tokens=200
            def run_conversation(self,prompt,**kw):
                self.session_input_tokens+=37
                self.session_output_tokens+=9
                return dict(api_calls=2,input_tokens=self.session_input_tokens,
                            output_tokens=self.session_output_tokens,final_response='ok')
        usage=p.NativeUsage()
        client=Agent()
        for _ in range(2):usage.run(client,'fixture')
        self.assertEqual(usage.totals,[4,74,18])
        usage.add([1,15,7])
        self.assertEqual(usage.totals,[5,89,25])
        for bad in (True,-1,1.5,'1',10**60,None):
            u=p.NativeUsage()
            u.add([bad,30,12])
            u.add([1,20,5])
            self.assertEqual(u.totals,[None,50,17])
        usage.add([])
        self.assertEqual(usage.totals,[None,None,None])

    def test_unreported_not_free(self):
        class Adapter:
            session_input_tokens=100
            session_output_tokens=23
            def run_conversation(self,prompt):
                return dict(api_calls=2,input_tokens=100,output_tokens=23)
        usage=p.NativeUsage()
        usage.run(Adapter(),'test')
        self.assertEqual(usage.totals,[2,None,None])
        with patch.object(Adapter,'run_conversation',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):usage.run(Adapter(),'test')
        self.assertEqual(usage.totals,[None,None,None])

    def test_native_metrics_are_separate(self):
        class Adapter:
            session_input_tokens=80
            session_output_tokens=10
            def run_conversation(self,*args,**kw):
                return dict(api_calls=3,input_tokens=140,output_tokens=22,final_response='בדיקה')
        p.execute_request(dict(job=1,prompt='שלום',history=[],notes=[],_guard=True),Adapter())
        with p.db() as c:
            c.execute('update pilot_timing set worker_ms=99,queue_ms=15 where job=1')
            c.execute('insert into pilot_latency values(1,0,53,188)')
            timing,usage=p.latest_measurement(c)
        self.assertEqual(timing[4],1)
        self.assertEqual(usage,dict(api_calls=3,input_tokens=60,output_tokens=12,first_ms=68,total_ms=203))

    def test_review_completeness(self):
        import subprocess
        payload='REVIEW_METERS=[2,100,40]\nREVIEW="ok"'
        for output,expected in [(payload,[4,200,80]),('REVIEW="ok"',[None]*3),
                                ('REVIEW_METERS=null\n'+payload,[None]*3)]:
            usage=p.NativeUsage()
            with patch.dict(os.environ,LANG='C',OPENCODE_GO_API_KEY='fixture'),patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0,output)):
                self.assertEqual(p.reviews('test',usage=usage),['ok','ok'])
            self.assertEqual(usage.totals,expected)

    def test_reviewer_and_synthesis(self):
        import contextlib,io,json,subprocess
        class Adapter:
            session_input_tokens=0
            session_output_tokens=0
            def run_conversation(self,*args,**kwargs):
                return dict(api_calls=2,input_tokens=15,output_tokens=3,final_response='סקירה')
        with patch.object(p,'restricted_agent',return_value=Adapter()):
            request=json.dumps(dict(role='requirements',material='sample'))
            with patch.object(sys,'stdin',io.StringIO(request)),contextlib.redirect_stdout(io.StringIO()) as raw:
                p.critique()
            leaf=subprocess.CompletedProcess([],0,raw.getvalue())
            request=json.dumps(dict(job=1,prompt='/review sample',history=[],notes=[]))
            with patch.object(subprocess,'run',return_value=leaf),patch.dict(os.environ,LANG='C',OPENCODE_GO_API_KEY='fixture'),patch.object(sys,'stdin',io.StringIO(request)),contextlib.redirect_stdout(io.StringIO()) as output:
                p.agent()
        self.assertEqual(json.loads(output.getvalue().partition('PILOT_RESULT=')[2]),'סקירה')
        with p.db() as c:
            self.assertEqual(c.execute('select * from pilot_usage').fetchone(),(1,6,45,9))
            self.assertEqual(c.execute('select calls from pilot_timing').fetchone(),(3,))

    def test_legacy_jobs_do_not_inherit_counts(self):
        with p.db() as c:
            c.executemany('insert into pilot_timing(job,worker_ms) values(?,10)',[(1,),(2,)])
            c.execute('insert into pilot_usage values(1,3,17,9)')
            c.execute('insert into pilot_latency values(2,0,null,9)')
            timing,usage=p.latest_measurement(c)
        self.assertEqual(timing[3],10)
        self.assertTrue(all(v is None for v in usage.values()))
