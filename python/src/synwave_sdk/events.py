# =============================================================================
# SYNWAVE - python/src/synwave_sdk/events.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Follows the events and the readings of the server over the WebSocket and reconnects without losing events.

The channel only publishes: nothing is sent to the server but the token, and no item leads to transmission.

`follow` is a generator of dictionaries with a `kind`:

* `snapshot`: the state, with `reason` `first`, `restarted` (the server has another `boot_id`), `reconnected` (no event had been seen yet)
  or `events_lost` (the server could not give every event after the last one seen). Read the state again from `data`.
* `event`: an event, in order and once; `replayed` is true when it comes from the events missed while disconnected.
* `telemetry`: the readings of one sampling, with the `fm` and `dab` snapshots when the server sends them.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from urllib.parse import urlsplit, urlunsplit

from ._websocket import WebSocket, WebSocketClosed


def _websocket_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    return urlunsplit(("wss" if parts.scheme == "https" else "ws", parts.netloc, "/ws", "", ""))


def follow(client, *, backoff: tuple[float, float] = (0.5, 30.0), max_failures: int | None = None,
           idle_timeout: float = 30.0, sleep: Callable[[float], None] = time.sleep,
           connect: Callable[[str, float], WebSocket] | None = None) -> Iterator[dict]:
    """Follow the server until the generator is closed. A connection that drops is reopened after a wait that doubles from
    `backoff[0]` to `backoff[1]` seconds; after `max_failures` failures in a row (None: never) the last error is raised.

    A token the server refuses raises `ApiError` UNAUTHENTICATED and is not retried. `idle_timeout` is how long the channel may be
    silent: the server sends a reading at every sampling, so a longer silence means the connection is dead.
    """
    from .client import ApiError

    token = client._token
    if token is None:
        raise ValueError("following the events needs a token")
    url = _websocket_url(client.base_url)
    opener = connect or (lambda address, wait: WebSocket(address, wait, idle_timeout))
    boot_id: str | None = None
    sequence: int | None = None
    failures = 0
    delay = backoff[0]
    while True:
        socket = None
        try:
            socket = opener(url, client.timeout)
            socket.send_text(json.dumps({"type": "auth", "token": token}))
            while True:
                message = _parse(socket.receive_text())
                kind = message.get("type")
                if kind == "snapshot":
                    data = message.get("data")
                    if not isinstance(data, dict):
                        continue  # a state that is not an object cannot be followed; wait for a real one
                    failures = 0
                    delay = backoff[0]
                    snapshot_boot = data.get("boot_id")
                    reason = None
                    replay: list[dict] = []
                    if boot_id is None:
                        reason = "first"
                    elif snapshot_boot != boot_id:
                        reason = "restarted"
                    elif sequence is None:
                        reason = "reconnected"
                    else:
                        missed = client.events(boot_id, sequence)
                        if missed.get("snapshot_required"):
                            reason = "events_lost"
                        else:
                            replay = list(missed.get("events") or [])
                    if reason is not None:
                        boot_id, sequence = snapshot_boot, None
                        yield {"kind": "snapshot", "reason": reason, "data": data}
                    for event in replay:
                        sequence = event["sequence"]
                        yield {"kind": "event", "event": event, "replayed": True}
                elif kind == "event" and isinstance(message.get("event"), dict) and boot_id is not None:
                    event = message["event"]
                    if event.get("boot_id") != boot_id:
                        # Another boot slipped in between: nothing known about it is reliable, read the state again.
                        raise WebSocketClosed(None, "boot changed")
                    number = event.get("sequence")
                    if sequence is not None and isinstance(number, int):
                        if number <= sequence:
                            continue
                        if number > sequence + 1:
                            for missed_event in client.events(boot_id, sequence).get("events") or []:
                                if missed_event["sequence"] < number:
                                    sequence = missed_event["sequence"]
                                    yield {"kind": "event", "event": missed_event, "replayed": True}
                    if isinstance(number, int):
                        sequence = number
                    yield {"kind": "event", "event": event, "replayed": False}
                elif kind == "telemetry" and boot_id is not None:
                    item = {"kind": "telemetry", "readings": message.get("readings") or []}
                    item.update({key: message[key] for key in ("fm", "dab") if isinstance(message.get(key), list)})
                    yield item
        except WebSocketClosed as closing:
            if closing.code == 1008:
                raise ApiError(401, "UNAUTHENTICATED", "the server closed the channel: " + closing.reason) from None
            error: Exception = closing
        except (OSError, ConnectionError) as failure:
            error = failure
        finally:
            if socket is not None:
                socket.close()
        failures += 1
        if max_failures is not None and failures >= max_failures:
            raise error
        sleep(delay)
        delay = min(delay * 2, backoff[1])


def _parse(text: str) -> dict:
    try:
        message = json.loads(text)
    except ValueError:
        return {}
    return message if isinstance(message, dict) else {}
