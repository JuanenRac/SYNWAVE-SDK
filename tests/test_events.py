# =============================================================================
# SYNWAVE - tests/test_events.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
import base64
import hashlib
import json
import socket
import struct
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from synwave_sdk._websocket import GUID, WebSocket, WebSocketClosed
from synwave_sdk.client import ApiError, SynwaveClient

BOOT = "boot-1"


def event(sequence, boot=BOOT):
    return {"event_id": f"e{sequence}", "event_type": "TEST", "severity": "INFO", "source": "t", "timestamp_utc": "2000-01-01T00:00:00.000Z",
            "boot_id": boot, "sequence": sequence}


def snapshot(boot=BOOT):
    return {"type": "snapshot", "data": {"boot_id": boot, "config_generation": 0, "health": "ONLINE", "transmitter": {}, "alarms": [], "telemetry": []}}


class FakeServer:
    """A WebSocket server that plays one script for each connection, and an events route that answers from a list."""

    def __init__(self, scripts, events_answers=()):
        self.scripts = list(scripts)
        self.events_answers = list(events_answers)
        self.auths = []
        self.event_queries = []
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(5)
        self.port = self.listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()

    def _serve(self, connection):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = connection.recv(4096)
            if not chunk:
                connection.close()
                return
            data += chunk
        head = data.decode("latin-1")
        if head.startswith("GET /api/v1/events"):
            self._events(connection, head.split(" ")[1])
            return
        key = [line.split(":", 1)[1].strip() for line in head.split("\r\n") if line.lower().startswith("sec-websocket-key")][0]
        accept = base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()
        connection.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
        script = self.scripts.pop(0) if self.scripts else [("hold",)]
        try:
            for step in script:
                if step[0] == "send":
                    self._frame(connection, 0x1, json.dumps(step[1]).encode())
                elif step[0] == "auth":
                    self.auths.append(json.loads(self._read_text(connection)))
                elif step[0] == "ping":
                    self._frame(connection, 0x9, b"hi")
                elif step[0] == "close":
                    self._frame(connection, 0x8, struct.pack(">H", step[1]) + b"bye")
                    break
                elif step[0] == "drop":
                    break
                elif step[0] == "hold":
                    connection.settimeout(5)
                    try:
                        while connection.recv(1024):
                            pass
                    except OSError:
                        pass
        finally:
            # Read what the client still sends (the answer to a ping) before closing, or the reset would discard what it has not read.
            try:
                connection.shutdown(socket.SHUT_WR)
                connection.settimeout(0.5)
                while connection.recv(1024):
                    pass
            except OSError:
                pass
            connection.close()

    def _events(self, connection, path):
        self.event_queries.append({key: values[0] for key, values in parse_qs(urlsplit(path).query).items()})
        body = json.dumps({"status": "ok", "data": self.events_answers.pop(0)}).encode()
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        connection.close()

    @staticmethod
    def _frame(connection, opcode, payload):
        size = len(payload)
        head = bytes([0x80 | opcode]) + (bytes([size]) if size < 126 else b"\x7e" + struct.pack(">H", size))
        connection.sendall(head + payload)

    @staticmethod
    def _read_text(connection):
        def take(count):
            data = b""
            while len(data) < count:
                chunk = connection.recv(count - len(data))
                if not chunk:
                    raise OSError("closed")
                data += chunk
            return data
        first, second = take(2)
        size = second & 0x7F
        if size == 126:
            size = struct.unpack(">H", take(2))[0]
        mask = take(4)
        return bytes(byte ^ mask[index % 4] for index, byte in enumerate(take(size))).decode()

    def close(self):
        self.listener.close()


def collect(stream, count):
    items = []
    for item in stream:
        items.append(item)
        if len(items) == count:
            break
    stream.close()
    return items


class WebSocketTest(unittest.TestCase):
    def test_refuses_other_schemes(self):
        with self.assertRaises(ValueError):
            WebSocket("http://127.0.0.1/ws")

    def test_reads_messages_answers_a_ping_and_reports_the_close_code(self):
        server = FakeServer([[("send", {"a": 1}), ("ping",), ("send", {"b": 2}), ("close", 1008)]])
        self.addCleanup(server.close)
        socket_ = WebSocket(f"ws://127.0.0.1:{server.port}/ws", 2, 2)
        self.addCleanup(socket_.close)
        self.assertEqual(json.loads(socket_.receive_text()), {"a": 1})
        self.assertEqual(json.loads(socket_.receive_text()), {"b": 2})
        with self.assertRaises(WebSocketClosed) as closing:
            socket_.receive_text()
        self.assertEqual((closing.exception.code, closing.exception.reason), (1008, "bye"))

    def test_a_server_that_does_not_upgrade_is_an_error(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)

        def refuse():
            connection, _ = listener.accept()
            connection.recv(4096)
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
            connection.close()

        threading.Thread(target=refuse, daemon=True).start()
        with self.assertRaises(ConnectionError):
            WebSocket(f"ws://127.0.0.1:{listener.getsockname()[1]}/ws", 2, 2)


class FollowTest(unittest.TestCase):
    def follow(self, server, **options):
        client = SynwaveClient(server.url, timeout=2, token="good")
        self.addCleanup(server.close)
        return client.follow_events(sleep=lambda seconds: self.sleeps.append(seconds), idle_timeout=2, **options)

    def setUp(self):
        self.sleeps = []

    def test_sends_the_token_and_yields_the_snapshot_events_and_readings(self):
        server = FakeServer([[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(1)}),
                              ("send", {"type": "telemetry", "readings": [{"metric_id": "m"}]}), ("hold",)]])
        items = collect(self.follow(server), 3)
        self.assertEqual(server.auths, [{"type": "auth", "token": "good"}])
        self.assertEqual([item["kind"] for item in items], ["snapshot", "event", "telemetry"])
        self.assertEqual(items[0]["reason"], "first")
        self.assertEqual(items[1]["event"]["sequence"], 1)
        self.assertFalse(items[1]["replayed"])
        self.assertEqual(items[2]["readings"], [{"metric_id": "m"}])

    def test_a_reconnection_with_the_same_boot_gives_the_events_missed_and_no_duplicates(self):
        server = FakeServer(
            [[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(1)}), ("send", {"type": "event", "event": event(2)}), ("drop",)],
             [("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(4)}), ("send", {"type": "event", "event": event(4)}),
              ("send", {"type": "event", "event": event(5)}), ("hold",)]],
            [{"snapshot_required": False, "events": [event(3), event(4)]}])
        items = collect(self.follow(server), 6)
        self.assertEqual([(item["kind"], item.get("event", {}).get("sequence"), item.get("replayed")) for item in items],
                         [("snapshot", None, None), ("event", 1, False), ("event", 2, False), ("event", 3, True), ("event", 4, True), ("event", 5, False)])
        self.assertEqual(server.event_queries, [{"boot_id": BOOT, "sequence": "2"}])
        self.assertEqual(self.sleeps, [0.5])

    def test_a_server_with_another_boot_gives_a_new_snapshot_and_no_replay(self):
        server = FakeServer(
            [[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(7)}), ("drop",)],
             [("auth",), ("send", snapshot("boot-2")), ("send", {"type": "event", "event": event(1, "boot-2")}), ("hold",)]])
        items = collect(self.follow(server), 4)
        self.assertEqual([item["kind"] for item in items], ["snapshot", "event", "snapshot", "event"])
        self.assertEqual((items[2]["reason"], items[2]["data"]["boot_id"]), ("restarted", "boot-2"))
        self.assertEqual(items[3]["event"]["sequence"], 1)
        self.assertEqual(server.event_queries, [])

    def test_when_the_server_cannot_give_every_event_it_says_so_with_a_snapshot(self):
        server = FakeServer(
            [[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(1)}), ("drop",)],
             [("auth",), ("send", snapshot()), ("hold",)]],
            [{"snapshot_required": True, "events": []}])
        items = collect(self.follow(server), 3)
        self.assertEqual([item["kind"] for item in items], ["snapshot", "event", "snapshot"])
        self.assertEqual(items[2]["reason"], "events_lost")

    def test_a_jump_in_the_sequence_fetches_what_is_missing_first(self):
        server = FakeServer(
            [[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": event(1)}), ("send", {"type": "event", "event": event(4)}), ("hold",)]],
            [{"snapshot_required": False, "events": [event(2), event(3), event(4)]}])
        items = collect(self.follow(server), 5)
        self.assertEqual([item["event"]["sequence"] for item in items[1:]], [1, 2, 3, 4])
        self.assertEqual([item["replayed"] for item in items[1:]], [False, True, True, False])

    def test_a_refused_token_is_an_error_and_is_not_retried(self):
        server = FakeServer([[("auth",), ("close", 1008)]])
        with self.assertRaises(ApiError) as refusal:
            collect(self.follow(server), 1)
        self.assertEqual((refusal.exception.status, refusal.exception.code), (401, "UNAUTHENTICATED"))
        self.assertEqual(self.sleeps, [])

    def test_the_wait_doubles_up_to_its_limit_and_the_failures_end_in_an_error(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()  # nothing listens here
        client = SynwaveClient(f"http://127.0.0.1:{port}", timeout=1, token="good")
        with self.assertRaises(OSError):
            collect(client.follow_events(backoff=(1, 3), max_failures=5, sleep=self.sleeps.append), 1)
        self.assertEqual(self.sleeps, [1, 2, 3, 3])

    def test_it_needs_a_token(self):
        with self.assertRaises(ValueError):
            collect(SynwaveClient("http://127.0.0.1:1").follow_events(), 1)


if __name__ == "__main__":
    unittest.main()
