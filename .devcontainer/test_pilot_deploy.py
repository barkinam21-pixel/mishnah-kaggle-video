import base64, hashlib, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
import deploy_pilot as dp
import pilot_launch as l
import pilot_quota as q
import pilot_switch as sw

FILES=sw.FILES

def cleanup(path):
    for root,dirs,files in os.walk(path):
        for name in dirs+files:
            try:os.chmod(os.path.join(root,name),0o700)
            except OSError:pass
    shutil.rmtree(path,ignore_errors=True)

def make_bundle(root):
    src=root/'src';src.mkdir()
    lines=[]
    for name in FILES:
        text='VALUE='+json.dumps(name)+'\n'
        (src/name).write_text(text)
        lines.append(hashlib.sha256(text.encode()).hexdigest()+'  '+name+'\n')
    (src/'SHA256SUMS').write_text(''.join(lines))
    return src

class Bundle(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(tempfile.mkdtemp())
        self.addCleanup(cleanup,self.tmp)
        self.src=make_bundle(self.tmp)
    def test_load_bundle(self):
        files,pin=dp.load_bundle(self.src)
        self.assertEqual(set(files),set(FILES)|{'SHA256SUMS'})
        self.assertEqual(len(pin),64)
    def test_rejects_tampered_source(self):
        (self.src/'pilot_chat.py').write_text('VALUE="changed"\n')
        with self.assertRaisesRegex(RuntimeError,'manifest mismatch'):dp.load_bundle(self.src)
    def test_rejects_missing_or_symlink_file(self):
        (self.src/'pilot_video.py').unlink()
        with self.assertRaisesRegex(RuntimeError,'missing release file'):dp.load_bundle(self.src)
    def test_deploy_stages_release_switches_link_and_preserves_data(self):
        home=self.tmp/'home';home.mkdir()
        old=home/'releases'/('0'*40);old.mkdir(parents=True)
        (old/'pilot_chat.py').write_text('old')
        link=home/'current-chat.py'
        try:link.symlink_to(old/'pilot_chat.py')
        except OSError as exc:self.skipTest('symlink unavailable: '+str(exc))
        (home/'pilot-chat.sqlite').write_bytes(b'chat-data')
        work=home/'pilot-work'/'x';work.mkdir(parents=True)
        (work/'note.txt').write_bytes(b'user-file')
        ref='a'*40
        new=dp.deploy(self.src,home,ref)
        self.assertEqual(new,home/'releases'/ref/'pilot_chat.py')
        self.assertEqual(link.resolve(),new)
        self.assertEqual((home/'pilot-chat.sqlite').read_bytes(),b'chat-data')
        self.assertEqual((work/'note.txt').read_bytes(),b'user-file')
        self.assertTrue((home/('before-'+ref+'.py')).is_symlink())
        files,pin=dp.load_bundle(self.src)
        self.assertEqual((home/'releases'/ref/'SHA256SUMS').read_text(),files['SHA256SUMS'])
        self.assertEqual(dp.deploy(self.src,home,ref),new)
    def test_deploy_rejects_bad_ref(self):
        with self.assertRaisesRegex(RuntimeError,'full commit'):dp.deploy(self.src,self.tmp,'short')

class FakeResponse:
    def __init__(self,status,headers=None):self.status=status;self.headers=headers or {}

class FakeBody:
    def inner_text(self,timeout=0):return 'true'

class ReadyPage:
    def __init__(self,sequence):self.sequence=list(sequence);self.calls=0
    def goto(self,url,timeout=0):
        self.calls+=1
        item=self.sequence.pop(0)
        if isinstance(item,Exception):raise item
        return item
    def locator(self,selector):return FakeBody()

class FakeLocator:
    def __init__(self,parent=None):self.parent=parent
    @property
    def first(self):return self
    def wait_for(self,timeout=0):self.parent.calls.append(('wait',timeout))
    def click(self,timeout=0):self.parent.calls.append(('click',timeout))

class FakeKeyboard:
    def __init__(self,parent):self.parent=parent
    def press(self,key):self.parent.calls.append(('press',key))
    def type(self,text,delay=0):self.parent.calls.append(('type',text))

class FakeEditor:
    def __init__(self,url):
        self.url='about:blank';self.target_url=url;self.calls=[];self.closed=False;self.keyboard=FakeKeyboard(self)
    def goto(self,url,**kw):self.url=url;self.calls.append(('goto',url))
    def locator(self,selector):self.calls.append(('locator',selector));return FakeLocator(self)
    def reload(self,**kw):self.calls.append(('reload',));self.url=self.target_url
    def close(self):self.closed=True

class FakeContext:
    def __init__(self,editor):self.editor=editor
    def new_page(self):return self.editor

class LauncherDeploy(unittest.TestCase):
    def test_branch_release(self):
        content=b'print(1)\n';ref='b'*40
        blob={'path':'.devcontainer/pilot_chat.py','encoding':'base64','content':base64.b64encode(content).decode()}
        paths=[]
        def gh(path):
            paths.append(path)
            return {'object':{'sha':ref}} if 'git/ref' in path else blob
        got=l.branch_release(gh)
        self.assertEqual(got,(ref,hashlib.sha256(content).hexdigest()))
        self.assertEqual(paths[0],'repos/'+q.REPO+'/git/ref/heads/'+l.BRANCH)
        self.assertIn('?ref='+ref,paths[1])
    def test_deploy_command_exact_steps(self):
        command=l.deploy_command()
        for part in ('git pull --ff-only origin '+l.BRANCH,'deploy_pilot.py --ref "$(git rev-parse HEAD)"',
                     'bash .devcontainer/pilot-start.sh'):
            self.assertIn(part,command)
    def test_wait_ready_requires_exact_release_and_private_gate(self):
        ref='c'*40;sha='d'*64;good=FakeResponse(200,{'x-hermes-release':ref,'x-hermes-sha256':sha})
        page=ReadyPage([Exception('offline'),FakeResponse(503),FakeResponse(200,{'x-hermes-release':'wrong','x-hermes-sha256':sha}),good])
        self.assertTrue(l.wait_ready(page,ref,sha,timeout=10,sleep=lambda _:None))
        self.assertEqual(page.calls,4)
        bad=ReadyPage([FakeResponse(200,{'x-hermes-release':ref,'x-hermes-sha256':'wrong'})])
        self.assertFalse(l.wait_ready(bad,ref,sha,timeout=-1,sleep=lambda _:None))
    def test_deploy_in_web_terminal_uses_command_and_reloads(self):
        url='https://'+q.SPACE+'.github.dev/?folder=/workspaces/mishnah-kaggle-video'
        editor=FakeEditor(url);ctx=FakeContext(editor);check=Mock()
        with patch.object(l,'wait_ready',side_effect=[False,True]) as ready,patch.object(l,'deploy_command',return_value='CMD'):
            l.deploy_in_web_terminal(ctx,check,'e'*40,'f'*64,sleep=lambda _:None)
        self.assertIn(('goto',url),editor.calls)
        self.assertIn(('type','CMD'),editor.calls)
        self.assertIn(('press','Enter'),editor.calls)
        self.assertIn(('reload',),editor.calls)
        self.assertTrue(editor.closed)
        self.assertEqual(ready.call_count,2)
    def test_deploy_in_web_terminal_fails_closed(self):
        url='https://'+q.SPACE+'.github.dev/?folder=/workspaces/mishnah-kaggle-video'
        editor=FakeEditor(url);ctx=FakeContext(editor)
        with patch.object(l,'wait_ready',return_value=False),patch.object(l,'deploy_command',return_value='CMD'):
            with self.assertRaisesRegex(RuntimeError,'did not become ready'):
                l.deploy_in_web_terminal(ctx,Mock(),'e'*40,'f'*64,sleep=lambda _:None)
        self.assertTrue(editor.closed)
    def test_verify_owner_fails_closed(self):
        info={'name':q.SPACE,'owner':{'login':q.OWNER},'repository':{'full_name':q.REPO},
              'billable_owner':{'login':q.OWNER},'state':'Shutdown'}
        def run(user,data,balance=None,refresh_error=None):
            calls=[user,data]
            def gh(path):
                value=calls.pop(0)
                if isinstance(value,Exception):raise value
                return value
            with patch.object(l.q,'gh_json',side_effect=gh), \
                 patch.object(l,'refresh',side_effect=refresh_error or (lambda *a:{'report':{}})) as refresh, \
                 patch.object(l.q,'remaining',return_value=balance if balance is not None else {'core_hours':5,'gb_month':2}):
                return l.verify_owner(Mock(),Mock(),Mock())
        state,record,balance=run({'login':q.OWNER},info)
        self.assertEqual((state,balance),(('Shutdown'),{'core_hours':5,'gb_month':2}))
        for user,data,balance,err in [
            ({'login':'other'},info,None,None),
            (OSError('gh missing'),info,None,None),
            ({'login':q.OWNER},dict(info,billable_owner={'login':'other'}),None,None),
            ({'login':q.OWNER},dict(info,name='other'),None,None),
            ({'login':q.OWNER},info,{'core_hours':0,'gb_month':2},None),
            ({'login':q.OWNER},info,{'core_hours':5,'gb_month':float('nan')},None),
            ({'login':q.OWNER},info,None,RuntimeError('budget not blocked')),
            ({'login':q.OWNER},info,None,RuntimeError('Go window closed')),
        ]:
            with self.subTest(user=user,data=data,balance=balance,err=err):
                with self.assertRaises((RuntimeError,OSError,ValueError)):run(user,data,balance,err)

if __name__=='__main__':unittest.main()
