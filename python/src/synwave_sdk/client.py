# =============================================================================
# SYNWAVE - python/src/synwave_sdk/client.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Client of the public API: health, information, readings, configuration transactions and the few orders a client may give,
and of the routes of the machine: signing in, the own account, users, backups and updates.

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
    def reason(self) -> str:
        """Why an account, backup or update route refused (`code_required`, `bad_code`, `disabled` and so on); empty otherwise."""
        found = self.details.get("reason")
        return found if isinstance(found, str) else ""

    @property
    def licensed_limit_db(self) -> float | None:
        """The licensed limit of the output level, when a level above it was refused (`reason` = `above_licensed_limit`);
        None otherwise. Nothing of the refused change was applied."""
        found = self.details.get("licensed_limit_db")
        return found if self.reason == "above_licensed_limit" and type(found) in (int, float) else None

    @property
    def setting_errors(self) -> list[dict]:
        """Why each setting of a refused change was refused (`setting`, `code`, `reason`); empty otherwise."""
        found = self.details.get("errors")
        return [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []

    @property
    def blockers(self) -> list[str]:
        """The safety conditions that do not hold, when the server answered INTERLOCK_OPEN (423); empty otherwise."""
        found = self.details.get("blockers")
        return [str(item) for item in found] if isinstance(found, list) else []


# The channel modes the server accepts for a station; which of them a codec takes is in the report of `stations()`.
CHANNEL_MODES = ("stereo", "mono", "joint_stereo", "dual_mono", "parametric_stereo")
# The profiles of the RDS editor, the value of the preference `rds_profile`. A profile only chooses what a client shows: `rds2`
# shows what `complete` does and the RDS2 part, the other four hide it. It grants nothing and switches nothing on; a server
# that does not take `rds2` refuses that preference, and the client keeps the choice for its session.
RDS_PROFILES = ("basic", "intermediate", "advanced", "complete", "rds2")
# The functions of the multiplex editor that can be switched off.
STATION_SWITCHES = ("edit", "ensemble", "order", "setups", "output", "preview", "listen", "monitor", "levels", "network", "sources")


def channel_modes(view: object, codec: str) -> list[str]:
    """The channel modes the station service takes for `codec` (`dab+` or `dab`), from the answer of `stations()`.
    Empty when the service does not say: then `channel_mode` must not be sent, and the audio goes out as the service
    makes it (stereo)."""
    report = view.get("report") if isinstance(view, dict) else None
    modes = report.get("channel_modes") if isinstance(report, dict) else None
    found = modes.get(codec) if isinstance(modes, dict) else None
    return [mode for mode in found if mode in CHANNEL_MODES] if isinstance(found, list) else []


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


def transmit_order_status(view: object) -> str:
    """What may be said of the last arm or activate: REQUESTED, CONFIRMED, UNCONFIRMED, REFUSED or UNKNOWN.

    Takes what `mute_status()` takes. UNKNOWN whenever the server does not say, and only CONFIRMED is a yes.
    """
    for key in ("resource", "transmitter"):
        if isinstance(view, dict) and isinstance(view.get(key), dict):
            view = view[key]
    request = view.get("tx_request") if isinstance(view, dict) else None
    status = request.get("status") if isinstance(request, dict) else None
    return status if status in ("REQUESTED", "CONFIRMED", "UNCONFIRMED", "REFUSED") else "UNKNOWN"


def confirmation_id(view: object) -> str | None:
    """The identifier that the first step of an installation or a return answers; None when the order was already taken."""
    found = view.get("confirmation") if isinstance(view, dict) else None
    identifier = found.get("id") if isinstance(found, dict) else None
    return identifier if isinstance(identifier, str) else None


def _levels_query(kinds: list[str] | None, ids: list[str] | None, rate: int | None = None) -> str:
    query = {name: ",".join(value) for name, value in (("kinds", kinds), ("ids", ids)) if value}
    if rate is not None:
        query["rate"] = str(int(rate))
    return "?" + urlencode(query) if query else ""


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

    def _request(self, method: str, path: str, body: dict | None = None, *, raw: bytes | None = None,
                 extra: dict | None = None, timeout: float | None = None) -> dict:
        headers = {"Accept": "application/json", **(extra or {})}
        data = raw
        if raw is not None:
            headers["Content-Type"] = "application/octet-stream"
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        if self._token is not None:
            # Unredirected: a redirection must not carry the token to another address.
            request.add_unredirected_header("Authorization", "Bearer " + self._token)
        try:
            with urlopen(request, timeout=self.timeout if timeout is None else timeout) as response:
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

    def clock(self) -> dict:
        """The time reference and, in `ocxo`, the used share of the tuning range of the oven oscillator and the date
        it is expected to run out (each None when it cannot be told). Simulation; needs a SYNWAVE-SERVER that has the
        route."""
        return self._data("/clock")

    def level_ceiling(self) -> dict:
        """The stored ceiling of the output level; `level_dbm` is None while none was set. Simulation."""
        return self._data("/transmitter/level-ceiling")

    def equipment(self) -> dict:
        """What the unit is for, its power model and the `features`, `outputs` and `setting_groups` to show. A server
        without this route has every function."""
        return self._data("/equipment")

    def telemetry(self) -> dict:
        return self._data("/telemetry")

    def fm_telemetry(self) -> dict:
        """One snapshot for each FM channel (`channels`): levels, processing, multiplex signal and RDS. Each says its `origin`."""
        return self._data("/telemetry/fm")

    def dab_telemetry(self) -> dict:
        """One snapshot for each DAB channel (`channels`): ensemble, services, FIC, MSC, ETI, EDI and errors, with its `origin`."""
        return self._data("/telemetry/dab")

    def outputs(self) -> dict:
        """Every FM station and DAB multiplex at once (`fm`, `dab`), each with its `channel` and whether it is enabled."""
        return self._data("/outputs")

    def dab_multiplex(self, channel: int | None = None) -> dict:
        """Whether a multiplex can be applied to the DAB chain service and what became of the last one (`state`).
        `channel` chooses the multiplex; without it, the first."""
        return self._data("/dab/multiplex" if channel is None else f"/dab/multiplex?channel={int(channel)}")

    def apply_dab_multiplex(self, multiplex: str, confirm: bool = False, reason: str | None = None,
                            command_id: str | None = None, channel: int | None = None) -> dict:
        """Hand the text of `multiplex.conf` to the DAB chain service; pass `confirm` True only after the person
        confirmed it. The answer says pending: read `dab_multiplex()` for the result. Simulation; nothing is transmitted."""
        return self._command("/dab/multiplex", "multiplex.apply", "multiplex", reason,
                             {"multiplex": multiplex, "confirm": confirm, **({} if channel is None else {"channel": channel})},
                             command_id)

    def revert_dab_multiplex(self, confirm: bool = False, reason: str | None = None, command_id: str | None = None,
                             channel: int | None = None) -> dict:
        """Go back to the multiplex that ran before the last one kept, with the same confirmation."""
        return self._command("/dab/multiplex/revert", "multiplex.revert", "multiplex", reason,
                             {"confirm": confirm, **({} if channel is None else {"channel": channel})}, command_id)

    def quantity_catalog(self) -> dict:
        """Names, units, ranges and default limits of every `metric_id` a reading may carry."""
        return self._data("/telemetry/catalog")

    def history(self, metric_id: str, instance: str | None = None, start: str | None = None, end: str | None = None,
                limit: int | None = None) -> dict:
        """The readings kept of one quantity (`points`) between two UTC times; by default the last hour. A point without a
        valid figure is None."""
        query = {"metric_id": metric_id}
        for name, value in (("instance", instance), ("from", start), ("to", end), ("limit", limit)):
            if value is not None:
                query[name] = str(value)
        return self._data("/history?" + urlencode(query))

    def export_history(self, metric_ids: list | None = None, start: str | None = None, end: str | None = None) -> dict:
        """The history as CSV text (`csv`, with `filename`, `rows` and `truncated`); all quantities unless `metric_ids`."""
        query = {}
        if metric_ids:
            query["metric_id"] = ",".join(metric_ids)
        if start is not None:
            query["from"] = start
        if end is not None:
            query["to"] = end
        return self._data("/history/export" + ("?" + urlencode(query) if query else ""))

    def analyzer(self) -> dict:
        """State of the link with the RF analyzer, its channel figures and the DAB `mask`. `reading` is None when it does
        not answer. Levels are relative and uncalibrated."""
        return self._data("/analyzer")

    def analyzer_spectrum(self) -> dict:
        return self._data("/analyzer/spectrum")

    def analyzer_waterfall(self, rows: int | None = None, cols: int | None = None) -> dict:
        """Waterfall of the analyzer. `rows` (1 to 600) keeps only the newest rows and `cols` (1 to 16384) reduces each
        row, keeping the strongest level of each stretch. Without them the answer can take several MiB."""
        query = {name: value for name, value in (("rows", rows), ("cols", cols)) if value is not None}
        return self._data("/analyzer/waterfall" + ("?" + urlencode(query) if query else ""))

    def analyzer_fm(self) -> dict:
        """FM figures of the analyzer: deviation, pilot, composite spectrum and RDS."""
        return self._data("/analyzer/fm")

    def analyzer_dab(self) -> dict:
        """DAB figures of the analyzer: synchronisation, occupancy, MER, mask and multiplex."""
        return self._data("/analyzer/dab")

    def settings(self) -> dict:
        """The settings in force (`values`), their `generation`, `rf_off` and `can_rollback`."""
        return self._data("/settings")

    def settings_catalog(self) -> dict:
        """Type, range, factory value, permission and names of every setting."""
        return self._data("/settings/catalog")

    def write_settings(self, changes: dict, base_generation: int | None = None, confirm: bool = False,
                       reason: str | None = None, command_id: str | None = None) -> dict:
        """Change settings; all are applied or none, and `details["errors"]` of the `ApiError` says why.

        A change that is not live needs `confirm` True. It builds on `base_generation`, by default the one in force
        (STALE_REVISION when it has moved). Nothing here arms or transmits.
        """
        return self._settings_command("/settings", "settings.write", {"changes": changes}, base_generation, confirm,
                                      reason, command_id)

    def rollback_settings(self, base_generation: int | None = None, confirm: bool = False, reason: str | None = None,
                          command_id: str | None = None) -> dict:
        """Go back to the values before the last change, with the same checks and the same `confirm`."""
        return self._settings_command("/settings/rollback", "settings.rollback", {}, base_generation, confirm, reason,
                                      command_id)

    def _settings_command(self, path: str, action: str, parameters: dict, base_generation: int | None, confirm: bool,
                          reason: str | None, command_id: str | None) -> dict:
        if base_generation is None:
            base_generation = self.system()["config_generation"]
        parameters = {"base_generation": base_generation, **parameters}
        if confirm:
            parameters["confirm"] = True
        return self._command(path, action, "settings", reason, parameters, command_id)

    def alarms(self) -> dict:
        return self._data("/alarms")

    def notifications(self) -> dict:
        """The channels that tell of alarms: which are on, what waits and how the last attempt went."""
        return self._data("/notifications")

    def test_notification(self, channel: str, reason: str | None = None, command_id: str | None = None) -> dict:
        """Queue a test notice on `channel` (webhook, syslog, email or telegram). For an administrator."""
        return self._command("/notifications/test", "notifications.test", channel, reason, {"channel": channel}, command_id)

    def preflight(self) -> dict:
        """What holds and what blocks before putting the unit to work (`checks`, `ready`); it cannot arm."""
        return self._data("/preflight")

    def monthly_report(self, month: str | None = None) -> dict:
        """The figures of one UTC month (`2030-01`), by default the current one; a figure without data is None."""
        return self._data("/reports/monthly" + ("" if month is None else "?" + urlencode({"month": month})))

    def preferences(self) -> dict:
        """Language, theme and units of the caller, with the choices there are."""
        return self._data("/preferences")

    def write_preferences(self, changes: dict, reason: str | None = None, command_id: str | None = None) -> dict:
        """Change the preferences named in `changes`; the rest stays."""
        return self._command("/preferences", "preferences.write", "preferences", reason, {"changes": changes}, command_id)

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

    def audit_export(self) -> dict:
        """The audit as a JSONL file (`["jsonl"]`) with its newest hash, the SHA-256 of the file and, when the unit has a
        signing key, an Ed25519 signature. The export is written to the audit. The token needs the audit permission."""
        return self._data("/audit/export")

    def verify_audit_trail(self) -> dict:
        """Whether the hash chain of the audit is whole (`["intact"]`) and where it breaks (`["broken_at"]`); it repairs
        nothing. The role of the token needs the audit permission."""
        return self._data("/audit/verify")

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

    # The routes below are about the machine and its users, not about the radio: they are not under /api/v1.
    # None of them arms, unmutes or transmits.

    def _machine(self, method: str, path: str, body: dict | None = None, **options) -> dict:
        return self._request(method, "/api" + path, body, **options)["data"]

    def login(self, user: str, password: str, code: str | None = None) -> dict:
        """Sign in with a password; the session token it answers is used by every later call of this client.

        With the second factor on, the server refuses with `reason` = `code_required` until `code` is given.
        The session ends at `logout()`, when it expires, when the server restarts or when the user is changed.
        """
        body = {"user": user, "password": password}
        if code is not None:
            body["code"] = code
        data = self._machine("POST", "/auth/login", body, timeout=self._keyed())
        self._token, self._actor = data["token"], None
        return data

    def logout(self) -> None:
        """End the session and forget its token."""
        self._machine("POST", "/auth/logout", {})
        self._token, self._actor = None, None

    def set_pin(self, password: str, pin: str | None) -> None:
        """Set the own PIN (6 to 12 digits) for the screen of the equipment, or remove it with None. Needs the password.

        The server refuses a new PIN with `reason` = `panel_pin_off` unless it is set to accept PINs.
        """
        self._machine("POST", "/auth/pin", {"password": password, "pin": pin}, timeout=self._keyed())

    def pin_login(self, user: str, pin: str) -> dict:
        """A short session for a person at the screen of the equipment, asked with the token of the screen (this client).

        This client keeps its own token. Use `token` of the answer in another client: `SynwaveClient(url, token=...)`.
        The session reaches `/api/v1`, `pin_touch()` and `logout()` only and never administers. It arms and transmits only
        where the server is set to allow that from the screen (`arm` of `panel()`).
        """
        return self._machine("POST", "/auth/pin-login", {"user": user, "pin": pin}, timeout=self._keyed())

    def panel(self) -> dict:
        """What the screen of the equipment needs before anybody signs in: `pin` (PIN sign in is on), `arm` (such a session
        may arm and transmit), `idle_s` (seconds without anybody that end it) and `commissioned` (the unit was set up).
        """
        return self._machine("GET", "/auth/panel")

    def pin_touch(self) -> dict:
        """Say that the person of this PIN session is still at the screen; answers `idle_s`. Only a PIN session may."""
        return self._machine("POST", "/auth/pin-touch", {})

    def account(self) -> dict:
        """Who is signed in: `actor`, `role`, `kind` (`user` or `token`) and `two_factor`."""
        return self._machine("GET", "/auth/account")

    def change_password(self, current: str, password: str) -> None:
        self._machine("POST", "/auth/password", {"current": current, "password": password}, timeout=self._keyed())

    def setup_two_factor(self, password: str) -> dict:
        """A new secret (`secret`, `uri`) for an authenticator application; it counts after `confirm_two_factor()`."""
        return self._machine("POST", "/auth/two-factor/start", {"password": password}, timeout=self._keyed())

    def confirm_two_factor(self, code: str) -> dict:
        """Switch the codes on. Keep what the server answers: what it shows here (`recovery_codes`) is not shown again."""
        return self._machine("POST", "/auth/two-factor/confirm", {"code": code}, timeout=self._keyed())

    def renew_recovery_codes(self, password: str) -> dict:
        """Other recovery codes (`recovery_codes`), shown only now; the old ones stop working. Needs the second factor on.

        A recovery code is given to `login()` as `code` when the application of the codes is not at hand, once each.
        """
        return self._machine("POST", "/auth/two-factor/recovery", {"password": password}, timeout=self._keyed())

    def stop_two_factor(self, password: str) -> None:
        self._machine("POST", "/auth/two-factor/off", {"password": password}, timeout=self._keyed())

    def sessions(self) -> dict:
        """The open sessions of the signed in user (`sessions`); `current` marks the one of this client."""
        return self._machine("GET", "/auth/sessions")

    def close_session(self, session_id: str) -> dict:
        """End one of the own sessions; the answer has how many (`closed`) and the `sessions` left."""
        return self._machine("POST", "/auth/sessions/close", {"id": session_id})

    def close_other_sessions(self) -> dict:
        """End every own session but the one of this client."""
        return self._machine("POST", "/auth/sessions/close", {"others": True})

    def all_sessions(self) -> dict:
        """The open sessions of everybody. Administrator only, as `roles()` and `sign_out_user()`."""
        return self._machine("GET", "/admin/sessions")

    def roles(self) -> dict:
        """What each role may do (`roles`, with who has it) and the list of `actions`. Read only."""
        return self._machine("GET", "/admin/roles")

    def sign_out_user(self, name: str) -> dict:
        """End every session of another user; the account stays."""
        return self._machine("POST", f"/admin/users/{quote(name, safe='')}/sign-out", {})

    def server_info(self) -> dict:
        """Health, machine figures and `restart_available` of the server. Administrator only, as the three calls below."""
        return self._machine("GET", "/admin/system")

    def server_logs(self) -> dict:
        """The last lines of the server (`entries`), oldest first."""
        return self._machine("GET", "/admin/system/logs")

    def diagnostics(self) -> dict:
        """A file without secrets to hand to whoever helps."""
        return self._machine("GET", "/admin/system/diagnostics")

    def restart_server(self, confirm: bool = False) -> dict:
        """End the server so that the service manager starts it again. Refused unless `confirm` is True and the server allows it."""
        return self._machine("POST", "/admin/system/restart", {"confirm": confirm})

    def users(self) -> dict:
        """The users (`users`) and whether the server can keep them (`available`). Administrator only, as the calls below."""
        return self._machine("GET", "/admin/users")

    def create_user(self, name: str, role: str, password: str) -> dict:
        return self._machine("POST", "/admin/users", {"name": name, "role": role, "password": password}, timeout=self._keyed())

    def change_user(self, name: str, *, role: str | None = None, disabled: bool | None = None,
                    password: str | None = None, reset_two_factor: bool | None = None) -> dict:
        changes = {"role": role, "disabled": disabled, "password": password, "reset_two_factor": reset_two_factor}
        body = {key: value for key, value in changes.items() if value is not None}
        return self._machine("POST", f"/admin/users/{quote(name, safe='')}", body, timeout=self._keyed())

    def delete_user(self, name: str, confirm: bool = False) -> dict:
        """The server refuses unless `confirm` is True."""
        return self._machine("POST", f"/admin/users/{quote(name, safe='')}/delete", {"confirm": confirm})

    def create_backup(self, passphrase: str) -> dict:
        """The encrypted backup of the state and the users, to keep as it is."""
        return self._machine("POST", "/admin/backup", {"passphrase": passphrase}, timeout=self._slow())

    def restore_backup(self, backup: dict, passphrase: str, confirm: bool = False) -> dict:
        """Put a backup in place. The server needs `confirm`, the mute confirmed and the transmitter disarmed, and ends
        every session, this one included. Restoring never unmutes."""
        body = {"passphrase": passphrase, "backup": backup, "confirm": confirm}
        return self._machine("POST", "/admin/backup/restore", body, timeout=self._slow())

    def verify_backup(self, backup: dict, passphrase: str) -> dict:
        """Open and check a backup without restoring it: `valid` and what it holds. Nothing changes."""
        return self._machine("POST", "/admin/backup/verify", {"passphrase": passphrase, "backup": backup}, timeout=self._slow())

    def backup_schedule(self) -> dict:
        """The backups the server makes by itself: `enabled`, `files`, `last_success` and `error`."""
        return self._machine("GET", "/admin/backup/schedule")

    def nodes(self) -> dict:
        """The nodes of the unit (`nodes`), each with its `status`, `enrolled` and `fingerprint`. Any role that reads."""
        return self._machine("GET", "/nodes")

    def enrol_node(self, node_id: str, fingerprint: str, confirm: bool = False) -> dict:
        """Enrol the unit seen at that place; another fingerprint is refused, and so is a call without `confirm` True.
        Administrator only. Enrolling a node never arms or enables anything."""
        return self._machine("POST", f"/nodes/{quote(node_id, safe='')}/enrol", {"fingerprint": fingerprint, "confirm": confirm})

    def remove_node(self, node_id: str, confirm: bool = False) -> dict:
        """Take a node off the enrolled ones. Administrator only; refused unless `confirm` is True."""
        return self._machine("POST", f"/nodes/{quote(node_id, safe='')}/delete", {"confirm": confirm})

    def updates(self) -> dict:
        """Switches, installed versions, the package waiting for a decision and the last report."""
        return self._machine("GET", "/admin/update")

    def check_github_update(self, component: str) -> dict:
        """Download and check the newest release of `server` or `studio`; installs nothing."""
        return self._machine("POST", "/admin/update/github", {"component": component}, timeout=self._slow())

    def upload_update(self, file_name: str, package: bytes, signature: str) -> dict:
        """Upload a package with its signature (the text of its `.sig` file); installs nothing."""
        headers = {"X-Synwave-File": file_name, "X-Synwave-Signature": signature.strip()}
        return self._machine("POST", "/admin/update/upload", raw=package, extra=headers, timeout=self._slow())

    def install_update(self, plan_id: str, confirm: bool = False, downgrade: bool = False,
                       confirmation: str | None = None, at: str | None = None) -> dict:
        """Install the plan that `updates()` shows, in two steps. Without `confirmation` nothing changes: the answer
        carries `confirmation.id` (see `confirmation_id`), and the same call with it gives the order. `at` is the time,
        as an ISO 8601 text, of an installation set for later. The server refuses unless `confirm` is True."""
        body = {"plan_id": plan_id, "confirm": confirm, "downgrade": downgrade}
        if confirmation is not None:
            body["confirmation"] = confirmation
        if at is not None:
            body["at"] = at
        return self._machine("POST", "/admin/update/install", body, timeout=self._slow())

    def cancel_update(self) -> dict:
        """Take a scheduled installation back."""
        return self._machine("POST", "/admin/update/cancel", {})

    def rollback_update(self, component: str, confirm: bool = False, confirmation: str | None = None) -> dict:
        """Go back to the previous version, in the same two steps as `install_update`."""
        body = {"component": component, "confirm": confirm}
        if confirmation is not None:
            body["confirmation"] = confirmation
        return self._machine("POST", "/admin/update/rollback", body, timeout=self._slow())

    def _slow(self) -> float:
        """The time allowed to the calls that move a whole package or derive a key."""
        return max(self.timeout, 120.0)

    def _keyed(self) -> float:
        """The time allowed to the calls that send a password or a PIN: the server derives a key from it, which takes long on a
        small or busy computer."""
        return max(self.timeout, 30.0)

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

    def set_simulator_fault(self, fault: str, active: bool, command_id: str | None = None) -> dict:
        """Switch a fault of the simulated subsystem on or off, for tests; the answer lists the `faults` now on.
        Simulator only: the route exists only on a server started with `SYNWAVE_SIMULATOR_CONTROL=1` (else NOT_FOUND),
        and takes the permission `simulate`. No equipment is touched."""
        return self._command("/sim/faults", "sim.fault", "simulator", None, {"fault": fault, "active": active},
                             command_id)

    def metrics(self, metrics_token: str) -> str:
        """The figures of the server (`GET /metrics`) in the text format of Prometheus. It takes its own token, the one
        whose SHA-256 the server holds in `SYNWAVE_METRICS_TOKEN_SHA256`, and never sends the token of this client.
        Without that variable there is no such route and the call raises `ApiError`."""
        request = Request(self.base_url + "/metrics", headers={"Accept": "text/plain"}, method="GET")
        request.add_unredirected_header("Authorization", "Bearer " + metrics_token)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8")
        except HTTPError as refusal:
            raise _api_error(refusal) from None

    # The programme and RDS. None of these calls arms, enables, unmutes or mutes the transmitter; the server decides who may
    # make each change.

    def programme(self) -> dict:
        """The programme in force and the next change."""
        return self._data("/programme")

    def timetable(self) -> dict:
        """The timetable (`timetable`) and its `revision`."""
        return self._data("/programme/timetable")

    def preview_programme(self, days: int | None = None, start: str | None = None) -> dict:
        """The changes that are coming in `days` (the server takes 7) from `start`, an ISO 8601 UTC time (now)."""
        query = {}
        if days is not None:
            query["days"] = str(days)
        if start is not None:
            query["from"] = start
        return self._data("/programme/preview" + ("?" + urlencode(query) if query else ""))

    def set_timetable(self, base_revision: int, timetable: dict, reason: str | None = None,
                      command_id: str | None = None) -> dict:
        """Replace the whole timetable. STALE_REVISION when `base_revision` is not the one in force."""
        return self._command("/programme/timetable", "programme.timetable", "programme", reason,
                             {"base_revision": base_revision, "timetable": timetable}, command_id)

    def override_programme(self, changes: dict, minutes: int | None = None, reason: str | None = None,
                           command_id: str | None = None) -> dict:
        """Override fields of the programme by hand, for `minutes` or until `release_programme()`."""
        parameters: dict = {"changes": changes}
        if minutes is not None:
            parameters["minutes"] = minutes
        return self._command("/programme/override", "programme.override", "programme", reason, parameters, command_id)

    def release_programme(self, reason: str | None = None, command_id: str | None = None) -> dict:
        """Put the timetable back in force. INVALID_STATE when there is no override."""
        return self._command("/programme/release", "programme.release", "programme", reason, None, command_id)

    def rds(self) -> dict:
        """The RDS settings, their revision and what would be on air."""
        return self._data("/rds")

    def set_rds_settings(self, base_revision: int, settings: dict, reason: str | None = None,
                         command_id: str | None = None) -> dict:
        """Replace all the RDS settings. STALE_REVISION when `base_revision` is not the one in force."""
        return self._command("/rds/settings", "rds.settings", "rds", reason,
                             {"base_revision": base_revision, "settings": settings}, command_id)

    def set_rds2(self, on: bool, levels_khz: list, reason: str | None = None, command_id: str | None = None) -> dict:
        """Set the plan of the additional carriers of RDS2: `levels_khz` holds three levels, 0 leaves a carrier out.
        Simulation only: the server keeps and shows the plan (`rds()["rds2"]`) and sends it nowhere. The other RDS
        settings are sent back as they are; STALE_REVISION when they changed in between. Needs a server with `rds2`."""
        now = self.rds()
        settings = {**now["settings"], "rds2": {"on": on, "levels_khz": list(levels_khz)}}
        return self.set_rds_settings(now["revision"], settings, reason, command_id)

    def set_traffic_announcement(self, on: bool, minutes: int | None = None, station: str | None = None,
                                 reason: str | None = None, command_id: str | None = None) -> dict:
        """Switch a traffic announcement on (for `minutes`) or off, of the own station or of the one whose PI is `station`."""
        parameters: dict = {"on": on}
        if minutes is not None:
            parameters["minutes"] = minutes
        if station is not None:
            parameters["station"] = station
        return self._command("/rds/traffic", "rds.traffic", "rds", reason, parameters, command_id)

    def ews(self) -> dict:
        """The emergency warning: whether it is switched on and the one in force. Simulated; nothing is transmitted."""
        return self._data("/ews")

    def launch_ews(self, confirm: bool, reason: str | None = None, command_id: str | None = None) -> dict:
        """Launch the emergency warning. The order of a person: pass `confirm` True only after they confirmed it.
        Refused while the warning is switched off on the server."""
        return self._command("/ews", "ews.start", "ews", reason, {"confirm": confirm}, command_id)

    def end_ews(self, confirm: bool, reason: str | None = None, command_id: str | None = None) -> dict:
        """End the warning in force, with the confirmation of a person."""
        return self._command("/ews", "ews.stop", "ews", reason, {"confirm": confirm}, command_id)

    # The data sources of the RDS texts and the output level timetable: routes of the server, not under /api/v1.

    def rds_sources(self) -> dict:
        """The data sources (`sources`, with the state of each), their `revision` and the `types` the server takes."""
        return self._machine("GET", "/rds/sources")

    def set_rds_sources(self, base_revision: int, sources: list) -> dict:
        """Replace all the data sources (at most 8); `configure`. STALE_REVISION when `base_revision` is not the one in force.
        An empty `password` keeps the stored one while the address is the same."""
        return self._machine("POST", "/rds/sources", {"base_revision": base_revision, "sources": sources})

    def test_rds_source(self, source: dict) -> dict:
        """Read one source once without saving it; `configure`. The answer says `ok`, `error` and `shown`."""
        return self._machine("POST", "/rds/sources/test", {"source": source})

    def power_timetable(self) -> dict:
        """The output level timetable, its `revision`, the limit and the level in force. Simulation: see `simulated`."""
        return self._machine("GET", "/power/timetable")

    def set_power_timetable(self, base_revision: int, timetable: dict) -> dict:
        """Replace the whole timetable; `configure`. It only ever lowers the level and switches no RF on."""
        return self._machine("POST", "/power/timetable", {"base_revision": base_revision, "timetable": timetable})

    def set_power_limit(self, base_revision: int, max_level_db: float | None) -> dict:
        """The licensed limit of the output level (-60 to 0 dB, or None for none); permission `level_ceiling`."""
        return self._machine("POST", "/power/limit", {"base_revision": base_revision, "max_level_db": max_level_db})

    def grid(self) -> dict:
        """The single programme grid, its `revision`, what is in force and the presets it names and RDS lacks. Simulation."""
        return self._machine("GET", "/grid")

    def preview_grid(self, days: int | None = None, start: str | None = None) -> dict:
        """What the grid changes in the next `days` (1 to 31, 7 by default) from `start` (UTC, now by default)."""
        query = {key: value for key, value in (("days", days), ("from", start)) if value is not None}
        return self._machine("GET", "/grid/preview" + ("?" + urlencode(query) if query else ""))

    def import_grid(self) -> dict:
        """A grid proposed from the earlier timetables, with what it leaves out; nothing is saved."""
        return self._machine("GET", "/grid/import")

    def set_grid(self, base_revision: int, grid: dict) -> dict:
        """Replace the whole grid; `configure`. It arms and mutes nothing."""
        return self._machine("POST", "/grid", {"base_revision": base_revision, "grid": grid})

    # Continuity, the continuous recorder and the black box: routes of the server, not under /api/v1. All off as shipped;
    # none of these calls arms, activates or mutes a transmitter. The files themselves are downloaded from the server.

    def continuity(self) -> dict:
        """The offers after a mains cut and as reserve; an offer is taken only with the arm and activate orders."""
        return self._machine("GET", "/continuity")

    def recorder(self) -> dict:
        """The state of the recorder: `enabled`, `link`, sizes and errors."""
        return self._machine("GET", "/recorder")

    def recordings(self, from_ms: int | None = None, to_ms: int | None = None, stream: str | None = None) -> dict:
        """Up to 200 recorded pieces (`items`, `next_from_ms`); `stream` is audio, eti or edi."""
        query = {key: value for key, value in (("from_ms", from_ms), ("to_ms", to_ms), ("stream", stream)) if value is not None}
        return self._machine("GET", "/recorder/list" + ("?" + urlencode(query) if query else ""))

    def recorder_marks(self, from_ms: int | None = None, to_ms: int | None = None) -> dict:
        query = {key: value for key, value in (("from_ms", from_ms), ("to_ms", to_ms)) if value is not None}
        return self._machine("GET", "/recorder/marks" + ("?" + urlencode(query) if query else ""))

    def mark_recording(self, text: str, t_ms: int | None = None) -> dict:
        """Set a mark (1 to 80 characters), now unless `t_ms` is given; permission `acknowledge`."""
        return self._machine("POST", "/recorder/mark", {"text": text, **({} if t_ms is None else {"t_ms": t_ms})})

    def export_recording(self, name: str, from_ms: int | None = None, to_ms: int | None = None, stream: str | None = None,
                         confirm: bool = False) -> dict:
        """Export a span to a folder of the recorder; `configure` or `administer`. Pass `confirm` True only after the
        person confirmed it."""
        body = {"name": name, "confirm": confirm, "from_ms": from_ms, "to_ms": to_ms, "stream": stream}
        return self._machine("POST", "/recorder/export", {key: value for key, value in body.items() if value is not None})

    def blackbox(self) -> dict:
        """The captures of the black box, newest first, and what the supervisor says of it."""
        return self._machine("GET", "/blackbox")

    def keep_capture(self, capture_id: str, keep: bool = True) -> dict:
        """Mark a capture so that it is not removed to make room, or let it go; permission `acknowledge`."""
        return self._machine("POST", f"/blackbox/{quote(capture_id, safe='')}/keep", {"keep": keep})

    # The DAB+ streaming stations and their multiplex: routes of the server, not under /api/v1. Software with real audio
    # on the computer of the server; none of these calls reaches a transmitter. Changing needs `configure` or `administer`.

    def stations(self) -> dict:
        """`enabled` (a station service is set up), its `report` (None otherwise) and the `switches` of the editor."""
        return self._stations("GET", "")

    def station_levels(self) -> dict:
        """Only the levels of the stations, for a meter that asks often: `enabled` and `report`."""
        return self._stations("GET", "/levels")

    def set_station_switches(self, switches: dict) -> dict:
        """Turn functions of the editor on or off (see `STATION_SWITCHES`); what is not named stays. An order of a
        function that is off is refused with `reason` = `feature_off` and `details["feature"]`."""
        return self._stations("POST", "/switches", switches)

    def add_station(self, station: dict) -> dict:
        """Add a station. Send `channel_mode` only when `channel_modes()` lists it for the codec, and `sbr` only when the
        report says `sbr_available`. A refusal has `reason` = `station_not_accepted` and `details["field"]`."""
        return self._stations("POST", "", station)

    def change_station(self, station_id: int, changes: dict) -> dict:
        return self._stations("POST", f"/{int(station_id)}", changes)

    def remove_station(self, station_id: int) -> dict:
        return self._stations("POST", f"/{int(station_id)}/delete", {})

    def monitor_station(self, station_id: int | None) -> dict:
        """Play one station on the computer of the service, or none with None (never refused)."""
        return self._stations("POST", "/monitor", {"station": station_id})

    def set_ensemble(self, ensemble: dict) -> dict:
        """Name the multiplex: `label`, `short_label`, `id`, `ecc`; what is not named stays."""
        return self._stations("POST", "/ensemble", ensemble)

    def set_station_output(self, running: bool) -> dict:
        """Start or stop the encoders and the multiplexer (ETI and EDI, no RF). Stopping is never refused."""
        return self._stations("POST", "/output", {"running": running})

    def set_stations_network(self, network: dict) -> dict:
        """ZeroMQ, live changes and further EDI destinations of the multiplex of the stations, whole
        (`zmq_enabled`, `watch_multiplex`, `destinations`). Software only."""
        return self._stations("POST", "/network", network)

    def set_stations_leveller(self, leveller: str) -> dict:
        """The general loudness leveller of the stations (`synwave`, `loudnorm` or empty: the settings file); a station may name its own."""
        return self._stations("POST", "/leveller", {"leveller": leveller})

    def set_stations_files(self, files: dict) -> dict:
        """Whether ETI and EDI of the multiplex are written to files (`eti`, `edi`); what is not named stays. Off from
        the factory; switching off is never refused."""
        return self._stations("POST", "/files", files)

    def order_stations(self, station_ids: list) -> dict:
        return self._stations("POST", "/order", {"ids": station_ids})

    def station_setup(self, action: str, name: str | None = None, to: str | None = None, overwrite: bool = False) -> dict:
        """Saved multiplexes: `save`, `load`, `delete` (`name`), `duplicate` (`name` to `to`) or `new` (an empty one)."""
        body: dict = {"action": action}
        if name is not None:
            body["name"] = name
        if to is not None:
            body["to"] = to
        if overwrite:
            body["overwrite"] = True
        return self._stations("POST", "/setups", body)

    def preview_station(self, station_id: int | None = None, url: str | None = None) -> dict:
        """Try a station or a stream address without putting it on air; with neither, stop (never refused)."""
        body: dict = {}
        if station_id is not None:
            body["station"] = station_id
        if url is not None:
            body["url"] = url
        return self._stations("POST", "/preview", body)

    def station_logo(self, station_id: int) -> bytes:
        """The picture of a station; `ApiError` NOT_FOUND when it has none."""
        with self._open(f"/api/stations/{int(station_id)}/logo", self.timeout) as response:
            return response.read()

    def upload_station_logo(self, station_id: int, picture: bytes) -> dict:
        """A PNG, JPEG, GIF or WebP picture of at most 2 MB."""
        return self._machine("POST", f"/stations/{int(station_id)}/logo", raw=picture, timeout=self._slow())

    def remove_station_logo(self, station_id: int) -> dict:
        return self._stations("POST", f"/{int(station_id)}/logo/delete", {})

    def listen_station(self, station_id: int, timeout: float = 15.0):
        """The audio of a station while it is read: 16 bit PCM, 48 kHz, stereo (0 is the stream under test). It answers
        an open response: read it in pieces and close it (`with`)."""
        return self._open(f"/api/stations/{int(station_id)}/listen", timeout)

    def _stations(self, method: str, path: str, body: dict | None = None) -> dict:
        # The server waits up to 10 s for the station service.
        return self._machine(method, "/stations" + path, body, timeout=max(self.timeout, 15.0))

    def _open(self, path: str, timeout: float):
        request = Request(self.base_url + path, method="GET")
        if self._token is not None:
            request.add_unredirected_header("Authorization", "Bearer " + self._token)
        try:
            return urlopen(request, timeout=timeout)
        except HTTPError as refusal:
            raise _api_error(refusal) from None

    # Level meters, multiplex status, EDI reception, level calibration and pairing: routes of the machine under /api,
    # described in tools/contracts/screens.openapi.yaml. None of these calls touches the transmitter.

    def levels(self, kinds: list[str] | None = None, ids: list[str] | None = None) -> dict:
        """One look at the level meters (`seq`, `at`, `meters`). A meter says whether its figure is `simulated`."""
        return self._machine("GET", "/levels" + _levels_query(kinds, ids))

    def follow_levels(self, rate: int = 25, kinds: list[str] | None = None, ids: list[str] | None = None,
                      timeout: float = 15.0):
        """Yields the meters `rate` times a second (1 to 30) as the server sends them, until it closes the stream (the
        session ended) or the loop is left. A reader that falls behind misses looks. `timeout` is the longest silence."""
        with self._open("/api/levels/stream" + _levels_query(kinds, ids, rate), timeout) as response:
            event, data = "", []
            for raw in response:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].removeprefix(" "))
                elif not line:
                    if event == "levels" and data:
                        yield json.loads("\n".join(data))
                    event, data = "", []

    def mux_status(self) -> dict:
        """Stations, multiplex chains, output files, services and computer at a glance. Read only."""
        return self._machine("GET", "/mux-status", timeout=max(self.timeout, 15.0))

    def broadcast(self) -> dict:
        """What SYNWAVE-BROADCAST says it is generating (simulated or recorded signal). Read only."""
        return self._machine("GET", "/broadcast")

    def reception(self) -> dict:
        """The EDI reception of the computer: `enabled`, `link` and `reading` (None when there is none)."""
        return self._machine("GET", "/reception", timeout=max(self.timeout, 15.0))

    def switch_reception(self, name: str, value: bool | str, sid: str | int | None = None) -> dict:
        """Turn one switch of the reception: `multicast`, `announce`, `read_labels`, `format` (`coded`, `pcm`) or `send`
        (with the `sid` of a service). Refused with `reason` = `reception_read_only` when its page takes no orders."""
        body = {"name": name, "value": value} if sid is None else {"name": name, "value": value, "sid": sid}
        return self._machine("POST", "/reception/switch", body, timeout=max(self.timeout, 15.0))

    def calibration(self) -> dict:
        """The level calibration profiles of the RF analyzer (`calibration_profiles`). Reception only."""
        return self._machine("GET", "/analyzer/calibration", timeout=max(self.timeout, 15.0))

    def calibrate(self, action: str, **fields: object) -> dict:
        """One step of the level calibration: `enable` (enabled), `measure_level` (reference_hz, reference_dbm),
        `measure_frequency` (reference_hz, method), `save` (name, antenna, attenuator_db, span_hz), `discard`,
        `select` (profile or None) or `delete` (name). Who tunes the receiver may take it."""
        return self._machine("POST", "/analyzer/calibration", {"action": action, **fields}, timeout=max(self.timeout, 15.0))

    def pairing_settings(self) -> dict:
        """Whether pairing by QR and discovery are on (both off as shipped), the fingerprint and the ports. Administrator."""
        return self._machine("GET", "/pairing/settings")

    def set_pairing(self, pairing: bool | None = None, discovery: bool | None = None) -> dict:
        """Switch pairing, discovery or both; what is not named stays. Administrator."""
        body = {name: value for name, value in (("pairing", pairing), ("discovery", discovery)) if value is not None}
        return self._machine("POST", "/pairing/settings", body)

    def pairing_code(self, origin: str | None = None) -> dict:
        """A code for the QR (`code`, `expires_at`, `origin`, `cert_fingerprint`), good once and for 5 minutes.
        `origin` is `https://host:port` as the app will reach the server. Administrator."""
        return self._machine("POST", "/pairing/code", {} if origin is None else {"origin": origin})

    def read_pairing(self, code: str) -> dict:
        """What a code of the QR stands for (`origin`, `cert_fingerprint`), once. It needs no session."""
        return self._machine("GET", f"/pairing/{quote(code, safe='')}")

    # Programs, streams and input modules: a simulated model on the server. None of these calls touches the transmitter.

    def programs(self) -> dict:
        """The FM stations and DAB ensembles, with the source the rules choose for each."""
        return self._data("/programs")

    def program(self, program_id: str) -> dict:
        return self._data(f"/programs/{quote(program_id, safe='')}")

    def set_programs(self, base_revision: int, programs: list, reason: str | None = None,
                     command_id: str | None = None) -> dict:
        """Replace all the programs. STALE_REVISION when `base_revision` is not the one in force."""
        return self._command("/programs", "programs.replace", "programs", reason,
                             {"base_revision": base_revision, "programs": programs}, command_id)

    def select_program_source(self, program_id: str, source: str, reason: str | None = None,
                              command_id: str | None = None) -> dict:
        """Choose `auto`, `primary`, `backup` or `emergency`."""
        return self._command(f"/programs/{quote(program_id, safe='')}/source", "programs.source", program_id, reason,
                             {"source": source}, command_id)

    def emergency_file(self, program_id: str) -> dict:
        return self._data(f"/programs/{quote(program_id, safe='')}/emergency-file")

    def set_emergency_file(self, program_id: str, file: dict | None, reason: str | None = None,
                           command_id: str | None = None) -> dict:
        """Register the description of the emergency file, or forget it with None. No audio is uploaded."""
        return self._command(f"/programs/{quote(program_id, safe='')}/emergency-file", "programs.emergency", program_id,
                             reason, {"file": file}, command_id)

    def streams(self) -> dict:
        return self._data("/streams")

    def set_streams(self, base_revision: int, streams: list, reason: str | None = None,
                    command_id: str | None = None) -> dict:
        """Replace all the content streams. STALE_REVISION when `base_revision` is not the one in force."""
        return self._command("/streams", "streams.replace", "streams", reason,
                             {"base_revision": base_revision, "streams": streams}, command_id)

    def input_modules(self) -> dict:
        return self._data("/input-modules")

    def authorize_input_module(self, module_id: str, fingerprint: str, reason: str | None = None,
                               command_id: str | None = None) -> dict:
        """Trust a module; `fingerprint` is the one that was seen."""
        return self._command(f"/input-modules/{quote(module_id, safe='')}/authorize", "modules.authorize", module_id,
                             reason, {"fingerprint": fingerprint}, command_id)

    def revoke_input_module(self, module_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        return self._command(f"/input-modules/{quote(module_id, safe='')}/revoke", "modules.revoke", module_id, reason,
                             None, command_id)

    def inhibit_rf(self, reason: str | None = None, command_id: str | None = None) -> dict:
        """Ask to mute the RF output. It is only a request: `mute_status()` says whether it was confirmed.

        Sending the same `command_id` again does nothing more.
        """
        return self._command("/rf/inhibit", "rf.inhibit", "rf", reason, None, command_id)

    def arm_request(self, destination: str, config_generation: int | None = None, boot_id: str | None = None,
                    reason: str | None = None, command_id: str | None = None) -> dict:
        """Ask to arm the simulated transmitter, the first of two orders. Simulation only: nothing is transmitted.

        `destination` is ANTENNA or LOAD; the generation and the boot are those in force by default. The answer is a
        request: `transmit_order_status()` says what became of it, and `transmitter()["arm"]` gives the number and the
        summary to read. The server refuses unless arming is switched on there.
        """
        if config_generation is None or boot_id is None:
            now = self.system()
            config_generation = now["config_generation"] if config_generation is None else config_generation
            boot_id = now["boot_id"] if boot_id is None else boot_id
        return self._command("/transmitter/arm-request", "transmitter.arm", "transmitter", reason,
                             {"config_generation": config_generation, "boot_id": boot_id, "destination": destination},
                             command_id)

    def activate_request(self, arm_id: str, summary_digest: str, reason: str | None = None,
                         command_id: str | None = None) -> dict:
        """Confirm an arming: pass the `arm_id` and `summary_digest` of the summary that was read."""
        return self._command("/transmitter/activate-request", "transmitter.activate", "transmitter", reason,
                             {"arm_id": arm_id, "summary_digest": summary_digest}, command_id)

    def stop_transmitter(self, reason: str | None = None, command_id: str | None = None) -> dict:
        """Ask to stop and disarm; always taken. It is only a request: `mute_status()` says whether it was confirmed."""
        return self._command("/transmitter/stop", "transmitter.stop", "transmitter", reason, None, command_id)

    def acknowledge_alarm(self, alarm_id: str, reason: str | None = None, command_id: str | None = None) -> dict:
        return self._command(f"/alarms/{quote(alarm_id, safe='')}/acknowledge", "alarm.acknowledge", alarm_id,
                             reason, None, command_id)

    def renew_holdover(self, confirm: bool, reason: str | None = None, command_id: str | None = None) -> dict:
        """Start a new period without the time reference, FM only. The order of a person: pass `confirm` True only
        after they confirmed it. The server refuses while a DAB channel is enabled. Nothing is armed or started."""
        return self._command("/clock/holdover/renew", "holdover.renew", "clock", reason, {"confirm": confirm},
                             command_id)

    def set_level_ceiling(self, level_dbm: float, confirm: bool = False, reason: str | None = None,
                          command_id: str | None = None) -> dict:
        """Lower or raise the ceiling of the output level, only with the RF off. Either needs the permission
        `level_ceiling`; raising it, or setting the first one, also `confirm` True after the person confirmed it."""
        return self._command("/transmitter/level-ceiling", "ceiling.set", "transmitter", reason,
                             {"level_dbm": level_dbm, "confirm": confirm}, command_id)

    def set_equipment(self, base_revision: int, profile: dict | None, reason: str, confirm: bool = False,
                      command_id: str | None = None) -> dict:
        """Factory operation: fix the equipment profile, or go back to the default with None. It needs the factory switch
        of the server, the permission `factory`, a token of its security file, `confirm` True and the RF off."""
        return self._command("/equipment", "equipment.set", "equipment", reason,
                             {"base_revision": base_revision, "profile": profile, "confirm": confirm}, command_id)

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
