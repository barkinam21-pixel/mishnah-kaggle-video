"""Deterministic regression for the real deployment's profile mismatch."""
import errno, os, socket, unittest
from unittest.mock import patch, MagicMock
import hermes_local_gate as g

def catalog(n):
    return {"data":[{"id":g.MODEL,"meta":{"n_ctx":n}}]}

class Profiles(unittest.TestCase):
    def test_legacy_strict(self):
        with self.assertRaises(ValueError):g.check_catalog(catalog(8192))
        self.assertEqual(g.check_catalog(catalog(65536)),65536)
    def test_explicit_profile(self):
        self.assertEqual(g.check_catalog(catalog(8192),8192),8192)
        for n in (4096,65536,"8192",None):
            with self.assertRaises(ValueError):g.check_catalog(catalog(n),8192)
    @patch.object(g.os,"getuid",return_value=1000)
    @patch.object(g.socket,"if_nameindex",return_value=[(1,"lo")])
    def test_namespace(self,*_):
        self.assertEqual(g.config_candidate(catalog(8192),8192)["model"]["context_length"],8192)
    @patch.object(g.os,"getuid",return_value=1000)
    @patch.object(g.socket,"if_nameindex",return_value=[(1,"lo"),(2,"eth0")])
    def test_guard(self,*_):
        with patch.dict(os.environ,{"PILOT_LOOPBACK_GUARD_REQUIRED":"1","LD_PRELOAD":"/fixture/guard.so"},clear=True):
            with self.assertRaises(RuntimeError):g.require_network_gate()
            conn=MagicMock()
            conn.__enter__.return_value.connect.side_effect=PermissionError(errno.EPERM,"blocked")
            with patch.object(g.socket,"socket",return_value=conn),patch.object(g.socket,"getaddrinfo",side_effect=socket.gaierror(socket.EAI_FAIL,"blocked")):
                self.assertEqual(g.config_candidate(catalog(8192),8192,True)["model"]["context_length"],8192)
            conn.__enter__.return_value.connect.side_effect=TimeoutError("timeout")
            with patch.object(g.socket,"socket",return_value=conn):
                with self.assertRaises(RuntimeError):g.require_network_gate(True)
    @patch.object(g.os,"getuid",return_value=0)
    def test_root_rejected(self,*_):
        with self.assertRaises(RuntimeError):g.require_network_gate(True)

if __name__=="__main__":unittest.main()
