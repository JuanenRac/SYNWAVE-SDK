# =============================================================================
# SYNWAVE - tests/test_gaps.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Limits and failures of the clients: odd answers of the server, odd messages and odd arguments. No network, no broker.
import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError

from synwave_sdk.client import ApiError, SynwaveClient, _api_error
from synwave_sdk.events import _parse, _websocket_url
from synwave_sdk.mqtt import TOPICS, MqttFollower

BOOT = "boot-1"


def event(sequence, boot=BOOT):
    return {"event_id": f"e{sequence}", "event_type": "TEST", "severity": "INFO", "source": "t", "timestamp_utc": "2000-01-01T00:00:00.000Z",
            "boot_id": boot, "sequence": sequence}


def refusal(body, status=500):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return HTTPError("http://127.0.0.1/api/v1/x", status, "refused", Message(), io.BytesIO(raw))


class RecordingClient(SynwaveClient):
    """Records the path of every read instead of opening a connection."""

    def __init__(self):
        super().__init__("http://127.0.0.1:1", token="t")
        self.paths = []

    def _get(self, path):
        self.paths.append(path)
        return {"data": {}}


class ApiErrorTest(unittest.TestCase):
    def test_blockers_are_texts_and_only_when_the_server_gave_a_list(self):
        self.assertEqual(ApiError(423, "X", details={"blockers": ["A", 2]}).blockers, ["A", "2"])
        self.assertEqual(ApiError(423, "X", details={"blockers": "A"}).blockers, [])
        self.assertEqual(ApiError(423, "X", details={}).blockers, [])
        self.assertEqual(ApiError(423, "X").blockers, [])

    def test_the_message_has_the_status_and_the_code(self):
        self.assertEqual(str(ApiError(404, "NOT_FOUND")), "404 NOT_FOUND")
        self.assertEqual(str(ApiError(404, "NOT_FOUND", "gone")), "404 NOT_FOUND: gone")

    def test_a_refusal_with_odd_details_still_has_empty_blockers(self):
        for details in ("text", ["blockers"], 7, None):
            with self.subTest(details=details):
                error = _api_error(refusal({"error": {"code": "INTERLOCK_OPEN", "details": details}}, 423))
                self.assertEqual((error.status, error.code), (423, "INTERLOCK_OPEN"))
                self.assertEqual(error.blockers, [])
                self.assertEqual(error.details, {})

    def test_an_answer_that_is_not_an_envelope_is_unknown(self):
        for body in (b"", b"not json", b"[]", b"null", b"7", b'"text"', b'{"error": null}', b'{"error": []}', b'{"error": "x"}', b'{"error": {}}'):
            with self.subTest(body=body):
                error = _api_error(refusal(body, 502))
                self.assertEqual((error.status, error.code), (502, "UNKNOWN"))

    def test_a_code_that_is_not_a_text_becomes_one(self):
        self.assertEqual(_api_error(refusal({"error": {"code": 5}}, 400)).code, "5")


class ClientArgumentsTest(unittest.TestCase):
    def test_only_http_and_https_addresses(self):
        for address in ("ftp://host", "ws://host", "host:8470", "", "file:///etc/passwd"):
            with self.subTest(address=address):
                with self.assertRaises(ValueError):
                    SynwaveClient(address)
        self.assertEqual(SynwaveClient("https://host:1/").base_url, "https://host:1")
        self.assertEqual(SynwaveClient("http://host///").base_url, "http://host")

    def test_the_sequence_zero_is_sent_and_the_ids_are_escaped(self):
        client = RecordingClient()
        client.events("boot 1&x=2", 0)
        client.events("b", None)
        client.events(None, 5)
        client.events()
        self.assertEqual(client.paths, ["/api/v1/events?boot_id=boot+1%26x%3D2&sequence=0", "/api/v1/events?boot_id=b",
                                        "/api/v1/events?sequence=5", "/api/v1/events"])

    def test_an_identifier_cannot_climb_out_of_its_route(self):
        client = RecordingClient()
        client.config_transaction("a/../b")
        client.config_transaction("x?y#z")
        self.assertEqual(client.paths, ["/api/v1/config-transactions/a%2F..%2Fb", "/api/v1/config-transactions/x%3Fy%23z"])


class WebSocketAddressTest(unittest.TestCase):
    def test_the_address_of_the_channel(self):
        self.assertEqual(_websocket_url("http://h:8470"), "ws://h:8470/ws")
        self.assertEqual(_websocket_url("https://h"), "wss://h/ws")
        self.assertEqual(_websocket_url("https://h:9/base/path?x=1"), "wss://h:9/ws")

    def test_a_message_that_is_not_an_object_is_empty(self):
        for text in ("", "not json", "[]", "null", "7", '"text"'):
            with self.subTest(text=text):
                self.assertEqual(_parse(text), {})
        self.assertEqual(_parse('{"a": 1}'), {"a": 1})


class MqttLimitsTest(unittest.TestCase):
    def feed(self, follower, name, body, retain=False):
        raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
        return follower.feed(TOPICS[name][0], raw, retain)

    def kinds(self, items):
        return [item["kind"] for item in items]

    def test_a_payload_that_cannot_be_read_is_invalid_and_never_raised(self):
        follower = MqttFollower()
        for payload in (b"\xff\xfe", b"", "", "{", "[]", "null", "7", '"text"', None):
            with self.subTest(payload=payload):
                items = follower.feed(TOPICS["events"][0], payload)
                self.assertEqual(self.kinds(items), ["invalid"])

    def test_a_topic_of_another_service_is_ignored(self):
        self.assertEqual(MqttFollower().feed("other/topic", b"{}"), [])
        self.assertEqual(MqttFollower().feed("synwave/server/events/", b"{}"), [])

    def test_the_sequence_must_be_a_whole_non_negative_number(self):
        follower = MqttFollower()
        for number in (True, False, -1, 1.5, 2.0, "3", None):
            with self.subTest(number=number):
                self.assertEqual(self.kinds(self.feed(follower, "events", {**event(1), "sequence": number})), ["invalid"])
        self.assertEqual(self.kinds(self.feed(follower, "events", event(0))), ["event"])
        self.assertEqual((follower.boot_id, follower.sequence), (BOOT, 0))

    def test_an_event_missing_a_field_or_with_an_empty_one_is_invalid(self):
        follower = MqttFollower()
        for field in ("event_id", "event_type", "severity", "source", "timestamp_utc", "boot_id"):
            for broken in ("", None, 3):
                with self.subTest(field=field, broken=broken):
                    self.assertEqual(self.kinds(self.feed(follower, "events", {**event(1), field: broken})), ["invalid"])
            missing = event(1)
            del missing[field]
            self.assertEqual(self.kinds(self.feed(follower, "events", missing)), ["invalid"])
        self.assertIsNone(follower.boot_id)

    def test_alarms_and_readings_must_be_lists_of_objects(self):
        follower = MqttFollower()
        stamp = {"boot_id": BOOT, "timestamp_utc": "2000-01-01T00:00:00.000Z"}
        for name, key in (("alarms", "alarms"), ("telemetry", "readings")):
            for bad in (None, {}, "x", [1], [{}, "x"], [[]]):
                with self.subTest(name=name, bad=bad):
                    self.assertEqual(self.kinds(self.feed(follower, name, {**stamp, key: bad})), ["invalid"])
            self.assertEqual(self.kinds(self.feed(follower, name, {**stamp, key: []})), [name])
            self.assertEqual(self.kinds(self.feed(follower, name, {**stamp, key: [{"a": 1}]})), [name])
            self.assertEqual(self.kinds(self.feed(follower, name, {"timestamp_utc": "t", key: []})), ["invalid"])
            self.assertEqual(self.kinds(self.feed(follower, name, {"boot_id": BOOT, key: []})), ["invalid"])

    def test_only_the_status_may_be_retained(self):
        follower = MqttFollower()
        ok = {"service": "s", "version": "0.0.1", "status": "ok", "transmit": "inhibited"}
        self.assertEqual(self.kinds(self.feed(follower, "status", ok, retain=True)), ["status"])
        self.assertEqual(self.kinds(self.feed(follower, "events", event(1), retain=True)), ["invalid"])
        self.assertEqual(self.kinds(self.feed(follower, "alarms", {"boot_id": "b", "timestamp_utc": "t", "alarms": []}, retain=True)), ["invalid"])
        self.assertEqual(self.kinds(self.feed(follower, "telemetry", {"boot_id": "b", "timestamp_utc": "t", "readings": []}, retain=True)), ["invalid"])
        self.assertIsNone(follower.boot_id)

    def test_the_status_needs_its_texts_and_the_transmitter_inhibited(self):
        follower = MqttFollower()
        ok = {"service": "s", "version": "0.0.1", "status": "ok", "transmit": "inhibited"}
        for change in ({"service": ""}, {"version": ""}, {"service": 1}, {"status": "OK"}, {"status": None}, {"transmit": "Inhibited"}, {"transmit": None}):
            with self.subTest(change=change):
                self.assertEqual(self.kinds(self.feed(follower, "status", {**ok, **change})), ["invalid"])
        for field in ("service", "version", "status", "transmit"):
            partial = dict(ok)
            del partial[field]
            self.assertEqual(self.kinds(self.feed(follower, "status", partial)), ["invalid"])

    def test_bytes_and_text_payloads_are_the_same(self):
        ok = {"service": "s", "version": "0.0.1", "status": "ok", "transmit": "inhibited"}
        self.assertEqual(MqttFollower().feed(TOPICS["status"][0], json.dumps(ok).encode()),
                         MqttFollower().feed(TOPICS["status"][0], json.dumps(ok)))

    def test_a_jump_with_no_fetch_function_is_a_gap_and_the_event_still_comes(self):
        follower = MqttFollower()
        self.feed(follower, "events", event(1))
        items = self.feed(follower, "events", event(5))
        self.assertEqual(self.kinds(items), ["gap", "event"])
        self.assertEqual(items[0]["reason"], "events_lost")
        self.assertEqual(follower.sequence, 5)

    def test_a_fetch_that_fails_or_answers_badly_is_a_gap(self):
        def broken(_boot, _sequence):
            raise OSError("down")

        for fetch in (broken, lambda b, s: None, lambda b, s: [], lambda b, s: "x", lambda b, s: {"snapshot_required": True, "events": [event(2)]}):
            follower = MqttFollower(fetch)
            self.feed(follower, "events", event(1))
            items = self.feed(follower, "events", event(3))
            self.assertEqual(self.kinds(items), ["gap", "event"])
            self.assertEqual(follower.sequence, 3)

    def test_the_events_fetched_are_checked_one_by_one(self):
        garbage = [None, "x", 7, {}, {"sequence": "2"}, {"sequence": 2.0}, {"sequence": True}, {"sequence": 1}, event(0), event(9), event(2)]
        follower = MqttFollower(lambda b, s: {"snapshot_required": False, "events": garbage})
        self.feed(follower, "events", event(1))
        items = self.feed(follower, "events", event(3))
        self.assertEqual([(item["kind"], item.get("event", {}).get("sequence"), item.get("replayed")) for item in items],
                         [("event", 2, True), ("event", 3, False)])

    def test_a_fetch_that_leaves_a_hole_is_a_gap_after_what_it_gave(self):
        follower = MqttFollower(lambda b, s: {"events": [event(2), event(4)]})
        self.feed(follower, "events", event(1))
        items = self.feed(follower, "events", event(5))
        self.assertEqual(self.kinds(items), ["event", "event", "gap", "event"])
        self.assertEqual([item.get("event", {}).get("sequence") for item in items], [2, 4, None, 5])

    def test_the_fetch_gets_the_boot_and_the_last_sequence(self):
        asked = []
        follower = MqttFollower(lambda boot, sequence: asked.append((boot, sequence)) or {"events": []})
        self.feed(follower, "events", event(0))
        self.feed(follower, "events", event(2))
        self.assertEqual(asked, [(BOOT, 0)])

    def test_another_boot_is_a_gap_and_starts_again(self):
        follower = MqttFollower()
        self.feed(follower, "events", event(8))
        items = self.feed(follower, "events", event(1, "boot-2"))
        self.assertEqual(self.kinds(items), ["gap", "event"])
        self.assertEqual(items[0]["reason"], "restarted")
        self.assertEqual((follower.boot_id, follower.sequence), ("boot-2", 1))
        self.assertEqual(self.feed(follower, "events", event(1, "boot-2")), [])


if __name__ == "__main__":
    unittest.main()
