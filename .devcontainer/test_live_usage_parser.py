import unittest
import pilot_launch as p
import pilot_quota as q

BODY='\n'.join(['Codespaces compute 2-core','12.90 hours','$0.18','$2.32','$0.00',
                'Codespaces compute 4-core','22.05 hours','$0.36','$7.94','$0.00',
                'Codespaces storage','14.21 gigabyte-months','$0.07','$0.99','$0.00'])

class LiveUsageParser(unittest.TestCase):
    def test_official_rows_and_free_allowance(self):
        now=q.utc()
        report=p.ui_report(BODY,now)
        balance=q.remaining(report,now)
        self.assertAlmostEqual(balance['core_hours'],6.0,places=6)
        self.assertAlmostEqual(balance['gb_month'],0.78,places=6)
        units={item['sku']:item['unitType'] for item in report['usageItems']}
        self.assertEqual(units,{'Codespaces compute 2-core':'hours','Codespaces compute 4-core':'hours',
                                'Codespaces storage':'GB-month'})
        self.assertTrue(all(item['netAmount']==0 for item in report['usageItems']))
        self.assertGreater(balance['core_hours'],4*(30+5)/60)
        self.assertGreater(balance['gb_month'],0.1)
    def test_short_units_still_accepted(self):
        body=BODY.replace('12.90 hours','12.90 hr').replace('22.05 hours','22.05 hr').replace('14.21 gigabyte-months','14.21 GB-month')
        now=q.utc()
        self.assertEqual(q.remaining(p.ui_report(body,now),now),q.remaining(p.ui_report(BODY,now),now))
    def test_rejects_nonzero_net_wrong_units_and_malformed_rows(self):
        now=q.utc()
        bad=[BODY.replace('$0.00','$0.01',1),
             BODY.replace('$0.00','$1.00',1),
             BODY.replace('12.90 hours','12.90 gigabyte-months'),
             BODY.replace('22.05 hours','22.05 GB-month'),
             BODY.replace('14.21 gigabyte-months','14.21 hours'),
             BODY.replace('14.21 gigabyte-months','14.21 hr'),
             BODY.replace('12.90 hours','-12.90 hours'),
             BODY.replace('Codespaces storage','Codespaces unknown'),
             BODY.replace('Codespaces compute 4-core','Codespaces compute 4-core\nCodespaces compute 4-core'),
             '\n'.join(BODY.splitlines()[:-5]),
             BODY+'\nCodespaces other\n1 hr\n$0.00\n$0.00\n$0.00']
        for body in bad:
            with self.subTest(body=body[:80]),self.assertRaises((RuntimeError,ValueError)):
                p.ui_report(body,now)
if __name__=='__main__':unittest.main()
