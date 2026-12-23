// =============================================================================
// SYNWAVE - typescript/src/mqtt.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// Reads what SYNWAVE-SERVER publishes on its MQTT topics, as the AsyncAPI contract of the server describes it.
//
// The SDK has no MQTT library of its own and opens no connection: connect with the client you already use, call `subscribeAll`
// with its subscribe function and give every message to `MqttFollower.feed`. The server only publishes: nothing is ever
// published from here, and no item leads to transmission. A message that does not match the contract becomes an `invalid`
// item and is never thrown, so one bad message does not stop a stream.
import type { SynwaveEvent } from "./events.ts";

/** Topic, quality of service and whether the server retains it, as in the contract. Only the status is retained. */
export const TOPICS = {
  status: { topic: "synwave/server/status", qos: 1, retain: true },
  events: { topic: "synwave/server/events", qos: 1, retain: false },
  alarms: { topic: "synwave/server/alarms", qos: 1, retain: false },
  telemetry: { topic: "synwave/server/telemetry", qos: 0, retain: false },
} as const;

/** Major version of the MQTT contract this reader follows; any minor version of it only adds to it. */
export const CONTRACT_MAJOR = 1;

type Name = keyof typeof TOPICS;

/**
 * - `status`: the status of the server (`ok`, or `offline` from its last will) with `contract`, the version of the MQTT contract
 *   it speaks (null from a server that does not say it). A status of another major version is `invalid`.
 * - `event`: an event, once and in order; `replayed` is true when it was fetched after a jump in the sequence.
 * - `gap`: events may have been lost (`restarted`: another `boot_id`; `events_lost`). Read the state again.
 * - `alarms` and `telemetry`: the active alarms and the readings of one sampling.
 */
export type MqttItem =
  | { kind: "status"; status: "ok" | "offline"; service: string; version: string; contract: string | null }
  | { kind: "event"; event: SynwaveEvent; replayed: boolean }
  | { kind: "gap"; reason: "restarted" | "events_lost" }
  | { kind: "alarms"; boot_id: string; timestamp_utc: string; alarms: Record<string, unknown>[] }
  | { kind: "telemetry"; boot_id: string; timestamp_utc: string; readings: Record<string, unknown>[] }
  | { kind: "invalid"; topic: string; reason: string };

/** What the events route of the API answers. */
export interface EventsAnswer {
  snapshot_required?: boolean;
  events?: SynwaveEvent[];
}

/** Subscribes to the four topics with the quality of service of the contract. `subscribe(topic, qos)` is the one of your client. */
export function subscribeAll(subscribe: (topic: string, qos: number) => unknown): void {
  for (const { topic, qos } of Object.values(TOPICS)) subscribe(topic, qos);
}

type Body = Record<string, unknown>;

const isObject = (value: unknown): value is Body => typeof value === "object" && value !== null && !Array.isArray(value);
const isText = (value: unknown): value is string => typeof value === "string" && value !== "";
const isList = (value: unknown): value is Body[] => Array.isArray(value) && value.every(isObject);

function problem(name: Name, body: Body): string | null {
  if (name === "status") {
    if (body.status !== "ok" && body.status !== "offline") return "status must be ok or offline";
    if (body.transmit !== "inhibited") return "transmit must be inhibited";
    if (body.contract !== undefined) {
      const version = typeof body.contract === "string" ? /^([0-9]+)\.[0-9]+$/.exec(body.contract) : null;
      if (version === null || Number(version[1]) !== CONTRACT_MAJOR) return "this version of the MQTT contract is not supported";
    }
    return !isText(body.service) ? "service must be a text" : !isText(body.version) ? "version must be a text" : null;
  }
  if (name === "events") {
    for (const field of ["event_id", "event_type", "severity", "source", "timestamp_utc", "boot_id"]) {
      if (!isText(body[field])) return `${field} must be a text`;
    }
    return Number.isInteger(body.sequence) && (body.sequence as number) >= 0 ? null : "sequence must be a whole number";
  }
  if (!isText(body.boot_id)) return "boot_id must be a text";
  if (!isText(body.timestamp_utc)) return "timestamp_utc must be a text";
  const key = name === "alarms" ? "alarms" : "readings";
  return isList(body[key]) ? null : `${key} must be a list of objects`;
}

/**
 * Turns the messages of the topics into items, and keeps the `boot_id` and the sequence to notice lost events. MQTT cannot replay
 * what was missed: give `fetchEvents` (the `events` method of the client) to fetch them from the API after a jump in the
 * sequence of the same boot; without it, or when the server cannot give them all, a `gap` is reported instead.
 */
export class MqttFollower {
  bootId: string | null = null;
  sequence: number | null = null;

  constructor(private readonly fetchEvents?: (bootId: string, sequence: number) => Promise<unknown>) {}

  async feed(topic: string, payload: Uint8Array | string, retain = false): Promise<MqttItem[]> {
    const name = (Object.keys(TOPICS) as Name[]).find((key) => TOPICS[key].topic === topic);
    if (name === undefined) return [];
    const invalid = (reason: string): MqttItem[] => [{ kind: "invalid", topic, reason }];
    if (retain && !TOPICS[name].retain) return invalid("retained message on a topic the server never retains");
    let body: unknown;
    try {
      body = JSON.parse(typeof payload === "string" ? payload : new TextDecoder("utf-8", { fatal: true }).decode(payload));
    } catch {
      return invalid("the payload is not JSON");
    }
    if (!isObject(body)) return invalid("the payload is not an object");
    const wrong = problem(name, body);
    if (wrong !== null) return invalid(wrong);
    if (name === "status") return [{ kind: "status", status: body.status as "ok" | "offline", service: body.service as string, version: body.version as string, contract: (body.contract as string | undefined) ?? null }];
    if (name === "events") return this.event(body as unknown as SynwaveEvent);
    if (name === "alarms") return [{ kind: "alarms", boot_id: body.boot_id as string, timestamp_utc: body.timestamp_utc as string, alarms: body.alarms as Body[] }];
    return [{ kind: "telemetry", boot_id: body.boot_id as string, timestamp_utc: body.timestamp_utc as string, readings: body.readings as Body[] }];
  }

  private async event(event: SynwaveEvent): Promise<MqttItem[]> {
    const out: MqttItem[] = [];
    if (this.bootId !== null && event.boot_id !== this.bootId) {
      out.push({ kind: "gap", reason: "restarted" });
      this.sequence = null;
    }
    this.bootId = event.boot_id;
    if (this.sequence !== null) {
      if (event.sequence <= this.sequence) return out;
      if (event.sequence > this.sequence + 1) out.push(...(await this.catchUp(event.sequence)));
    }
    this.sequence = event.sequence;
    out.push({ kind: "event", event, replayed: false });
    return out;
  }

  private async catchUp(upto: number): Promise<MqttItem[]> {
    const lost: MqttItem[] = [{ kind: "gap", reason: "events_lost" }];
    if (this.fetchEvents === undefined || this.bootId === null || this.sequence === null) return lost;
    let answer: unknown;
    try {
      answer = await this.fetchEvents(this.bootId, this.sequence);
    } catch {
      return lost;
    }
    if (!isObject(answer) || answer.snapshot_required === true) return lost;
    const out: MqttItem[] = [];
    let hole = false;
    for (const missed of Array.isArray(answer.events) ? (answer.events as SynwaveEvent[]) : []) {
      if (isObject(missed) && Number.isInteger(missed.sequence) && this.sequence < missed.sequence && missed.sequence < upto) {
        hole = hole || missed.sequence !== this.sequence + 1;
        this.sequence = missed.sequence;
        out.push({ kind: "event", event: missed, replayed: true });
      }
    }
    if (hole || this.sequence + 1 !== upto) out.push(...lost);
    return out;
  }
}
