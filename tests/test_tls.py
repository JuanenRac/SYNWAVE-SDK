# =============================================================================
# SYNWAVE - tests/test_tls.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The TLS context of the WebSocket client, checked without a network."""
from __future__ import annotations

import ssl
import unittest
from unittest import mock

from synwave_sdk import _websocket
from synwave_sdk._websocket import WebSocket, tls_context


class TlsContextTest(unittest.TestCase):
    def test_the_lowest_version_is_tls_12(self):
        context = tls_context()
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_certificates_and_host_name_are_checked(self):
        context = tls_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_a_wss_connection_uses_that_context(self):
        used = []
        context = mock.Mock()
        context.wrap_socket.side_effect = lambda raw, server_hostname: used.append(server_hostname) or raise_stop()

        def raise_stop():
            raise RuntimeError("stop")

        with mock.patch.object(_websocket.socket, "create_connection", return_value=mock.Mock()), \
                mock.patch.object(_websocket, "tls_context", return_value=context):
            with self.assertRaises(RuntimeError):
                WebSocket("wss://example.invalid/ws")
        self.assertEqual(used, ["example.invalid"])


if __name__ == "__main__":
    unittest.main()
