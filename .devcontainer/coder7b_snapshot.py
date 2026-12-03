"""Private, quiescent queue snapshot; never automatically restore stale state."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import uuid
from contextlib import closing

DB = 'flexible.sqlite3'
EXCLUDE = {DB, DB+'-wal', DB+'-shm', DB+'-journal', 'worker.lock'}

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def snapshot(root, backups):
    root, backups = Path(root), Path(backups)
    if not root.is_absolute() or not backups.is_absolute() or root.is_symlink() or backups.is_symlink():
        raise ValueError('Absolute private paths required')
    root, backups = root.resolve(), backups.resolve()
    if backups.is_relative_to(root) or root.is_relative_to(backups):
        raise ValueError('Separate backup directory required')
    if not (root/DB).is_file() or (root/DB).is_symlink():
        raise RuntimeError('Existing queue database required')
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    if stat.S_IMODE(backups.stat().st_mode)&0o077:
        raise RuntimeError('Backup directory must be private')
    fd=os.open(root/'worker.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        dest=backups/('queue-'+uuid.uuid4().hex)
        with tempfile.TemporaryDirectory(prefix='.staging-',dir=backups) as scratch:
            stage=Path(scratch)/'snapshot';stage.mkdir(mode=0o700)
            for src in root.rglob('*'):
                rel=src.relative_to(root)
                mode=src.lstat().st_mode
                if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                    raise RuntimeError('Unexpected nonregular queue entry')
                if len(rel.parts)==1 and rel.name in EXCLUDE:
                    continue
                dst=stage/rel
                if src.is_dir():dst.mkdir(mode=0o700,parents=True,exist_ok=True)
                else:
                    dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                    shutil.copyfile(src,dst);dst.chmod(0o600)
            with closing(sqlite3.connect((root/DB).as_uri()+'?mode=ro',uri=True,timeout=5)) as source, closing(sqlite3.connect(stage/DB)) as target:
                source.backup(target,pages=128)
                if target.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                    raise RuntimeError('Backup integrity check failed')
            (stage/DB).chmod(0o600)
            manifest={str(x.relative_to(stage)):sha(x) for x in stage.rglob('*') if x.is_file()}
            if not manifest or DB not in manifest:raise RuntimeError('Missing backup database')
            (stage/'snapshot-manifest.json').write_text(json.dumps(manifest,sort_keys=True))
            (stage/'snapshot-manifest.json').chmod(0o600)
            os.rename(stage,dest)
        return dest
