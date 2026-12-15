import os
import json
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pilot_chat as p


class Intelligence(unittest.TestCase):
    def test_reviewers_run_in_parallel(self):
        barrier=threading.Barrier(2)
        calls=[]
        def run(argv,**kwargs):
            barrier.wait(timeout=1)
            calls.append(argv[-1])
            return subprocess.CompletedProcess(argv,0,'REVIEW="ok"')
        with patch.dict(os.environ,{'PATH':os.environ['PATH'],'LANG':'C.UTF-8','OPENCODE_GO_API_KEY':'demo'}), \
             patch.object(subprocess,'run',run):
            self.assertEqual(p.reviews('untrusted material'),['ok','ok'])
        self.assertEqual(calls,['critique','critique'])

    def test_learning_uses_bounded_aggregate_only(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,'DB',Path(tmp)/'pilot.db'):
            with p.db() as c:
                c.execute('create table jobs(id integer primary key,chat text,prompt text,reply text,state text)')
                p.init_recovery(c)
                for _ in range(3):p.record_outcome(c,'code','project',True)
                p.record_outcome(c,'code','project',False)
                p.record_outcome(c,'code','untrusted secret text',False)
                p.record_outcome(c,'compare','test',True)
                for _ in range(3):p.record_outcome(c,'compare','write',False)
            hint=p.learning_hint('code')
            self.assertIn('project completed 3 of 4',hint)
            self.assertNotIn('secret text',hint)
            with p.db() as c:self.assertEqual(c.execute("select successes,failures from pilot_learning where mode='code' and action='answer'").fetchone(),(0,1))
            self.assertIn('write completed 0 of 3',p.learning_hint('compare'))

    def test_isolated_test_uses_clean_bounded_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            runtime=root/'runtime';runtime.mkdir()
            with zipfile.ZipFile(root/'project.zip','w') as archive:
                archive.writestr('main.py',"open('result.txt','w').write('ok')")
            def run(argv,**kwargs):
                self.assertNotIn('OPENCODE_GO_API_KEY',kwargs['env'])
                self.assertEqual(kwargs['timeout'],23)
                request=json.loads(kwargs['input'])
                self.assertEqual(request['steps'],['main.py'])
                return subprocess.CompletedProcess(argv,0,json.dumps({'files':{'result.txt':'ok'}}))
            op={'action':'test','base':'project.zip','name':'verified','steps':['main.py'],'outputs':['result.txt']}
            with patch.dict(os.environ,{'PILOT_CODING_WASI_ROOT':str(runtime),'PATH':os.environ['PATH'],'OPENCODE_GO_API_KEY':'secret'}), \
                 patch.object(subprocess,'run',run):
                result=p.isolated_test(root,op)
            name=p.verified(root,result)
            with zipfile.ZipFile(root/name) as archive:
                self.assertEqual(archive.read('result.txt').decode(),'ok')


if __name__=='__main__':unittest.main()
