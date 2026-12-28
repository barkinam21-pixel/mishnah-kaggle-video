"""One accepted loopback connection for the fixed, offline demo only."""
import os
from contextlib import nullcontext
from pathlib import Path
import socket
import sys
from types import SimpleNamespace


def accepted():
    try:
        conn = socket.socket(fileno=0)
        addr, port = conn.getsockname()
        peer = conn.getpeername()
        if (conn.family == socket.AF_INET and conn.type == socket.SOCK_STREAM
                and addr == peer[0] == '127.0.0.1' and port >= 1024):
            return conn, peer, f'{addr}:{port}'
    except (OSError, TypeError, ValueError):
        pass
    raise SystemExit('Expected an accepted loopback TCP connection')


def main():
    os.umask(0o077)
    conn, peer, host = accepted()
    with conn:
        root = Path.cwd()
        if (root != Path.home() or root.name != 'demo' or root.stat().st_uid != os.getuid()
                or root.stat().st_mode & 0o077):
            raise SystemExit('Private demo directory required')
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from demand_pilot import Handler
        class DemoHandler(Handler):
            def handle_request(self):
                # Fixed markers only. The browser may attach after initial navigation.
                if self.command == 'POST':
                    print('Demo submit attempt', file=sys.stderr)
                elif self.path == '/':
                    print('Demo document request', file=sys.stderr)
                super().handle_request()

            do_GET = do_POST = handle_request

        # The inherited connection handles one request. The demo's transaction
        # lock serializes job effects across processes, including simultaneous opens.
        server = SimpleNamespace(root=root, allowed=host, origin='http://'+host,
                                 workers=nullcontext())
        try:
            DemoHandler(conn, peer, server)
        except (BrokenPipeError, ConnectionResetError):
            pass  # A closing browser can drop an in-flight read.


if __name__ == '__main__':
    main()
