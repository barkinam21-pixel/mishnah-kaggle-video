"""No production environment, credentials, model, or remote calls."""
import sqlite3, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import demand_pilot as pilot


class Demand(unittest.TestCase):
    def test_interrupted_then_two_opens(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            def invoke(action):
                return pilot.invoke(root,action)
            self.assertEqual(invoke('read'),[])
            with self.assertRaises(ValueError):
                invoke('/research private')
            # A real process exits after committing one step of the batch.
            script = """import os,sys,pathlib
sys.path.insert(0,sys.argv[1])
import demand_pilot as d
home=pathlib.Path.cwd()
p=d.engine(home)
work=p.work
def interrupt(i):
    work(i)
    os._exit(17)
p.work=interrupt
d.run(p,'run')
"""
            result = subprocess.run([sys.executable,'-IS','-c',script,str(Path(__file__).resolve().parent)],
                                    cwd=t, env={'HOME':t},timeout=5)
            self.assertEqual(result.returncode,17)
            with sqlite3.connect(root/'demo.sqlite') as db:
                self.assertEqual(db.execute('select state from jobs order by id').fetchall(),
                                 [('done',),('queued',),('queued',)])
            with ThreadPoolExecutor(2) as pool:
                a,b = pool.map(invoke,['read','run'])
            self.assertEqual(a,b)
            self.assertEqual(len(a),3)
            self.assertIn('648',a[1][1])
            self.assertIn('אופק',a[2][1])
            self.assertEqual(invoke('read'),a)
            with sqlite3.connect(root/'demo.sqlite') as db:
                self.assertEqual(db.execute('select count(*) from notes').fetchone(),(1,))
            with sqlite3.connect(root/'before.sqlite') as backup,sqlite3.connect(root/'restore.sqlite') as restored:
                backup.backup(restored)
                self.assertEqual(restored.execute('pragma integrity_check').fetchone(),('ok',))
                self.assertEqual(restored.execute('select count(*) from jobs').fetchone(),(0,))
            print('Interrupted worker, two concurrent opens, one note, three completed jobs, restored clean snapshot')

    def test_no_fallback_hosts(self):
        for host in ('','localhost','0.0.0.0','x.preview.chatgpt.site.evil','*.preview.chatgpt.site'):
            with self.assertRaises(ValueError):
                pilot.address(host)


if __name__=='__main__':unittest.main()
