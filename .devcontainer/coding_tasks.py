"""Bounded Python coding protocol and fail-closed Linux sandbox launcher."""
import json
import os
import pathlib
import re
import subprocess
import sysconfig

SANDBOX = "/usr/bin/bwrap"
MAX_FILE = 32_768
MAX_FILES = 8
MAX_REPLY = 3000
RUNNER = pathlib.Path(__file__).with_name("coding_sandbox_runner.py").resolve()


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
    change = json.loads(raw)
    if not isinstance(change, dict) or set(change) != {"edits", "steps", "outputs"}:
        raise ValueError("Expected edits, steps and outputs")
    edits, steps, outputs = (change[key] for key in ("edits", "steps", "outputs"))
    if not isinstance(edits, list) or len(edits) > MAX_FILES:
        raise ValueError("Edit count")
    files = dict(originals)
    edited = set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"path", "content"}:
            raise ValueError("Invalid edit")
        name = file_name(edit["path"])
        if name in edited:
            raise ValueError("Duplicate edit")
        edited.add(name)
        files[name] = edit["content"]
    check_files(files)
    if not isinstance(steps, list) or len(steps) > 2:
        raise ValueError("Expected at most two Python script steps")
    if any(not file_name(name).endswith(".py") or name not in files for name in steps):
        raise ValueError("Step must name an existing Python script")
    if not isinstance(outputs, list) or not 1 <= len(outputs) <= MAX_FILES:
        raise ValueError("Artifact count")
    exports = sorted({file_name(name) for name in outputs} | edited)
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
        "--ro-bind", str(RUNNER), "/runner.py",
        "--size", str(8 * 1024 * 1024), "--tmpfs", "/work",
        "--remount-ro", "/", "--chdir", "/work",
        "--", "/usr/bin/python3", "-I", "-S", "-B", "/runner.py",
    ]


def execute(files, steps, outputs, timeout):
    check_files(files)
    check_files(dict.fromkeys(outputs, ""))
    if any(not file_name(name).endswith(".py") or name not in files for name in steps):
        raise ValueError("Invalid sandbox step")
    if timeout <= 0:
        raise RuntimeError("Worker budget exhausted")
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


def preflight():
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
