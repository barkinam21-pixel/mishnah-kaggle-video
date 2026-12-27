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
