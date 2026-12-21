import http.client
import json
import os
import pathlib
import signal
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

import pilot_chat as p


class Streaming(unittest.TestCase):
    def setUp(self):
        p.shutdown_requested.clear()
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
        self.chat=str(uuid.uuid4())
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(p.port_ok.clear)
        self.db_patch=patch.multiple(p,DB=self.root/'pilot.db',W=self.root,feed=p.JobFeed())
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        with p.db() as c:
            c.execute('create table jobs(id integer primary key,chat text,prompt text,reply text,state text)')
            c.execute('create table pilot_phase(job integer primary key,label text)')
            c.execute("insert into jobs values(1,?,'בדיקה',NULL,'running')",(self.chat,))
            p.init_recovery(c)
        p.port_ok.set()

    def test_disconnect_during_stream_open(self):
        from unittest.mock import Mock
        for operation,exc in [('headers',ConnectionResetError),('retry',BrokenPipeError)]:
            with self.subTest(operation=operation),patch.object(p,'db') as db:
                handler=Mock()
                if operation=='headers':handler.end_headers.side_effect=exc
                else:handler.wfile.write.side_effect=exc
                p.Handler.stream_events(handler,self.chat,0)
                db.assert_not_called()

    def test_phase_event_is_streamed(self):
        server=p.ThreadingHTTPServer(('127.0.0.1',0),p.Handler)
        p.host='127.0.0.1:'+str(server.server_port)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        conn=http.client.HTTPConnection(*server.server_address,timeout=3)
        try:
            conn.request('GET','/events?chat='+self.chat)
            response=conn.getresponse()
            self.assertEqual(response.status,200)
            self.assertIn('text/event-stream',response.getheader('Content-Type'))
            p.phase(1,'בדיקת שידור')
            payload=[]
            for _ in range(12):
                line=response.readline()
                if line.startswith(b'data: '):
                    payload.append(json.loads(line[6:]))
                    break
            self.assertEqual(payload[-1],{'job':1,'kind':'phase','message':'בדיקת שידור'})
        finally:
            conn.close();server.shutdown();server.server_close()

    def test_reply_stream_keeps_json_actions_private(self):
        stream=p.ReplyStream(1)
        stream('{"action":')
        stream('\"write\"}')
        stream.flush()
        with p.db() as c:
            self.assertEqual(c.execute("select count(*) from pilot_events where kind='delta'").fetchone()[0],0)
        stream=p.ReplyStream(1)
        stream('תשובה קצרה ')
        stream('בעברית.')
        stream.flush()
        with p.db() as c:
            self.assertEqual(c.execute('select message from pilot_events where kind=? order by seq desc limit 1',('delta',)).fetchone()[0],'תשובה קצרה בעברית.')

    def test_long_reply_snapshot_replays_bounded_tail(self):
        stream=p.ReplyStream(1)
        stream('א'*13000);stream.flush()
        with p.db() as c:
            text,truncated=c.execute('select text,truncated from pilot_streams where job=1').fetchone()
        self.assertEqual((len(text),truncated),(12000,1))
        server=p.ThreadingHTTPServer(('127.0.0.1',0),p.Handler)
        p.host='127.0.0.1:'+str(server.server_port)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        conn=http.client.HTTPConnection(*server.server_address,timeout=3)
        try:
            conn.request('GET','/events?chat='+self.chat,headers={'Last-Event-ID':'1'})
            response=conn.getresponse()
            data=None
            for _ in range(4):
                line=response.readline()
                if line.startswith(b'data: '):
                    data=json.loads(line[6:]);break
            self.assertEqual(data['kind'],'snapshot')
            self.assertTrue(data['truncated'])
            self.assertEqual(len(data['message']),12000)
        finally:
            conn.close();server.shutdown();server.server_close()

    def test_supported_adapter_receives_stream_callback(self):
        class Adapter:
            def run_conversation(self,guide,conversation_history,stream_callback):
                stream_callback('תשובה זורמת בזמן אמת')
                return {'final_response':'תשובה זורמת בזמן אמת'}
        request={'job':1,'prompt':'שלום','history':[],'notes':[],'_guard':True}
        with patch.object(p,'phase'):
            state,reply=p.execute_request(request,Adapter())
        self.assertEqual((state,reply),('done','תשובה זורמת בזמן אמת'))
        with p.db() as c:
            self.assertEqual(c.execute("select message from pilot_events where kind='delta' order by seq desc limit 1").fetchone()[0],reply)

    def test_pause_terminates_worker_group(self):
        worker=self.root/'worker.py'
        pid_file=self.root/'child.pid'
        worker.write_text(
            'import os,pathlib,subprocess,time\n'
            f'child=subprocess.Popen(["/bin/sleep","30"])\npathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n'
            'time.sleep(30)\n'
        )
        result=[]
        def run():
            try:p.run_worker(1,[sys.executable,str(worker)],'ignored',{'PATH':os.environ['PATH']},self.root,timeout=10)
            except Exception as exc:result.append(exc)
        thread=threading.Thread(target=run)
        thread.start()
        for _ in range(30):
            if pid_file.exists():break
            time.sleep(.1)
        self.assertTrue(pid_file.exists())
        pgid=int(pid_file.read_text())
        with p.db() as c:self.assertEqual(p.pause_job(c,self.chat,1),1)
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertIsInstance(result[0],RuntimeError)
        with self.assertRaises(ProcessLookupError):os.killpg(pgid,0)

    def test_server_shutdown_terminates_detached_workers(self):
        worker=self.root/'server-worker.py'
        pid_file=self.root/'server-worker.pid'
        worker.write_text(
            'import os,pathlib,time\n'
            f'pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\ntime.sleep(30)\n'
        )
        thread=threading.Thread(target=p.run_worker,args=(1,[sys.executable,str(worker)],'',{'PATH':os.environ['PATH']},self.root))
        thread.start()
        for _ in range(30):
            if pid_file.exists():break
            time.sleep(.1)
        pgid=int(pid_file.read_text())
        p.stop_all_workers()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        with self.assertRaises(ProcessLookupError):os.killpg(pgid,0)
        p.shutdown_requested.clear()

    def test_worker_output_is_bounded_after_fast_exit(self):
        worker=self.root/'large-output.py'
        worker.write_text("import sys\nsys.stdout.write('x'*1001000)\n")
        with self.assertRaisesRegex(RuntimeError,'output'):
            p.run_worker(1,[sys.executable,str(worker)],'',{'PATH':os.environ['PATH']},self.root,timeout=10)

    def test_orphan_group_is_killed_after_leader_exit(self):
        ready=self.root/'child-ready'
        leader=self.root/'orphan.py'
        child=(
            'import pathlib,signal,time;'
            'signal.signal(signal.SIGTERM,signal.SIG_IGN);'
            f'pathlib.Path({str(ready)!r}).write_text("ready");'
            'time.sleep(30)'
        )
        leader.write_text(
            'import os,pathlib,subprocess,sys,time\n'
            f'child=subprocess.Popen([sys.executable,"-c",{child!r}])\n'
            f'pathlib.Path({str(self.root/"leader.pid")!r}).write_text(str(os.getpid()))\n'
            f'while not pathlib.Path({str(ready)!r}).exists(): time.sleep(.01)\n'
        )
        started=time.monotonic()
        p.run_worker(1,[sys.executable,str(leader)],'',{'PATH':os.environ['PATH']},self.root,timeout=10)
        self.assertLess(time.monotonic()-started,2.5)
        pgid=int((self.root/'leader.pid').read_text())
        with self.assertRaises(ProcessLookupError):os.killpg(pgid,0)


if __name__=='__main__':unittest.main()
