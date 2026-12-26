# =============================================================================
# SYNWAVE - tests/test_client_routes.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""What every call of the Python client sends, and what it does with refused and cut answers, against a local stand-in."""
import io
import json
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from synwave_sdk.client import ApiError, SynwaveClient

REQUESTS: list[tuple] = []
# path -> (status, body bytes) for the answers that are not the plain envelope
ANSWERS: dict[str, tuple[int, bytes]] = {}


class Handler(BaseHTTPRequestHandler):
    def _answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        kind = self.headers.get("Content-Type")
        body = json.loads(raw) if raw and kind == "application/json" else (raw or None)
        REQUESTS.append((self.command, self.path, body, self.headers))
        status, data = ANSWERS.get(self.path, (200, json.dumps(
            {"data": {"actor": "maria", "config_generation": 9, "token": "session"}}).encode()))
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _answer

    def log_message(self, *arguments):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        REQUESTS.clear()
        ANSWERS.clear()
        self.client = SynwaveClient(self.url, token="good")

    def sent(self):
        method, path, body, _ = REQUESTS[-1]
        return method, path, body


class RoutesTest(Base):
    def test_the_readings_ask_their_route(self):
        c = self.client
        for call, path in ((c.capabilities, "capabilities"), (c.transmitter, "transmitter"), (c.telemetry, "telemetry"),
                           (c.alarms, "alarms"), (c.configs, "configs"), (c.system, "system"),
                           (c.audit_events, "audit/events"), (c.events, "events"),
                           (c.verify_audit_trail, "audit/verify"),
                           (c.audit_export, "audit/export"),
                           (lambda: c.events("b 1", 0), "events?boot_id=b+1&sequence=0"),
                           (lambda: c.operation("a/b"), "operations/a%2Fb"),
                           (lambda: c.config_transaction("t?1"), "config-transactions/t%3F1")):
            call()
            self.assertEqual(self.sent(), ("GET", "/api/v1/" + path, None))

    def test_the_machine_routes_send_their_body(self):
        c = self.client
        cases = (
            (lambda: c.account(), "GET", "auth/account", None),
            (lambda: c.change_password("a", "b"), "POST", "auth/password", {"current": "a", "password": "b"}),
            (lambda: c.setup_two_factor("p"), "POST", "auth/two-factor/start", {"password": "p"}),
            (lambda: c.confirm_two_factor("123456"), "POST", "auth/two-factor/confirm", {"code": "123456"}),
            (lambda: c.stop_two_factor("p"), "POST", "auth/two-factor/off", {"password": "p"}),
            (lambda: c.server_info(), "GET", "admin/system", None),
            (lambda: c.server_logs(), "GET", "admin/system/logs", None),
            (lambda: c.diagnostics(), "GET", "admin/system/diagnostics", None),
            (lambda: c.restart_server(), "POST", "admin/system/restart", {"confirm": False}),
            (lambda: c.users(), "GET", "admin/users", None),
            (lambda: c.create_user("n", "viewer", "p"), "POST", "admin/users", {"name": "n", "role": "viewer", "password": "p"}),
            (lambda: c.change_user("a/b", disabled=False), "POST", "admin/users/a%2Fb", {"disabled": False}),
            (lambda: c.delete_user("n"), "POST", "admin/users/n/delete", {"confirm": False}),
            (lambda: c.create_backup("p"), "POST", "admin/backup", {"passphrase": "p"}),
            (lambda: c.restore_backup({"x": 1}, "p"), "POST", "admin/backup/restore",
             {"passphrase": "p", "backup": {"x": 1}, "confirm": False}),
            (lambda: c.verify_backup({"x": 1}, "p"), "POST", "admin/backup/verify", {"passphrase": "p", "backup": {"x": 1}}),
            (lambda: c.backup_schedule(), "GET", "admin/backup/schedule", None),
            (lambda: c.nodes(), "GET", "nodes", None),
            (lambda: c.enrol_node("pa-1", "aa"), "POST", "nodes/pa-1/enrol", {"fingerprint": "aa", "confirm": False}),
            (lambda: c.enrol_node("a/b", "aa", True), "POST", "nodes/a%2Fb/enrol", {"fingerprint": "aa", "confirm": True}),
            (lambda: c.remove_node("pa-1"), "POST", "nodes/pa-1/delete", {"confirm": False}),
            (lambda: c.remove_node("pa-1", True), "POST", "nodes/pa-1/delete", {"confirm": True}),
            (lambda: c.updates(), "GET", "admin/update", None),
            (lambda: c.check_github_update("studio"), "POST", "admin/update/github", {"component": "studio"}),
            (lambda: c.install_update("plan"), "POST", "admin/update/install",
             {"plan_id": "plan", "confirm": False, "downgrade": False}),
            (lambda: c.install_update("plan", True, True, "id", "2030-01-01T00:00:00Z"), "POST", "admin/update/install",
             {"plan_id": "plan", "confirm": True, "downgrade": True, "confirmation": "id", "at": "2030-01-01T00:00:00Z"}),
            (lambda: c.cancel_update(), "POST", "admin/update/cancel", {}),
            (lambda: c.rollback_update("server"), "POST", "admin/update/rollback", {"component": "server", "confirm": False}),
            (lambda: c.rollback_update("server", True, "id"), "POST", "admin/update/rollback",
             {"component": "server", "confirm": True, "confirmation": "id"}),
        )
        for call, method, path, body in cases:
            call()
            self.assertEqual(self.sent(), (method, "/api/" + path, body), path)

    def test_an_uploaded_package_travels_as_bytes_with_its_signature(self):
        self.client.upload_update("synwave-server-1.0.0.tgz", b"\x00\x01", "c2ln\n")
        _, path, body, headers = REQUESTS[-1]
        self.assertEqual((path, body), ("/api/admin/update/upload", b"\x00\x01"))
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertEqual((headers["X-Synwave-File"], headers["X-Synwave-Signature"]), ("synwave-server-1.0.0.tgz", "c2ln"))

    def test_the_session_of_login_is_used_and_logout_forgets_it(self):
        client = SynwaveClient(self.url)
        client.login("maria", "secret")
        self.assertEqual(self.sent(), ("POST", "/api/auth/login", {"user": "maria", "password": "secret"}))
        self.assertIsNone(REQUESTS[-1][3]["Authorization"])
        client.login("maria", "secret", "000000")
        self.assertEqual(self.sent()[2]["code"], "000000")
        client.account()
        self.assertEqual(REQUESTS[-1][3]["Authorization"], "Bearer session")
        client.logout()
        client.health()
        self.assertIsNone(REQUESTS[-1][3]["Authorization"])


class KeyDerivationTimeTest(unittest.TestCase):
    """The calls that make the server derive a key get more time than the others."""

    def test_a_password_call_waits_longer_than_a_reading(self):
        waited = []

        def record(request, timeout=None):
            waited.append(timeout)
            return io.BytesIO(json.dumps({"data": {"token": "x"}}).encode())

        client = SynwaveClient("http://127.0.0.1:1", token="t")
        with mock.patch("synwave_sdk.client.urlopen", record):
            client.login("maria", "secret")
            client.create_user("ana", "viewer", "secret")
            client.account()
            SynwaveClient("http://127.0.0.1:1", timeout=60.0).pin_login("maria", "1234")
        self.assertEqual(waited, [30.0, 30.0, 5.0, 60.0])


class CommandsTest(Base):
    def test_every_command_names_its_action_and_target(self):
        c = self.client
        cases = (
            (lambda: c.stage_config_transaction("t1"), "config-transactions/t1/stage", "config.stage", "t1"),
            (lambda: c.validate_config_transaction("t1"), "config-transactions/t1/validate", "config.validate", "t1"),
            (lambda: c.prepare_config_transaction("t1"), "config-transactions/t1/prepare", "config.prepare", "t1"),
            (lambda: c.commit_config_transaction("t1"), "config-transactions/t1/commit", "config.commit", "t1"),
            (lambda: c.discard_config_transaction("t1"), "config-transactions/t1/abort", "config.abort", "t1"),
            (lambda: c.acknowledge_alarm("a 1"), "alarms/a%201/acknowledge", "alarm.acknowledge", "a 1"),
            (lambda: c.clear_fault("a1"), "maintenance/clear-fault", "fault.clear", "a1"),
            (lambda: c.renew_holdover(True), "clock/holdover/renew", "holdover.renew", "clock"),
            (lambda: c.launch_ews(True), "ews", "ews.start", "ews"),
            (lambda: c.end_ews(True), "ews", "ews.stop", "ews"),
            (lambda: c.set_level_ceiling(-3.0), "transmitter/level-ceiling", "ceiling.set", "transmitter"),
        )
        for call, path, action, target in cases:
            call()
            method, sent, body = self.sent()
            self.assertEqual((method, sent, body["action"], body["target"], body["actor"]),
                             ("POST", "/api/v1/" + path, action, target, "maria"))
            self.assertNotIn("reason", body)
        # who the token is was asked once for all of them
        self.assertEqual([path for _, path, *_ in REQUESTS].count("/api/v1/me"), 1)

    def test_a_new_transaction_takes_the_generation_of_the_server_unless_one_is_given(self):
        self.client.create_config_transaction({"a": 1}, reason="why")
        body = self.sent()[2]
        self.assertEqual(body["parameters"]["base_generation"], 9)
        self.assertRegex(body["parameters"]["txn_id"], r"^txn-[0-9a-f]{16}$")
        self.assertEqual(body["reason"], "why")
        REQUESTS.clear()
        self.client.create_config_transaction({"a": 1}, txn_id="mine", base_generation=0, command_id="c1")
        body = self.sent()[2]
        self.assertEqual((body["command_id"], body["parameters"]["txn_id"], body["parameters"]["base_generation"]), ("c1", "mine", 0))
        self.assertNotIn("/api/v1/system", [path for _, path, *_ in REQUESTS])


class ProgrammeAndRdsTest(Base):
    def test_the_sources_and_the_level_timetable_ask_their_route(self):
        c = self.client
        cases = (
            (c.rds_sources, "GET", "rds/sources", None),
            (lambda: c.set_rds_sources(1, []), "POST", "rds/sources", {"base_revision": 1, "sources": []}),
            (lambda: c.test_rds_source({"id": "a"}), "POST", "rds/sources/test", {"source": {"id": "a"}}),
            (c.grid, "GET", "grid", None),
            (c.import_grid, "GET", "grid/import", None),
            (lambda: c.preview_grid(3), "GET", "grid/preview?days=3", None),
            (lambda: c.set_grid(1, {"enabled": False}), "POST", "grid", {"base_revision": 1, "grid": {"enabled": False}}),
            (c.power_timetable, "GET", "power/timetable", None),
            (lambda: c.set_power_timetable(2, {"enabled": False}), "POST", "power/timetable",
             {"base_revision": 2, "timetable": {"enabled": False}}),
            (lambda: c.set_power_limit(3, None), "POST", "power/limit", {"base_revision": 3, "max_level_db": None}),
        )
        for call, method, path, body in cases:
            call()
            self.assertEqual(self.sent(), (method, "/api/" + path, body), path)

    def test_the_readings_ask_their_route(self):
        c = self.client
        for call, path in ((c.programme, "programme"), (c.timetable, "programme/timetable"), (c.rds, "rds"),
                           (c.preview_programme, "programme/preview"),
                           (lambda: c.preview_programme(31, "2030-01-01T00:00:00Z"),
                            "programme/preview?days=31&from=2030-01-01T00%3A00%3A00Z")):
            call()
            self.assertEqual(self.sent(), ("GET", "/api/v1/" + path, None))

    def test_the_changes_send_their_parameters_and_only_the_ones_given(self):
        c = self.client
        cases = (
            (lambda: c.set_timetable(2, {"events": []}), "programme/timetable", "programme.timetable",
             "programme", {"base_revision": 2, "timetable": {"events": []}}),
            (lambda: c.override_programme({"dls": "d"}), "programme/override", "programme.override",
             "programme", {"changes": {"dls": "d"}}),
            (lambda: c.override_programme({"dls": "d"}, 1), "programme/override", "programme.override",
             "programme", {"changes": {"dls": "d"}, "minutes": 1}),
            (lambda: c.release_programme(), "programme/release", "programme.release", "programme", None),
            (lambda: c.set_rds_settings(0, {"enabled": False}), "rds/settings", "rds.settings", "rds",
             {"base_revision": 0, "settings": {"enabled": False}}),
            (lambda: c.set_traffic_announcement(False), "rds/traffic", "rds.traffic", "rds", {"on": False}),
            (lambda: c.set_traffic_announcement(True, 5, "1234"), "rds/traffic", "rds.traffic", "rds",
             {"on": True, "minutes": 5, "station": "1234"}),
        )
        for call, path, action, target, parameters in cases:
            call()
            method, sent, body = self.sent()
            self.assertEqual((method, sent, body["action"], body["target"], body.get("parameters")),
                             ("POST", "/api/v1/" + path, action, target, parameters))


class Rds2Test(Base):
    def test_the_plan_goes_with_the_other_settings_and_their_revision(self):
        ANSWERS["/api/v1/rds"] = (200, json.dumps({"data": {"revision": 4, "settings": {"pi": "1234"}}}).encode())
        self.client.set_rds2(True, (2.0, 0, 0))
        method, path, body = self.sent()
        self.assertEqual((method, path, body["action"]), ("POST", "/api/v1/rds/settings", "rds.settings"))
        self.assertEqual(body["parameters"], {"base_revision": 4, "settings": {
            "pi": "1234", "rds2": {"on": True, "levels_khz": [2.0, 0, 0]}}})


class RefusalsTest(Base):
    def refused(self, status, data):
        ANSWERS["/api/health"] = (status, data)
        with self.assertRaises(ApiError) as caught:
            self.client.health()
        return caught.exception

    def test_a_refusal_that_is_cut_or_has_another_shape_keeps_its_status(self):
        for data in (b"", b'{"error": {"code": "X"', b"[]", b'{"error": "text"}', b'{"error": {}}', b"\xff\xfe"):
            error = self.refused(502, data)
            self.assertEqual((error.status, error.code, error.reason, error.blockers), (502, "UNKNOWN", "", []), data)

    def test_details_that_are_not_what_they_should_be_are_ignored(self):
        for details in (None, "text", ["a"], {"reason": 3, "blockers": "x"}):
            error = self.refused(403, json.dumps({"error": {"code": "FORBIDDEN", "details": details}}).encode())
            self.assertEqual((error.code, error.reason, error.blockers, str(error)), ("FORBIDDEN", "", [], "403 FORBIDDEN"))


if __name__ == "__main__":
    unittest.main()
