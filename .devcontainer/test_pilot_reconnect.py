import http.client, json, pathlib, tempfile, threading, unittest, uuid
from unittest.mock import patch
import pilot_chat as p

class Reconnect(unittest.TestCase):
    def test_private_port_evidence(self):
        from pilot_quota import private_port
        self.assertTrue(private_port('[{"sourcePort":8765,"visibility":"private"}]'))
        self.assertTrue(private_port('[{"sourcePort":3000,"visibility":"public"},{"sourcePort":8765,"visibility":"private"}]'))
        self.assertFalse(private_port('[{"sourcePort":3000,"visibility":"private"}]'))
        for bad in ('[{"sourcePort":8765,"visibility":"public"}]',
                    '[{"sourcePort":8765,"visibility":"org"}]',
                    '[{"sourcePort":8765,"visibility":"private"},{"sourcePort":8765,"visibility":"private"}]',
                    '[{"sourcePort":8765,"visibility":"public","visibility":"private"}]',
                    '[{"sourcePort":3000,"sourcePort":8765,"visibility":"private"}]',
                    '[{"sourcePort":8765.0,"visibility":"private"}]',
                    '[{"sourcePort":"8765","visibility":"private"}]',
                    '[{"sourcePort":8765,"visibility":"private"},{"sourcePort":true,"visibility":"private"}]',
                    '{"sourcePort":8765,"visibility":"private"}'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):private_port(bad)
    def test_recovery(self):
        with tempfile.TemporaryDirectory() as d, patch.object(p,'DB',pathlib.Path(d)/'t.db'), patch.object(p,'feed',p.JobFeed()), patch.object(p,'host','localhost:8765',create=True), patch.object(p,'port_ok',threading.Event()):
            with p.db() as c:
                c.execute('create table jobs(id integer primary key,chat text,prompt text,reply text,state text)')
                c.execute('create table pilot_phase(job integer primary key,label text)')
                p.init_recovery(c)
            with p.ThreadingHTTPServer(('127.0.0.1',0),p.Handler) as srv:
                threading.Thread(target=srv.serve_forever,daemon=True).start()
                def call(path,body=None,token=p.csrf):
                    conn=http.client.HTTPConnection(*srv.server_address,timeout=2)
                    conn.request('GET' if body is None else 'POST',path,body,{'Host':p.host,'Sec-Fetch-Site':'same-origin','X-Pilot-CSRF':token,'Content-Type':'application/json'})
                    r=conn.getresponse()
                    return r.status,r.read()
                try:
                    data=dict(chat=str(uuid.uuid4()),prompt='בדיקה',request=str(uuid.uuid4()))
                    body=json.dumps(data)
                    with patch.object(p,'private',side_effect=[OSError(),RuntimeError(),None,OSError(),None]):
                        for _ in range(2):
                            self.assertFalse(p.verify_port())
                            for path in ('/home','/jobs','/ready','/files/','/memory'):
                                self.assertEqual(call(path),(503,b''))
                            self.assertEqual(call('/jobs',body),(503,b''))
                        self.assertTrue(p.verify_port())
                        self.assertEqual(call('/ready'),(200,b'true'))
                        self.assertEqual(call('/jobs',body,'expired')[0],403)
                        first=call('/jobs',body)
                        self.assertEqual(first[0],200)
                        self.assertFalse(p.verify_port())
                        self.assertEqual(call('/jobs'),(503,b''))
                        self.assertTrue(p.verify_port())
                        self.assertEqual(first,call('/jobs',body))
                        self.assertEqual(call('/jobs',json.dumps(dict(data,prompt="other")))[0],409)
                        with p.db() as c:self.assertEqual(c.execute('select count(*) from jobs').fetchone()[0],1)
                finally:srv.shutdown()
if __name__=='__main__':unittest.main()
