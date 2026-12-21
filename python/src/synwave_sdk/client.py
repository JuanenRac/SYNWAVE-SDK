# =============================================================================
# SYNWAVE - python/src/synwave_sdk/client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Client of the public API: health, information, readings and the few orders a client may give.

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
        self.details = details or {}


class SynwaveClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8470", timeout: float = 5.0, token: str | None = None):
        if urlsplit(base_url).scheme not in ("http", "https"):
            raise ValueError("the server address must be http or https")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._token = token
        self._actor: str | None = None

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
        """Mute the RF output. Sending the same `command_id` again does nothing more."""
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
