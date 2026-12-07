"""Trusted bootstrap invoked inside Bubblewrap, before any generated script."""
import ctypes
import errno
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import tempfile

if 'syntax_diagnostic' not in globals():
    from coding_syntax import syntax_diagnostic

MAX_FILE = 32_768
PYTHON = "/usr/bin/python3"

# Prevent network sockets across all address families, subprocess/thread escape
# from per-process limits, and access to the supervisor in the PID namespace.
DENIED = (
    "socket", "socketpair", "clone", "clone3", "fork", "vfork", "unshare", "setns",
    "io_uring_setup", "io_uring_enter", "io_uring_register", "bpf",
    "keyctl", "add_key", "request_key", "ptrace", "process_vm_readv",
    "process_vm_writev", "pidfd_open", "pidfd_getfd", "pidfd_send_signal",
    "kill", "tkill", "tgkill", "rt_sigqueueinfo", "rt_tgsigqueueinfo", "prlimit64",
)


def restrict_script():
    for limit, size in (
        (resource.RLIMIT_AS, 256 * 1024 * 1024), (resource.RLIMIT_CPU, 3),
        (resource.RLIMIT_FSIZE, 64 * 1024), (resource.RLIMIT_NOFILE, 32),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (size, size))
    seccomp = ctypes.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    seccomp.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
    seccomp.seccomp_release.argtypes = [ctypes.c_void_p]
    context = seccomp.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("seccomp initialization failed")
    try:
        for name in DENIED:
            number = seccomp.seccomp_syscall_resolve_name(name.encode())
            if number == -1 or seccomp.seccomp_rule_add(context, 0x00050000 | errno.EPERM, number, 0):
                raise RuntimeError("seccomp rule failed: " + name)
        if seccomp.seccomp_load(context):
            raise RuntimeError("seccomp load failed")
    finally:
        seccomp.seccomp_release(context)


def run_step(name):
    with tempfile.TemporaryFile(dir="/work") as log:
        try:
            result = subprocess.run(
                [PYTHON, "-E", "-S", "-B", "./" + name], stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, preexec_fn=restrict_script,
                close_fds=True, timeout=6,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"{name}: timed out") from exc
        if result.returncode:
            log.seek(max(0, log.tell() - 400))
            detail = log.read(400).decode(errors="replace")
            raise ValueError(f"{name}: exit {result.returncode}: {detail}")


def read_artifact(name):
    path = Path(name)
    try:
        if any(not stat.S_ISDIR(parent.lstat().st_mode) for parent in path.parents):
            raise ValueError("Non-directory artifact parent: " + name)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
            raise ValueError("Invalid artifact: " + name)
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError("Missing or unreadable artifact: " + name) from exc


def main():
    request = json.load(sys.stdin)
    diagnostic = syntax_diagnostic(request["files"])
    if diagnostic is not None:
        raise ValueError(diagnostic)
    for name, content in request["files"].items():
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())
    for step in request["steps"]:
        run_step(step)
    return {"files": {name: read_artifact(name) for name in request["outputs"]}}


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)[:500]}))
