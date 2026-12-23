# =============================================================================
# SYNWAVE - tests/test_mqtt.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# No broker and no network: the messages are fed by hand, as a client would deliver them.
import json
import os
import re
import unittest

from synwave_sdk.mqtt import TOPICS, MqttFollower, subscribe_all

BOOT = "boot-1"


def event(sequence, boot=BOOT):
    return {"event_id": f"e{sequence}", "event_type": "TEST", "severity": "INFO", "source": "t", "timestamp_utc": "2000-01-01T00:00:00.000Z",
            "boot_id": boot, "sequence": sequence}


def feed(follower, name, body, retain=False):
    raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
    return follower.feed(TOPICS[name][0], raw, retain)


class TopicsTest(unittest.TestCase):
    def test_subscribes_with_the_quality_of_service_of_the_contract(self):
        calls = []
        subscribe_all(lambda topic, qos: calls.append((topic, qos)))
        self.assertEqual(calls, [("synwave/server/status", 1), ("synwave/server/events", 1), ("synwave/server/alarms", 1),
                                 ("synwave/server/telemetry", 0)])

    def test_matches_the_contract_of_the_server_when_it_is_next_to_it(self):
        server = os.environ.get("SYNWAVE_SERVER_DIR") or os.path.join(os.path.dirname(__file__), "..", "..", "SYNWAVE-SERVER")
        path = os.path.join(server, "schemas", "synwave-server-async.yaml")
        if not os.path.exists(path):
            self.skipTest("the contract of the server is not next to this repository")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        for name, (topic, qos, retain) in TOPICS.items():
            self.assertIn(f"address: {topic}\n", text, name)
        # The quality of service and the retention of each publish operation, in the order of the topics.
        found = re.findall(r"qos: (\d)\n\s+retain: (true|false)", text)
        self.assertEqual(found, [(str(qos), "true" if retain else "false") for _t, qos, retain in TOPICS.values()])


class FollowerTest(unittest.TestCase):
    def test_status_and_the_last_will(self):
        follower = MqttFollower()
        ok = {"service": "synwave-server", "version": "0.0.1", "status": "ok", "transmit": "inhibited"}
        self.assertEqual(feed(follower, "status", ok, retain=True)[0]["status"], "ok")
        self.assertEqual(feed(follower, "status", {**ok, "status": "offline"}, retain=True)[0]["status"], "offline")
        self.assertEqual(feed(follower, "status", {**ok, "transmit": "armed"})[0]["kind"], "invalid")

    def test_the_version_of_the_contract(self):
        follower = MqttFollower()
        ok = {"service": "synwave-server", "version": "0.0.3", "status": "ok", "transmit": "inhibited"}
        self.assertIsNone(feed(follower, "status", ok)[0]["contract"])
        for version in ("1.0", "1.7"):
            self.assertEqual(feed(follower, "status", {**ok, "contract": version})[0]["contract"], version)
        for version in ("2.0", "0.1", "1", "1.0.0", "", 1.0, None):
            items = feed(follower, "status", {**ok, "contract": version})
            self.assertEqual([i["kind"] for i in items], ["invalid"], version)

    def test_events_come_once_and_in_order(self):
        follower = MqttFollower()
        self.assertEqual([i["event"]["sequence"] for i in feed(follower, "events", event(4))], [4])
        self.assertEqual(feed(follower, "events", event(4)), [])
        self.assertEqual(feed(follower, "events", event(3)), [])
        self.assertEqual([i["kind"] for i in feed(follower, "events", event(5))], ["event"])

    def test_a_jump_is_filled_from_the_api_or_reported(self):
        asked = []

        def fetch(boot, sequence):
            asked.append((boot, sequence))
            return {"snapshot_required": False, "events": [event(2), event(3)]}

        follower = MqttFollower(fetch)
        feed(follower, "events", event(1))
        items = feed(follower, "events", event(4))
        self.assertEqual(asked, [(BOOT, 1)])
        self.assertEqual([(i["event"]["sequence"], i["replayed"]) for i in items], [(2, True), (3, True), (4, False)])
        # Without a fetcher, or when the server cannot give them all, the loss is reported.
        for other in (MqttFollower(), MqttFollower(lambda b, s: {"snapshot_required": True, "events": []}),
                      MqttFollower(lambda b, s: {"snapshot_required": False, "events": [event(2)]})):
            feed(other, "events", event(1))
            items = feed(other, "events", event(4))
            self.assertIn({"kind": "gap", "reason": "events_lost"}, items)
            self.assertEqual(items[-1]["event"]["sequence"], 4)

    def test_a_failing_fetch_does_not_stop_the_stream(self):
        def broken(boot, sequence):
            raise OSError("no route")

        follower = MqttFollower(broken)
        feed(follower, "events", event(1))
        items = feed(follower, "events", event(3))
        self.assertEqual([i["kind"] for i in items], ["gap", "event"])

    def test_another_boot_is_a_gap(self):
        follower = MqttFollower()
        feed(follower, "events", event(7))
        items = feed(follower, "events", event(0, boot="boot-2"))
        self.assertEqual([i["kind"] for i in items], ["gap", "event"])
        self.assertEqual(items[0]["reason"], "restarted")
        self.assertEqual(follower.boot_id, "boot-2")

    def test_alarms_and_telemetry(self):
        follower = MqttFollower()
        body = {"boot_id": BOOT, "timestamp_utc": "2000-01-01T00:00:00.000Z"}
        self.assertEqual(feed(follower, "alarms", {**body, "alarms": [{"code": "X"}]})[0]["alarms"], [{"code": "X"}])
        self.assertEqual(feed(follower, "telemetry", {**body, "readings": []})[0]["readings"], [])

    def test_what_does_not_match_is_reported_and_never_raised(self):
        follower = MqttFollower()
        body = {"boot_id": BOOT, "timestamp_utc": "2000-01-01T00:00:00.000Z"}
        bad = [("events", "not json"), ("events", b"\xff\xfe"), ("events", []), ("events", {**event(1), "sequence": "1"}),
               ("events", {**event(1), "sequence": True}), ("events", {**event(1), "sequence": -1}), ("events", {k: v for k, v in event(1).items() if k != "source"}),
               ("alarms", {**body, "alarms": "x"}), ("telemetry", {**body, "readings": [1]}), ("telemetry", {"readings": []})]
        for name, payload in bad:
            items = feed(follower, name, payload)
            self.assertEqual([i["kind"] for i in items], ["invalid"], (name, payload))
        self.assertIsNone(follower.boot_id)

    def test_a_retained_reading_is_refused_and_an_unknown_topic_ignored(self):
        follower = MqttFollower()
        self.assertEqual(feed(follower, "events", event(1), retain=True)[0]["kind"], "invalid")
        self.assertIsNone(follower.sequence)
        self.assertEqual(follower.feed("other/topic", "{}"), [])


if __name__ == "__main__":
    unittest.main()
