# =============================================================================
# SYNWAVE - tests/test_equipment_services.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Continuity, the recorder and the black box, without a network.
import io
import json
import unittest
from unittest import mock

from synwave_sdk import client as client_module
from synwave_sdk.client import SynwaveClient


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class EquipmentServicesTest(unittest.TestCase):
    def test_each_call_reaches_its_route(self):
        seen = []

        def transport(request, timeout=None):
            url = request.full_url.partition("://")[2]
            seen.append((request.get_method(), url[url.index("/"):], json.loads(request.data) if request.data else None))
            return Answer(b'{"data":{}}')

        sdk = SynwaveClient("http://127.0.0.1:8470", token="t")
        with mock.patch.object(client_module, "urlopen", transport):
            sdk.continuity()
            sdk.recorder()
            sdk.recordings(1, 2, "eti")
            sdk.recorder_marks()
            sdk.mark_recording("start")
            sdk.export_recording("morning", stream="audio", confirm=True)
            sdk.blackbox()
            sdk.keep_capture("bb-1-x", False)
        self.assertEqual(seen, [
            ("GET", "/api/continuity", None),
            ("GET", "/api/recorder", None),
            ("GET", "/api/recorder/list?from_ms=1&to_ms=2&stream=eti", None),
            ("GET", "/api/recorder/marks", None),
            ("POST", "/api/recorder/mark", {"text": "start"}),
            ("POST", "/api/recorder/export", {"name": "morning", "confirm": True, "stream": "audio"}),
            ("GET", "/api/blackbox", None),
            ("POST", "/api/blackbox/bb-1-x/keep", {"keep": False}),
        ])


if __name__ == "__main__":
    unittest.main()
