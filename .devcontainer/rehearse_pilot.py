"""Offline destructive rehearsal only inside a newly allocated HOME. No inference."""
from pathlib import Path
import hashlib, os, sqlite3, subprocess, sys, tempfile, uuid, time, signal
from unittest.mock import patch
import pilot_switch as s
import pilot_quota as q

def exercise(tmp):
    home=tmp/'.agent-cloud-pilot-v11'/'hermes-go-profile'
    old=home/'releases/bd59044/pilot_chat.py'
    old.parent.mkdir(parents=True)
    for name in ('pilot_chat.py','coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py','pilot_video.py'):
        (old.parent/name).write_bytes(subprocess.check_output(['git','show','bd590444d297c294827a486b8ef3293f3bded912:.devcontainer/'+name]))
    assert s.digest(old)==s.OLD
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
    script=Path('pilot-start.sh').resolve()
    env=dict(PATH=str(tmp)+':'+os.environ['PATH'],HOME=str(tmp),CODESPACE_NAME=q.SPACE,
        GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN='app.github.dev',OPENCODE_GO_API_KEY='fixture-only',LANG='C.UTF-8')
    files={name:Path(name).read_text() for name in s.FILES}
    files['SHA256SUMS']=''.join(s.digest(Path(n))+'  '+n+'\n' for n in s.FILES)
    packet={'files':files,'pin':hashlib.sha256(files['SHA256SUMS'].encode()).hexdigest()}
    ref='a'*40
    with patch.dict(os.environ,env,clear=True),patch.object(q,'permitted',return_value=True):
        import socket
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(('127.0.0.1',8765))
        s.start(home,script,old)
        try:
            for ack in ('wrong','entry '+ref):
                with tempfile.TemporaryFile('w+t') as f,patch.object(sys,'stdin',f):
                    f.write(ack+'\n');f.seek(0)
                    try:s.activate(home,ref,packet)
                    except RuntimeError as exc:
                        if str(exc)!='external entry' or ack!='wrong':raise
                        assert s.ready(old)
                        continue
                    assert ack.startswith('entry ') and s.ready(home/'releases'/ref/'pilot_chat.py')
            assert old.is_file() and len(list((home/'backups').glob('*.sqlite')))==3
            print('Isolated real supervisor, negative acknowledgement, rollback, second switch and preservation passed')
        finally:
            s.stop_verified(home,s.processes(home))
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:exercise(Path(d))
