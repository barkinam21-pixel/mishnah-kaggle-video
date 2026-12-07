"""Bounded Python coding protocol and fail-closed Linux sandbox launcher."""
import json
import os
import pathlib
import re
import subprocess
import sys
import sysconfig
import tempfile

SANDBOX = "/usr/bin/bwrap"
MAX_FILE = 32_768
MAX_FILES = 8
MAX_REPLY = 6000
CODING_TOKENS = 1024
STANDARD_TOKENS = 512


def coding_generation(phase, data):
    return data.get("kind") == "coding" and phase in ("implement", "repair")

WASI_ROOT = "PILOT_CODING_WASI_ROOT"
WASI_HOST = pathlib.Path(__file__).with_name("coding_wasi_host.py").resolve()
WASI_FILE_BUDGET = 65_536
RUNNER = pathlib.Path(__file__).with_name("coding_sandbox_runner.py").resolve()
SYNTAX = pathlib.Path(__file__).with_name("coding_syntax.py").resolve()


def file_name(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 96 or not all(
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part) for part in name.split("/")
    ):
        raise ValueError("Invalid workspace path")
    return name


def check_files(files):
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError("Workspace file count")
    for name, content in files.items():
        file_name(name)
        if any(str(parent) in files for parent in pathlib.PurePosixPath(name).parents):
            raise ValueError("Conflicting workspace paths")
        if not isinstance(content, str) or len(content.encode()) > MAX_FILE:
            raise ValueError("Workspace file size")
    return files


def candidate(raw, originals):
    if not isinstance(raw, str) or len(raw) > MAX_REPLY:
        raise ValueError("Coding response bound")
    def unique_keys(items):
        result = {}
        for name, value in items:
            if name in result and result[name] != value:
                raise ValueError("Conflicting JSON field: " + name[:96])
            result[name] = value
        return result
    change = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(change, dict) or set(change) != {"edits", "steps", "outputs"}:
        raise ValueError("Expected edits, steps and outputs")
    edits, steps, outputs = (change[key] for key in ("edits", "steps", "outputs"))
    if isinstance(edits, list):
        # Accept older candidates stored in queue history for replay.
        mapping = {}
        for edit in edits:
            if not isinstance(edit, dict) or set(edit) != {"path", "content"}:
                raise ValueError("Invalid edit")
            name = file_name(edit["path"])
            if name in mapping:
                raise ValueError("Duplicate edit")
            mapping[name] = edit["content"]
        edits = mapping
    if not isinstance(edits, dict) or len(edits) > MAX_FILES:
        raise ValueError("Edit count")
    files = {**originals, **edits}
    check_files(files)
    if not isinstance(steps, list) or len(steps) > 2:
        raise ValueError("Expected at most two Python script steps")
    if any(not file_name(name).endswith(".py") or name not in files for name in steps):
        raise ValueError("Step must name an existing Python script")
    if not isinstance(outputs, list) or not 1 <= len(outputs) <= MAX_FILES:
        raise ValueError("Artifact count")
    exports = sorted({file_name(name) for name in outputs} | edits.keys())
    check_files(dict.fromkeys(exports, ""))
    return files, steps, exports


def sandbox_command():
    python = pathlib.Path("/usr/bin/python3").resolve(strict=True)
    stdlib = "/usr/lib/" + python.name
    libraries = "/usr/lib/" + sysconfig.get_config_var("MULTIARCH")
    return [
        SANDBOX, "--unshare-user", "--disable-userns", "--unshare-pid", "--unshare-net",
        "--unshare-ipc", "--unshare-uts", "--cap-drop", "ALL", "--new-session",
        "--die-with-parent", "--clearenv", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "HOME", "/work", "--setenv", "TMPDIR", "/work",
        "--ro-bind", str(python), "/usr/bin/python3",
        "--ro-bind", stdlib, stdlib, "--ro-bind", libraries, libraries,
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--ro-bind-try", "/usr/lib64", "/usr/lib64",
        "--ro-bind", "/dev/null", "/dev/null",
        "--size", str(8 * 1024 * 1024), "--tmpfs", "/work",
        "--remount-ro", "/", "--chdir", "/work",
        "--", "/usr/bin/python3", "-I", "-S", "-B", "-c", SYNTAX.read_text() + "\n" + RUNNER.read_text(),
    ]


def execute(files, steps, outputs, timeout):
    check_files(files)
    check_files(dict.fromkeys(outputs, ""))
    if len(steps)>2 or any(not file_name(name).endswith(".py") or name not in files for name in steps):
        raise ValueError("Invalid sandbox step")
    if timeout <= 0:
        raise RuntimeError("Worker budget exhausted")
    if WASI_ROOT in os.environ:
        return execute_wasi(files, steps, outputs, timeout, os.environ[WASI_ROOT])
    try:
        result = subprocess.run(
            sandbox_command(), env={}, cwd="/", close_fds=True,
            input=json.dumps({"files": files, "steps": steps, "outputs": outputs}).encode(),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=min(timeout, 20),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Sandbox time limit exceeded") from exc
    except OSError as exc:
        raise RuntimeError("Bubblewrap isolation unavailable") from exc
    if result.returncode:
        detail = result.stderr[:500].decode(errors="replace").strip()
        raise RuntimeError("Sandbox isolation or runner failed: " + detail)
    payload = json.loads(result.stdout)
    if set(payload) == {"error"}:
        raise ValueError(payload["error"])
    if set(payload) != {"files"} or set(payload["files"]) != set(outputs):
        raise RuntimeError("Unexpected sandbox response")
    return check_files(payload["files"])


def execute_wasi(files, steps, outputs, timeout, root):
    archives = pathlib.Path(root)
    if not archives.is_absolute() or not archives.is_dir():
        raise RuntimeError("WASI archive directory required")
    if sum(len(value.encode()) for value in files.values()) > WASI_FILE_BUDGET:
        raise ValueError("Workspace aggregate byte limit")
    with tempfile.TemporaryDirectory(prefix="pilot-wasi-host-") as scratch:
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(WASI_HOST), str(archives), scratch, str(os.getpid())],
                input=json.dumps({"files": files, "steps": steps, "outputs": outputs}).encode(),
                capture_output=True, env={"LANG": "C.UTF-8"}, cwd="/", close_fds=True,
                timeout=min(timeout, 20),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("WASI wall-clock limit exceeded") from exc
    if proc.returncode:
        tail = proc.stderr[-360:].decode(errors="replace").strip()
        detail = "".join(c for c in tail if c.isprintable() or c == "\n")
        raise RuntimeError("WASI host failed: " + detail)
    if len(proc.stdout) > 512 * 1024:
        raise RuntimeError("WASI result too large")
    result = json.loads(proc.stdout)
    if isinstance(result, dict) and set(result) == {"error"}:
        diagnostic = str(result["error"])[:500]
        raise ValueError("".join(c for c in diagnostic if c.isprintable() or c == "\n"))
    if not isinstance(result, dict) or set(result) != {"files"}:
        raise RuntimeError("Invalid WASI protocol")
    files = check_files(result["files"])
    if set(files) != set(outputs) or sum(len(value.encode()) for value in files.values()) > WASI_FILE_BUDGET:
        raise RuntimeError("Unexpected WASI artifacts")
    return files


def preflight_wasi():
    code = """import os, sys
from pathlib import Path
assert sys.platform == 'wasi' and not os.environ
assert Path('/usr/local/lib/python3.14/os.py').is_file()
for operation in (lambda: os.open('/etc/passwd', os.O_RDONLY),
                  lambda: os.open('/usr/local/lib/pilot-probe', os.O_CREAT | os.O_WRONLY)):
    try:
        fd = operation()
    except OSError:
        pass
    else:
        os.close(fd)
        raise AssertionError('unexpected host filesystem access')
Path('ready').write_text('ok')
"""
    if execute({"probe.py": code}, ["probe.py"], ["ready"], 20) != {"ready": "ok"}:
        raise RuntimeError("WASI preflight failed")


def preflight():
    if WASI_ROOT in os.environ:
        return preflight_wasi()
    code = """import errno, os, socket
from pathlib import Path
assert all(not Path(p).exists() for p in ('/proc', '/etc', '/home', '/workspace', '/runner-secret'))
assert 'GITHUB_TOKEN' not in os.environ and 'LD_PRELOAD' not in os.environ
for operation in (lambda: socket.socket(), os.fork, lambda: Path('/escape').touch()):
    try:
        operation()
    except OSError as exc:
        assert exc.errno in (errno.EPERM, errno.EROFS)
    else:
        raise AssertionError('operation escaped isolation')
Path('ready').write_text('ok')
"""
    if execute({"probe.py": code}, ["probe.py"], ["ready"], 10) != {"ready": "ok"}:
        raise RuntimeError("Sandbox preflight failed")
