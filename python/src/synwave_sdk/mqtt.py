# =============================================================================
# SYNWAVE - python/src/synwave_sdk/mqtt.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Reads what SYNWAVE-SERVER publishes on its MQTT topics, as the AsyncAPI contract of the server describes it.

The SDK has no MQTT library of its own and opens no connection: connect with the client you already use, call
`subscribe_all` with its subscribe function and give every message to `MqttFollower.feed`. The server only publishes: nothing
is ever published from here, and no item leads to transmission.

`feed` returns a list of dictionaries with a `kind`:

* `status`: the status of the server (`ok`, or `offline` from its last will) with `contract`, the version of the MQTT contract
  it speaks (None from a server that does not say it). An `offline` means the server is gone. A status of another major version
  is `invalid`: this reader cannot follow that server.
* `event`: an event, once and in order; `replayed` is true when it was fetched after a jump in the sequence.
* `gap`: events may have been lost, with `reason` `restarted` (another `boot_id`) or `events_lost`. Read the state again.
* `alarms` and `telemetry`: the active alarms and the readings of one sampling.
* `invalid`: a message that does not match the contract, with the `reason`. It is never raised, so one bad message does not stop a stream.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable

# Topic, quality of service and whether the server retains it, as in the contract. Only the status is retained: a retained
# reading would look current after the server is gone.
TOPICS: dict[str, tuple[str, int, bool]] = {
    "status": ("synwave/server/status", 1, True),
    "events": ("synwave/server/events", 1, False),
    "alarms": ("synwave/server/alarms", 1, False),
    "telemetry": ("synwave/server/telemetry", 0, False),
}
_BY_TOPIC = {topic: name for name, (topic, _qos, _retain) in TOPICS.items()}
# Major version of the MQTT contract this reader follows; any minor version of it only adds to it.
CONTRACT_MAJOR = 1
_CONTRACT = re.compile(r"([0-9]+)\.[0-9]+")
_EVENT_FIELDS = ("event_id", "event_type", "severity", "source", "timestamp_utc", "boot_id")


def subscribe_all(subscribe: Callable[[str, int], object]) -> None:
    """Subscribes to the four topics with the quality of service of the contract. `subscribe(topic, qos)` is the one of your client."""
    for topic, qos, _retain in TOPICS.values():
        subscribe(topic, qos)


def _text(value: object, name: str) -> str | None:
    return None if isinstance(value, str) and value else f"{name} must be a text"


def _check(name: str, body: dict) -> str | None:
    if name == "status":
        if body.get("status") not in ("ok", "offline"):
            return "status must be ok or offline"
        if body.get("transmit") != "inhibited":
            return "transmit must be inhibited"
        if "contract" in body:
            version = _CONTRACT.fullmatch(body["contract"]) if isinstance(body["contract"], str) else None
            if version is None or int(version[1]) != CONTRACT_MAJOR:
                return "this version of the MQTT contract is not supported"
        return _text(body.get("service"), "service") or _text(body.get("version"), "version")
    if name == "events":
        for field in _EVENT_FIELDS:
            if not isinstance(body.get(field), str) or not body[field]:
                return f"{field} must be a text"
        number = body.get("sequence")
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            return "sequence must be a whole number"
        return None
    for field in ("boot_id", "timestamp_utc"):
        if not isinstance(body.get(field), str) or not body[field]:
            return f"{field} must be a text"
    key = "alarms" if name == "alarms" else "readings"
    items = body.get(key)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return f"{key} must be a list of objects"
    return None


class MqttFollower:
    """Turns the messages of the topics into items, and keeps the `boot_id` and the sequence to notice lost events.

    MQTT cannot replay what was missed. Give `fetch_events` (the `events` method of the client) to fetch them from the API after
    a jump in the sequence of the same boot; without it, or when the server cannot give them all, a `gap` is reported instead.
    """

    def __init__(self, fetch_events: Callable[[str, int], dict] | None = None):
        self._fetch = fetch_events
        self.boot_id: str | None = None
        self.sequence: int | None = None

    def feed(self, topic: str, payload: bytes | str, retain: bool = False) -> list[dict]:
        name = _BY_TOPIC.get(topic)
        if name is None:
            return []

        def invalid(reason: str) -> list[dict]:
            return [{"kind": "invalid", "topic": topic, "reason": reason}]

        if retain and not TOPICS[name][2]:
            return invalid("retained message on a topic the server never retains")
        try:
            body = json.loads(payload)
        except (ValueError, TypeError):
            return invalid("the payload is not JSON")
        if not isinstance(body, dict):
            return invalid("the payload is not an object")
        problem = _check(name, body)
        if problem is not None:
            return invalid(problem)
        if name == "status":
            return [{"kind": "status", "status": body["status"], "service": body["service"], "version": body["version"], "contract": body.get("contract")}]
        if name == "events":
            return self._event(body)
        if name == "alarms":
            return [{"kind": "alarms", "boot_id": body["boot_id"], "timestamp_utc": body["timestamp_utc"], "alarms": body["alarms"]}]
        return [{"kind": "telemetry", "boot_id": body["boot_id"], "timestamp_utc": body["timestamp_utc"], "readings": body["readings"]}]

    def _event(self, event: dict) -> list[dict]:
        out: list[dict] = []
        number = event["sequence"]
        if self.boot_id is not None and event["boot_id"] != self.boot_id:
            out.append({"kind": "gap", "reason": "restarted"})
            self.boot_id, self.sequence = event["boot_id"], None
        elif self.boot_id is None:
            self.boot_id = event["boot_id"]
        if self.sequence is not None:
            if number <= self.sequence:
                return out
            if number > self.sequence + 1:
                out.extend(self._catch_up(number))
        self.sequence = number
        out.append({"kind": "event", "event": event, "replayed": False})
        return out

    def _catch_up(self, upto: int) -> list[dict]:
        if self._fetch is None or self.boot_id is None or self.sequence is None:
            return [{"kind": "gap", "reason": "events_lost"}]
        try:
            answer = self._fetch(self.boot_id, self.sequence)
        except Exception:  # the stream goes on; the caller reads the state again
            return [{"kind": "gap", "reason": "events_lost"}]
        if not isinstance(answer, dict) or answer.get("snapshot_required"):
            return [{"kind": "gap", "reason": "events_lost"}]
        out: list[dict] = []
        hole = False
        for missed in answer.get("events") or []:
            number = missed.get("sequence") if isinstance(missed, dict) else None
            if isinstance(number, int) and not isinstance(number, bool) and self.sequence < number < upto:
                hole = hole or number != self.sequence + 1
                self.sequence = number
                out.append({"kind": "event", "event": missed, "replayed": True})
        if hole or self.sequence + 1 != upto:
            out.append({"kind": "gap", "reason": "events_lost"})
        return out
