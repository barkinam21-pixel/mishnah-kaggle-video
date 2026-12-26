"""Test launcher for Linux containers without an orphan-reaping init."""
import ctypes
import os
import sys

if __name__=='__main__':
    if sys.platform.startswith('linux'):
        # PR_SET_CHILD_SUBREAPER. Only adopt descendants of this test process.
        if ctypes.CDLL(None).prctl(36,1,0,0,0):
            raise RuntimeError('subreaper unavailable')
    child=os.fork()
    if not child:
        os.execvp(sys.argv[1],sys.argv[1:])
    while True:
        pid,status=os.wait()
        if pid==child:
            sys.exit(os.waitstatus_to_exitcode(status))
