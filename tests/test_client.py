# =============================================================================
# SYNWAVE - tests/test_client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from synwave_sdk.client import SynwaveClient


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        data = json.dumps({"path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *arguments):
        pass


class ClientTest(unittest.TestCase):
    def test_asks_the_two_endpoints(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = SynwaveClient(f"http://127.0.0.1:{server.server_address[1]}/")
            self.assertEqual(client.health(), {"path": "/api/health"})
            self.assertEqual(client.info(), {"path": "/api/info"})
        finally:
            server.shutdown()
            server.server_close()

    def test_refuses_other_schemes(self):
        with self.assertRaises(ValueError):
            SynwaveClient("file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
