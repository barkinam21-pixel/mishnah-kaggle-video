import fcntl,json,os,pathlib,sqlite3,tempfile,unittest
from contextlib import closing
from coder7b_snapshot import snapshot,sha

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        base=pathlib.Path(self.tmp.name)
        self.queue=base/'queue';self.queue.mkdir()
        self.backups=base/'backups'
        self.db=sqlite3.connect(self.queue/'flexible.sqlite3')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE memory(key TEXT,value TEXT)')
        self.db.execute("INSERT INTO memory VALUES('scope','saved')")
        self.db.commit()
        (self.queue/'file-runs').mkdir()
        (self.queue/'file-runs'/'artifact.txt').write_text('synthetic evidence')
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def test_wal_snapshot_and_artifact_hashes(self):
        dest=snapshot(self.queue,self.backups)
        with closing(sqlite3.connect(dest/'flexible.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT * FROM memory').fetchall(),[('scope','saved')])
        manifest=json.loads((dest/'snapshot-manifest.json').read_text())
        self.assertEqual(manifest['file-runs/artifact.txt'],sha(dest/'file-runs/artifact.txt'))
        self.assertEqual(manifest['flexible.sqlite3'],sha(dest/'flexible.sqlite3'))
        self.assertEqual((dest/'file-runs/artifact.txt').read_text(),'synthetic evidence')
        self.assertEqual(dest.stat().st_mode&0o077,0)
    def test_worker_contention(self):
        with (self.queue/'worker.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):snapshot(self.queue,self.backups)
        self.assertFalse(any(self.backups.iterdir()))
    def test_symlink_refused(self):
        (self.queue/'escape').symlink_to('/etc/passwd')
        with self.assertRaises(RuntimeError):snapshot(self.queue,self.backups)
        self.assertFalse(any(self.backups.iterdir()))
    def test_backup_is_non_destructive(self):
        first=snapshot(self.queue,self.backups)
        self.db.execute("UPDATE memory SET value='new'");self.db.commit()
        second=snapshot(self.queue,self.backups)
        self.assertNotEqual(first,second)
        with closing(sqlite3.connect(first/'flexible.sqlite3')) as db:self.assertEqual(db.execute('SELECT value FROM memory').fetchone(),('saved',))
        with closing(sqlite3.connect(second/'flexible.sqlite3')) as db:self.assertEqual(db.execute('SELECT value FROM memory').fetchone(),('new',))
        self.assertEqual(self.db.execute('SELECT value FROM memory').fetchone(),('new',))
    def test_nested_destination_refused(self):
        with self.assertRaises(ValueError):snapshot(self.queue,self.queue/'backups')

if __name__=='__main__':unittest.main(verbosity=2)
