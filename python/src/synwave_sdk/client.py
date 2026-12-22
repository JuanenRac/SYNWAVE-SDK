# =============================================================================
# SYNWAVE - python/src/synwave_sdk/client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Client of the public API: health, information, readings, configuration transactions and the few orders a client may give.

There is no call that arms or starts a transmission: the API has no such route.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


class ApiError(Exception):
    """The server refused a request. `code` is the API code, `status` the HTTP status."""

    def __init__(self, status: int, code: str, message: str = "", retryable: bool = False, details: dict | None = None):
        super().__init__(f"{status} {code}: {message}" if message else f"{status} {code}")
        self.status = status
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details if isinstance(details, dict) else {}

    @property
    def blockers(self) -> list[str]:
        """The safety conditions that do not hold, when the server answered INTERLOCK_OPEN (423); empty otherwise."""
        found = self.details.get("blockers")
        return [str(item) for item in found] if isinstance(found, list) else []


def mute_status(view: object) -> str:
    """What may be said of the request to mute: REQUESTED, CONFIRMED, UNCONFIRMED or UNKNOWN.

    Takes a transmitter view, or anything that carries one: what `transmitter()` or `system()` return, the `data` of a
    snapshot, or the answer of `inhibit_rf()`. UNKNOWN whenever the server does not say (no request, or a server that does
    not track it) or says something not understood, and it is never to be read as muted. CONFIRMED is kept only while the
    RF condition of the same view says muted too.
    """
    for key in ("resource", "transmitter"):
        if isinstance(view, dict) and isinstance(view.get(key), dict):
            view = view[key]
    if not isinstance(view, dict) or not isinstance(view.get("mute_request"), dict):
        return "UNKNOWN"
    status = view["mute_request"].get("status")
    if status == "CONFIRMED" and view.get("rf_condition") not in ("MUTED", "FAULT-MUTED"):
        return "UNCONFIRMED"
    return status if status in ("REQUESTED", "CONFIRMED", "UNCONFIRMED") else "UNKNOWN"


class SynwaveClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8470", timeout: float = 5.0, token: str | None = None):
        if urlsplit(base_url).scheme not in ("http", "https"):
            raise ValueError("the server address must be http or https")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._token = token
        self._actor: str | None = None

    def follow_events(self, **options):
        """Follow the events and the readings over the WebSocket, and reconnect without losing events; see `events.follow`."""
        from .events import follow

        return follow(self, **options)

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"Accept": "application/json"}
        data = None
        if self._token is not None:
            headers["Authorization"] = "Bearer " + self._token
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except HTTPError as refusal:
            raise _api_error(refusal) from None

    def _get(self, path: str) -> dict:
        return self._request("GET", path)

    def health(self) -> dict:
        return self._get("/api/health")

    def info(self) -> dict:
        return self._get("/api/info")

    def _data(self, path: str) -> dict:
        return self._get("/api/v1" + path)["data"]

    def me(self) -> dict:
        """Who the token is and what its role may do."""
        return self._data("/me")

    def system(self) -> dict:
        return self._data("/system")

    def capabilities(self) -> dict:
        return self._data("/capabilities")

    def transmitter(self) -> dict:
        return self._data("/transmitter")

    def telemetry(self) -> dict:
        return self._data("/telemetry")

    def alarms(self) -> dict:
        return self._data("/alarms")

    def configs(self) -> dict:
        return self._data("/configs")

    def events(self, boot_id: str | None = None, sequence: int | None = None) -> dict:
        """Events after `sequence` of the boot `boot_id`; without both, a snapshot."""
        query = {}
        if boot_id is not None:
            query["boot_id"] = boot_id
        if sequence is not None:
            query["sequence"] = str(sequence)
        return self._data("/events" + ("?" + urlencode(query) if query else ""))

    def operation(self, operation_id: str) -> dict:
        """The recorded answer of a command: `operation_id` comes from `data["command"]` of the answer to that command."""
        return self._data(f"/operations/{quote(operation_id, safe='')}")

    def audit_events(self) -> dict:
        """The audit trail of commands, oldest first (`["entries"]`). The role of the token needs the audit permission."""
        return self._data("/audit/events")

    def config_transaction(self, txn_id: str) -> dict:
        """The transaction as the server holds it."""
        return self._data(f"/config-transactions/{quote(txn_id, safe='')}")

    def create_config_transaction(self, settings: dict, txn_id: str | None = None, base_generation: int | None = None,
                                  reason: str | None = None, command_id: str | None = None) -> dict:
        """Open a transaction that sets `settings`, a flat dictionary of numbers, texts and booleans.

        It builds on `base_generation`, by default the one the server has now; if another transaction completes first, a later
        step is refused with STALE_REVISION. The identifier of the transaction is in `["resource"]["txn_id"]` of the answer.
        Completing it changes parameters only: nothing arms or transmits.
        """
        if base_generation is None:
            base_generation = self.system()["config_generation"]
        txn_id = txn_id or "txn-" + uuid.uuid4().hex[:16]
        return self._command("/config-transactions", "config.create", "config", reason,
                             {"txn_id": txn_id, "base_generation": base_generation, "settings": settings}, command_id)

    def _step(self, txn_id: str, step: str, reason: str | None, command_id: str | None) -> dict:
        return self._command(f"/config-transactions/{quote(txn_id, safe='')}/{step}", f"config.{step}", txn_id, reason, None, command_id)

    def stage_config_transaction(self, txn_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        return self._step(txn_id, "stage", reason, command_id)

    def validate_config_transaction(self, txn_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        """A failed validation is INCOMPATIBLE_HARDWARE (422); `details["report"]` says why."""
        return self._step(txn_id, "validate", reason, command_id)

    def prepare_config_transaction(self, txn_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        return self._step(txn_id, "prepare", reason, command_id)

    def commit_config_transaction(self, txn_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        """Apply a prepared transaction. When a safety condition does not hold the server answers INTERLOCK_OPEN (423):
        the `ApiError` lists them in `blockers` and nothing is applied."""
        return self._step(txn_id, "commit", reason, command_id)

    def abort_config_transaction(self, txn_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        """Discard a transaction that is not complete."""
        return self._step(txn_id, "abort", reason, command_id)

    discard_config_transaction = abort_config_transaction

    def _command(self, path: str, action: str, target: str, reason: str | None = None,
                 parameters: dict | None = None, command_id: str | None = None) -> dict:
        if self._actor is None:
            self._actor = self.me()["actor"]
        body: dict = {
            "command_id": command_id or str(uuid.uuid4()),
            "actor": self._actor,
            "target": target,
            "action": action,
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        }
        if reason:
            body["reason"] = reason
        if parameters:
            body["parameters"] = parameters
        return self._request("POST", "/api/v1" + path, body)["data"]

    def inhibit_rf(self, reason: str | None = None, command_id: str | None = None) -> dict:
        """Ask to mute the RF output. It is only a request: `mute_status()` says whether it was confirmed.

        Sending the same `command_id` again does nothing more.
        """
        return self._command("/rf/inhibit", "rf.inhibit", "rf", reason, None, command_id)

    def acknowledge_alarm(self, alarm_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        return self._command(f"/alarms/{quote(alarm_id, safe='')}/acknowledge", "alarm.acknowledge", alarm_id,
                             reason, None, command_id)

    def clear_fault(self, alarm_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        """Clear a latched fault. The server checks that the role may."""
        return self._command("/maintenance/clear-fault", "fault.clear", alarm_id, reason,
                             {"alarm_id": alarm_id}, command_id)


def _api_error(refusal: HTTPError) -> ApiError:
    try:
        error = json.load(refusal)["error"]
        return ApiError(refusal.code, str(error["code"]), str(error.get("message", "")),
                        bool(error.get("retryable", False)), error.get("details"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return ApiError(refusal.code, "UNKNOWN")
    finally:
        refusal.close()
