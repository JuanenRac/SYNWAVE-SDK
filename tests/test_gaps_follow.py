# =============================================================================
# SYNWAVE - tests/test_gaps_follow.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# The follower of the events against messages the server should not send, over the fake server of the event tests.
import unittest

from synwave_sdk.client import SynwaveClient
from test_events import BOOT, FakeServer, collect, event, snapshot


class FollowOddMessagesTest(unittest.TestCase):
    def setUp(self):
        self.sleeps = []

    def follow(self, server):
        client = SynwaveClient(server.url, timeout=2, token="good")
        self.addCleanup(server.close)
        return client.follow_events(sleep=self.sleeps.append, idle_timeout=2)

    def test_a_snapshot_whose_state_is_not_an_object_is_skipped(self):
        for odd in (None, [], ["boot_id"], "text", 7, True):
            with self.subTest(odd=odd):
                server = FakeServer([[("auth",), ("send", {"type": "snapshot", "data": odd}), ("send", snapshot()),
                                      ("send", {"type": "event", "event": event(1)}), ("hold",)]])
                items = collect(self.follow(server), 2)
                self.assertEqual([item["kind"] for item in items], ["snapshot", "event"])
                self.assertEqual(items[0]["data"]["boot_id"], BOOT)
                self.assertEqual(self.sleeps, [])

    def test_a_snapshot_without_state_is_skipped_too(self):
        server = FakeServer([[("auth",), ("send", {"type": "snapshot"}), ("send", snapshot()), ("hold",)]])
        items = collect(self.follow(server), 1)
        self.assertEqual(items[0]["data"]["boot_id"], BOOT)

    def test_nothing_is_given_before_the_first_snapshot(self):
        server = FakeServer([[("auth",), ("send", {"type": "event", "event": event(1)}), ("send", {"type": "telemetry", "readings": []}),
                              ("send", snapshot()), ("hold",)]])
        items = collect(self.follow(server), 1)
        self.assertEqual(items[0]["kind"], "snapshot")

    def test_messages_that_make_no_sense_are_ignored(self):
        server = FakeServer([[("auth",), ("send", snapshot()), ("send", [1, 2]), ("send", "text"), ("send", {"type": "event", "event": "x"}),
                              ("send", {"type": "event", "event": None}), ("send", {"type": "other"}), ("send", {}),
                              ("send", {"type": "event", "event": event(1)}), ("hold",)]])
        items = collect(self.follow(server), 2)
        self.assertEqual([item["kind"] for item in items], ["snapshot", "event"])

    def test_readings_that_are_not_a_list_are_empty(self):
        server = FakeServer([[("auth",), ("send", snapshot()), ("send", {"type": "telemetry", "readings": None}),
                              ("send", {"type": "telemetry"}), ("send", {"type": "telemetry", "readings": [{"metric_id": "m"}]}), ("hold",)]])
        items = collect(self.follow(server), 4)
        self.assertEqual([item.get("readings") for item in items[1:]], [[], [], [{"metric_id": "m"}]])

    def test_an_event_of_another_boot_makes_it_reconnect_and_read_the_state_again(self):
        server = FakeServer(
            [[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(1, "boot-9")}), ("hold",)],
             [("auth",), ("send", snapshot("boot-9")), ("hold",)]])
        items = collect(self.follow(server), 2)
        self.assertEqual([(item["kind"], item.get("reason")) for item in items], [("snapshot", "first"), ("snapshot", "restarted")])
        self.assertEqual(self.sleeps, [0.5])


if __name__ == "__main__":
    unittest.main()
