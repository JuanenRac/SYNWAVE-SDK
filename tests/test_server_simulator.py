# =============================================================================
# SYNWAVE - tests/test_server_simulator.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Simulator faults and /metrics of the Python client against a real SYNWAVE-SERVER.

SYNWAVE_SERVER_DIR names a built server; without it these tests are skipped with a message that says so. Every password
and token is made for the run.
"""
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import URLError

from synwave_sdk.client import ApiError, SynwaveClient

SERVER_DIR = os.environ.get("SYNWAVE_SERVER_DIR", "")
SKIP = "SYNWAVE_SERVER_DIR is not set; the tests against a real server are skipped"


def start(case, extra: dict) -> tuple[str, str]:
    """A server of its own with `extra` in its environment; returns its address and the token of the administrator."""
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    token = secrets.token_urlsafe(32)
    security = Path(folder.name) / "security.json"
    security.write_text(json.dumps({"tokens": [{"actor": "root", "role": "administrator",
                                                "token_sha256": hashlib.sha256(token.encode()).hexdigest()}]}),
                        encoding="utf-8")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {key: value for key, value in os.environ.items() if not key.startswith("SYNWAVE_")}
    env.update(SYNWAVE_PORT=str(port), SYNWAVE_DATA_DIR=str(Path(folder.name) / "data"),
               SYNWAVE_SECURITY_FILE=str(security), SYNWAVE_SAMPLE_PERIOD_MS="100", **extra)
    process = subprocess.Popen([shutil.which("node"), "dist/server.mjs"], cwd=Path(SERVER_DIR).resolve(), env=env,
                               stdout=subprocess.DEVNULL)

    def stop():
        process.terminate()
        process.wait(timeout=10)

    case.addCleanup(stop)
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20
    while True:
        try:
            SynwaveClient(url).health()
            return url, token
        except (URLError, OSError):
            if time.monotonic() > deadline or process.poll() is not None:
                raise AssertionError("the server did not start") from None
            time.sleep(0.1)


@unittest.skipUnless(SERVER_DIR, SKIP)
class SimulatorTest(unittest.TestCase):
    def person(self, url, admin_token, role):
        password = secrets.token_urlsafe(16)
        SynwaveClient(url, token=admin_token).create_user(role, role, password)
        client = SynwaveClient(url)
        client.login(role, password)
        return client

    def test_faults_are_switched_and_the_metrics_read_with_their_own_token(self):
        metrics_token = secrets.token_urlsafe(32)
        url, admin_token = start(self, {
            "SYNWAVE_SIMULATOR_CONTROL": "1",
            "SYNWAVE_METRICS_TOKEN_SHA256": hashlib.sha256(metrics_token.encode()).hexdigest(),
        })
        engineer = self.person(url, admin_token, "engineer")
        self.assertIn("fan_failure", engineer.set_simulator_fault("fan_failure", True)["resource"]["faults"])
        self.assertNotIn("fan_failure", engineer.set_simulator_fault("fan_failure", False)["resource"]["faults"])
        with self.assertRaises(ApiError) as raised:
            engineer.set_simulator_fault("no_such_fault", True)
        self.assertEqual(raised.exception.code, "INVALID_SCHEMA")
        with self.assertRaises(ApiError) as raised:
            self.person(url, admin_token, "viewer").set_simulator_fault("fan_failure", True)
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")

        # Nothing of the client but the token given to the call: a client with no token reads the figures.
        text = SynwaveClient(url).metrics(metrics_token)
        self.assertIn('synwave_info{', text)
        self.assertIn('simulated="true"', text)
        with self.assertRaises(ApiError) as raised:
            SynwaveClient(url, token=admin_token).metrics(admin_token)
        self.assertEqual(raised.exception.status, 401)
        # The token of the metrics opens nothing else.
        with self.assertRaises(ApiError) as raised:
            SynwaveClient(url, token=metrics_token).system()
        self.assertEqual(raised.exception.status, 401)

    def test_the_level_timetable_and_the_rds_sources_are_read_and_written(self):
        url, admin_token = start(self, {})
        admin = SynwaveClient(url, token=admin_token)
        engineer = self.person(url, admin_token, "engineer")
        before = engineer.power_timetable()
        self.assertEqual((before["simulated"], before["timetable"]["enabled"]), (True, False))
        saved = engineer.set_power_timetable(before["revision"], {**before["timetable"], "default_level_db": -6})
        self.assertEqual(saved["timetable"]["default_level_db"], -6)
        with self.assertRaises(ApiError) as raised:
            engineer.set_power_timetable(before["revision"], before["timetable"])
        self.assertEqual(raised.exception.code, "STALE_REVISION")
        limited = admin.set_power_limit(saved["revision"], -3)
        self.assertEqual(limited["max_level_db"], -3)
        with self.assertRaises(ApiError) as raised:
            self.person(url, admin_token, "viewer").set_power_limit(limited["revision"], None)
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")

        sources = engineer.rds_sources()
        self.assertEqual(sources["sources"], [])
        self.assertIn("http", sources["types"])
        self.assertEqual(engineer.set_rds_sources(sources["revision"], [])["sources"], [])

    def test_without_the_settings_there_is_neither(self):
        url, admin_token = start(self, {})
        engineer = self.person(url, admin_token, "engineer")
        with self.assertRaises(ApiError) as raised:
            engineer.set_simulator_fault("fan_failure", True)
        self.assertEqual(raised.exception.code, "NOT_FOUND")
        with self.assertRaises(ApiError):
            SynwaveClient(url).metrics(secrets.token_urlsafe(32))


if __name__ == "__main__":
    unittest.main()
