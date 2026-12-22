# =============================================================================
# SYNWAVE - python/src/synwave_sdk/_websocket.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The little of a WebSocket client (RFC 6455) that the event stream needs, with the standard library only.

Text messages in both directions, answers to ping, the close frame, messages in fragments. No extensions and no compression.
"""
from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
from urllib.parse import urlsplit

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 4 * 1024 * 1024


def tls_context() -> ssl.SSLContext:
    """The TLS context of a wss connection: certificates and host name checked, TLS 1.2 as the lowest version."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class WebSocketClosed(Exception):
    """The connection ended. `code` is the close code of the server, or None when it just dropped."""

    def __init__(self, code: int | None = None, reason: str = ""):
        super().__init__(f"closed {code}: {reason}" if code is not None else "connection lost")
        self.code = code
        self.reason = reason


class WebSocket:
    def __init__(self, url: str, timeout: float = 5.0, idle_timeout: float = 30.0):
        parts = urlsplit(url)
        if parts.scheme not in ("ws", "wss"):
            raise ValueError("the WebSocket address must be ws or wss")
        self._buffer = b""
        self._closed = False
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        host = parts.hostname or ""
        raw = socket.create_connection((host, port), timeout=timeout)
        try:
            self._socket = tls_context().wrap_socket(raw, server_hostname=host) if parts.scheme == "wss" else raw
            self._handshake(parts.netloc, (parts.path or "/") + (("?" + parts.query) if parts.query else ""))
        except BaseException:
            raw.close()
            raise
        self._socket.settimeout(idle_timeout)

    def _handshake(self, netloc: str, target: str) -> None:
        key = base64.b64encode(os.urandom(16))
        request = (f"GET {target} HTTP/1.1\r\nHost: {netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key.decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self._socket.sendall(request.encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self._socket.recv(4096)
            if not chunk:
                raise WebSocketClosed()
            data += chunk
            if len(data) > 65536:
                raise WebSocketClosed(None, "answer too long")
        head, _, rest = data.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        if len(lines[0].split(" ")) < 2 or lines[0].split(" ")[1] != "101":
            raise ConnectionError(f"the server did not accept the WebSocket: {lines[0]}")
        headers = {name.strip().lower(): value.strip() for name, _, value in (line.partition(":") for line in lines[1:])}
        expected = base64.b64encode(hashlib.sha1(key + GUID).digest()).decode()
        if headers.get("sec-websocket-accept") != expected:
            raise ConnectionError("the server answered the WebSocket handshake wrongly")
        self._buffer = rest

    def _read(self, count: int) -> bytes:
        while len(self._buffer) < count:
            try:
                chunk = self._socket.recv(65536)
            except (socket.timeout, TimeoutError):
                raise WebSocketClosed(None, "idle") from None
            except OSError:
                raise WebSocketClosed() from None
            if not chunk:
                raise WebSocketClosed()
            self._buffer += chunk
        data, self._buffer = self._buffer[:count], self._buffer[count:]
        return data

    def _send(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        size = len(payload)
        head = bytes([0x80 | opcode])
        if size < 126:
            head += bytes([0x80 | size])
        elif size < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", size)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        try:
            self._socket.sendall(head + mask + masked)
        except OSError:
            raise WebSocketClosed() from None

    def send_text(self, text: str) -> None:
        self._send(0x1, text.encode())

    def receive_text(self) -> str:
        """The next text message. Raises WebSocketClosed when the connection ends."""
        message = b""
        while True:
            first, second = self._read(2)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            if size > MAX_MESSAGE:
                raise WebSocketClosed(1009, "message too big")
            mask = self._read(4) if second & 0x80 else None
            payload = self._read(size)
            if mask is not None:
                payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            if opcode == 0x8:
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else None
                try:
                    self._send(0x8, payload[:2])
                except WebSocketClosed:
                    pass
                self.close()
                raise WebSocketClosed(code, payload[2:].decode("utf-8", "replace"))
            if opcode == 0x9:
                self._send(0xA, payload)
            elif opcode in (0x0, 0x1):
                message += payload
                if len(message) > MAX_MESSAGE:
                    raise WebSocketClosed(1009, "message too big")
                if first & 0x80:
                    return message.decode("utf-8", "replace")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._socket.close()
        except OSError:
            pass
