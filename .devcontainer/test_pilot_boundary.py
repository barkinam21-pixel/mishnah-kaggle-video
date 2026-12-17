"""Local network replay with no credentials or user database."""
import http.client as http
from unittest import TestCase,main
from unittest.mock import patch
import threading
import pilot_chat as app

class Boundary(TestCase):
    def setUp(self):
        self.server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host='private-test-8765.app.github.dev'
        for key,value in [('host',self.host),('port_ok',threading.Event())]:
            m=patch.object(app,key,value,create=True)
            m.start()
            self.addCleanup(m.stop)
        app.port_ok.set()
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def call(self,url,site='cross-site',host=None,post=False,**headers):
        c=http.HTTPConnection(*self.server.server_address,timeout=3)
        c.request('POST' if post else 'GET',url,b'{}' if post else None,
          {'Host':host or self.host,'Sec-Fetch-Site':site,**headers})
        r=c.getresponse()
        return r.status,r.headers,r.read()

    def test_links(self):
        for path in ['/home?source=phone','/?t=1','/home/?x=3','/home?return=https://example.org','/entry','/home','/']:
            for site in ['cross-site','same-origin','none','same-site']:
                code,h,body=self.call(path,site)
                self.assertEqual(code,200,(path,site))
                self.assertEqual(body,app.PAGE)
                self.assertNotIn('Location',h)
                self.assertNotIn('X-Pilot-CSRF',h)
                self.assertEqual(h['Cache-Control'],'no-store')
        self.assertEqual(self.call('/home?joining&src=mobile')[2],app.WAKE.encode())
        self.assertEqual(self.call('/home?notjoining')[2],app.PAGE)

    def test_protected(self):
        for url in ['/jobs','/quota','/jobs?from=home','/events?chat=0','/memory','/files/','/artifacts/','/preview/x/demo.png','/home/../jobs','/home%3F','/ready']:
            code,h,body=self.call(url)
            self.assertEqual(code,403,url)
            self.assertNotIn('X-Pilot-CSRF',h)
            self.assertEqual(h['X-Hermes-Denial'],'site')
            self.assertNotIn(app.csrf.encode(),body)
        self.assertEqual(self.call('/home?x',host='fake.invalid')[1]['X-Hermes-Denial'],'host')
        self.assertEqual(self.call('/jobs','same-origin',post=True,Origin='https://untrusted.invalid',**{'X-Pilot-CSRF':app.csrf,'Content-Type':'application/json'})[1]['X-Hermes-Denial'],'origin')
        self.assertEqual(self.call('/jobs','same-origin',post=True,**{'X-Pilot-CSRF':'stale','Content-Type':'application/json'})[1]['X-Hermes-Denial'],'csrf')
        loopback={'Origin':'https://localhost:8765','Content-Type':'application/json','X-Pilot-CSRF':app.csrf}
        self.assertEqual(self.call('/jobs','same-origin',post=True,**loopback)[0],400)  # invalid payload reaches parser
        self.assertEqual(self.call('/jobs',post=True,**loopback)[0],403)
        loopback['X-Pilot-CSRF']='stale'
        self.assertEqual(self.call('/jobs','same-origin',post=True,**loopback)[0],403)
        self.assertEqual(self.call('/home?x',post=True)[0],403)
        app.port_ok.clear()
        for path in ['/entry','/home?x','/jobs']:
            self.assertEqual(self.call(path)[0],503)
if __name__=='__main__':main()
