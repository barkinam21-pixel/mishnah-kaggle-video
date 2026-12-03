"""Opt-in checks against the existing pinned WASI installation, without inference."""
import os
import unittest
import coding_tasks


@unittest.skipUnless(os.environ.get(coding_tasks.WASI_ROOT), 'requires existing pinned WASI archives')
class NativeSyntaxTests(unittest.TestCase):
    def test_export_without_steps_rejects_invalid_source(self):
        with self.assertRaisesRegex(ValueError, 'SyntaxError: parser.py:1:'):
            coding_tasks.execute({'parser.py': 'def bad(:\n'}, [], ['parser.py'], 20)

    def test_unused_helper_rejected_before_main(self):
        files = {'main.py': 'raise AssertionError("entry executed")', 'parser.py': 'def bad(:\n'}
        with self.assertRaisesRegex(ValueError, 'SyntaxError: parser.py:1:'):
            coding_tasks.execute(files, ['main.py'], ['main.py', 'parser.py'], 20)

    def test_export_without_steps_preserves_valid_source(self):
        files = {'parser.py': 'raise AssertionError("must not execute")'}
        self.assertEqual(coding_tasks.execute(files, [], ['parser.py'], 20), files)


if __name__ == '__main__':
    unittest.main(verbosity=2)
