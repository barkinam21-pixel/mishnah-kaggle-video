import unittest
from unittest.mock import Mock, patch
import pilot_owner as o, pilot_quota as q
from test_pilot_quota import report, NOW

ROW='Account\nbarkinam21-pixel · Codespaces\n\t\n$0.00 / $0.00 spent\n\t\n100%\nUsage blocked\n\t'
def state(s):
    return dict(state=s,owner={'login':q.OWNER},name=q.SPACE,repository={'full_name':q.REPO},machine={'cpus':4},idle_timeout_minutes=30,billable_owner={'login':q.OWNER})
class Boot(unittest.TestCase):
    def test_owner_row(self):
        self.assertEqual(o.budget_line([ROW]),'Codespaces $0.00 Usage blocked')
        for wrong in [ROW.replace('pixel','other'),ROW.replace('Usage blocked','Alert only'),ROW.replace('$0.00 spent','$8.00 spent'),ROW.replace('$0.00 /','$1.00 /')]:
            self.assertIsNone(o.budget_line([wrong]))
        self.assertIsNone(o.budget_line([ROW,ROW]))
    def test_cli_cannot_start_without_recovery_evidence(self):
        import pilot_launch as l
        with patch.object(l,'cli') as cli:
            with self.assertRaisesRegex(RuntimeError,'No start sent'):l.start()
            cli.assert_not_called()
    def test_cold_start(self):
        import pilot_launch as l
        api,check,post=Mock(side_effect=[state(s) for s in ('Shutdown','Starting','Available')]),Mock(return_value=dict(core_hours=5,gb_month=1)),Mock()
        l.wake(api,check,post,lambda _:None)
        post.assert_called_once_with()
        check.assert_called_once()
        api.side_effect=[state('Available')]
        l.wake(api,check,post,lambda _:None)
        self.assertEqual(post.call_count,1)
    def test_refuse(self):
        import pilot_launch as l
        for change in [dict(owner={'login':'other'}),dict(repository={'full_name':'bad'}),dict(name='other'),dict(state='Deleted'),dict(billable_owner={'login':'other'}),dict(machine={'cpus':32})]:
            post=Mock()
            with self.assertRaises(RuntimeError):l.wake(lambda:dict(state('Shutdown'),**change),lambda:dict(core_hours=5,gb_month=1),post,lambda _:None)
            post.assert_not_called()
        for hours in (-1,.1,2,float('nan')):
            post=Mock()
            with self.assertRaises(RuntimeError):l.wake(lambda:state('Shutdown'),lambda:dict(core_hours=hours,gb_month=2),post,lambda _:None)
            post.assert_not_called()
    def test_no_repeat_after_uncertain_start(self):
        import pilot_launch as l
        post=Mock()
        with self.assertRaises(RuntimeError):l.wake(lambda:state('Shutdown'),lambda:dict(core_hours=10,gb_month=1),post,lambda _:None)
        post.assert_called_once()
    def test_ui_usage(self):
        import pilot_launch as l
        body='Codespaces compute 2-core\n12.9 hr\n$0.18\n$2.32\n$0\nCodespaces compute 4-core\n16.98 hr\n$0.36\n$6.11\n$0\nCodespaces storage\n8.89 GB-month\n$0.07\n$0.62\n$0'
        self.assertAlmostEqual(q.remaining(l.ui_report(body,NOW),NOW)['core_hours'],26.28,delta=.011)
        for wrong in [body.replace('8.89 GB-month','8.89 hr'),body.replace('Codespaces compute','Codespaces unknown'),body+'\nCodespaces other',body[:-1]+'1']:
            with self.assertRaises((ValueError,RuntimeError)):l.ui_report(wrong,NOW)

class Lease(unittest.TestCase):
    def test_renewal(self):
        import tempfile
        from pathlib import Path
        from test_pilot_quota import meters
        now=NOW.timestamp()
        fresh=dict(eligible=True,observed=now,go=q.windows(meters(),NOW))
        with tempfile.TemporaryDirectory() as folder,patch.object(q,'HOME',Path(folder)),patch.object(q,'utc',return_value=NOW):
            file=Path(folder)/q.OBS
            file.touch()
            with patch.object(q,'_last',(0,fresh,file.stat().st_mtime_ns)):
                self.assertEqual(q.renew(now+30,now+200),now+180)
                self.assertEqual(q.renew(now+30,now+35),now+35)
                self.assertIsNone(q.renew(now-1,now+200))
                fresh['eligible']=False
                self.assertIsNone(q.renew(now+30,now+200))
    def test_demand_only(self):
        import pilot_launch as l
        self.assertFalse(l.renew_due(3600,False,False))
        self.assertTrue(l.renew_due(3600,False,True))
        self.assertTrue(l.renew_due(100,True,False))
        self.assertFalse(l.renew_due(15,True,True))
