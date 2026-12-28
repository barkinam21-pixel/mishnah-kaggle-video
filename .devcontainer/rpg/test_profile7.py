"""Only game storage follows an upgrade. Never replace a live profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from player import instance_lock, seed_profile, profile_key


class Migration(unittest.TestCase):
    def test_copy_game_storage_once_while_idle(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            game = base / 'game'
            game.mkdir()
            v6, v7 = base / 'v6', base / 'v7'
            suffix = Path('profiles') / profile_key(game) / 'Default'
            store = suffix / 'Local Storage' / 'leveldb'
            (v6 / store).mkdir(parents=True)
            (v6 / store / 'file').write_text('saved')
            (v6 / suffix / 'Cookies').write_text('private')
            with instance_lock(v6):
                with self.assertRaises(BlockingIOError):
                    seed_profile(v7, game)
            self.assertFalse((v7 / suffix).exists())
            seed_profile(v7, game)
            self.assertFalse((v7 / suffix / 'Cookies').exists())
            self.assertEqual((v7 / store / 'file').read_text(), 'saved')
            (v7 / store / 'file').write_text('advanced')
            seed_profile(v7, game)
            self.assertEqual((v7 / store / 'file').read_text(), 'advanced')
            self.assertEqual((v6 / store / 'file').read_text(), 'saved')

    def test_v8_prefers_latest_profile_and_never_merges_slots(self):
        from player import last_game
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            v6, v7, v8 = [base / name for name in ('v6','v7','v8')]
            game = base / 'משחק נוסף'
            (game/'data').mkdir(parents=True)
            (game/'js').mkdir()
            for filename in ('data/System.json','index.html','js/rpg_core.js'):
                (game/filename).touch()
            db=Path('profiles') / profile_key(game) / 'Default/Local Storage/leveldb'
            for home in (v6,v7):
                (home/db).mkdir(parents=True)
                (home/db/home.name).write_text('slot')
            (v7/'last-game.txt').write_text(str(game),encoding='utf8')
            self.assertEqual(last_game(v8),game)
            with instance_lock(v7):
                with self.assertRaises(BlockingIOError):
                    seed_profile(v8,game)
            seed_profile(v8,game)
            self.assertEqual([p.name for p in (v8/db).iterdir()],['v7'])
            (v8/db/'v7').write_text('new')
            seed_profile(v8,game)
            self.assertEqual((v7/db/'v7').read_text(),'slot')
            self.assertEqual((v8/db/'v7').read_text(),'new')

    def test_mz_copies_only_hermes_databases_and_blobs_atomically(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            game=base/'game'
            game.mkdir()
            rel=Path('profiles')/profile_key(game)/'Default'
            old=base/'v7'/rel
            new=base/'v8'/rel
            db=Path('IndexedDB/https_hermes-rpg.invalid_0.indexeddb.leveldb')
            blob=Path('IndexedDB/https_hermes-rpg.invalid_0.indexeddb.blob/1/00')
            for part in [Path('Local Storage/leveldb'),db,blob,Path('IndexedDB/other.indexeddb.leveldb')]:
                (old/part).mkdir(parents=True)
                (old/part/'data').write_bytes(b'MZ')
                (old/part/'LOCK').touch()
            seed_profile(base/'v8',game)
            for part in [db,blob]:
                self.assertEqual((new/part/'data').read_bytes(),b'MZ')
                self.assertFalse((new/part/'LOCK').exists())
            self.assertFalse((new/'IndexedDB/other.indexeddb.leveldb').exists())
