// =============================================================================
// SYNWAVE - typescript/src/events.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
// Follows the events and the readings of the server over the WebSocket and reconnects without losing events.
// The channel only publishes: nothing is sent to the server but the token, and no item leads to transmission.
import { ApiError, type SynwaveClient } from "./client.ts";

export interface SynwaveEvent {
  boot_id: string;
  sequence: number;
  [field: string]: unknown;
}

/**
 * - `snapshot`: the state, with `reason` `first`, `restarted` (the server has another `boot_id`), `reconnected` (no event had been
 *   seen yet) or `events_lost` (the server could not give every event after the last one seen). Read the state again from `data`.
 * - `event`: an event, in order and once; `replayed` is true when it comes from the events missed while disconnected.
 * - `telemetry`: the readings of one sampling, with the `fm` and `dab` snapshots when the server sends them.
 */
export type FollowItem =
  | { kind: "snapshot"; reason: "first" | "restarted" | "reconnected" | "events_lost"; data: Record<string, unknown> }
  | { kind: "event"; event: SynwaveEvent; replayed: boolean }
  | { kind: "telemetry"; readings: unknown[]; fm?: unknown[]; dab?: unknown[] };

export interface FollowOptions {
  /** First and longest wait before reconnecting, in milliseconds; it doubles after each failure. */
  backoffMs?: [number, number];
  /** Failures in a row after which the last error is thrown; none by default. */
  maxFailures?: number;
  /** How long the channel may be silent: the server sends a reading at every sampling, so a longer silence is a dead connection. */
  idleTimeoutMs?: number;
  /** Ends the stream. */
  signal?: AbortSignal;
  /** For tests: how to wait. */
  sleep?: (ms: number) => Promise<void>;
}

class Closed extends Error {
  constructor(readonly code: number | undefined, readonly reason = "") {
    super(code === undefined ? "connection lost" : `closed ${code}: ${reason}`);
  }
}

/** One connection: messages come out in order, a close or an error ends the wait with `Closed`. */
class Channel {
  private readonly queue: (string | Closed)[] = [];
  private waiting: ((item: string | Closed) => void) | undefined;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private ended = false;
  private readonly socket: WebSocket;

  private constructor(url: string, private readonly idleMs: number) {
    this.socket = new WebSocket(url);
    this.socket.onmessage = (message) => this.push(String(message.data));
    this.socket.onclose = (closing) => this.finish(new Closed(closing.code === 1005 || closing.code === 1006 ? undefined : closing.code, closing.reason));
    this.socket.onerror = () => this.finish(new Closed(undefined));
  }

  static async open(url: string, idleMs: number, signal: AbortSignal | undefined): Promise<Channel> {
    const channel = new Channel(url, idleMs);
    let giveUp: ReturnType<typeof setTimeout> | undefined;
    await new Promise<void>((resolve, reject) => {
      const abort = () => reject(new Closed(undefined, "aborted"));
      // Whatever ends the attempt (an error, a close, silence or an abort) must end the wait: a refused connection reports differently by platform.
      giveUp = setTimeout(() => reject(new Closed(undefined, "no answer")), idleMs);
      signal?.addEventListener("abort", abort, { once: true });
      channel.socket.onopen = () => {
        clearTimeout(giveUp);
        signal?.removeEventListener("abort", abort);
        channel.arm();
        resolve();
      };
      channel.socket.addEventListener("error", () => reject(new Closed(undefined)), { once: true });
      channel.socket.addEventListener("close", () => reject(new Closed(undefined)), { once: true });
    }).catch((error: unknown) => {
      clearTimeout(giveUp);
      channel.close();
      throw error;
    });
    return channel;
  }

  private arm(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.finish(new Closed(undefined, "idle")), this.idleMs);
  }

  private push(item: string | Closed): void {
    if (typeof item === "string") this.arm();
    if (this.waiting !== undefined) {
      const take = this.waiting;
      this.waiting = undefined;
      take(item);
    } else this.queue.push(item);
  }

  private finish(closed: Closed): void {
    if (this.ended) return;
    this.ended = true;
    clearTimeout(this.timer);
    this.push(closed);
    try {
      this.socket.close();
    } catch {
      // already closed
    }
  }

  send(text: string): void {
    this.socket.send(text);
  }

  async receive(): Promise<string> {
    const item = this.queue.shift() ?? (await new Promise<string | Closed>((resolve) => (this.waiting = resolve)));
    if (item instanceof Closed) {
      this.queue.unshift(item);
      throw item;
    }
    return item;
  }

  close(): void {
    this.ended = true;
    clearTimeout(this.timer);
    this.socket.onmessage = null;
    this.socket.onclose = null;
    this.socket.onerror = null;
    try {
      this.socket.close();
    } catch {
      // already closed
    }
  }
}

const wait = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

function parse(text: string): Record<string, unknown> {
  try {
    const message: unknown = JSON.parse(text);
    return typeof message === "object" && message !== null && !Array.isArray(message) ? (message as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

type Missed = { snapshot_required?: boolean; events?: SynwaveEvent[] };

export async function* followEvents(client: SynwaveClient, options: FollowOptions = {}): AsyncGenerator<FollowItem> {
  const { url, token } = client.streamTarget();
  if (token === undefined) throw new Error("following the events needs a token");
  const [firstWait, longestWait] = options.backoffMs ?? [500, 30_000];
  const sleep = options.sleep ?? wait;
  const signal = options.signal;
  let bootId: string | undefined;
  let sequence: number | undefined;
  let failures = 0;
  let delay = firstWait;
  const stopped = (): boolean => signal?.aborted === true;
  const missedAfter = (boot: string, last: number) => client.events(boot, last) as Promise<Missed>;

  while (!stopped()) {
    let channel: Channel | undefined;
    let failure: unknown;
    try {
      channel = await Channel.open(url, options.idleTimeoutMs ?? 30_000, signal);
      channel.send(JSON.stringify({ type: "auth", token }));
      for (;;) {
        const message = parse(await channel.receive());
        if (message.type === "snapshot") {
          failures = 0;
          delay = firstWait;
          const data = (message.data ?? {}) as Record<string, unknown>;
          const snapshotBoot = data.boot_id as string | undefined;
          let reason: "first" | "restarted" | "reconnected" | "events_lost" | undefined;
          let replay: SynwaveEvent[] = [];
          if (bootId === undefined) reason = "first";
          else if (snapshotBoot !== bootId) reason = "restarted";
          else if (sequence === undefined) reason = "reconnected";
          else {
            const missed = await missedAfter(bootId, sequence);
            if (missed.snapshot_required === true) reason = "events_lost";
            else replay = missed.events ?? [];
          }
          if (reason !== undefined) {
            bootId = snapshotBoot;
            sequence = undefined;
            yield { kind: "snapshot", reason, data };
          }
          for (const event of replay) {
            sequence = event.sequence;
            yield { kind: "event", event, replayed: true };
          }
        } else if (message.type === "event" && typeof message.event === "object" && message.event !== null && bootId !== undefined) {
          const event = message.event as SynwaveEvent;
          // Another boot slipped in between: nothing known about it is reliable, read the state again.
          if (event.boot_id !== bootId) throw new Closed(undefined, "boot changed");
          if (sequence !== undefined && typeof event.sequence === "number") {
            if (event.sequence <= sequence) continue;
            if (event.sequence > sequence + 1) {
              for (const missed of (await missedAfter(bootId, sequence)).events ?? []) {
                if (missed.sequence < event.sequence) {
                  sequence = missed.sequence;
                  yield { kind: "event", event: missed, replayed: true };
                }
              }
            }
          }
          if (typeof event.sequence === "number") sequence = event.sequence;
          yield { kind: "event", event, replayed: false };
        } else if (message.type === "telemetry" && bootId !== undefined) {
          yield {
            kind: "telemetry",
            readings: Array.isArray(message.readings) ? message.readings : [],
            ...(Array.isArray(message.fm) ? { fm: message.fm } : {}),
            ...(Array.isArray(message.dab) ? { dab: message.dab } : {}),
          };
        }
      }
    } catch (error) {
      if (stopped()) return;
      if (error instanceof Closed && error.code === 1008) {
        throw new ApiError(401, "UNAUTHENTICATED", "the server closed the channel: " + error.reason);
      }
      if (error instanceof ApiError) throw error;
      failure = error;
    } finally {
      channel?.close();
    }
    failures += 1;
    if (options.maxFailures !== undefined && failures >= options.maxFailures) throw failure;
    await sleep(delay);
    delay = Math.min(delay * 2, longestWait);
  }
}
