# =============================================================================
# SYNWAVE - tests/test_coverage_gaps.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The WebSocket frames and handshake against a scripted socket, the read routes the other tests skip and the two
reconnection paths of the event stream that none of them reaches."""
import socket
import struct
import unittest

from synwave_sdk._websocket import MAX_MESSAGE, WebSocket, WebSocketClosed
from synwave_sdk.client import SynwaveClient

from test_events import BOOT, FakeServer, collect, event, snapshot


class ScriptedSocket:
    """Gives out what it was told in the chunks it was told, then raises what it was told at the end."""

    def __init__(self, chunks=(), end=b"", send_error=None):
        self.chunks = list(chunks)
        self.end = end
        self.sent = []
        self.send_error = send_error
        self.closed = False

    def recv(self, count):
        if self.chunks:
            return self.chunks.pop(0)
        if isinstance(self.end, BaseException):
            raise self.end
        return self.end

    def sendall(self, data):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(data)

    def close(self):
        self.closed = True


def websocket(socket_):
    ws = object.__new__(WebSocket)
    ws._socket = socket_
    ws._buffer = b""
    ws._closed = False
    return ws


def frame(opcode, payload=b"", fin=True, mask=None):
    size = len(payload)
    first = bytes([(0x80 if fin else 0) | opcode])
    flag = 0x80 if mask else 0
    if size < 126:
        head = first + bytes([flag | size])
    elif size < 65536:
        head = first + bytes([flag | 126]) + struct.pack(">H", size)
    else:
        head = first + bytes([flag | 127]) + struct.pack(">Q", size)
    if mask:
        return head + mask + bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return head + payload


def unmask(data):
    """The opcode and payload of one frame a client sent."""
    opcode = data[0] & 0x0F
    size = data[1] & 0x7F
    offset = 2
    if size == 126:
        size = struct.unpack(">H", data[2:4])[0]
        offset = 4
    elif size == 127:
        size = struct.unpack(">Q", data[2:10])[0]
        offset = 10
    mask = data[offset:offset + 4]
    body = data[offset + 4:offset + 4 + size]
    return opcode, bytes(byte ^ mask[index % 4] for index, byte in enumerate(body))


class HandshakeTest(unittest.TestCase):
    def test_an_answer_that_ends_before_the_header_is_a_lost_connection(self):
        ws = websocket(ScriptedSocket([b"HTTP/1.1 101"]))
        with self.assertRaises(WebSocketClosed) as closing:
            ws._handshake("h", "/ws")
        self.assertIsNone(closing.exception.code)

    def test_an_answer_that_never_ends_is_cut_off(self):
        ws = websocket(ScriptedSocket([b"x" * 40000, b"x" * 40000]))
        with self.assertRaises(WebSocketClosed) as closing:
            ws._handshake("h", "/ws")
        self.assertEqual(closing.exception.reason, "answer too long")

    def test_a_status_line_without_a_code_is_refused(self):
        ws = websocket(ScriptedSocket([b"garbage\r\n\r\n"]))
        with self.assertRaisesRegex(ConnectionError, "did not accept"):
            ws._handshake("h", "/ws")

    def test_a_wrong_accept_key_is_refused(self):
        ws = websocket(ScriptedSocket([b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: nope\r\n\r\n"]))
        with self.assertRaisesRegex(ConnectionError, "wrongly"):
            ws._handshake("h", "/ws")

    def test_the_request_names_the_host_and_the_target(self):
        scripted = ScriptedSocket([b"HTTP/1.1 403 Forbidden\r\n\r\n"])
        ws = websocket(scripted)
        with self.assertRaises(ConnectionError):
            ws._handshake("example:8470", "/ws?a=1")
        text = scripted.sent[0].decode()
        self.assertTrue(text.startswith("GET /ws?a=1 HTTP/1.1\r\nHost: example:8470\r\n"))
        self.assertIn("Sec-WebSocket-Version: 13", text)

    def test_the_socket_is_closed_when_the_handshake_fails(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        with self.assertRaises((OSError, WebSocketClosed)):
            WebSocket(f"ws://127.0.0.1:{listener.getsockname()[1]}/ws", timeout=0.3, idle_timeout=0.3)


class ReadingTest(unittest.TestCase):
    def test_a_timeout_is_an_idle_close(self):
        ws = websocket(ScriptedSocket(end=socket.timeout()))
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertEqual(closing.exception.reason, "idle")

    def test_an_os_error_is_a_lost_connection(self):
        ws = websocket(ScriptedSocket(end=ConnectionResetError()))
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertIsNone(closing.exception.code)
        self.assertEqual(str(closing.exception), "connection lost")

    def test_an_end_of_stream_is_a_lost_connection(self):
        ws = websocket(ScriptedSocket([frame(1, b"abc")[:3]]))
        with self.assertRaises(WebSocketClosed):
            ws.receive_text()

    def test_medium_and_long_messages_are_read(self):
        medium, long_ = "m" * 300, "l" * 70000
        ws = websocket(ScriptedSocket([frame(1, medium.encode()) + frame(1, long_.encode())]))
        self.assertEqual(ws.receive_text(), medium)
        self.assertEqual(ws.receive_text(), long_)

    def test_a_masked_frame_is_unmasked(self):
        ws = websocket(ScriptedSocket([frame(1, b"hello", mask=b"\x01\x02\x03\x04")]))
        self.assertEqual(ws.receive_text(), "hello")

    def test_fragments_are_joined_and_a_ping_between_them_is_answered(self):
        scripted = ScriptedSocket([frame(1, b"he", fin=False) + frame(9, b"p") + frame(0, b"llo")])
        ws = websocket(scripted)
        self.assertEqual(ws.receive_text(), "hello")
        self.assertEqual(unmask(scripted.sent[0]), (0xA, b"p"))

    def test_binary_and_pong_frames_are_ignored(self):
        ws = websocket(ScriptedSocket([frame(2, b"\x00\x01") + frame(0xA, b"") + frame(1, b"text")]))
        self.assertEqual(ws.receive_text(), "text")

    def test_invalid_utf8_is_replaced_not_raised(self):
        ws = websocket(ScriptedSocket([frame(1, b"a\xffb")]))
        self.assertEqual(ws.receive_text(), "a\ufffdb")

    def test_a_declared_size_above_the_limit_is_refused_before_it_is_read(self):
        ws = websocket(ScriptedSocket([bytes([0x81, 127]) + struct.pack(">Q", MAX_MESSAGE + 1)]))
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertEqual(closing.exception.code, 1009)

    def test_fragments_that_add_up_above_the_limit_are_refused(self):
        piece = b"x" * (MAX_MESSAGE // 2 + 1)
        ws = websocket(ScriptedSocket([frame(1, piece, fin=False) + frame(0, piece, fin=False)]))
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertEqual(closing.exception.code, 1009)

    def test_a_close_without_a_code_gives_none_and_is_answered(self):
        scripted = ScriptedSocket([frame(8, b"")])
        ws = websocket(scripted)
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertIsNone(closing.exception.code)
        self.assertEqual(unmask(scripted.sent[0]), (0x8, b""))
        self.assertTrue(scripted.closed)

    def test_a_close_that_cannot_be_answered_is_still_reported_with_its_code(self):
        scripted = ScriptedSocket([frame(8, struct.pack(">H", 1001) + b"going away")], send_error=BrokenPipeError())
        ws = websocket(scripted)
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertEqual((closing.exception.code, closing.exception.reason), (1001, "going away"))

    def test_a_close_reason_that_is_not_utf8_is_replaced(self):
        ws = websocket(ScriptedSocket([frame(8, struct.pack(">H", 1000) + b"\xff")]))
        with self.assertRaises(WebSocketClosed) as closing:
            ws.receive_text()
        self.assertEqual(closing.exception.reason, "\ufffd")


class SendingTest(unittest.TestCase):
    def test_every_length_class_is_masked_and_round_trips(self):
        for size in (0, 5, 125, 126, 65535, 65536):
            scripted = ScriptedSocket()
            websocket(scripted).send_text("a" * size)
            opcode, body = unmask(scripted.sent[0])
            self.assertEqual((opcode, body), (1, b"a" * size), size)
            self.assertTrue(scripted.sent[0][1] & 0x80, "a client frame has to be masked")

    def test_a_send_that_fails_is_a_lost_connection(self):
        ws = websocket(ScriptedSocket(send_error=BrokenPipeError()))
        with self.assertRaises(WebSocketClosed):
            ws.send_text("x")

    def test_close_is_idempotent_and_survives_an_os_error(self):
        class Failing(ScriptedSocket):
            def close(self):
                raise OSError("already gone")

        ws = websocket(Failing())
        ws.close()
        ws.close()
        self.assertTrue(ws._closed)


class ReadRoutesTest(unittest.TestCase):
    def test_each_read_route_asks_its_own_path(self):
        asked = []

        class Recorder(SynwaveClient):
            def _get(self, path):
                asked.append(path)
                return {"data": {"path": path}}

        client = Recorder("http://127.0.0.1:1")
        for name, path in (("capabilities", "/capabilities"), ("transmitter", "/transmitter"), ("telemetry", "/telemetry"),
                           ("alarms", "/alarms"), ("configs", "/configs"), ("system", "/system"), ("me", "/me")):
            self.assertEqual(getattr(client, name)(), {"path": "/api/v1" + path})
        self.assertEqual(len(asked), 7)

    def test_events_builds_its_query_from_what_is_given(self):
        asked = []

        class Recorder(SynwaveClient):
            def _get(self, path):
                asked.append(path)
                return {"data": {}}

        client = Recorder("http://127.0.0.1:1")
        client.events()
        client.events("b 1")
        client.events("b", 0)
        client.events(sequence=7)
        self.assertEqual(asked, ["/api/v1/events", "/api/v1/events?boot_id=b+1", "/api/v1/events?boot_id=b&sequence=0", "/api/v1/events?sequence=7"])


class FollowGapsTest(unittest.TestCase):
    def follow(self, server):
        self.sleeps = []
        client = SynwaveClient(server.url, timeout=2, token="good")
        self.addCleanup(server.close)
        return client.follow_events(sleep=lambda seconds: self.sleeps.append(seconds), idle_timeout=2)

    def test_a_reconnection_before_any_event_gives_a_snapshot_marked_reconnected(self):
        server = FakeServer([[("auth",), ("send", snapshot()), ("drop",)],
                             [("auth",), ("send", snapshot()), ("hold",)]])
        items = collect(self.follow(server), 2)
        self.assertEqual([(item["kind"], item["reason"]) for item in items], [("snapshot", "first"), ("snapshot", "reconnected")])
        self.assertEqual(server.event_queries, [])

    def test_an_event_without_a_sequence_is_passed_on_and_does_not_move_the_position(self):
        loose = event(1)
        del loose["sequence"]
        server = FakeServer([[("auth",), ("send", snapshot()), ("send", {"type": "event", "event": loose}),
                              ("send", {"type": "event", "event": event(1)}), ("hold",)]])
        items = collect(self.follow(server), 3)
        self.assertEqual([item["kind"] for item in items], ["snapshot", "event", "event"])
        self.assertNotIn("sequence", items[1]["event"])
        self.assertEqual(items[2]["event"]["sequence"], 1)
        self.assertEqual(items[1]["event"]["boot_id"], BOOT)


if __name__ == "__main__":
    unittest.main()
