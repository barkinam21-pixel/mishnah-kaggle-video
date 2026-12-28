"""Offline destructive rehearsal only inside a newly allocated HOME. No inference."""
from pathlib import Path
import hashlib, http.client, json, os, sqlite3, subprocess, sys, tempfile, uuid, time
from contextlib import closing
from unittest.mock import patch
import pilot_switch as s
import pilot_quota as q

BASE='c3ef3feb5152ae1cb33aa405d50e3f195a047ee5'

def git_file(ref,name):
    return subprocess.check_output(['git','show',ref+':.devcontainer/'+name])

def receipt(chat,request):
    with closing(http.client.HTTPConnection('127.0.0.1',8765,timeout=3)) as conn:
        conn.request('GET','/jobs',headers={'Sec-Fetch-Site':'same-origin'})
        response=conn.getresponse()
        token=response.getheader('X-Pilot-CSRF')
        assert response.status==200 and token
        response.read()
        conn.request('GET','/receipt',headers={'Sec-Fetch-Site':'same-origin','X-Pilot-CSRF':token,
            'X-Pilot-Chat':chat,'X-Pilot-Request':request})
        response=conn.getresponse()
        assert response.status==200 and json.loads(response.read())=={'id':'1'}

def verify_snapshot(file):
    # Restore into an independent database, never over the selected profile.
    with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(':memory:')) as restored:
        src.backup(restored)
        assert restored.execute('pragma integrity_check').fetchall()==[('ok',)]
        assert restored.execute('select note from notes').fetchall()==[('retained',)]
        assert restored.execute('select id,state from jobs order by id').fetchall()==[(1,'done'),(2,'paused')]
        assert restored.execute('select job from pilot_requests').fetchall()==[(1,)]

def downloads(chat,expected):
    from urllib.parse import quote
    for name,data in expected.items():
        with closing(http.client.HTTPConnection('127.0.0.1',8765,timeout=4)) as conn:
            conn.request('GET','/files/'+chat+'/'+quote(name),headers={'Sec-Fetch-Site':'same-origin'})
            response=conn.getresponse()
            assert response.status==200 and response.read()==data

def restore_server(tmp,backup,script,packet,ref,chat,request,expected):
    # Restore data to a distinct HOME. Re-create only the disposable runtime.
    root=tmp/'independent'
    home=root/'.agent-cloud-pilot-v11'/'hermes-go-profile'
    home.parent.mkdir(parents=True)
    s.restore_snapshot(backup,home)
    assert not (home/q.OBS).exists() and not (home/'current-chat.py').exists()
    verify_snapshot(home/'pilot-chat.sqlite')
    py=home/'installs/test/environments/test/venv/bin/python'
    py.parent.mkdir(parents=True)
    py.symlink_to(sys.executable)
    source=s.stage(home,ref,packet['files'],packet['pin'])
    (home/'current-chat.py').symlink_to(source)
    with patch.dict(os.environ,HOME=str(root)):
        identity=s.start(home,script,source)
        try:
            receipt(chat,request)
            downloads(chat,expected)
            verify_snapshot(home/'pilot-chat.sqlite')
        finally:s.stop_verified(home,identity)
    print('Restored into separate HOME. Receipt and',len(expected),'HTTP downloads matched, bytes',sum(map(len,expected.values())))


def exercise(tmp,examples=None):
    home=tmp/'.agent-cloud-pilot-v11'/'hermes-go-profile'
    old=home/'releases'/BASE[:7]/'pilot_chat.py'
    old.parent.mkdir(parents=True)
    for name in ('pilot_chat.py','coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py','pilot_video.py'):
        (old.parent/name).write_bytes(git_file(BASE,name))
    s.verify_previous(old)
    py=home/'installs/test/environments/test/venv/bin/python'
    py.parent.mkdir(parents=True)
    py.symlink_to(sys.executable)
    agent=home.parent/'hermes-v27/install-home/.hermes/hermes-agent/run_agent.py'
    agent.parent.mkdir(parents=True)
    agent.write_text('raise RuntimeError("fixture must never invoke inference")')
    (home/'current-chat.py').symlink_to(old)
    with sqlite3.connect(home/'pilot-chat.sqlite') as c:
        c.executescript("create table notes(id integer primary key,note,active);insert into notes(note,active) values('retained',1)")
    gh=tmp/'gh'
    gh.write_text("""#!/bin/sh
echo '[{"sourcePort":8765,"visibility":"private"}]'
""")
    gh.chmod(0o700)
    # Use the actual prior supervisor checked by pilot_switch, not the newer
    # unrelated working-tree copy. Never relax the digest for the rehearsal.
    script=tmp/'pilot-start.sh'
    script.write_bytes(git_file(BASE,'pilot-start.sh'))
    assert s.digest(script) in s.GUARDS
    env=dict(PATH=str(tmp)+':'+os.environ['PATH'],HOME=str(tmp),CODESPACE_NAME=q.SPACE,
        GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN='app.github.dev',OPENCODE_GO_API_KEY='fixture-only',LANG='C.UTF-8')
    ref=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    files={name:git_file(ref,name).decode() for name in s.FILES}
    assert all(Path(n).read_text()==files[n] for n in s.FILES)
    files['SHA256SUMS']=''.join(s.digest(Path(n))+'  '+n+'\n' for n in s.FILES)
    packet={'files':files,'pin':hashlib.sha256(files['SHA256SUMS'].encode()).hexdigest()}
    chat,request=str(uuid.uuid4()),str(uuid.uuid4())
    with patch.dict(os.environ,env,clear=True),patch.object(q,'permitted',return_value=True),patch.object(q,'status',return_value={'github':{'gb_month':1}}):
        import socket
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(('127.0.0.1',8765))
        expected=examples or {'סיכום.csv':'פרויקט,תוצאה\nאופק,648\n'.encode('utf-8-sig'),'input-demo.txt':b'sample'}
        folder=home/'pilot-work'/chat
        folder.mkdir(parents=True)
        for name,data in expected.items():
            assert Path(name).name==name and name not in ('','.','..')
            (folder/name).write_bytes(data)
        s.start(home,script,old)
        try:
            with closing(sqlite3.connect(home/'pilot-chat.sqlite')) as db,db:
                db.executemany('insert into jobs(id,chat,prompt,reply,state) values(?,?,?,?,?)',[
                    (1,chat,'2+2','2+2 = 4','done'),(2,chat,'demo',None,'paused')])
                db.execute('insert into pilot_requests values(?,1)',(request,))
                first=next(iter(expected))
                db.execute('insert into pilot_outputs values(1,?,?,?)',(Path(first).suffix[1:],first,s.digest(folder/first)))
            downloads(chat,expected)
            print('Isolated profile, simulated port and quota. Starting revision',BASE[:7],flush=True)
            for ack in ('wrong','entry '+ref):
                with tempfile.TemporaryFile('w+t') as f,patch.object(sys,'stdin',f):
                    f.write(ack+'\n');f.seek(0)
                    try:s.activate(home,ref,packet)
                    except RuntimeError as exc:
                        if str(exc)!='external entry' or ack!='wrong':raise
                        assert s.ready(old)
                        verify_snapshot(home/'pilot-chat.sqlite')
                        continue
                    assert ack.startswith('entry ') and s.ready(home/'releases'/ref/'pilot_chat.py')
            assert old.is_file() and len(list((home/'backups').glob('*.sqlite')))==3
            for backup in (home/'backups').glob('*.sqlite'):verify_snapshot(backup)
            receipt(chat,request)
            current=home/'releases'/ref/'pilot_chat.py'
            identity=s.processes(home)
            s.stop_verified(home,identity)
            assert not s.ready(current)
            assert s.start(home,script,current)[:2]!=identity[:2]
            receipt(chat,request)
            downloads(chat,expected)
            verify_snapshot(home/'pilot-chat.sqlite')
            print('Isolated supervisor, rejected acknowledgement, rollback, accepted switch, three restored backups and receipt after explicit restart passed',ref)
        finally:
            s.stop_verified(home,s.processes(home))
        backup=next((home/'backups').glob('*.sqlite'))
        folder.rename(home/'old-files-unavailable')
        (home/'pilot-chat.sqlite').rename(home/'old-data-unavailable')
        restore_server(tmp,backup,script,packet,ref,chat,request,expected)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:exercise(Path(d))
