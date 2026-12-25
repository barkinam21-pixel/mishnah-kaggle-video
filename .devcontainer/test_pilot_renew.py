import hashlib, json, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import Mock, patch
import pilot_launch as l
import pilot_quota as q
import pilot_renew as pr
import pilot_switch as sw

FILES=sw.FILES

def report_now():
    now=q.utc()
    return {'user':q.OWNER,'timePeriod':{'year':now.year,'month':now.month},'usageItems':[
        dict(product='Codespaces',sku='codespaces_compute_2_core',unitType='hours',grossQuantity=2,netAmount=0),
        dict(product='Codespaces',sku='codespaces_storage',unitType='gb-month',grossQuantity=1,netAmount=0)]}

def record(now=None):
    return dict(time=time.time() if now is None else now,user=q.OWNER,budget='Codespaces $0.00 Usage blocked',
                workspace='wrk_abc123',control='Use balance',state='false',report=report_now())

def info(rec,eligible=True,open_go=True,core=5,gb=2):
    return dict(checked=q.utc().isoformat(),observed=rec['time'],
                go={k:dict(used=1,reset='2026-12-31T00:00:00+00:00',open=open_go) for k in q.WINDOWS},
                github=dict(core_hours=core,gb_month=gb),extra='off',blocked=True,eligible=eligible)

def success_text(nonce,data,wrap=False):
    payload=json.dumps(data,separators=(',',':'))
    body='METERS '+payload
    if wrap:
        body='\r\n'.join(body[i:i+37] for i in range(0,len(body),37))
    return 'noise\r\nHERMES_BEGIN '+nonce+'\r\n'+body+'\r\nHERMES_END '+nonce+'\r\nprompt$ '

class Observation(unittest.TestCase):
    def test_valid_and_stale(self):
        rec=record();raw=json.dumps(rec).encode()
        self.assertEqual(pr.parse_observation(raw,rec['time']+1),rec)
        for now in (rec['time']+90.1,rec['time']-1):
            with self.subTest(now=now),self.assertRaisesRegex(RuntimeError,'stale observation'):
                pr.parse_observation(raw,now)
    def test_fail_closed_fields(self):
        rec=record()
        def changed(**kw):
            value=dict(rec);value.update(kw);return json.dumps(value).encode()
        cases=[changed(user='other'),changed(extra=1),changed(budget='Codespaces $1.00 Usage blocked'),
               changed(budget='Codespaces $0.00 Alert only'),changed(state='true'),changed(control='unknown'),
               changed(workspace='wrk_bad space'),changed(time=float('nan')),
               changed(report=None),b'',b'x'*(pr.MAX_INPUT+1),b'{"time":1,"time":2}']
        for raw in cases:
            with self.subTest(raw=raw[:80]),self.assertRaises(RuntimeError):pr.parse_observation(raw,rec['time']+1)
        rep=report_now();rep['usageItems'][0]['netAmount']=1
        with self.assertRaisesRegex(RuntimeError,'allowance report invalid'):
            pr.parse_observation(changed(report=rep),rec['time']+1)
        rep=report_now();rep['usageItems'][0]['grossQuantity']=120
        with self.assertRaisesRegex(RuntimeError,'free allowance empty'):
            pr.parse_observation(changed(report=rep),rec['time']+1)
    def test_renew_installs_only_observation(self):
        rec=record();raw=json.dumps(rec).encode();nonce='0011223344556677'
        with patch.object(pr,'verify_workspace',return_value=Path('home')) as verify, \
             patch.object(pr.switch,'record_meters',return_value=info(rec)) as meters, \
             patch.object(pr.switch,'activate',side_effect=AssertionError('activation must not run')):
            got,status=pr.renew('ws','home','a'*40,q.OWNER,q.REPO,nonce,raw,now=rec['time']+1)
        self.assertEqual((got,status['eligible']),(rec,True))
        verify.assert_called_once_with('ws','home','a'*40)
        meters.assert_called_once_with(Path('home'),rec)
        for owner,repo,good_nonce in (('other',q.REPO,nonce),(q.OWNER,'other/repo',nonce),
                                      (q.OWNER,q.REPO,'short'),(q.OWNER,q.REPO,'zzzzzzzzzzzzzzzz')):
            with self.subTest(owner=owner,repo=repo,nonce=good_nonce),self.assertRaisesRegex(RuntimeError,'identity mismatch|nonce'):
                pr.renew('ws','home','a'*40,owner,repo,good_nonce,raw,now=rec['time']+1)

class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(tempfile.mkdtemp());self.addCleanup(self._clean,self.tmp)
        self.ws=self.tmp/'ws';self.dev=self.ws/'.devcontainer';self.dev.mkdir(parents=True)
        lines=[]
        for name in FILES:
            text='VALUE='+json.dumps(name)+'\n';(self.dev/name).write_text(text)
            lines.append(hashlib.sha256(text.encode()).hexdigest()+'  '+name+'\n')
        manifest=''.join(lines);(self.dev/'SHA256SUMS').write_text(manifest)
        self.ref='b'*40;self.home=self.tmp/'home';rel=self.home/'releases'/self.ref;rel.mkdir(parents=True)
        for name in FILES:(rel/name).write_text((self.dev/name).read_text())
        (rel/'SHA256SUMS').write_text(manifest)
        self.link=self.home/'current-chat.py'
        try:self.link.symlink_to(rel/'pilot_chat.py')
        except OSError as exc:self.skipTest('symlink unavailable: '+str(exc))
    def _clean(self,path):
        for root,dirs,files in os.walk(path):
            for name in dirs+files:
                try:os.chmod(os.path.join(root,name),0o700)
                except OSError:pass
        import shutil;shutil.rmtree(path,ignore_errors=True)
    def fake_git(self,ref=None,branch=None,remote=None,status=''):
        ref=ref or self.ref;branch=branch or pr.BRANCH;remote=remote or 'https://github.com/'+q.REPO+'.git'
        def git(workspace,*args):
            if args==('rev-parse','HEAD'):return ref
            if args==('rev-parse','--abbrev-ref','HEAD'):return branch
            if args==('remote','get-url','origin'):return remote
            if args[:2]==('status','--porcelain'):return status
            raise AssertionError(args)
        return git
    def test_verified_workspace_and_failures(self):
        with patch.object(pr,'__file__',str(self.dev/'pilot_renew.py')), \
             patch.dict(os.environ,{'CODESPACE_NAME':pr.SPACE}), \
             patch.object(pr,'git',side_effect=self.fake_git()):
            self.assertEqual(pr.verify_workspace(self.ws,self.home,self.ref),self.home)
        bad=[(dict(ref='c'*40),'workspace ref mismatch'),(dict(branch='main'),'workspace branch mismatch'),
             (dict(remote='https://github.com/other/repo.git'),'workspace repository mismatch'),
             (dict(status=' M .devcontainer/pilot_quota.py'),'workspace helper modified')]
        for changes,message in bad:
            with self.subTest(changes=changes),patch.object(pr,'__file__',str(self.dev/'pilot_renew.py')), \
                 patch.dict(os.environ,{'CODESPACE_NAME':pr.SPACE}), \
                 patch.object(pr,'git',side_effect=self.fake_git(**changes)):
                with self.assertRaisesRegex(RuntimeError,message):pr.verify_workspace(self.ws,self.home,self.ref)
        with patch.object(pr,'__file__',str(self.dev/'pilot_renew.py')), \
             patch.dict(os.environ,{'CODESPACE_NAME':'other'}),patch.object(pr,'git',side_effect=self.fake_git()):
            with self.assertRaisesRegex(RuntimeError,'wrong Codespace'):pr.verify_workspace(self.ws,self.home,self.ref)
        (self.dev/'pilot_quota.py').write_text('tampered\n')
        with patch.object(pr,'__file__',str(self.dev/'pilot_renew.py')), \
             patch.dict(os.environ,{'CODESPACE_NAME':pr.SPACE}),patch.object(pr,'git',side_effect=self.fake_git()):
            with self.assertRaisesRegex(RuntimeError,'current release file mismatch'):pr.verify_workspace(self.ws,self.home,self.ref)

class Output(unittest.TestCase):
    def test_success_wrapped_and_failures(self):
        rec=record();nonce='0123456789abcdef';good=info(rec)
        self.assertEqual(l.parse_renew_output(success_text(nonce,good),nonce,rec['time']),good)
        self.assertEqual(l.parse_renew_output(success_text(nonce,good,wrap=True),nonce,rec['time']),good)
        self.assertIsNone(l.parse_renew_output('nothing yet',nonce,rec['time']))
        self.assertIsNone(l.parse_renew_output('HERMES_BEGIN '+nonce+'\n',nonce,rec['time']))
        bad_cases=[
            ('HERMES_BEGIN '+nonce+'\nMETERS '+json.dumps(good)+'\nHERMES_BEGIN '+nonce+'\nHERMES_END '+nonce,
             'Ambiguous renewal markers'),
            ('HERMES_BEGIN '+nonce+'\nMETERS '+json.dumps(good)+'\nMETERS '+json.dumps(good)+'\nHERMES_END '+nonce,
             'Ambiguous renewal METERS output'),
            ('HERMES_BEGIN '+nonce+'\nMETERS {bad\nHERMES_END '+nonce,'Invalid renewal METERS JSON'),
            ('HERMES_BEGIN '+nonce+'\nother\nHERMES_END '+nonce,'Missing renewal METERS output'),
            (success_text(nonce,dict(good,eligible=False)),'Renewal not eligible'),
            (success_text(nonce,dict(good,blocked=False)),'Renewal not eligible'),
            (success_text(nonce,dict(good,observed=rec['time']+1)),'Renewal not eligible'),
            (success_text(nonce,dict(good,extra='on')),'Renewal not eligible'),
            (success_text(nonce,dict(good,go={'rolling':{'open':False}})),'Go window closed'),
            (success_text(nonce,dict(good,github={'core_hours':0,'gb_month':2})),'Free allowance empty'),
            (success_text(nonce,dict(good,github={'core_hours':5,'gb_month':-1})),'Free allowance empty'),
            (success_text(nonce,dict(good,github={'core_hours':5,'gb_month':float('nan')})),'Invalid renewal METERS JSON'),
        ]
        for text,message in bad_cases:
            with self.subTest(message=message,text=text[:100]),self.assertRaisesRegex(RuntimeError,message):
                l.parse_renew_output(text,nonce,rec['time'])
    def test_command_only_carries_observation_and_identity(self):
        rec=record();ref='c'*40;nonce='0011223344556677'
        command=l.renew_command(rec,ref,nonce)
        self.assertIn('pilot_renew.py',command);self.assertIn('timeout 25s',command)
        self.assertIn('--ref '+ref,command);self.assertIn('--nonce '+nonce,command)
        self.assertIn('--owner '+q.OWNER,command);self.assertIn('--repo '+q.REPO,command)
        self.assertNotIn('--activate',command);self.assertNotIn('curl',command);self.assertNotIn('ssh',command)
        b64=command.split("printf '%s' '",1)[1].split("'",1)[0]
        self.assertEqual(json.loads(__import__('base64').b64decode(b64)),rec)
        with self.assertRaises(RuntimeError):l.renew_command(rec,'short',nonce)
        with self.assertRaises(RuntimeError):l.renew_command(rec,ref,'bad')
        with self.assertRaises(RuntimeError):l.renew_command(dict(rec,big='x'*40000),ref,nonce)

class FakeLocator:
    def __init__(self,parent=None):self.parent=parent
    @property
    def first(self):return self
    def click(self,timeout=0):self.parent.calls.append(('click',timeout))

class FakeEditor:
    def __init__(self):self.calls=[];self.keyboard=self;self.closed=False;self.front=0
    def is_closed(self):return self.closed
    def close(self):self.closed=True
    def bring_to_front(self):self.front+=1
    def locator(self,selector):self.calls.append(('locator',selector));return FakeLocator(self)
    def press(self,key):self.calls.append(('press',key))
    def insertText(self,text):self.calls.append(('insert',text))

class FakePage:
    def __init__(self):self.front=0
    def bring_to_front(self):self.front+=1

class Renewal(unittest.TestCase):
    def test_stale_rejected_before_terminal(self):
        rec=record();rec['time']=time.time()-91
        with self.assertRaisesRegex(RuntimeError,'Stale renewal observation'):
            l.renew_via_terminal(Mock(),FakePage(),{},rec,'a'*40,sleep=lambda _:None,read_output=Mock(return_value=''))
    def test_recovers_from_partial_output_and_reuses_terminal(self):
        rec=record();nonce='0011223344556677';good=info(rec);editor=FakeEditor();page=FakePage()
        session={'renew_editor':editor}
        outputs=['', 'HERMES_BEGIN '+nonce, success_text(nonce,good)]
        reads=iter(outputs)
        with patch.object(l.os,'urandom',return_value=bytes.fromhex(nonce)), \
             patch.object(l.time,'time',return_value=rec['time']+5):
            result=l.renew_via_terminal(Mock(),page,session,rec,'a'*40,sleep=lambda _:None,
                                        read_output=lambda _:next(reads))
        self.assertEqual(result,good)
        self.assertTrue(any(call[0]=='insert' and 'pilot_renew.py' in call[1] for call in editor.calls))
        self.assertIn(('press','Enter'),editor.calls)
        self.assertEqual(editor.front,1);self.assertEqual(page.front,1)
        self.assertIs(session['renew_editor'],editor)
    def test_timeout_and_ambiguous_fail_closed(self):
        rec=record();page=FakePage();editor=FakeEditor()
        with patch.object(l.os,'urandom',return_value=bytes.fromhex('0011223344556677')), \
             patch.object(l.time,'time',return_value=rec['time']+5):
            with self.assertRaisesRegex(RuntimeError,'Renewal response missing'):
                l.renew_via_terminal(Mock(),page,{'renew_editor':editor},rec,'a'*40,sleep=lambda _:None,
                                     timeout=0,read_output=lambda _:'')
            bad='HERMES_BEGIN 0011223344556677\nMETERS {}\nMETERS {}\nHERMES_END 0011223344556677'
            with self.assertRaisesRegex(RuntimeError,'Ambiguous renewal METERS output'):
                l.renew_via_terminal(Mock(),page,{'renew_editor':editor},rec,'a'*40,sleep=lambda _:None,
                                     timeout=1,read_output=lambda _:bad)
        self.assertEqual(page.front,2)
    def test_channel_selection_preserves_ssh(self):
        rec=record();page=FakePage();session={}
        with patch.object(l.owner,'transmit') as transmit,patch.dict(os.environ,{'HERMES_RENEW_CHANNEL':'ssh'}):
            l.transmit_renewal(None,page,session,rec,'a'*40)
        transmit.assert_called_once_with(rec,{},None,page,session['ssh'])
        with patch.object(l,'renew_via_terminal') as terminal,patch.dict(os.environ,{'HERMES_RENEW_CHANNEL':''}):
            l.transmit_renewal('ctx',page,session,rec,'a'*40)
        terminal.assert_called_once_with('ctx',page,session,rec,'a'*40)

class Login(unittest.TestCase):
    def test_login_mode_verifies_official_screens_without_wake_deploy_or_terminal(self):
        import sys, types
        pages=[Mock(),Mock()]
        pages[0].url='https://github.com/settings/billing/budgets'
        pages[1].url='https://opencode.ai/console/workspace/wrk_abc123/go'
        context=Mock();context.new_page.side_effect=pages
        launch=Mock(return_value=context)
        pw=Mock(chromium=Mock(launch_persistent_context=launch))
        pw.__enter__=Mock(return_value=pw);pw.__exit__=Mock(return_value=False)
        mod=types.ModuleType('playwright.sync_api');mod.sync_playwright=Mock(return_value=pw)
        pkg=types.ModuleType('playwright');pkg.sync_api=mod
        tmp=Path(tempfile.mkdtemp());self.addCleanup(lambda:__import__('shutil').rmtree(tmp,ignore_errors=True))
        with patch.dict(sys.modules,{'playwright':pkg,'playwright.sync_api':mod}), \
             patch.object(l.Path,'home',return_value=tmp), \
             patch.object(l.owner,'screens',return_value={}) as screens, \
             patch.object(l,'wake') as wake, patch.object(l,'deploy_in_web_terminal') as dep, \
             patch.object(l,'renew_via_terminal') as ren:
            l.login_mode()
        screens.assert_called_once_with(pages[0],pages[1])
        wake.assert_not_called();dep.assert_not_called();ren.assert_not_called()
        context.close.assert_called_once()
        self.assertTrue((tmp/'.hermes-owner-browser'/'go-workspace.txt').is_file())

if __name__=='__main__':unittest.main()
