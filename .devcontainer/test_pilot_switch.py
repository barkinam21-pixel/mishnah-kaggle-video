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
