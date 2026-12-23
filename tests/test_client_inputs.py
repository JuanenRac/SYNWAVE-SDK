# =============================================================================
# SYNWAVE - tests/test_client_inputs.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""What the calls of programs, streams and input modules send, against the local stand-in."""
import unittest

from test_client_routes import REQUESTS, Base


class InputsTest(Base):
    def test_the_readings_ask_their_route(self):
        c = self.client
        for call, path in ((c.programs, "programs"), (c.streams, "streams"), (c.input_modules, "input-modules"),
                           (lambda: c.program("a/b"), "programs/a%2Fb"),
                           (lambda: c.emergency_file("fm1"), "programs/fm1/emergency-file")):
            call()
            self.assertEqual(REQUESTS[-1][:2], ("GET", "/api/v1/" + path))

    def test_the_changes_send_their_parameters(self):
        c = self.client
        for call, path, action, target, parameters in (
            (lambda: c.set_programs(1, []), "programs", "programs.replace", "programs", {"base_revision": 1, "programs": []}),
            (lambda: c.set_streams(2, []), "streams", "streams.replace", "streams", {"base_revision": 2, "streams": []}),
            (lambda: c.select_program_source("fm1", "backup"), "programs/fm1/source", "programs.source", "fm1", {"source": "backup"}),
            (lambda: c.set_emergency_file("fm1", None), "programs/fm1/emergency-file", "programs.emergency", "fm1", {"file": None}),
            (lambda: c.authorize_input_module("m", "f"), "input-modules/m/authorize", "modules.authorize", "m", {"fingerprint": "f"}),
            (lambda: c.revoke_input_module("m"), "input-modules/m/revoke", "modules.revoke", "m", None),
        ):
            call()
            method, sent, body = self.sent()
            self.assertEqual((method, sent, body["action"], body["target"], body.get("parameters")),
                             ("POST", "/api/v1/" + path, action, target, parameters))


if __name__ == "__main__":
    unittest.main()
