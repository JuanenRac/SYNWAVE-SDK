# =============================================================================
# SYNWAVE - tests/test_screens.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# The calls for level meters, multiplex status, reception, calibration and pairing against their OpenAPI file, without a
# network: the transport is replaced by a double that records the request.
import io
import json
import os
import unittest
from unittest import mock

from synwave_sdk import client as client_module
from synwave_sdk.client import SynwaveClient
from test_contract import parse_openapi, template_regex

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACT = os.path.join(HERE, "..", "tools", "contracts", "screens.openapi.yaml")
STREAM = (b'retry: 2000\nevent: hello\ndata: {"rate_hz":30}\n\n'
          b'event: levels\ndata: {"seq":1,"meters":[]}\n\nevent: levels\ndata: {"seq":2,"meters":[]}\n\nevent: levels\ndata: {"se')


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ScreensTest(unittest.TestCase):
    def setUp(self):
        with open(CONTRACT, encoding="utf-8") as handle:
            self.operations = parse_openapi(handle.read())
        self.requests = []

    def transport(self, request, timeout=None):
        url = request.full_url.partition("://")[2]
        path, _, query = url[url.index("/"):].partition("?")
        body = json.loads(request.data) if request.data else None
        self.requests.append((request.get_method(), path, query, body))
        return Answer(STREAM if path == "/api/levels/stream" else b'{"data":{"seq":7}}')

    def test_each_call_reaches_its_route_of_the_contract(self):
        sdk = SynwaveClient("http://127.0.0.1:8470", token="t")
        calls = (
            ("getLevels", lambda: sdk.levels(["station"], ["station:3"])),
            ("streamLevels", lambda: list(sdk.follow_levels(30, ["mpx"]))),
            ("getMuxStatus", sdk.mux_status),
            ("getBroadcast", sdk.broadcast),
            ("getReception", sdk.reception),
            ("switchReception", lambda: sdk.switch_reception("send", True, 4660)),
            ("getCalibration", sdk.calibration),
            ("calibrate", lambda: sdk.calibrate("select", profile=None)),
            ("getPairingSettings", sdk.pairing_settings),
            ("setPairing", lambda: sdk.set_pairing(discovery=False)),
            ("makePairingCode", lambda: sdk.pairing_code("https://synwave.local:8471")),
            ("readPairing", lambda: sdk.read_pairing("a/b")),
        )
        reached = set()
        with mock.patch.object(client_module, "urlopen", self.transport):
            for operation, call in calls:
                call()
                method, path, query, _ = self.requests[-1]
                exact = [op for (route, verb), op in self.operations.items() if verb == method and route == path]
                found = exact or [op for (route, verb), op in self.operations.items()
                                  if verb == method and template_regex(route).match(path)]
                self.assertEqual([op["operationId"] for op in found], [operation], path)
                names = {part.split("=")[0] for part in query.split("&") if part}
                self.assertLessEqual(names, set(found[0]["query"]), operation)
                reached.add(operation)
        self.assertEqual(reached, {op["operationId"] for op in self.operations.values()})
        bodies = [body for method, _, _, body in self.requests if method == "POST"]
        self.assertEqual(bodies, [{"name": "send", "value": True, "sid": 4660}, {"action": "select", "profile": None},
                                  {"discovery": False}, {"origin": "https://synwave.local:8471"}])
        self.assertEqual(self.requests[1][2], "kinds=mpx&rate=30")

    def test_the_stream_gives_only_whole_level_events(self):
        sdk = SynwaveClient("http://127.0.0.1:8470", token="t")
        with mock.patch.object(client_module, "urlopen", self.transport):
            self.assertEqual([frame["seq"] for frame in sdk.follow_levels()], [1, 2])


if __name__ == "__main__":
    unittest.main()
