// =============================================================================
// SYNWAVE - typescript/src/client.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// There is no call that arms or starts a transmission: the API has no such route.
import { followEvents, type FollowItem, type FollowOptions } from "./events.ts";
import type { Role } from "./shared.ts";

// The lists of states, codes and permissions of SYNWAVE-CORE.
export * from "./shared.ts";

/** The channel modes the server accepts for a station; which of them a codec takes is in the report of `stations()`. */
export const CHANNEL_MODES = ["stereo", "mono", "joint_stereo", "dual_mono", "parametric_stereo"] as const;
export type ChannelMode = (typeof CHANNEL_MODES)[number];

/** The profiles of the RDS editor, the value of the preference `rds_profile`. A profile only chooses what a client shows:
 * `rds2` shows what `complete` does and the RDS2 part, the other four hide it. It grants nothing and switches nothing on;
 * a server that does not take `rds2` refuses that preference, and the client keeps the choice for its session. */
export const RDS_PROFILES = ["basic", "intermediate", "advanced", "complete", "rds2"] as const;
export type RdsProfile = (typeof RDS_PROFILES)[number];
/** The functions of the multiplex editor that can be switched off. */
export const STATION_SWITCHES = ["edit", "ensemble", "order", "setups", "output", "preview", "listen", "monitor", "levels", "network", "sources"] as const;
export type StationSwitch = (typeof STATION_SWITCHES)[number];
export type Codec = "dab+" | "dab";

export interface StationsView {
  enabled: boolean;
  report: Record<string, unknown> | null;
  switches: Record<StationSwitch, boolean>;
}

/**
 * The channel modes the station service takes for `codec`, from the answer of `stations()`. Empty when the service does not
 * say: then `channel_mode` must not be sent, and the audio goes out as the service makes it (stereo).
 */
export function channelModes(view: unknown, codec: Codec): ChannelMode[] {
  const modes = (view as { report?: { channel_modes?: Record<string, unknown> } } | null | undefined)?.report?.channel_modes?.[codec];
  return Array.isArray(modes) ? modes.filter((mode): mode is ChannelMode => (CHANNEL_MODES as readonly unknown[]).includes(mode)) : [];
}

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

  /** Why an account, backup or update route refused (`code_required`, `bad_code`, `disabled` and so on); empty otherwise. */
  get reason(): string {
    return typeof this.details.reason === "string" ? this.details.reason : "";
  }

  /**
   * The licensed limit of the output level, when a level above it was refused (`reason` = `above_licensed_limit`); undefined
   * otherwise. Nothing of the refused change was applied.
   */
  get licensedLimitDb(): number | undefined {
    const found = this.details.licensed_limit_db;
    return this.reason === "above_licensed_limit" && typeof found === "number" ? found : undefined;
  }

  /** Why each setting of a refused change was refused; empty otherwise. */
  get settingErrors(): { setting: string; code: string; reason: string }[] {
    const found = this.details.errors;
    return Array.isArray(found) ? found.filter((item) => typeof item === "object" && item !== null) as { setting: string; code: string; reason: string }[] : [];
  }

  /** The safety conditions that do not hold, when the server answered INTERLOCK_OPEN (423); empty otherwise. */
  get blockers(): string[] {
    const found = this.details.blockers;
    return Array.isArray(found) ? found.map(String) : [];
  }
}

export interface SettingsOptions {
  baseGeneration?: number;
  confirm?: boolean;
  reason?: string;
  commandId?: string;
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

export type TransmitOrderStatus = "REQUESTED" | "CONFIRMED" | "UNCONFIRMED" | "REFUSED" | "UNKNOWN";

/** What may be said of the last arm or activate. UNKNOWN whenever the server does not say; only CONFIRMED is a yes. */
export function transmitOrderStatus(source: unknown): TransmitOrderStatus {
  let view = source;
  for (const key of ["resource", "transmitter"]) {
    if (isObject(view) && isObject(view[key])) view = view[key];
  }
  if (!isObject(view) || !isObject(view.tx_request)) return "UNKNOWN";
  const status = view.tx_request.status;
  return status === "REQUESTED" || status === "CONFIRMED" || status === "UNCONFIRMED" || status === "REFUSED" ? status : "UNKNOWN";
}

export type Component = "server" | "studio";

export interface Session {
  token: string;
  expires_at: string;
  actor: string;
  role: Role;
}

interface RequestOptions {
  /** A body sent as it is, as application/octet-stream. */
  raw?: Uint8Array<ArrayBuffer>;
  headers?: Record<string, string>;
  timeoutMs?: number;
}

/** The time allowed to the calls that move a whole package or derive a key. */
const SLOW_MS = 120_000;
/** The time allowed to the calls that send a password or a PIN: the server derives a key from it, which takes long on a small or busy computer. */
const KEYED_MS = 30_000;

/** The identifier that the first step of an installation or a return answers; undefined when the order was already taken. */
export function confirmationId(view: unknown): string | undefined {
  const id = (view as { confirmation?: { id?: unknown } } | null | undefined)?.confirmation?.id;
  return typeof id === "string" ? id : undefined;
}

/** The `ApiError` of an answer that is not OK, from its envelope when it has one. */
async function refusalOf(response: Response): Promise<ApiError> {
  let error: { code?: unknown; message?: unknown; retryable?: unknown; details?: Record<string, unknown> } | undefined;
  try {
    error = ((await response.json()) as { error?: typeof error }).error;
  } catch {
    error = undefined;
  }
  if (typeof error !== "object" || error === null || typeof error.code !== "string") return new ApiError(response.status, "UNKNOWN");
  const details = typeof error.details === "object" && error.details !== null && !Array.isArray(error.details) ? error.details : {};
  return new ApiError(response.status, error.code, String(error.message ?? ""), error.retryable === true, details);
}

export interface LevelsFilter {
  kinds?: ("station" | "chain" | "fm_audio" | "mpx")[];
  ids?: string[];
}

export type CalibrationAction = "enable" | "measure_level" | "measure_frequency" | "save" | "discard" | "select" | "delete";

function levelsQuery(filter: LevelsFilter, rate?: number): string {
  const query = new URLSearchParams();
  if (filter.kinds?.length) query.set("kinds", filter.kinds.join(","));
  if (filter.ids?.length) query.set("ids", filter.ids.join(","));
  if (rate !== undefined) query.set("rate", String(rate));
  return query.size > 0 ? `?${query}` : "";
}

export class SynwaveClient {
  private readonly base: string;
  private actor: string | undefined;

  constructor(baseUrl = "http://127.0.0.1:8470", private token?: string) {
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
  /** `equipment_settings` comes only in a PIN session of the screen, which has no `configure` and may still write those settings. */
  me(): Promise<{ actor: string; role: string; permissions: string[]; equipment_settings?: boolean }> {
    return this.data("/me") as Promise<{ actor: string; role: string; permissions: string[]; equipment_settings?: boolean }>;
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

  /**
   * The time reference and, in `ocxo`, the used share of the tuning range of the oven oscillator and the date it is
   * expected to run out (each null when it cannot be told). Simulation; needs a SYNWAVE-SERVER that has the route.
   */
  clock(): Promise<unknown> {
    return this.data("/clock");
  }

  /** The stored ceiling of the output level; `level_dbm` is null while none was set. Simulation. */
  levelCeiling(): Promise<unknown> {
    return this.data("/transmitter/level-ceiling");
  }

  /**
   * Lower or raise the ceiling of the output level, only with the RF off. Either needs the permission `level_ceiling`;
   * raising it, or setting the first one, also `confirm` true after the person confirmed it.
   */
  setLevelCeiling(levelDbm: number, confirm = false, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/transmitter/level-ceiling", "ceiling.set", "transmitter", reason, { level_dbm: levelDbm, confirm }, commandId);
  }

  /**
   * What the unit is for, its power model and the `features`, `outputs` and `setting_groups` to show. A server without
   * this route has every function.
   */
  equipment(): Promise<unknown> {
    return this.data("/equipment");
  }

  /**
   * Factory operation: fix the equipment profile, or go back to the default with null. It needs the factory switch of the
   * server, the permission `factory`, a token of its security file, `confirm` true and the RF off.
   */
  setEquipment(baseRevision: number, profile: Record<string, unknown> | null, reason: string, confirm = false, commandId?: string): Promise<unknown> {
    return this.command("/equipment", "equipment.set", "equipment", reason, { base_revision: baseRevision, profile, confirm }, commandId);
  }

  telemetry(): Promise<unknown> {
    return this.data("/telemetry");
  }

  /** One snapshot for each FM channel (`channels`): levels, processing, multiplex signal and RDS. Each says its `origin`. */
  fmTelemetry(): Promise<unknown> {
    return this.data("/telemetry/fm");
  }

  /** One snapshot for each DAB channel (`channels`): ensemble, services, FIC, MSC, ETI, EDI and errors, with its `origin`. */
  dabTelemetry(): Promise<unknown> {
    return this.data("/telemetry/dab");
  }

  /** Whether a multiplex can be applied to the DAB chain service and what became of the last one (`state`). */
  dabMultiplex(channel?: number): Promise<unknown> {
    return this.data(channel === undefined ? "/dab/multiplex" : `/dab/multiplex?channel=${channel}`);
  }

  /** Every FM station and DAB multiplex at once (`fm`, `dab`), each with its `channel` and whether it is enabled. */
  outputs(): Promise<unknown> {
    return this.data("/outputs");
  }

  /**
   * Hand the text of `multiplex.conf` to the DAB chain service; pass `confirm` true only after the person confirmed it.
   * The answer says pending: read `dabMultiplex()` for the result. Simulation; nothing is transmitted.
   */
  applyDabMultiplex(multiplex: string, confirm: boolean, reason?: string, commandId?: string, channel?: number): Promise<unknown> {
    return this.command("/dab/multiplex", "multiplex.apply", "multiplex", reason,
      { multiplex, confirm, ...(channel === undefined ? {} : { channel }) }, commandId);
  }

  /** Go back to the multiplex that ran before the last one kept, with the same confirmation. */
  revertDabMultiplex(confirm: boolean, reason?: string, commandId?: string, channel?: number): Promise<unknown> {
    return this.command("/dab/multiplex/revert", "multiplex.revert", "multiplex", reason,
      { confirm, ...(channel === undefined ? {} : { channel }) }, commandId);
  }

  /** Names, units, ranges and default limits of every `metric_id` a reading may carry. */
  quantityCatalog(): Promise<unknown> {
    return this.data("/telemetry/catalog");
  }

  /** The readings kept of one quantity (`points`) between two UTC times; by default the last hour. A point without a valid figure is null. */
  history(metricId: string, options: { instance?: string; from?: string; to?: string; limit?: number } = {}): Promise<unknown> {
    const query = new URLSearchParams({ metric_id: metricId });
    for (const [name, value] of Object.entries(options)) if (value !== undefined) query.set(name, String(value));
    return this.data("/history?" + query.toString());
  }

  /** The history as CSV text (`csv`, with `filename`, `rows` and `truncated`); all quantities unless `metricIds`. */
  exportHistory(options: { metricIds?: string[]; from?: string; to?: string } = {}): Promise<unknown> {
    const query = new URLSearchParams();
    if (options.metricIds !== undefined && options.metricIds.length > 0) query.set("metric_id", options.metricIds.join(","));
    if (options.from !== undefined) query.set("from", options.from);
    if (options.to !== undefined) query.set("to", options.to);
    const text = query.toString();
    return this.data("/history/export" + (text === "" ? "" : "?" + text));
  }

  /** State of the link with the RF analyzer, its channel figures and the DAB `mask`; `reading` is null when it does not answer. Levels are relative and uncalibrated. */
  analyzer(): Promise<unknown> {
    return this.data("/analyzer");
  }

  analyzerSpectrum(): Promise<unknown> {
    return this.data("/analyzer/spectrum");
  }

  /** `rows` (1 to 600) keeps only the newest rows and `cols` (1 to 16384) reduces each row, keeping its peaks. */
  analyzerWaterfall(options: { rows?: number; cols?: number } = {}): Promise<unknown> {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(options)) if (value !== undefined) query.set(name, String(value));
    const text = query.toString();
    return this.data("/analyzer/waterfall" + (text === "" ? "" : "?" + text));
  }

  /** FM figures of the analyzer: deviation, pilot, composite spectrum and RDS. */
  analyzerFm(): Promise<unknown> {
    return this.data("/analyzer/fm");
  }

  /** DAB figures of the analyzer: synchronisation, occupancy, MER, mask and multiplex. */
  analyzerDab(): Promise<unknown> {
    return this.data("/analyzer/dab");
  }

  /** The settings in force (`values`), their `generation`, `rf_off` and `can_rollback`. */
  settings(): Promise<unknown> {
    return this.data("/settings");
  }

  /** Type, range, factory value, permission and names of every setting. */
  settingsCatalog(): Promise<unknown> {
    return this.data("/settings/catalog");
  }

  /**
   * Change settings; all are applied or none, and `details.errors` of the `ApiError` says why. A change that is not live needs
   * `confirm`. It builds on `baseGeneration`, by default the one in force (STALE_REVISION when it has moved). Nothing here arms
   * or transmits.
   */
  writeSettings(changes: Record<string, number | string | boolean>, options: SettingsOptions = {}): Promise<unknown> {
    return this.settingsCommand("/settings", "settings.write", { changes }, options);
  }

  /** Go back to the values before the last change, with the same checks and the same `confirm`. */
  rollbackSettings(options: SettingsOptions = {}): Promise<unknown> {
    return this.settingsCommand("/settings/rollback", "settings.rollback", {}, options);
  }

  private async settingsCommand(path: string, action: string, parameters: Record<string, unknown>, options: SettingsOptions): Promise<unknown> {
    const base = options.baseGeneration ?? ((await this.system()) as { config_generation: number }).config_generation;
    return this.command(path, action, "settings", options.reason,
      { base_generation: base, ...parameters, ...(options.confirm === true ? { confirm: true } : {}) }, options.commandId);
  }

  alarms(): Promise<unknown> {
    return this.data("/alarms");
  }

  /** The channels that tell of alarms: which are on, what waits and how the last attempt went. */
  notifications(): Promise<unknown> {
    return this.data("/notifications");
  }

  /** Queue a test notice on `channel` (webhook, syslog, email or telegram). For an administrator. */
  testNotification(channel: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/notifications/test", "notifications.test", channel, reason, { channel }, commandId);
  }

  /** What holds and what blocks before putting the unit to work (`checks`, `ready`); it cannot arm. */
  preflight(): Promise<unknown> {
    return this.data("/preflight");
  }

  /** The figures of one UTC month (`2030-01`), by default the current one; a figure without data is null. */
  monthlyReport(month?: string): Promise<unknown> {
    return this.data("/reports/monthly" + (month === undefined ? "" : "?" + new URLSearchParams({ month }).toString()));
  }

  /** Language, theme and units of the caller, with the choices there are. */
  preferences(): Promise<unknown> {
    return this.data("/preferences");
  }

  /** Change the preferences named in `changes`; the rest stays. */
  writePreferences(changes: Record<string, string>, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/preferences", "preferences.write", "preferences", reason, { changes }, commandId);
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

  /**
   * Ask to arm the simulated transmitter, the first of two orders. Simulation only: nothing is transmitted. The generation
   * and the boot are those in force by default. The answer is a request: `transmitOrderStatus()` says what became of it,
   * and `arm` of `transmitter()` gives the number and the summary to read.
   */
  async armRequest(destination: "ANTENNA" | "LOAD", options: { configGeneration?: number; bootId?: string; reason?: string; commandId?: string } = {}): Promise<unknown> {
    let { configGeneration, bootId } = options;
    if (configGeneration === undefined || bootId === undefined) {
      const now = (await this.system()) as { config_generation: number; boot_id: string };
      configGeneration ??= now.config_generation;
      bootId ??= now.boot_id;
    }
    return this.command("/transmitter/arm-request", "transmitter.arm", "transmitter", options.reason,
      { config_generation: configGeneration, boot_id: bootId, destination }, options.commandId);
  }

  /** Confirm an arming: pass the `arm_id` and `summary_digest` of the summary that was read. */
  activateRequest(armId: string, summaryDigest: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/transmitter/activate-request", "transmitter.activate", "transmitter", reason,
      { arm_id: armId, summary_digest: summaryDigest }, commandId);
  }

  /** Ask to stop and disarm; always taken. It is only a request: `muteStatus()` says whether it was confirmed. */
  stopTransmitter(reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/transmitter/stop", "transmitter.stop", "transmitter", reason, undefined, commandId);
  }

  acknowledgeAlarm(alarmId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/alarms/${encodeURIComponent(alarmId)}/acknowledge`, "alarm.acknowledge", alarmId, reason, undefined, commandId);
  }

  /**
   * Start a new period without the time reference, FM only. The order of a person: pass `confirm` true only after they
   * confirmed it. The server refuses while a DAB channel is enabled. Nothing is armed or started.
   */
  renewHoldover(confirm: boolean, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/clock/holdover/renew", "holdover.renew", "clock", reason, { confirm }, commandId);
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

  /**
   * The audit as a JSONL file (`jsonl`) with its newest hash, the SHA-256 of the file and, when the unit has a signing
   * key, an Ed25519 signature. The export is written to the audit. The token needs the audit permission.
   */
  auditExport(): Promise<unknown> {
    return this.data("/audit/export");
  }

  /**
   * Whether the hash chain of the audit is whole (`intact`) and where it breaks (`broken_at`); it repairs nothing. The role
   * of the token needs the audit permission.
   */
  verifyAuditTrail(): Promise<unknown> {
    return this.data("/audit/verify");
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

  // The programme and RDS. None of these calls arms, enables, unmutes or mutes the transmitter; the server decides who may
  // make each change.

  /** The programme in force and the next change. */
  programme(): Promise<unknown> {
    return this.data("/programme");
  }

  /** The timetable (`timetable`) and its `revision`. */
  timetable(): Promise<unknown> {
    return this.data("/programme/timetable");
  }

  /** The changes that are coming in `days` (the server takes 7) from `from`, an ISO 8601 UTC time (now). */
  previewProgramme(days?: number, from?: string): Promise<unknown> {
    const query = new URLSearchParams();
    if (days !== undefined) query.set("days", String(days));
    if (from !== undefined) query.set("from", from);
    const text = query.toString();
    return this.data("/programme/preview" + (text === "" ? "" : "?" + text));
  }

  /** Replace the whole timetable. STALE_REVISION when `baseRevision` is not the one in force. */
  setTimetable(baseRevision: number, timetable: object, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/programme/timetable", "programme.timetable", "programme", reason,
      { base_revision: baseRevision, timetable }, commandId);
  }

  /** Override fields of the programme by hand, for `minutes` or until `releaseProgramme`. */
  overrideProgramme(changes: object, minutes?: number, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/programme/override", "programme.override", "programme", reason,
      { changes, ...(minutes === undefined ? {} : { minutes }) }, commandId);
  }

  /** Put the timetable back in force. INVALID_STATE when there is no override. */
  releaseProgramme(reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/programme/release", "programme.release", "programme", reason, undefined, commandId);
  }

  /** The RDS settings, their revision and what would be on air. */
  rds(): Promise<unknown> {
    return this.data("/rds");
  }

  /** Replace all the RDS settings. STALE_REVISION when `baseRevision` is not the one in force. */
  setRdsSettings(baseRevision: number, settings: object, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/rds/settings", "rds.settings", "rds", reason, { base_revision: baseRevision, settings }, commandId);
  }

  /**
   * Set the plan of the additional carriers of RDS2: `levelsKhz` holds three levels, 0 leaves a carrier out.
   * Simulation only: the server keeps and shows the plan (`rds2` of `rds()`) and sends it nowhere. The other RDS
   * settings are sent back as they are; STALE_REVISION when they changed in between. Needs a server with `rds2`.
   */
  async setRds2(on: boolean, levelsKhz: [number, number, number], reason?: string, commandId?: string): Promise<unknown> {
    const now = (await this.rds()) as { revision: number; settings: object };
    return this.setRdsSettings(now.revision, { ...now.settings, rds2: { on, levels_khz: levelsKhz } }, reason, commandId);
  }

  /** Switch a traffic announcement on (for `minutes`) or off, of the own station or of the one whose PI is `station`. */
  setTrafficAnnouncement(on: boolean, options: { minutes?: number; station?: string; reason?: string; commandId?: string } = {}): Promise<unknown> {
    const { minutes, station, reason, commandId } = options;
    return this.command("/rds/traffic", "rds.traffic", "rds", reason,
      { on, ...(minutes === undefined ? {} : { minutes }), ...(station === undefined ? {} : { station }) }, commandId);
  }

  /** The emergency warning: whether it is switched on and the one in force. Simulated; nothing is transmitted. */
  ews(): Promise<unknown> {
    return this.data("/ews");
  }

  /** Launch the emergency warning; `confirm` true only after the person confirmed it. */
  launchEws(confirm: boolean, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/ews", "ews.start", "ews", reason, { confirm }, commandId);
  }

  /** End the warning in force, with the confirmation of a person. */
  endEws(confirm: boolean, reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/ews", "ews.stop", "ews", reason, { confirm }, commandId);
  }

  // The data sources of the RDS texts and the output level timetable: routes of the server, not under /api/v1.

  /** The data sources (`sources`, with the state of each), their `revision` and the `types` the server takes. */
  rdsSources(): Promise<unknown> {
    return this.machine("GET", "/rds/sources");
  }

  /**
   * Replace all the data sources (at most 8); `configure`. STALE_REVISION when `baseRevision` is not the one in force.
   * An empty `password` keeps the stored one while the address is the same.
   */
  setRdsSources(baseRevision: number, sources: object[]): Promise<unknown> {
    return this.machine("POST", "/rds/sources", { base_revision: baseRevision, sources });
  }

  /** Read one source once without saving it; `configure`. The answer says `ok`, `error` and `shown`. */
  testRdsSource(source: object): Promise<unknown> {
    // The server waits for the source before it answers.
    return this.machine("POST", "/rds/sources/test", { source }, { timeoutMs: 30_000 });
  }

  /** The output level timetable, its `revision`, the limit and the level in force. Simulation: see `simulated`. */
  powerTimetable(): Promise<unknown> {
    return this.machine("GET", "/power/timetable");
  }

  /** Replace the whole timetable; `configure`. It only ever lowers the level and switches no RF on. */
  setPowerTimetable(baseRevision: number, timetable: object): Promise<unknown> {
    return this.machine("POST", "/power/timetable", { base_revision: baseRevision, timetable });
  }

  /** The licensed limit of the output level (-60 to 0 dB, or null for none); permission `level_ceiling`. */
  setPowerLimit(baseRevision: number, maxLevelDb: number | null): Promise<unknown> {
    return this.machine("POST", "/power/limit", { base_revision: baseRevision, max_level_db: maxLevelDb });
  }

  /** The single programme grid, its `revision`, what is in force and the presets it names and RDS lacks. Simulation. */
  grid(): Promise<unknown> {
    return this.machine("GET", "/grid");
  }

  /** What the grid changes in the next `days` (1 to 31, 7 by default) from `from` (UTC, now by default). */
  previewGrid(days?: number, from?: string): Promise<unknown> {
    const query = new URLSearchParams();
    if (days !== undefined) query.set("days", String(days));
    if (from !== undefined) query.set("from", from);
    const text = query.toString();
    return this.machine("GET", "/grid/preview" + (text === "" ? "" : "?" + text));
  }

  /** A grid proposed from the earlier timetables, with what it leaves out; nothing is saved. */
  importGrid(): Promise<unknown> {
    return this.machine("GET", "/grid/import");
  }

  /** Replace the whole grid; `configure`. It arms and mutes nothing. */
  setGrid(baseRevision: number, grid: object): Promise<unknown> {
    return this.machine("POST", "/grid", { base_revision: baseRevision, grid });
  }

  // Continuity, the continuous recorder and the black box: routes of the server, not under /api/v1. All off as shipped;
  // none of these calls arms, activates or mutes a transmitter. The files themselves are downloaded from the server.

  /** The offers after a mains cut and as reserve; an offer is taken only with the arm and activate orders. */
  continuity(): Promise<unknown> {
    return this.machine("GET", "/continuity");
  }

  /** The state of the recorder: `enabled`, `link`, sizes and errors. */
  recorder(): Promise<unknown> {
    return this.machine("GET", "/recorder");
  }

  /** Up to 200 recorded pieces (`items`, `next_from_ms`). */
  recordings(span: { fromMs?: number; toMs?: number; stream?: "audio" | "eti" | "edi" } = {}): Promise<unknown> {
    const query = new URLSearchParams();
    if (span.fromMs !== undefined) query.set("from_ms", String(span.fromMs));
    if (span.toMs !== undefined) query.set("to_ms", String(span.toMs));
    if (span.stream !== undefined) query.set("stream", span.stream);
    const text = query.toString();
    return this.machine("GET", "/recorder/list" + (text === "" ? "" : "?" + text));
  }

  recorderMarks(span: { fromMs?: number; toMs?: number } = {}): Promise<unknown> {
    const query = new URLSearchParams();
    if (span.fromMs !== undefined) query.set("from_ms", String(span.fromMs));
    if (span.toMs !== undefined) query.set("to_ms", String(span.toMs));
    const text = query.toString();
    return this.machine("GET", "/recorder/marks" + (text === "" ? "" : "?" + text));
  }

  /** Set a mark (1 to 80 characters), now unless `tMs` is given; permission `acknowledge`. */
  markRecording(text: string, tMs?: number): Promise<unknown> {
    return this.machine("POST", "/recorder/mark", { text, ...(tMs === undefined ? {} : { t_ms: tMs }) });
  }

  /** Export a span to a folder of the recorder. Pass `confirm` true only after the person confirmed it. */
  exportRecording(name: string, confirm = false, span: { fromMs?: number; toMs?: number; stream?: "audio" | "eti" | "edi" } = {}): Promise<unknown> {
    return this.machine("POST", "/recorder/export", { name, confirm, from_ms: span.fromMs, to_ms: span.toMs, stream: span.stream });
  }

  /** The captures of the black box, newest first, and what the supervisor says of it. */
  blackbox(): Promise<unknown> {
    return this.machine("GET", "/blackbox");
  }

  /** Mark a capture so that it is not removed to make room, or let it go; permission `acknowledge`. */
  keepCapture(captureId: string, keep = true): Promise<unknown> {
    return this.machine("POST", `/blackbox/${encodeURIComponent(captureId)}/keep`, { keep });
  }

  // The DAB+ streaming stations and their multiplex: routes of the server, not under /api/v1. Software with real audio on the
  // computer of the server; none of these calls reaches a transmitter. Changing needs `configure` or `administer`.

  /** `enabled` (a station service is set up), its `report` (null otherwise) and the `switches` of the editor. */
  stations(): Promise<StationsView> {
    return this.stationsCall("GET", "") as Promise<StationsView>;
  }

  /** Only the levels of the stations, for a meter that asks often: `enabled` and `report`. */
  stationLevels(): Promise<unknown> {
    return this.stationsCall("GET", "/levels");
  }

  /** Turn functions of the editor on or off; what is not named stays. An order of one that is off is refused (`feature_off`). */
  setStationSwitches(switches: Partial<Record<StationSwitch, boolean>>): Promise<unknown> {
    return this.stationsCall("POST", "/switches", switches);
  }

  /**
   * Add a station. Send `channel_mode` only when `channelModes()` lists it for the codec, and `sbr` only when the report says
   * `sbr_available`. A refusal has `reason` = `station_not_accepted` and `details.field`.
   */
  addStation(station: object): Promise<unknown> {
    return this.stationsCall("POST", "", station);
  }

  changeStation(stationId: number, changes: object): Promise<unknown> {
    return this.stationsCall("POST", `/${encodeURIComponent(stationId)}`, changes);
  }

  removeStation(stationId: number): Promise<unknown> {
    return this.stationsCall("POST", `/${encodeURIComponent(stationId)}/delete`, {});
  }

  /** Play one station on the computer of the service, or none with null (never refused). */
  monitorStation(stationId: number | null): Promise<unknown> {
    return this.stationsCall("POST", "/monitor", { station: stationId });
  }

  /** Name the multiplex: `label`, `short_label`, `id`, `ecc`; what is not named stays. */
  setEnsemble(ensemble: object): Promise<unknown> {
    return this.stationsCall("POST", "/ensemble", ensemble);
  }

  /** Start or stop the encoders and the multiplexer (ETI and EDI, no RF). Stopping is never refused. */
  setStationOutput(running: boolean): Promise<unknown> {
    return this.stationsCall("POST", "/output", { running });
  }

  /** ZeroMQ, live changes and further EDI destinations of the multiplex of the stations, whole
   * (`zmq_enabled`, `watch_multiplex`, `destinations`). Software only. */
  setStationsNetwork(network: object): Promise<unknown> {
    return this.stationsCall("POST", "/network", network);
  }

  /** The general loudness leveller of the stations (`synwave`, `loudnorm` or empty: the settings file); a station may name its own. */
  setStationsLeveller(leveller: "synwave" | "loudnorm" | ""): Promise<unknown> {
    return this.stationsCall("POST", "/leveller", { leveller });
  }

  /** Whether ETI and EDI of the multiplex are written to files; what is not named stays. Off from the factory. */
  setStationsFiles(files: { eti?: boolean; edi?: boolean }): Promise<unknown> {
    return this.stationsCall("POST", "/files", files);
  }

  orderStations(stationIds: number[]): Promise<unknown> {
    return this.stationsCall("POST", "/order", { ids: stationIds });
  }

  /** Saved multiplexes: `save`, `load`, `delete` (`name`), `duplicate` (`name` to `to`) or `new` (an empty one). */
  stationSetup(action: "save" | "load" | "delete" | "duplicate" | "new",
    options: { name?: string; to?: string; overwrite?: boolean } = {}): Promise<unknown> {
    return this.stationsCall("POST", "/setups", { action, ...options });
  }

  /** Try a station or a stream address without putting it on air; with neither, stop (never refused). */
  previewStation(source: { station?: number; url?: string } = {}): Promise<unknown> {
    return this.stationsCall("POST", "/preview", source);
  }

  /** The picture of a station; `ApiError` NOT_FOUND when it has none. */
  async stationLogo(stationId: number): Promise<Uint8Array> {
    const response = await this.open(`/api/stations/${encodeURIComponent(stationId)}/logo`, AbortSignal.timeout(15_000));
    return new Uint8Array(await response.arrayBuffer());
  }

  /** A PNG, JPEG, GIF or WebP picture of at most 2 MB. */
  uploadStationLogo(stationId: number, picture: Uint8Array<ArrayBuffer>): Promise<unknown> {
    return this.machine("POST", `/stations/${encodeURIComponent(stationId)}/logo`, undefined, { raw: picture, timeoutMs: SLOW_MS });
  }

  removeStationLogo(stationId: number): Promise<unknown> {
    return this.stationsCall("POST", `/${encodeURIComponent(stationId)}/logo/delete`, {});
  }

  /**
   * The audio of a station: 16 bit PCM, 48 kHz, stereo (0 is the stream under test). The body is a stream that lasts until
   * it is cancelled or `signal` aborts; `signal` also limits the wait for the answer.
   */
  async listenStation(stationId: number, signal?: AbortSignal): Promise<ReadableStream<Uint8Array>> {
    const waiting = new AbortController();
    const timer = setTimeout(() => waiting.abort(new DOMException("no answer", "TimeoutError")), 15_000);
    try {
      const response = await this.open(`/api/stations/${encodeURIComponent(stationId)}/listen`,
        signal === undefined ? waiting.signal : AbortSignal.any([signal, waiting.signal]));
      return response.body!;
    } finally {
      clearTimeout(timer);
    }
  }

  private stationsCall(method: string, path: string, body?: object): Promise<unknown> {
    // The server waits up to 10 s for the station service.
    return this.machine(method, "/stations" + path, body, { timeoutMs: 15_000 });
  }

  private async open(path: string, signal: AbortSignal): Promise<Response> {
    const headers: Record<string, string> = this.token === undefined ? {} : { Authorization: "Bearer " + this.token };
    const response = await fetch(this.base + path, { headers, signal });
    if (!response.ok) throw await refusalOf(response);
    return response;
  }

  // Level meters, multiplex status, EDI reception, level calibration and pairing: routes of the machine under /api,
  // described in tools/contracts/screens.openapi.yaml. None of these calls touches the transmitter.

  /** One look at the level meters (`seq`, `at`, `meters`). A meter says whether its figure is `simulated`. */
  levels(filter: LevelsFilter = {}): Promise<unknown> {
    return this.machine("GET", "/levels" + levelsQuery(filter));
  }

  /**
   * The meters `rate` times a second (1 to 30, 25 unless said) as the server sends them, until it closes the stream (the
   * session ended), `signal` aborts or the loop is left. A reader that falls behind misses looks.
   */
  async *followLevels(options: LevelsFilter & { rate?: number; signal?: AbortSignal } = {}): AsyncGenerator<unknown> {
    const stop = new AbortController();
    const signal = options.signal === undefined ? stop.signal : AbortSignal.any([options.signal, stop.signal]);
    try {
      const response = await this.open("/api/levels/stream" + levelsQuery(options, options.rate ?? 25), signal);
      const decoder = new TextDecoder();
      let pending = "";
      for await (const piece of response.body! as unknown as AsyncIterable<Uint8Array>) {
        pending += decoder.decode(piece, { stream: true });
        const blocks = pending.split(/\r?\n\r?\n/);
        pending = blocks.pop()!;
        for (const block of blocks) {
          const lines = block.split(/\r?\n/);
          const data = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).replace(/^ /, ""));
          if (lines.some((line) => line.replace(/^event: */, "event:") === "event:levels") && data.length > 0) {
            yield JSON.parse(data.join("\n")) as unknown;
          }
        }
      }
    } finally {
      stop.abort();
    }
  }

  /** Stations, multiplex chains, output files, services and computer at a glance. Read only. */
  muxStatus(): Promise<unknown> {
    return this.machine("GET", "/mux-status", undefined, { timeoutMs: 15_000 });
  }

  /** What SYNWAVE-BROADCAST says it is generating (simulated or recorded signal). Read only. */
  broadcast(): Promise<unknown> {
    return this.machine("GET", "/broadcast");
  }

  /** The EDI reception of the computer: `enabled`, `link` and `reading` (null when there is none). */
  reception(): Promise<unknown> {
    return this.machine("GET", "/reception", undefined, { timeoutMs: 15_000 });
  }

  /** Turn one switch of the reception; `send` takes the `sid` of a service. `reception_read_only` when it takes no orders. */
  switchReception(name: "multicast" | "announce" | "read_labels" | "format" | "send", value: boolean | string,
    sid?: string | number): Promise<unknown> {
    return this.machine("POST", "/reception/switch", { name, value, sid }, { timeoutMs: 15_000 });
  }

  /** The level calibration profiles of the RF analyzer (`calibration_profiles`). Reception only. */
  calibration(): Promise<unknown> {
    return this.machine("GET", "/analyzer/calibration", undefined, { timeoutMs: 15_000 });
  }

  /** One step of the level calibration; the fields go with the action (docs/SCREENS.md). Who tunes the receiver may take it. */
  calibrate(action: CalibrationAction, fields: Record<string, unknown> = {}): Promise<unknown> {
    return this.machine("POST", "/analyzer/calibration", { action, ...fields }, { timeoutMs: 15_000 });
  }

  /** Whether pairing by QR and discovery are on (both off as shipped), the fingerprint and the ports. Administrator. */
  pairingSettings(): Promise<unknown> {
    return this.machine("GET", "/pairing/settings");
  }

  /** Switch pairing, discovery or both; what is not named stays. Administrator. */
  setPairing(switches: { pairing?: boolean; discovery?: boolean }): Promise<unknown> {
    return this.machine("POST", "/pairing/settings", switches);
  }

  /** A code for the QR, good once and for 5 minutes. `origin` is `https://host:port` as the app will reach the server. */
  pairingCode(origin?: string): Promise<unknown> {
    return this.machine("POST", "/pairing/code", { origin });
  }

  /** What a code of the QR stands for (`origin`, `cert_fingerprint`), once. It needs no session. */
  readPairing(code: string): Promise<unknown> {
    return this.machine("GET", `/pairing/${encodeURIComponent(code)}`);
  }

  // Programs, streams and input modules: a simulated model on the server. None of these calls touches the transmitter.

  /** The FM stations and DAB ensembles, with the source the rules choose for each. */
  programs(): Promise<unknown> {
    return this.data("/programs");
  }

  program(programId: string): Promise<unknown> {
    return this.data(`/programs/${encodeURIComponent(programId)}`);
  }

  /** Replace all the programs, built on `baseRevision`. */
  setPrograms(baseRevision: number, programs: object[], reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/programs", "programs.replace", "programs", reason, { base_revision: baseRevision, programs }, commandId);
  }

  selectProgramSource(programId: string, source: "auto" | "primary" | "backup" | "emergency", reason?: string,
    commandId?: string): Promise<unknown> {
    return this.command(`/programs/${encodeURIComponent(programId)}/source`, "programs.source", programId, reason, { source }, commandId);
  }

  emergencyFile(programId: string): Promise<unknown> {
    return this.data(`/programs/${encodeURIComponent(programId)}/emergency-file`);
  }

  /** Register the description of the emergency file, or forget it with null. No audio is uploaded. */
  setEmergencyFile(programId: string, file: object | null, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/programs/${encodeURIComponent(programId)}/emergency-file`, "programs.emergency", programId, reason,
      { file }, commandId);
  }

  streams(): Promise<unknown> {
    return this.data("/streams");
  }

  /** Replace all the content streams, built on `baseRevision`. */
  setStreams(baseRevision: number, streams: object[], reason?: string, commandId?: string): Promise<unknown> {
    return this.command("/streams", "streams.replace", "streams", reason, { base_revision: baseRevision, streams }, commandId);
  }

  inputModules(): Promise<unknown> {
    return this.data("/input-modules");
  }

  /** Trust a module; `fingerprint` is the one that was seen. */
  authorizeInputModule(moduleId: string, fingerprint: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/input-modules/${encodeURIComponent(moduleId)}/authorize`, "modules.authorize", moduleId, reason,
      { fingerprint }, commandId);
  }

  revokeInputModule(moduleId: string, reason?: string, commandId?: string): Promise<unknown> {
    return this.command(`/input-modules/${encodeURIComponent(moduleId)}/revoke`, "modules.revoke", moduleId, reason, undefined, commandId);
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

  // The routes below are about the machine and its users, not about the radio: they are not under /api/v1.
  // None of them arms, unmutes or transmits.

  /**
   * Sign in with a password; the session token it answers is used by every later call of this client. With the second factor on,
   * the server refuses with `reason` "code_required" until `code` is given. The session ends at `logout`, when it expires, when the
   * server restarts or when the user is changed.
   */
  async login(user: string, password: string, code?: string): Promise<Session> {
    const session = (await this.machine("POST", "/auth/login", { user, password, ...(code === undefined ? {} : { code }) }, { timeoutMs: KEYED_MS })) as Session;
    this.token = session.token;
    this.actor = undefined;
    return session;
  }

  /** End the session and forget its token. */
  async logout(): Promise<void> {
    await this.machine("POST", "/auth/logout", {});
    this.token = undefined;
    this.actor = undefined;
  }

  /** Who is signed in. */
  account(): Promise<{ actor: string; role: Role; kind: "user" | "token"; two_factor: boolean }> {
    return this.machine("GET", "/auth/account") as Promise<{ actor: string; role: Role; kind: "user" | "token"; two_factor: boolean }>;
  }

  async changePassword(current: string, password: string): Promise<void> {
    await this.machine("POST", "/auth/password", { current, password }, { timeoutMs: KEYED_MS });
  }

  /** A new secret for an authenticator application; it counts after `confirmTwoFactor`. */
  setupTwoFactor(password: string): Promise<{ secret: string; uri: string }> {
    return this.machine("POST", "/auth/two-factor/start", { password }, { timeoutMs: KEYED_MS }) as Promise<{ secret: string; uri: string }>;
  }

  /** Switch the codes on. Keep what the server answers: what it shows here (`recovery_codes`) is not shown again. */
  confirmTwoFactor(code: string): Promise<{ recovery_codes?: string[] }> {
    return this.machine("POST", "/auth/two-factor/confirm", { code }, { timeoutMs: KEYED_MS }) as Promise<{ recovery_codes?: string[] }>;
  }

  /**
   * Other recovery codes, shown only now; the old ones stop working. Needs the second factor on. A recovery code is given
   * to `login` as the code when the application of the codes is not at hand, once each.
   */
  renewRecoveryCodes(password: string): Promise<{ recovery_codes: string[] }> {
    return this.machine("POST", "/auth/two-factor/recovery", { password }, { timeoutMs: KEYED_MS }) as Promise<{ recovery_codes: string[] }>;
  }

  /**
   * Set the own PIN (6 to 12 digits) for the screen of the equipment, or remove it with null. Needs the password. The
   * server refuses a new PIN with `reason` = `panel_pin_off` unless it is set to accept PINs.
   */
  async setPin(password: string, pin: string | null): Promise<void> {
    await this.machine("POST", "/auth/pin", { password, pin }, { timeoutMs: KEYED_MS });
  }

  /**
   * A short session for a person at the screen of the equipment, asked with the token of the screen (this client), which
   * keeps its own. Use `token` of the answer in another client. The session reaches `/api/v1`, `pinTouch` and `logout`
   * only and never administers. It arms and transmits only where the server is set to allow that from the screen.
   */
  pinLogin(user: string, pin: string): Promise<{ token: string; expires_at: string; actor: string; role: Role }> {
    return this.machine("POST", "/auth/pin-login", { user, pin }, { timeoutMs: KEYED_MS }) as Promise<{ token: string; expires_at: string; actor: string; role: Role }>;
  }

  /**
   * What the screen of the equipment needs before anybody signs in: `pin` (PIN sign in is on), `arm` (such a session may
   * arm and transmit), `idle_s` (seconds without anybody that end it) and `commissioned` (the unit was set up).
   */
  panel(): Promise<{ pin: boolean; arm: boolean; idle_s: number; commissioned: boolean }> {
    return this.machine("GET", "/auth/panel") as Promise<{ pin: boolean; arm: boolean; idle_s: number; commissioned: boolean }>;
  }

  /** Say that the person of this PIN session is still at the screen. Only a PIN session may. */
  pinTouch(): Promise<{ idle_s: number }> {
    return this.machine("POST", "/auth/pin-touch", {}) as Promise<{ idle_s: number }>;
  }

  async stopTwoFactor(password: string): Promise<void> {
    await this.machine("POST", "/auth/two-factor/off", { password }, { timeoutMs: KEYED_MS });
  }

  /** The open sessions of the signed in user (`sessions`); `current` marks the one of this client. */
  sessions(): Promise<unknown> {
    return this.machine("GET", "/auth/sessions");
  }

  /** End one of the own sessions; the answer has how many (`closed`) and the `sessions` left. */
  closeSession(sessionId: string): Promise<unknown> {
    return this.machine("POST", "/auth/sessions/close", { id: sessionId });
  }

  /** End every own session but the one of this client. */
  closeOtherSessions(): Promise<unknown> {
    return this.machine("POST", "/auth/sessions/close", { others: true });
  }

  /** The open sessions of everybody. Administrator only, as `roles` and `signOutUser`. */
  allSessions(): Promise<unknown> {
    return this.machine("GET", "/admin/sessions");
  }

  /** What each role may do (`roles`, with who has it) and the list of `actions`. Read only. */
  roles(): Promise<unknown> {
    return this.machine("GET", "/admin/roles");
  }

  /** End every session of another user; the account stays. */
  signOutUser(name: string): Promise<unknown> {
    return this.machine("POST", `/admin/users/${encodeURIComponent(name)}/sign-out`, {});
  }

  /** Health, machine figures and `restart_available` of the server. Administrator only, as the three calls below. */
  serverInfo(): Promise<unknown> {
    return this.machine("GET", "/admin/system");
  }

  /** The last lines of the server (`entries`), oldest first. */
  serverLogs(): Promise<unknown> {
    return this.machine("GET", "/admin/system/logs");
  }

  /** A file without secrets to hand to whoever helps. */
  diagnostics(): Promise<unknown> {
    return this.machine("GET", "/admin/system/diagnostics");
  }

  /** End the server so that the service manager starts it again. Refused unless `confirm` is true and the server allows it. */
  restartServer(confirm = false): Promise<unknown> {
    return this.machine("POST", "/admin/system/restart", { confirm });
  }

  /** The users (`users`) and whether the server can keep them (`available`). Administrator only, as the calls below. */
  users(): Promise<unknown> {
    return this.machine("GET", "/admin/users");
  }

  createUser(name: string, role: Role, password: string): Promise<unknown> {
    return this.machine("POST", "/admin/users", { name, role, password }, { timeoutMs: KEYED_MS });
  }

  changeUser(name: string, changes: { role?: Role; disabled?: boolean; password?: string; resetTwoFactor?: boolean }): Promise<unknown> {
    const { resetTwoFactor, ...rest } = changes;
    return this.machine("POST", `/admin/users/${encodeURIComponent(name)}`,
      { ...rest, ...(resetTwoFactor === undefined ? {} : { reset_two_factor: resetTwoFactor }) }, { timeoutMs: KEYED_MS });
  }

  /** The server refuses unless `confirm` is true. */
  deleteUser(name: string, confirm = false): Promise<unknown> {
    return this.machine("POST", `/admin/users/${encodeURIComponent(name)}/delete`, { confirm });
  }

  /** The encrypted backup of the state and the users, to keep as it is. */
  createBackup(passphrase: string): Promise<unknown> {
    return this.machine("POST", "/admin/backup", { passphrase }, { timeoutMs: SLOW_MS });
  }

  /**
   * Put a backup in place. The server needs `confirm`, the mute confirmed and the transmitter disarmed, and ends every session,
   * this one included. Restoring never unmutes.
   */
  restoreBackup(backup: unknown, passphrase: string, confirm = false): Promise<unknown> {
    return this.machine("POST", "/admin/backup/restore", { passphrase, backup, confirm }, { timeoutMs: SLOW_MS });
  }

  /** Open and check a backup without restoring it: `valid` and what it holds. Nothing changes. */
  verifyBackup(backup: unknown, passphrase: string): Promise<unknown> {
    return this.machine("POST", "/admin/backup/verify", { passphrase, backup }, { timeoutMs: SLOW_MS });
  }

  /** The backups the server makes by itself: `enabled`, `files`, `last_success` and `error`. */
  backupSchedule(): Promise<unknown> {
    return this.machine("GET", "/admin/backup/schedule");
  }

  /** Switches, installed versions, the package waiting for a decision and the last report. */
  updates(): Promise<unknown> {
    return this.machine("GET", "/admin/update");
  }

  /** Download and check the newest release of the component; installs nothing. */
  checkGithubUpdate(component: Component): Promise<unknown> {
    return this.machine("POST", "/admin/update/github", { component }, { timeoutMs: SLOW_MS });
  }

  /** Upload a package with its signature (the text of its `.sig` file); installs nothing. */
  uploadUpdate(fileName: string, data: Uint8Array<ArrayBuffer>, signature: string): Promise<unknown> {
    return this.machine("POST", "/admin/update/upload", undefined,
      { raw: data, headers: { "X-Synwave-File": fileName, "X-Synwave-Signature": signature.trim() }, timeoutMs: SLOW_MS });
  }

  /**
   * Install the plan that `updates` shows, in two steps. Without `confirmation` nothing changes: the answer carries
   * `confirmation.id` (see `confirmationId`), and the same call with it gives the order. `at` (ISO 8601) sets the
   * installation for later. The server refuses unless `confirm` is true.
   */
  installUpdate(planId: string, confirm = false, downgrade = false, confirmation?: string, at?: string): Promise<unknown> {
    return this.machine("POST", "/admin/update/install", { plan_id: planId, confirm, downgrade, confirmation, at }, { timeoutMs: SLOW_MS });
  }

  /** Take a scheduled installation back. */
  cancelUpdate(): Promise<unknown> {
    return this.machine("POST", "/admin/update/cancel", {});
  }

  /** Go back to the previous version, in the same two steps as `installUpdate`. */
  rollbackUpdate(component: Component, confirm = false, confirmation?: string): Promise<unknown> {
    return this.machine("POST", "/admin/update/rollback", { component, confirm, confirmation }, { timeoutMs: SLOW_MS });
  }

  /** The nodes of the unit, each with its status and fingerprint. Any role that reads. */
  nodes(): Promise<unknown> {
    return this.machine("GET", "/nodes");
  }

  /** Enrol the unit seen at that place; another fingerprint is refused, and so is a call without `confirm`. Administrator only. */
  enrolNode(nodeId: string, fingerprint: string, confirm = false): Promise<unknown> {
    return this.machine("POST", `/nodes/${encodeURIComponent(nodeId)}/enrol`, { fingerprint, confirm });
  }

  /** Take a node off the enrolled ones. Administrator only; refused without `confirm`. */
  removeNode(nodeId: string, confirm = false): Promise<unknown> {
    return this.machine("POST", `/nodes/${encodeURIComponent(nodeId)}/delete`, { confirm });
  }

  private async machine(method: string, path: string, body?: unknown, options?: RequestOptions): Promise<unknown> {
    return ((await this.request(method, "/api" + path, body, options)) as { data: unknown }).data;
  }

  /**
   * Switch a fault of the simulated subsystem on or off, for tests; the answer lists the `faults` now on. Simulator only:
   * the route exists only on a server started with `SYNWAVE_SIMULATOR_CONTROL=1` (else NOT_FOUND), and takes the
   * permission `simulate`. No equipment is touched.
   */
  setSimulatorFault(fault: string, active: boolean, commandId?: string): Promise<unknown> {
    return this.command("/sim/faults", "sim.fault", "simulator", undefined, { fault, active }, commandId);
  }

  /**
   * The figures of the server (`GET /metrics`) in the text format of Prometheus. It takes its own token, the one whose
   * SHA-256 the server holds in `SYNWAVE_METRICS_TOKEN_SHA256`, and never sends the token of this client. Without that
   * variable there is no such route and the call throws an `ApiError`.
   */
  async metrics(metricsToken: string): Promise<string> {
    const response = await fetch(this.base + "/metrics", {
      headers: { Accept: "text/plain", Authorization: "Bearer " + metricsToken },
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw await refusalOf(response);
    return response.text();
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

  private async request(method: string, path: string, body?: unknown, options: RequestOptions = {}): Promise<unknown> {
    const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
    if (this.token !== undefined) headers.Authorization = "Bearer " + this.token;
    if (options.raw !== undefined) headers["Content-Type"] = "application/octet-stream";
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetch(this.base + path, {
      method,
      headers,
      body: options.raw ?? (body === undefined ? undefined : JSON.stringify(body)),
      signal: AbortSignal.timeout(options.timeoutMs ?? 5000),
    });
    if (!response.ok) throw await refusalOf(response);
    return response.json();
  }
}
