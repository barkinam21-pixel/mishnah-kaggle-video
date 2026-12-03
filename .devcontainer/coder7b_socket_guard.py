"""Experimental rootless kernel socket-denial guard; not production isolation."""
import ctypes as C
import errno, os, pathlib, socket, stat, sys

ALLOW=0x7fff0000
DENY=0x00050000|errno.EPERM
NE=1
class Comparison(C.Structure):
    _fields_=[('arg',C.c_uint),('op',C.c_int),('a',C.c_uint64),('b',C.c_uint64)]

def restrict(role):
    if role not in ('worker','server') or os.getuid()==0:
        raise RuntimeError('Explicit nonroot role required')
    if len(list(pathlib.Path('/proc/self/task').iterdir()))!=1:
        raise RuntimeError('Must apply before any threads')
    for fd in range(3):
        if stat.S_ISSOCK(os.fstat(fd).st_mode):
            raise RuntimeError('Inherited network descriptor refused')
    # These roles use only stdin/stdout/stderr pipes at launch.
    for entry in os.listdir('/proc/self/fd'):
        fd=int(entry)
        if fd>2:
            try:os.close(fd)
            except OSError as exc:
                if exc.errno!=errno.EBADF:raise
    lib=C.CDLL('libseccomp.so.2',use_errno=True)
    lib.seccomp_init.argtypes=[C.c_uint32];lib.seccomp_init.restype=C.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[C.c_char_p];lib.seccomp_syscall_resolve_name.restype=C.c_int
    lib.seccomp_rule_add_array.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint,C.POINTER(Comparison)]
    lib.seccomp_rule_add_array.restype=C.c_int
    lib.seccomp_load.argtypes=[C.c_void_p];lib.seccomp_load.restype=C.c_int
    lib.seccomp_release.argtypes=[C.c_void_p]
    libc=C.CDLL(None,use_errno=True)
    libc.prctl.argtypes=[C.c_int,C.c_ulong,C.c_ulong,C.c_ulong,C.c_ulong];libc.prctl.restype=C.c_int
    if libc.prctl(38,1,0,0,0)!=0:raise OSError(C.get_errno(),'no_new_privs')
    ctx=lib.seccomp_init(ALLOW)
    if not ctx:raise RuntimeError('seccomp_init')
    def deny(name,comparison=None):
        nr=lib.seccomp_syscall_resolve_name(name.encode())
        if nr<0:raise RuntimeError('Unknown required syscall '+name)
        result=lib.seccomp_rule_add_array(ctx,DENY,nr,0 if comparison is None else 1,
                                          None if comparison is None else C.byref(comparison))
        if result!=0:raise OSError(-result,'seccomp rule '+name)
    try:
        # No process in either role can connect to any address, including Unix sockets.
        # Model server may create/listen on a private pathname Unix socket only.
        if role=='worker':deny('socket')
        else:deny('socket',Comparison(0,NE,socket.AF_UNIX,0))
        deny('socketpair',Comparison(0,NE,socket.AF_UNIX,0))
        for name in ('connect','sendmsg','sendmmsg','recvmsg','recvmmsg',
                     'io_uring_setup','io_uring_enter','io_uring_register','pidfd_getfd',
                     'ptrace','process_vm_writev','bpf'):
            deny(name)
        # send()/write() on accepted stream sockets work; explicit datagram destinations do not.
        deny('sendto',Comparison(4,NE,0,0))
        if lib.seccomp_load(ctx)!=0:raise RuntimeError('Cannot install kernel socket filter')
    finally:lib.seccomp_release(ctx)
    status=pathlib.Path('/proc/self/status').read_text()
    if 'NoNewPrivs:\t1' not in status or 'Seccomp:\t2' not in status:
        raise RuntimeError('Kernel filter not active')

if __name__=='__main__':
    if len(sys.argv)<4:raise SystemExit('role and command required')
    role=sys.argv[1];argv=sys.argv[2:]
    restrict(role)
    os.execv(argv[0],argv)
