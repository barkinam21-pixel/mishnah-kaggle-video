"""Test trusted bootstrap wiring without model calls or native sandbox startup."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


def invoke(bootstrap, request):
    source = (ROOT / 'coding_syntax.py').read_text() + '\n' + (ROOT / bootstrap).read_text()
    with tempfile.TemporaryDirectory() as directory:
        run = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', source],
                             input=json.dumps(request), text=True, capture_output=True,
                             cwd=directory, timeout=5, check=True)
        return json.loads(run.stdout), sorted(p.name for p in Path(directory).iterdir())


class BootstrapTests(unittest.TestCase):
    def test_guest_rejects_unused_invalid_helper_before_entry(self):
        result, files = invoke('coding_wasi_guest.py', {
            'files': {'main.py': 'raise AssertionError("entry executed")', 'parser.py': 'def bad(:\n'},
            'step': 'main.py'})
        self.assertIn('SyntaxError: parser.py:1:', result['error'])
        self.assertNotIn('entry executed', result['error'])
        self.assertEqual(files, [])

    def test_guest_compile_only_rejects_invalid_export(self):
        result, _ = invoke('coding_wasi_guest.py', {'files': {'parser.py': 'def bad(:\n'}, 'step': None})
        self.assertIn('SyntaxError: parser.py:1:', result['error'])

    def test_guest_compile_only_returns_unchanged_valid_files(self):
        source = {'parser.py': 'raise AssertionError("not executed")', 'input.txt': 'synthetic'}
        result, files = invoke('coding_wasi_guest.py', {'files': source, 'step': None})
        self.assertEqual(result, {'files': source})
        self.assertEqual(files, [])

    def test_bubblewrap_bootstrap_rejects_before_writing_or_running(self):
        result, files = invoke('coding_sandbox_runner.py', {
            'files': {'main.py': 'raise AssertionError("entry executed")', 'parser.py': 'def bad(:\n'},
            'steps': ['main.py'], 'outputs': ['parser.py']})
        self.assertIn('SyntaxError: parser.py:1:', result['error'])
        self.assertEqual(files, [])

    def test_bubblewrap_bootstrap_compile_only(self):
        source = 'raise AssertionError("not executed")'
        result, files = invoke('coding_sandbox_runner.py', {
            'files': {'parser.py': source}, 'steps': [], 'outputs': ['parser.py']})
        self.assertEqual(result, {'files': {'parser.py': source}})
        self.assertEqual(files, ['parser.py'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
