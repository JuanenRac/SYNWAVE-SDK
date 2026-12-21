// =============================================================================
// SYNWAVE - typescript/src/client.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// There is no call that arms or starts a transmission: the API has no such route.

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

  /** Mute the RF output. Sending the same `commandId` again does nothing more. */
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
      if (error === undefined || typeof error.code !== "string") {
        throw new ApiError(response.status, "UNKNOWN");
      }
      throw new ApiError(response.status, error.code, String(error.message ?? ""), error.retryable === true, error.details);
    }
    return response.json();
  }
}
