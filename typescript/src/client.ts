// =============================================================================
// SYNWAVE - typescript/src/client.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// There is no call that arms or starts a transmission: the API has no such route.
import { followEvents, type FollowItem, type FollowOptions } from "./events.ts";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message = "",
    readonly retryable = false,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message === "" ? `${status} ${code}` : `${status} ${code}: ${message}`);
    this.name = "ApiError";
  }

  /** The safety conditions that do not hold, when the server answered INTERLOCK_OPEN (423); empty otherwise. */
  get blockers(): string[] {
    const found = this.details.blockers;
    return Array.isArray(found) ? found.map(String) : [];
  }
}

export type MuteStatus = "REQUESTED" | "CONFIRMED" | "UNCONFIRMED" | "UNKNOWN";

const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);

/**
 * What may be said of the request to mute. Takes a transmitter view, or anything that carries one: what `transmitter()` or
 * `system()` return, the data of a snapshot, or the answer of `inhibitRf()`. UNKNOWN whenever the server does not say (no
 * request, or a server that does not track it) or says something not understood, and it is never to be read as muted.
 * CONFIRMED is kept only while the RF condition of the same view says muted too.
 */
export function muteStatus(source: unknown): MuteStatus {
  let view = source;
  for (const key of ["resource", "transmitter"]) {
    if (isObject(view) && isObject(view[key])) view = view[key];
  }
  if (!isObject(view) || !isObject(view.mute_request)) return "UNKNOWN";
  const status = view.mute_request.status;
  if (status === "CONFIRMED" && view.rf_condition !== "MUTED" && view.rf_condition !== "FAULT-MUTED") return "UNCONFIRMED";
  return status === "REQUESTED" || status === "CONFIRMED" || status === "UNCONFIRMED" ? status : "UNKNOWN";
}

export class SynwaveClient {
  private readonly base: string;
  private actor: string | undefined;

  constructor(baseUrl = "http://127.0.0.1:8470", private readonly token?: string) {
    const url = new URL(baseUrl);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      throw new Error("the server address must be http or https");
    }
    this.base = baseUrl.replace(/\/+$/, "");
  }

  /** Where and how the event stream connects: the address of the WebSocket and the token. Used by `follow`. */
  streamTarget(): { url: string; token: string | undefined } {
    const url = new URL(this.base);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.pathname = "/ws";
    url.search = "";
    return { url: url.toString(), token: this.token };
  }

  /** Follow the events and the readings over the WebSocket, reconnecting without losing events; see `followEvents`. */
  follow(options: FollowOptions = {}): AsyncGenerator<FollowItem> {
    return followEvents(this, options);
  }

  health(): Promise<unknown> {
    return this.request("GET", "/api/health");
  }

  info(): Promise<unknown> {
    return this.request("GET", "/api/info");
  }

  /** Who the token is and what its role may do. */
  me(): Promise<{ actor: string; role: string; permissions: string[] }> {
    return this.data("/me") as Promise<{ actor: string; role: string; permissions: string[] }>;
  }

  system(): Promise<unknown> {
    return this.data("/system");
  }

  capabilities(): Promise<unknown> {
    return this.data("/capabilities");
  }

  transmitter(): Promise<unknown> {
    return this.data("/transmitter");
  }

  telemetry(): Promise<unknown> {
    return this.data("/telemetry");
  }

  alarms(): Promise<unknown> {
    return this.data("/alarms");
  }

  configs(): Promise<unknown> {
    return this.data("/configs");
  }

  /** Events after `sequence` of the boot `bootId`; without both, a snapshot. */
  events(bootId?: string, sequence?: number): Promise<unknown> {
    const query = new URLSearchParams();
    if (bootId !== undefined) query.set("boot_id", bootId);
    if (sequence !== undefined) query.set("sequence", String(sequence));
    const text = query.toString();
    return this.data("/events" + (text === "" ? "" : "?" + text));
  }

  /** Ask to mute the RF output; `muteStatus` says whether it was confirmed. Sending the same `commandId` again does nothing more. */
  inhibitRf(reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/rf/inhibit", "rf.inhibit", "rf", reason, undefined, commandId);
  }

  acknowledgeAlarm(alarmId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/alarms/${encodeURIComponent(alarmId)}/acknowledge`, "alarm.acknowledge", alarmId, reason, undefined, commandId);
  }

  /** Clear a latched fault. The server checks that the role may. */
  clearFault(alarmId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/maintenance/clear-fault", "fault.clear", alarmId, reason, { alarm_id: alarmId }, commandId);
  }

  /** The recorded answer of a command: `operationId` comes from `data.command` of the answer to that command. */
  operation(operationId: string): Promise<unknown> {
    return this.data(`/operations/${encodeURIComponent(operationId)}`);
  }

  /** The audit trail of commands, oldest first (`entries`). The role of the token needs the audit permission. */
  auditEvents(): Promise<unknown> {
    return this.data("/audit/events");
  }

  /** The transaction as the server holds it. */
  configTransaction(txnId: string): Promise<unknown> {
    return this.data(`/config-transactions/${encodeURIComponent(txnId)}`);
  }

  /**
   * Open a transaction that sets `settings`, a flat object of numbers, texts and booleans. It builds on `baseGeneration`, by default
   * the one the server has now; if another transaction completes first, a later step is refused with STALE_REVISION. The identifier
   * of the transaction is in `resource.txn_id` of the answer. Completing it changes parameters only: nothing arms or transmits.
   */
  async createConfigTransaction(
    settings: Record<string, number | string | boolean>,
    options: { txnId?: string; baseGeneration?: number; reason?: string; commandId?: string } = {},
  ): Promise<unknown> {
    const base = options.baseGeneration ?? ((await this.system()) as { config_generation: number }).config_generation;
    const txnId = options.txnId ?? "txn-" + crypto.randomUUID().replaceAll("-", "").slice(0, 16);
    return this.command("/config-transactions", "config.create", "config", options.reason,
      { txn_id: txnId, base_generation: base, settings }, options.commandId);
  }

  private step(txnId: string, step: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/config-transactions/${encodeURIComponent(txnId)}/${step}`, `config.${step}`, txnId, reason, undefined, commandId);
  }

  stageConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.step(txnId, "stage", reason, commandId);
  }

  /** A failed validation is INCOMPATIBLE_HARDWARE (422); `details.report` says why. */
  validateConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.step(txnId, "validate", reason, commandId);
  }

  prepareConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.step(txnId, "prepare", reason, commandId);
  }

  /**
   * Apply a prepared transaction. When a safety condition does not hold the server answers INTERLOCK_OPEN (423): the `ApiError`
   * lists them in `blockers` and nothing is applied.
   */
  commitConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.step(txnId, "commit", reason, commandId);
  }

  /** Discard a transaction that is not complete. */
  abortConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.step(txnId, "abort", reason, commandId);
  }

  discardConfigTransaction(txnId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.abortConfigTransaction(txnId, reason, commandId);
  }

  private async data(path: string): Promise<unknown> {
    return ((await this.request("GET", "/api/v1" + path)) as { data: unknown }).data;
  }

  private async command(
    path: string,
    action: string,
    target: string,
    reason: string | undefined,
    parameters: Record<string, unknown> | undefined,
    commandId: string | undefined,
  ): Promise<unknown> {
    this.actor ??= (await this.me()).actor;
    const body: Record<string, unknown> = {
      command_id: commandId ?? crypto.randomUUID(),
      actor: this.actor,
      target,
      action,
      timestamp_utc: new Date().toISOString(),
    };
    if (reason !== undefined && reason !== "") body.reason = reason;
    if (parameters !== undefined) body.parameters = parameters;
    return ((await this.request("POST", "/api/v1" + path, body)) as { data: unknown }).data;
  }

  private async request(method: string, path: string, body?: unknown): Promise<unknown> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (this.token !== undefined) headers.Authorization = "Bearer " + this.token;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetch(this.base + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) {
      let error: { code?: unknown; message?: unknown; retryable?: unknown; details?: Record<string, unknown> } | undefined;
      try {
        error = ((await response.json()) as { error?: typeof error }).error;
      } catch {
        error = undefined;
      }
      if (typeof error !== "object" || error === null || typeof error.code !== "string") {
        throw new ApiError(response.status, "UNKNOWN");
      }
      const details = typeof error.details === "object" && error.details !== null && !Array.isArray(error.details) ? error.details : {};
      throw new ApiError(response.status, error.code, String(error.message ?? ""), error.retryable === true, details);
    }
    return response.json();
  }
}
