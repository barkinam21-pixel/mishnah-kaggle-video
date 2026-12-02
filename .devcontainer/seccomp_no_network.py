#!/usr/bin/env python3
"""Exec a command after installing a seccomp filter that denies networking."""

import ctypes
import ctypes.util
import errno
import os
import sys

SCMP_ACT_ALLOW = 0x7FFF0000


def scmp_act_errno(value):
    return 0x00050000 | (value & 0xFFFF)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: seccomp_no_network.py COMMAND [ARG...]")
    path = ctypes.util.find_library("seccomp")
    if not path:
        raise RuntimeError("libseccomp is unavailable")
    lib = ctypes.CDLL(path, use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]

    ctx = lib.seccomp_init(SCMP_ACT_ALLOW)
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    try:
        for name in (b"socket", b"connect", b"sendto", b"sendmsg", b"sendmmsg"):
            syscall = lib.seccomp_syscall_resolve_name(name)
            if syscall >= 0 and lib.seccomp_rule_add(
                ctx, scmp_act_errno(errno.EPERM), syscall, 0
            ) != 0:
                raise RuntimeError(f"failed to block {name.decode()}")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("seccomp_load failed")
    finally:
        lib.seccomp_release(ctx)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
