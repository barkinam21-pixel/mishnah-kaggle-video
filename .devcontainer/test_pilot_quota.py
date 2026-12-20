import datetime as dt
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pilot_quota as q

NOW=dt.datetime(2026,12,16,tzinfo=dt.timezone.utc)
def meters():
    return {'usage':{k:dict(percent=19,status='ok',resetsAt='2026-12-18T00:00:00Z') for k in q.WINDOWS}}
def report():
    return dict(user=q.OWNER,timePeriod=dict(year=2026,month=12),usageItems=[
        dict(product='Codespaces',sku='codespaces_compute_2_core',unitType='hours',grossQuantity=3,netAmount=0),
        dict(product='Codespaces',sku='codespaces_storage',unitType='gb-month',grossQuantity=1,netAmount=0)])
def observation():
    return dict(time=NOW.timestamp(),user=q.OWNER,budget='Codespaces $0.00 Usage blocked',
        workspace='wrk_abc123',control='Use balance',state='false',report=report())
class Quota(unittest.TestCase):
    def test_strict_windows(self):
        for key,bad in [('percent',True),('percent',101),('status','unknown'),('resetsAt','invalid')]:
            data=meters()
            data['usage']['weekly'][key]=bad
            with self.assertRaises(ValueError):q.windows(data,NOW)
    def test_required(self):
        with tempfile.TemporaryDirectory() as d,patch.object(q,'get_go',return_value=meters()),patch.object(q,'workspace',return_value='wrk_abc123'),patch.object(q,'github',side_effect=PermissionError):
            home=Path(d)
            self.assertFalse(q.collect(home,NOW)['eligible'])
            for change in ({},{'user':'unknown'},{'budget':'Codespaces $1.00 Usage blocked'},{'budget':'Codespaces $0.00 Alert only'},{'workspace':'wrk_abc456'},{'state':'true'},{'time':NOW.timestamp()-400},{'time':NOW.timestamp()+10}):
                q.install_observation(home,dict(observation(),**change))
                out=q.collect(home,NOW)
                self.assertEqual(out['eligible'],not change,change)
                self.assertNotIn('wrk_',json.dumps(out))
    def test_billing(self):
        self.assertEqual(q.remaining(report(),NOW)['core_hours'],114)
        for key,bad in [('sku','unknown'),('netAmount',1),('grossQuantity',float('nan')),('unitType','minutes')]:
            data=report()
            data['usageItems'][0][key]=bad
            with self.assertRaises(ValueError):q.remaining(data,NOW)
    def test_no_redirect_or_debug_body(self):
        with patch.object(q.http.client,'HTTPSConnection') as conn,patch.dict(q.os.environ,OPENCODE_GO_API_KEY='fixture'):
            conn.return_value.getresponse.return_value.status=302
            with self.assertRaises(ValueError):q.get_go()
            self.assertEqual(conn.call_count,1)

    def test_cached_deadline(self):
        record=observation()
        fresh=dict(eligible=True,observed=record['time'],go=q.windows(meters(),NOW))
        with patch.object(q,'status',return_value=fresh),patch.object(q,'utc',return_value=NOW):
            self.assertEqual(q.deadline(),NOW.timestamp()+180)
            fresh['go']['weekly']['reset']=(NOW+dt.timedelta(seconds=7)).isoformat()
            self.assertEqual(q.deadline(),NOW.timestamp()+7)
            fresh['observed']-=181
            self.assertIsNone(q.deadline())

    def test_unambiguous_go_json(self):
        valid=json.dumps(meters()).encode()
        with patch.object(q.http.client,'HTTPSConnection') as conn,patch.dict(q.os.environ,OPENCODE_GO_API_KEY='fixture'):
            response=conn.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=valid
            self.assertTrue(q.windows(q.get_go(),NOW)['weekly']['open'])
            for raw in (valid.replace(b'"percent": 19',b'"percent": 100, "percent": 19',1),
                        valid.replace(b'"status": "ok"',b'"status": "rate-limited", "status": "ok"',1),
                        b'{"workspace":{"id":"wrk_wrong","id":"wrk_abc123"}}',
                        b'{"unused":NaN}',b'{"unused":Infinity}',b'{"unused":-Infinity}'):
                with self.subTest(raw=raw),self.assertRaises(ValueError):
                    response.read.return_value=raw
                    q.get_go()

    def test_unambiguous_github_json(self):
        valid=json.dumps(report()).encode()
        with patch.object(q.subprocess,'check_output',return_value=valid) as command:
            self.assertEqual(q.remaining(q.github(NOW),NOW)['core_hours'],114)
            for raw in (valid.replace(b'"netAmount": 0',b'"netAmount": 1, "netAmount": 0',1),
                        valid.replace(b'"month": 12',b'"month": 11, "month": 12',1),
                        b'{"unused":NaN}'):
                with self.subTest(raw=raw),self.assertRaises(ValueError):
                    command.return_value=raw
                    q.github(NOW)

    def test_unambiguous_owner_observation(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            q.install_observation(home,observation())
            self.assertEqual(q.observation(home,NOW)['state'],'false')
            path=home/q.OBS
            valid=path.read_bytes()
            for raw in (valid.replace(b'"state": "false"',b'"state": "true", "state": "false"'),
                        valid.replace(b'"netAmount": 0',b'"netAmount": 1, "netAmount": 0',1),
                        valid.replace(b'"state": "false"',b'"state": "false", "unused": NaN')):
                with self.subTest(raw=raw),self.assertRaises(ValueError):
                    path.write_bytes(raw)
                    q.observation(home,NOW)
