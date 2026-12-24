# =============================================================================
# SYNWAVE - tests/test_client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from synwave_sdk.client import ApiError, SynwaveClient

REQUESTS: list[dict] = []


def envelope(data):
    return {"request_id": "r", "status": "ok", "data": data}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _record(self, body=None):
        REQUESTS.append({"method": self.command, "path": self.path, "auth": self.headers.get("Authorization"), "body": body})

    def do_GET(self):
        self._record()
        if self.path.startswith("/api/v1/") and self.headers.get("Authorization") != "Bearer good":
            self._send(401, {"status": "error", "error": {"code": "UNAUTHENTICATED", "message": "No token", "retryable": False}})
        elif self.path == "/api/v1/me":
            self._send(200, envelope({"actor": "maria", "role": "operator", "permissions": ["read", "inhibit"]}))
        elif self.path == "/api/v1/system":
            self._send(200, envelope({"config_generation": 4, "health": "ONLINE"}))
        elif self.path == "/api/v1/broken":
            self._send(500, {"oops": True})
        else:
            self._send(200, envelope({"path": self.path}) if self.path.startswith("/api/v1/") else {"path": self.path})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._record(body)
        if body["target"] == "locked":
            self._send(423, {"status": "error", "error": {"code": "INTERLOCK_OPEN", "message": "A safety condition does not hold", "retryable": True,
                                                          "details": {"blockers": ["INTERLOCK_OK", "COOLING_OK"]}}})
            return
        self._send(200, envelope({"command": {"command_id": body["command_id"], "outcome": "ACCEPTED"}}))

    def log_message(self, *arguments):
        pass


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        REQUESTS.clear()

    def test_asks_the_two_endpoints(self):
        client = SynwaveClient(self.url)
        self.assertEqual(client.health(), {"path": "/api/health"})
        self.assertEqual(client.info(), {"path": "/api/info"})
        self.assertIsNone(REQUESTS[0]["auth"])

    def test_refuses_other_schemes(self):
        with self.assertRaises(ValueError):
            SynwaveClient("file:///etc/passwd")

    def test_reads_send_the_token_and_return_the_data(self):
        client = SynwaveClient(self.url, token="good")
        self.assertEqual(client.me()["actor"], "maria")
        self.assertEqual(client.alarms(), {"path": "/api/v1/alarms"})
        self.assertEqual(client.telemetry(), {"path": "/api/v1/telemetry"})
        self.assertEqual({r["auth"] for r in REQUESTS}, {"Bearer good"})

    def test_events_ask_after_the_last_one_seen(self):
        client = SynwaveClient(self.url, token="good")
        self.assertEqual(client.events("boot 1", 7), {"path": "/api/v1/events?boot_id=boot+1&sequence=7"})
        self.assertEqual(client.events(), {"path": "/api/v1/events"})

    def test_a_refusal_becomes_an_api_error(self):
        with self.assertRaises(ApiError) as caught:
            SynwaveClient(self.url).alarms()
        self.assertEqual((caught.exception.status, caught.exception.code, caught.exception.retryable), (401, "UNAUTHENTICATED", False))

    def test_an_answer_that_is_not_an_envelope_is_unknown(self):
        with self.assertRaises(ApiError) as caught:
            SynwaveClient(self.url, token="good")._get("/api/v1/broken")
        self.assertEqual((caught.exception.status, caught.exception.code), (500, "UNKNOWN"))

    def test_inhibit_is_a_command_with_the_actor_of_the_token(self):
        client = SynwaveClient(self.url, token="good")
        result = client.inhibit_rf("test", command_id="c-1")
        self.assertEqual(result["command"]["outcome"], "ACCEPTED")
        post = REQUESTS[-1]
        self.assertEqual((post["method"], post["path"]), ("POST", "/api/v1/rf/inhibit"))
        body = post["body"]
        self.assertEqual((body["command_id"], body["actor"], body["target"], body["action"], body["reason"]),
                         ("c-1", "maria", "rf", "rf.inhibit", "test"))
        self.assertRegex(body["timestamp_utc"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")

    def test_the_actor_is_asked_once(self):
        client = SynwaveClient(self.url, token="good")
        client.inhibit_rf()
        client.inhibit_rf()
        self.assertEqual(sum(1 for r in REQUESTS if r["path"] == "/api/v1/me"), 1)

    def test_every_command_without_an_identifier_gets_its_own(self):
        client = SynwaveClient(self.url, token="good")
        client.inhibit_rf()
        client.inhibit_rf()
        ids = [r["body"]["command_id"] for r in REQUESTS if r["method"] == "POST"]
        self.assertEqual(len(set(ids)), 2)

    def test_acknowledge_and_clear_fault_match_the_routes(self):
        client = SynwaveClient(self.url, token="good")
        client.acknowledge_alarm("a/1")
        client.clear_fault("a-2", "checked")
        acknowledge, clear = [r for r in REQUESTS if r["method"] == "POST"]
        self.assertEqual(acknowledge["path"], "/api/v1/alarms/a%2F1/acknowledge")
        self.assertEqual((acknowledge["body"]["action"], acknowledge["body"]["target"]), ("alarm.acknowledge", "a/1"))
        self.assertNotIn("parameters", acknowledge["body"])
        self.assertEqual(clear["path"], "/api/v1/maintenance/clear-fault")
        self.assertEqual((clear["body"]["action"], clear["body"]["target"], clear["body"]["parameters"]),
                         ("fault.clear", "a-2", {"alarm_id": "a-2"}))

    def test_a_transaction_is_created_on_the_generation_the_server_has(self):
        client = SynwaveClient(self.url, token="good")
        client.create_config_transaction({"alpha": 1, "beta": "two"}, txn_id="t-1", command_id="c-1")
        post = REQUESTS[-1]
        self.assertEqual((post["method"], post["path"]), ("POST", "/api/v1/config-transactions"))
        self.assertEqual((post["body"]["action"], post["body"]["target"], post["body"]["command_id"]), ("config.create", "config", "c-1"))
        self.assertEqual(post["body"]["parameters"], {"txn_id": "t-1", "base_generation": 4, "settings": {"alpha": 1, "beta": "two"}})
        self.assertIn("/api/v1/system", [r["path"] for r in REQUESTS])

    def test_a_transaction_given_its_generation_and_no_identifier_makes_its_own(self):
        client = SynwaveClient(self.url, token="good")
        client.create_config_transaction({"a": True}, base_generation=9)
        client.create_config_transaction({"a": True}, base_generation=9)
        creates = [r["body"]["parameters"] for r in REQUESTS if r["method"] == "POST"]
        self.assertEqual({c["base_generation"] for c in creates}, {9})
        self.assertEqual(len({c["txn_id"] for c in creates}), 2)
        self.assertRegex(creates[0]["txn_id"], r"^[A-Za-z0-9._-]{1,64}$")
        self.assertNotIn("/api/v1/system", [r["path"] for r in REQUESTS])

    def test_each_step_of_a_transaction_has_its_route_and_action(self):
        client = SynwaveClient(self.url, token="good")
        client.stage_config_transaction("t/1")
        client.validate_config_transaction("t/1")
        client.prepare_config_transaction("t/1")
        client.commit_config_transaction("t/1", "go")
        client.abort_config_transaction("t/1")
        client.discard_config_transaction("t/1")
        posts = [r for r in REQUESTS if r["method"] == "POST"]
        self.assertEqual([r["path"].rsplit("/", 1)[1] for r in posts], ["stage", "validate", "prepare", "commit", "abort", "abort"])
        self.assertEqual([r["body"]["action"] for r in posts],
                         ["config.stage", "config.validate", "config.prepare", "config.commit", "config.abort", "config.abort"])
        self.assertEqual({r["body"]["target"] for r in posts}, {"t/1"})
        self.assertEqual({r["path"].rsplit("/", 1)[0] for r in posts}, {"/api/v1/config-transactions/t%2F1"})
        self.assertEqual(posts[3]["body"]["reason"], "go")

    def test_a_transaction_is_read_by_its_identifier(self):
        client = SynwaveClient(self.url, token="good")
        self.assertEqual(client.config_transaction("t/1"), {"path": "/api/v1/config-transactions/t%2F1"})

    def test_an_operation_is_read_by_its_identifier(self):
        client = SynwaveClient(self.url, token="good")
        self.assertEqual(client.operation("op/1 a"), {"path": "/api/v1/operations/op%2F1%20a"})
        self.assertEqual({r["method"] for r in REQUESTS}, {"GET"})

    def test_the_audit_trail_is_read_with_the_token(self):
        client = SynwaveClient(self.url, token="good")
        self.assertEqual(client.audit_events(), {"path": "/api/v1/audit/events"})
        with self.assertRaises(ApiError) as caught:
            SynwaveClient(self.url).audit_events()
        self.assertEqual(caught.exception.code, "UNAUTHENTICATED")

    def test_the_simulator_is_reached_only_by_the_call_that_names_it(self):
        names = {name.lower() for name in dir(SynwaveClient)}
        self.assertEqual({name for name in names if "simulat" in name or "fault" in name and name != "clear_fault"},
                         {"set_simulator_fault"})

    def test_an_open_interlock_is_a_423_with_its_blockers(self):
        client = SynwaveClient(self.url, token="good")
        with self.assertRaises(ApiError) as caught:
            client.commit_config_transaction("locked")
        error = caught.exception
        self.assertEqual((error.status, error.code, error.retryable), (423, "INTERLOCK_OPEN", True))
        self.assertEqual(error.blockers, ["INTERLOCK_OK", "COOLING_OK"])
        self.assertEqual(ApiError(409, "INVALID_STATE").blockers, [])

    def test_only_the_first_of_the_two_orders_starts_with_arm(self):
        names = {name for name in dir(SynwaveClient) if not name.startswith("_")}
        # Committing a configuration changes parameters only. Arming is one explicit call, and activating needs what it answered.
        allowed = {"arm_request", "transmit_order_status", "commit_config_transaction"}
        self.assertFalse({name for name in names if name.startswith(("arm", "start", "transmit_", "commit"))} - allowed)


if __name__ == "__main__":
    unittest.main()
