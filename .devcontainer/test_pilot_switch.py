import hashlib, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pilot_switch as s

class Switch(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.old=self.home/'old.py'
        self.new=self.home/'new.py'
        for p in (self.old,self.new):p.write_text('source')
        (self.home/'current-chat.py').symlink_to(self.old)
        self.db=self.home/'pilot-chat.sqlite'
        with sqlite3.connect(self.db) as c:
            c.executescript("create table jobs(state,reply); insert into jobs values('paused','unchanged'); create table notes(note); insert into notes values('private')")
    def test_busy_and_wrong_link(self):
        with sqlite3.connect(self.db) as c:c.execute("insert into jobs values('running','')")
        with self.assertRaises(RuntimeError):s.swap(self.home,self.old,self.new,lambda:None)
        with self.assertRaises(RuntimeError):s.swap(self.home,self.new,self.old,lambda:None)
        self.assertEqual((self.home/'current-chat.py').resolve(),self.old)
    def test_snapshot(self):
        backup=s.swap(self.home,self.old,self.new,lambda:None)
        with sqlite3.connect(backup) as c:self.assertEqual(c.execute('select * from notes').fetchall(),[('private',)])
        self.assertEqual((self.home/'current-chat.py').resolve(),self.new)
        with sqlite3.connect(self.db) as c:c.execute("insert into notes values('new')")
        s.swap(self.home,self.new,self.old,lambda:None)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('select count(*) from notes').fetchone(),(2,))
    def test_stage(self):
        data={name:'pass\n' for name in s.FILES}
        data['SHA256SUMS']=''.join(hashlib.sha256(b'pass\n').hexdigest()+'  '+n+'\n' for n in s.FILES)
        ref='d'*40
        pin=hashlib.sha256(data['SHA256SUMS'].encode()).hexdigest()
        with self.assertRaises(RuntimeError):s.stage(self.home,ref,dict(data,**{'pilot_chat.py':'invalid'}),pin)
        path=s.stage(self.home,ref,data,pin)
        self.assertEqual(s.stage(self.home,ref,data,pin),path)
        self.assertEqual(path.read_text(),'pass\n')
        with self.assertRaises(RuntimeError):s.stage(self.home,'../bad',data,pin)

class RecoveryFiles(unittest.TestCase):
    def setUp(self):
        import uuid
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.old=self.home/'prior'/'pilot_chat.py'
        self.new=self.home/'next'/'pilot_chat.py'
        for f in [self.old,self.new]:
            f.parent.mkdir()
            f.write_text('source')
        (self.home/'current-chat.py').symlink_to(self.old)
        self.chat=str(uuid.uuid4())
        self.folder=self.home/'pilot-work'/self.chat
        self.folder.mkdir(parents=True)
        self.file=self.folder/'דוח.xlsx'
        self.file.write_bytes(b'example\x00\x01')
        self.db=self.home/'pilot-chat.sqlite'
        with sqlite3.connect(self.db) as c:
            c.executescript("""create table jobs(id integer primary key,chat,state,reply);
                create table pilot_requests(request,job);
                create table pilot_outputs(origin,format,name,digest);
                insert into pilot_requests values('receipt',1);""")
            c.execute("insert into jobs values(1,?,'done','saved')",(self.chat,))
            c.execute('insert into pilot_outputs values(1,?,?,?)',('xlsx',self.file.name,s.digest(self.file)))
        self.stops=0

    def stop(self):self.stops+=1

    def snapshot(self):
        return s.swap(self.home,self.old,self.new,self.stop)

    def test_restore_without_source(self):
        snap=self.snapshot()
        original=self.file.read_bytes()
        self.file.write_bytes(b'updated after snapshot')
        self.db.unlink()
        dest=self.home/'recovery'
        s.restore_snapshot(snap,dest)
        self.assertEqual((dest/'pilot-work'/self.chat/self.file.name).read_bytes(),original)
        self.assertEqual((dest/'pilot-work'/self.chat/self.file.name).stat().st_mode&0o077,0)
        with sqlite3.connect(dest/'pilot-chat.sqlite') as c:
            self.assertEqual(c.execute('select request from pilot_requests').fetchone(),('receipt',))
        with self.assertRaises((RuntimeError,FileExistsError)):s.restore_snapshot(snap,dest)
        self.assertEqual(self.stops,1)

    def test_missing_or_changed_committed_file_blocks_stop(self):
        self.file.unlink()
        for data in [None,b'other']:
            if data:self.file.write_bytes(data)
            with self.assertRaises(RuntimeError):self.snapshot()
            self.assertEqual(self.stops,0)
            self.assertEqual((self.home/'current-chat.py').resolve(),self.old)

    def test_no_links_or_partial_backup(self):
        external=self.home/'unrelated'
        external.write_bytes(b'not chat data')
        link=self.folder/'link'
        for sym in [True,False]:
            if sym:link.symlink_to(external)
            else:link.hardlink_to(external)
            with self.assertRaises(RuntimeError):self.snapshot()
            link.unlink()
        self.assertEqual(self.stops,0)

    def test_corruption_and_mismatched_pair(self):
        snap=self.snapshot()
        saved=snap.with_suffix('.files')/self.chat/self.file.name
        original=saved.read_bytes()
        saved.write_bytes(b'corrupt')
        dest=self.home/'failed'
        with self.assertRaises(RuntimeError):s.restore_snapshot(snap,dest)
        self.assertFalse(dest.exists())
        saved.write_bytes(original)
        with sqlite3.connect(snap) as c:c.execute('delete from pilot_requests')
        with self.assertRaises(RuntimeError):s.restore_snapshot(snap,dest)
        self.assertFalse(dest.exists())

    def test_preserved_includes_receipt_and_file(self):
        snap=self.snapshot()
        s.preserved(self.home,snap)
        with sqlite3.connect(self.db) as c:c.execute('delete from pilot_requests')
        with self.assertRaises(RuntimeError):s.preserved(self.home,snap)
        with sqlite3.connect(self.db) as c:c.execute("insert into pilot_requests values('receipt',1)")
        self.file.write_bytes(b'tampered')
        with self.assertRaises(RuntimeError):s.preserved(self.home,snap)

    def test_drift_before_stop(self):
        restore=s.restore_snapshot
        def changed(*args):
            restore(*args)
            (self.folder/'later.txt').write_text('arrived during rehearsal')
        with patch.object(s,'restore_snapshot',changed),self.assertRaises(RuntimeError):
            self.snapshot()
        self.assertEqual(self.stops,0)

    def test_capacity(self):
        for value in (None,{},dict(gb_month=0.000001)):
            with self.assertRaises(RuntimeError):
                s.swap(self.home,self.old,self.new,self.stop,allowance=lambda:value)
        self.assertEqual(self.stops,0)

    def test_unknown_queue_state_is_not_idle(self):
        with sqlite3.connect(self.db) as c:c.execute("update jobs set state='stopping'")
        with self.assertRaises(RuntimeError):self.snapshot()
        self.assertEqual(self.stops,0)

    def test_wal_recovery_includes_uncheckpointed_receipt(self):
        from contextlib import closing
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('pragma journal_mode=WAL').fetchone()[0],'wal')
            c.execute("update pilot_requests set request='committed-in-wal'")
            c.commit()
            snap=self.snapshot()
        dest=self.home/'separate'
        s.restore_snapshot(snap,dest)
        with closing(sqlite3.connect(dest/'pilot-chat.sqlite')) as c:
            self.assertEqual(c.execute('select request from pilot_requests').fetchone(),('committed-in-wal',))

class PortEvidence(unittest.TestCase):
    def test_consistent_probes(self):
        import pilot_chat as chat,pilot_launch as launch
        private=b'{"sourcePort":8765,"visibility":"private"}'
        good=b'['+private+b']'
        invalid=[
            b'[{"sourcePort":8765,"visibility":"public","visibility":"private"}]',
            b'[{"sourcePort":8765.0,"visibility":"private"}]',
            b'['+private+b',{"sourcePort":"8765","visibility":"public"}]',
            b'['+private+b',{"sourcePort":0,"visibility":"private"}]',
            b'['+private+b','+private+b']',
            b'[{"sourcePort":8765,"visibility":"org"}]']
        with patch.dict(s.os.environ,CODESPACE_NAME=s.quota.SPACE),patch.object(launch.time,'sleep'):
            for check in [chat.private,s.private,launch.wait_private]:
                with patch.object(s.subprocess,'check_output',return_value=good):check()
                for raw in invalid:
                    with self.subTest(probe=check.__module__,response=raw),patch.object(s.subprocess,'check_output',return_value=raw):
                        with self.assertRaises((RuntimeError,ValueError)):check()

class ConcurrentImport(unittest.TestCase):
    def test_submission_cannot_write_during_backup(self):
        import pilot_chat as app
        import threading
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'DB',Path(tmp)/'state.sqlite'),patch.object(app,'port_ok',threading.Event()):
            app.port_ok.set()
            saved=[]
            with sqlite3.connect(app.DB) as db:
                db.execute('begin immediate')
                with self.assertRaises(sqlite3.OperationalError):
                    app.store_upload(saved.append,'blocked')
                self.assertFalse(saved)
            app.store_upload(saved.append,'allowed')
            self.assertEqual(saved,['allowed'])
            app.port_ok.clear()
            with self.assertRaises(RuntimeError):app.store_upload(saved.append,'offline')
            self.assertEqual(saved,['allowed'])
