# =============================================================================
# SYNWAVE - tests/test_stations.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The station calls and the refusal of a level above the licensed limit, against a real SYNWAVE-SERVER.

The station service of the server is replaced by a double on this computer that records what reaches it. SYNWAVE_SERVER_DIR
names a built server; without it the tests against it are skipped with a message that says so.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError

from synwave_sdk.client import STATION_SWITCHES, ApiError, SynwaveClient, channel_modes

SERVER_DIR = os.environ.get("SYNWAVE_SERVER_DIR", "")
SKIP = "SYNWAVE_SERVER_DIR is not set; the tests against a real server are skipped"
PICTURE = b"\x89PNG\r\n\x1a\n" + bytes(16)
AUDIO = bytes(range(256)) * 4


class Stations(BaseHTTPRequestHandler):
    """Stands in for the station service: answers as it does and keeps what it was asked."""

    asked: list = []

    def log_message(self, *args):
        pass

    def _answer(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.asked.append((self.command, self.path, body))
        status, kind = 200, "application/json"
        data = b'{"sbr_available": true, "channel_modes": {"dab+": ["stereo", "mono"], "dab": ["stereo"]}}'
        if self.path.endswith("/logo") and self.command == "GET":
            data, kind = PICTURE, "image/png"
        elif self.path.startswith("/listen/"):
            data, kind = AUDIO, "application/octet-stream"
        elif self.path == "/stations" and b'"refuse"' in body:
            status, data = 400, b'{"field": "name", "code": "length", "message": "too long", "params": {"max": 16}}'
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = _answer


class HelperTest(unittest.TestCase):
    def test_channel_modes_are_only_those_the_service_says(self):
        view = {"report": {"channel_modes": {"dab+": ["mono", "surround", "stereo"]}}}
        self.assertEqual(channel_modes(view, "dab+"), ["mono", "stereo"])
        for silent in (view, {"report": None}, {"report": {}}, None):
            self.assertEqual(channel_modes(silent, "dab"), [])

    def test_the_limit_is_read_only_from_its_own_refusal(self):
        refusal = ApiError(409, "INVALID_STATE", details={"reason": "above_licensed_limit", "licensed_limit_db": -10,
                                                          "errors": [{"setting": "fm.1.level_db"}]})
        self.assertEqual(refusal.licensed_limit_db, -10)
        self.assertEqual(refusal.setting_errors[0]["setting"], "fm.1.level_db")
        other = ApiError(409, "INVALID_STATE", details={"licensed_limit_db": -10})
        self.assertIsNone(other.licensed_limit_db)
        self.assertEqual(other.setting_errors, [])


@unittest.skipUnless(SERVER_DIR, SKIP)
class StationServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_dir = Path(SERVER_DIR).resolve()
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        work = Path(folder.name)
        double = ThreadingHTTPServer(("127.0.0.1", 0), Stations)
        threading.Thread(target=double.serve_forever, daemon=True).start()
        cls.addClassCleanup(double.server_close)
        cls.addClassCleanup(double.shutdown)
        key = work / "stations.token"
        key.write_text(os.urandom(24).hex(), encoding="ascii")
        cls.tokens = {role: secrets.token_urlsafe(32) for role in ("administrator", "engineer", "viewer")}
        security = work / "security.json"
        security.write_text(json.dumps({"tokens": [
            {"actor": role, "role": role, "token_sha256": hashlib.sha256(token.encode()).hexdigest()}
            for role, token in cls.tokens.items()]}), encoding="utf-8")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = {name: value for name, value in os.environ.items() if not name.startswith("SYNWAVE_")}
        env.update(SYNWAVE_PORT=str(port), SYNWAVE_DATA_DIR=str(work / "data"), SYNWAVE_SECURITY_FILE=str(security),
                   SYNWAVE_STATIONS_URL=f"http://127.0.0.1:{double.server_address[1]}", SYNWAVE_STATIONS_TOKEN_FILE=str(key))
        process = subprocess.Popen([shutil.which("node"), "dist/server.mjs"], cwd=cls.server_dir, env=env,
                                   stdout=subprocess.DEVNULL)
        cls.addClassCleanup(process.wait, 10)
        cls.addClassCleanup(process.terminate)
        cls.url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 20
        while True:
            try:
                SynwaveClient(cls.url).health()
                return
            except (URLError, OSError):
                if time.monotonic() > deadline or process.poll() is not None:
                    raise AssertionError("the server did not start") from None
                time.sleep(0.1)

    def client(self, role="engineer"):
        return SynwaveClient(self.url, token=self.tokens[role])

    def reached(self, call, method, path, body=None):
        Stations.asked.clear()
        call()
        asked = [item for item in Stations.asked if item[1] != "/status" or path == "/status"]
        self.assertEqual([(item[0], item[1]) for item in asked], [(method, path)])
        if body is not None:
            self.assertEqual(json.loads(asked[0][2]), body)

    def test_reading_and_every_order_reach_the_station_service(self):
        sdk = self.client()
        view = sdk.stations()
        self.assertTrue(view["enabled"])
        self.assertEqual(set(view["switches"]), set(STATION_SWITCHES))
        self.assertEqual(channel_modes(view, "dab+"), ["stereo", "mono"])
        station = {"name": "a", "channel_mode": "mono", "sbr": False}
        self.reached(sdk.station_levels, "GET", "/levels")
        self.reached(lambda: sdk.add_station(station), "POST", "/stations", station)
        self.reached(lambda: sdk.change_station(3, {"name": "b"}), "PUT", "/stations/3", {"name": "b"})
        self.reached(lambda: sdk.remove_station(3), "DELETE", "/stations/3")
        self.reached(lambda: sdk.monitor_station(None), "POST", "/monitor", {"station": None})
        self.reached(lambda: sdk.set_ensemble({"label": "x"}), "PUT", "/ensemble", {"label": "x"})
        self.reached(lambda: sdk.set_station_output(False), "POST", "/output", {"running": False})
        self.reached(lambda: sdk.order_stations([2, 1]), "POST", "/order", {"ids": [2, 1]})
        self.reached(lambda: sdk.station_setup("duplicate", "a", to="b", overwrite=True), "POST", "/setups",
                     {"action": "duplicate", "name": "a", "to": "b", "overwrite": True})
        self.reached(lambda: sdk.preview_station(url="http://example.invalid/x"), "POST", "/preview",
                     {"url": "http://example.invalid/x"})
        self.reached(sdk.preview_station, "POST", "/preview", {})
        self.reached(lambda: sdk.upload_station_logo(3, PICTURE), "PUT", "/stations/3/logo")
        self.reached(lambda: sdk.remove_station_logo(3), "DELETE", "/stations/3/logo")
        self.assertEqual(sdk.station_logo(3), PICTURE)
        with sdk.listen_station(3) as audio:
            self.assertEqual(audio.read(), AUDIO)

    def test_refusals_of_the_station_orders(self):
        sdk = self.client()
        with self.assertRaises(ApiError) as caught:
            sdk.add_station({"name": "refuse"})
        self.assertEqual((caught.exception.reason, caught.exception.details["field"]), ("station_not_accepted", "name"))
        with self.assertRaises(ApiError) as caught:
            sdk.add_station({"name": "a", "channel_mode": "surround"})
        self.assertEqual(caught.exception.details["field"], "channel_mode")
        viewer = self.client("viewer")
        for call in (lambda: viewer.set_station_output(True), lambda: viewer.set_station_switches({"edit": False})):
            with self.assertRaises(ApiError) as caught:
                call()
            self.assertEqual(caught.exception.code, "PERMISSION_DENIED")

    def test_a_function_switched_off_is_refused_and_stopping_never_is(self):
        sdk = self.client()
        self.addCleanup(sdk.set_station_switches, {"output": True, "listen": True})
        self.assertFalse(sdk.set_station_switches({"output": False, "listen": False})["switches"]["output"])
        for name, call in (("output", lambda: sdk.set_station_output(True)), ("listen", lambda: sdk.listen_station(1))):
            with self.assertRaises(ApiError) as caught:
                call()
            self.assertEqual((caught.exception.reason, caught.exception.details["feature"]), ("feature_off", name))
        self.reached(lambda: sdk.set_station_output(False), "POST", "/output")

    def test_a_level_above_the_licensed_limit_is_refused_with_the_limit(self):
        admin, engineer = self.client("administrator"), self.client()
        admin.set_power_limit(admin.power_timetable()["revision"], -10)
        self.addCleanup(lambda: admin.set_power_limit(admin.power_timetable()["revision"], None))
        before = engineer.settings()["values"]["fm.1.level_db"]
        with self.assertRaises(ApiError) as caught:
            engineer.write_settings({"fm.1.level_db": -3}, confirm=True)
        refusal = caught.exception
        self.assertEqual((refusal.code, refusal.reason, refusal.licensed_limit_db), ("INVALID_STATE", "above_licensed_limit", -10))
        self.assertEqual([item["setting"] for item in refusal.setting_errors], ["fm.1.level_db"])
        self.assertEqual(engineer.settings()["values"]["fm.1.level_db"], before)

    def test_the_client_has_a_call_for_every_station_route(self):
        source = (self.server_dir / "src" / "stationRoutes.ts").read_text(encoding="utf-8")
        routes = {("GET", path) for path in re.findall(r'router\.get\("([^"]+)"', source)}
        routes |= {("POST", path) for path in re.findall(r'\border\("([^"]+)"', source)}
        self.assertGreaterEqual(len(routes), 15)
        sent = set()
        sdk = self.client()

        def record(method, path, *args, **kwargs):
            sent.add((method, path.removeprefix("/api/stations") or "/"))
            return {"data": {}}

        def opened(path, timeout):
            sent.add(("GET", path.removeprefix("/api/stations")))
            raise ApiError(404, "NOT_FOUND")

        sdk._request, sdk._open = record, opened
        sdk.stations()
        sdk.station_levels()
        sdk.set_station_switches({})
        sdk.add_station({})
        sdk.change_station(1, {})
        sdk.remove_station(1)
        sdk.monitor_station(1)
        sdk.set_ensemble({})
        sdk.set_station_output(False)
        sdk.order_stations([])
        sdk.set_stations_network({})
        sdk.set_stations_leveller("synwave")
        sdk.set_stations_files({})
        sdk.station_setup("new")
        sdk.preview_station()
        sdk.upload_station_logo(1, b"")
        sdk.remove_station_logo(1)
        for call in (sdk.station_logo, sdk.listen_station):
            with self.assertRaises(ApiError):
                call(1)
        missing = {(method, path) for method, path in routes if (method, path.replace(":id", "1")) not in sent}
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
