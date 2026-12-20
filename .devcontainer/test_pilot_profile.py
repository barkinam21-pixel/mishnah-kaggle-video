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
