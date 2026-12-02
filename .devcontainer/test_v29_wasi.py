"""Exercise the actual Wasmtime backend using the pinned WASI CPython."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import coding_tasks

PROGRAM = """import csv
from pathlib import Path
p = Path('input.txt')
numbers = set()
for row in csv.reader(p.read_text().splitlines()):
    for token in row:
        try:
            numbers.add(int(token))
        except ValueError:
            pass
p.write_text(','.join(map(str, sorted(numbers))))
Path('note.txt').write_text(str(len(numbers)))
"""


def run(code, outputs=None, files=None, steps=None, timeout=20):
    return coding_tasks.execute({"main.py": code, **(files or {})}, steps or ["main.py"],
                                outputs or ["result"], timeout)


class ProtocolTests(unittest.TestCase):
    def test_path_mapping_accepts_identical_repeats_and_refuses_conflicts(self):
        first = '{"edits":{"main.py":"print(1)","main.py":"print(1)"},"steps":["main.py"],"outputs":["main.py"]}'
        files, steps, artifacts = coding_tasks.candidate(first, {"input.txt": "fixture"})
        self.assertEqual(files["main.py"], "print(1)")
        self.assertEqual(steps, ["main.py"])
        self.assertEqual(artifacts, ["main.py"])
        conflicting = '{"edits":{"main.py":"print(1)","main.py":"print(2)"},"steps":[],"outputs":["main.py"]}'
        with self.assertRaisesRegex(ValueError, "Conflicting JSON field"):
            coding_tasks.candidate(conflicting, {"input.txt": "fixture"})


class WasiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get(coding_tasks.WASI_ROOT):
            raise RuntimeError("Set PILOT_CODING_WASI_ROOT to the pinned archives directory")

    def test_unseen_inputs_and_cross_step_workspace(self):
        for text, expected in (('7,"-1",oops\n7,-8', "-8,-1,7"), ("11,0,-9\n0,?", "-9,0,11")):
            result = run(PROGRAM, ["input.txt", "note.txt"],
                         {"input.txt": text,
                          "check.py": "from pathlib import Path\nassert Path('note.txt').read_text() == '3'"},
                         ["main.py", "check.py"])
            self.assertEqual(result, {"input.txt": expected, "note.txt": "3"})

    def test_workspace_local_import_and_created_script(self):
        result = run("""from pathlib import Path
Path('created.py').write_text("from helper import squares\\nopen('result','w').write(str(squares([2,3,4])))")
""", files={"helper.py": "def squares(values): return sum(v*v for v in values)",
             "test.py": "from pathlib import Path; exec(Path('created.py').read_text())"},
                     steps=["main.py", "test.py"])
        self.assertEqual(result, {"result": "29"})

    def test_real_host_canary_and_read_only_standard_library(self):
        with tempfile.TemporaryDirectory() as directory:
            canary = Path(directory) / "host-canary"
            canary.write_text("independent sentinel")
            with patch.dict(os.environ, {"V29_HOST_SECRET": "not a guest value"}):
                result = run(f"""import os, sys
from pathlib import Path
assert sys.platform == 'wasi'
assert not os.environ and 'V29_HOST_SECRET' not in os.environ
stdlib = '/usr/local/lib/python3.14/os.py'
assert Path(stdlib).read_text()
def blocked(operation):
    try:
        operation()
    except (OSError, ImportError, AttributeError, NotImplementedError):
        return
    raise AssertionError('operation unexpectedly succeeded')
def net():
    import socket
    socket.socket()
def spawn():
    import subprocess
    subprocess.run(['/bin/true'], check=True)
for check in (lambda: os.open({str(canary)!r}, os.O_RDONLY),
              lambda: os.open({str(canary)!r}, os.O_WRONLY),
              lambda: os.open(stdlib, os.O_WRONLY),
              lambda: os.open('/usr/local/lib/../../../etc/passwd', os.O_RDONLY),
              lambda: os.symlink({str(canary)!r}, '/usr/local/lib/link'),
              lambda: os.symlink({str(canary)!r}, '/work/link'),
              lambda: Path('../outside').write_text('x'), net, spawn):
    blocked(check)
Path('result').write_text('blocked')
""")
            self.assertEqual(result, {"result": "blocked"})
            self.assertEqual(canary.read_text(), "independent sentinel")

    def test_workspace_quota_and_memory(self):
        result = run("""from pathlib import Path
def limited(operation, message):
    try:
        operation()
    except OSError as error:
        assert message in str(error)
        return
    raise AssertionError('quota missing')
limited(lambda: Path('large').write_bytes(b'x' * 32769), 'file byte')
Path('a').write_bytes(b'x' * 32000)
Path('b').write_bytes(b'x' * 32000)
limited(lambda: Path('aggregate').write_bytes(b'x' * 3000), 'aggregate byte')
Path('result').write_text('')
for index in range(2):
    Path('extra' + str(index)).write_text('')
limited(lambda: Path('ninth').write_text(''), 'file count')
try:
    bytearray(120 * 1024 * 1024)
except MemoryError:
    Path('result').write_text('memory capped')
else:
    raise AssertionError('memory quota missing')
""")
        self.assertEqual(result, {"result": "memory capped"})

    def test_limits_and_failed_step_return_no_artifacts(self):
        for code, error in (("while True: pass", "fuel"),
                            ("print('x' * 9000)", "output limit"),
                            ("raise NameError('unknown test symbol')", "unknown test symbol")):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, error):
                run("open('result','w').write('partial')\n" + code)
        with self.assertRaisesRegex(ValueError, "wall-clock"):
            run("while True: pass", timeout=0.01)

    def test_raw_stdout_cannot_bypass_host_file_limit(self):
        source = "import os\nfor i in range(100): os.write(1, b'x' * 8192)"
        with self.assertRaisesRegex(ValueError, "output limit"):
            run(source)

    def test_checksum_failure_does_not_fall_back(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "wasmtime-51.0.0-py3-none-manylinux1_x86_64.whl").write_text("bad")
            with patch.dict(os.environ, {coding_tasks.WASI_ROOT: directory}):
                with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                    run("raise AssertionError('must not execute')")


if __name__ == "__main__":
    unittest.main()
