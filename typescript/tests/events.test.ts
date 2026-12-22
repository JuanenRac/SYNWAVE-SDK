// =============================================================================
// SYNWAVE - typescript/tests/events.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createServer, type Server } from "node:http";
import type { AddressInfo, Socket } from "node:net";
import { test } from "node:test";
import { ApiError, SynwaveClient } from "../src/client.ts";
import type { FollowItem } from "../src/events.ts";

const GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";
const BOOT = "boot-1";

const event = (sequence: number, boot = BOOT) => ({
  event_id: `e${sequence}`, event_type: "TEST", severity: "INFO", source: "t", timestamp_utc: "2000-01-01T00:00:00.000Z", boot_id: boot, sequence,
});
const snapshot = (boot = BOOT) => ({
  type: "snapshot", data: { boot_id: boot, config_generation: 0, health: "ONLINE", transmitter: {}, alarms: [], telemetry: [] },
});

type Step = ["send", unknown] | ["close", number] | ["drop"] | ["hold"];

function frame(opcode: number, payload: Buffer): Buffer {
  const head = payload.length < 126 ? Buffer.from([0x80 | opcode, payload.length]) : Buffer.from([0x80 | opcode, 126, payload.length >> 8, payload.length & 0xff]);
  return Buffer.concat([head, payload]);
}

/** A server that plays one script for each WebSocket connection and answers the events route from a list. */
async function withServer(
  scripts: Step[][],
  answers: unknown[],
  run: (url: string, seen: { auths: unknown[]; queries: string[] }) => Promise<void>,
): Promise<void> {
  const seen = { auths: [] as unknown[], queries: [] as string[] };
  const sockets = new Set<Socket>();
  const server: Server = createServer((request, response) => {
    seen.queries.push(request.url ?? "");
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ status: "ok", data: answers.shift() }));
  });
  server.on("upgrade", (request, socket: Socket) => {
    sockets.add(socket);
    const accept = createHash("sha1").update(String(request.headers["sec-websocket-key"]) + GUID).digest("base64");
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    const script = scripts.shift() ?? [["hold"]];
    socket.once("data", (data: Buffer) => {
      // The first frame of the client is its token; it is masked.
      const size = (data[1] as number) & 0x7f;
      const mask = data.subarray(2, 6);
      seen.auths.push(JSON.parse(Buffer.from(data.subarray(6, 6 + size).map((byte, index) => byte ^ (mask[index % 4] as number))).toString()));
      for (const step of script) {
        if (step[0] === "send") socket.write(frame(0x1, Buffer.from(JSON.stringify(step[1]))));
        else if (step[0] === "close") {
          socket.end(frame(0x8, Buffer.concat([Buffer.from([step[1] >> 8, step[1] & 0xff]), Buffer.from("bye")])));
          return;
        } else if (step[0] === "drop") {
          socket.destroy();
          return;
        } else return;
      }
    });
    socket.on("error", () => undefined);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    await run(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`, seen);
  } finally {
    for (const socket of sockets) socket.destroy();
    server.closeAllConnections();
    server.close();
  }
}

async function collect(stream: AsyncGenerator<FollowItem>, count: number): Promise<FollowItem[]> {
  const items: FollowItem[] = [];
  try {
    for await (const item of stream) {
      items.push(item);
      if (items.length === count) break;
    }
  } finally {
    await stream.return(undefined);
  }
  return items;
}

const sequences = (items: FollowItem[]) => items.map((item) => (item.kind === "event" ? `${item.event.sequence}${item.replayed ? "r" : ""}` : item.kind));

test("sends the token and yields the snapshot, the events and the readings", async () => {
  await withServer([[["send", snapshot()], ["send", { type: "event", event: event(1) }], ["send", { type: "telemetry", readings: [{ metric_id: "m" }] }], ["hold"]]], [], async (url, seen) => {
    const items = await collect(new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000 }), 3);
    assert.deepEqual(seen.auths, [{ type: "auth", token: "good" }]);
    assert.deepEqual(sequences(items), ["snapshot", "1", "telemetry"]);
    assert.equal(items[0]?.kind === "snapshot" && items[0].reason, "first");
    assert.deepEqual(items[2], { kind: "telemetry", readings: [{ metric_id: "m" }] });
  });
});

test("a reconnection with the same boot gives the events missed and no duplicates", async () => {
  const scripts: Step[][] = [
    [["send", snapshot()], ["send", { type: "event", event: event(1) }], ["send", { type: "event", event: event(2) }], ["drop"]],
    [["send", snapshot()], ["send", { type: "event", event: event(4) }], ["send", { type: "event", event: event(4) }], ["send", { type: "event", event: event(5) }], ["hold"]],
  ];
  await withServer(scripts, [{ snapshot_required: false, events: [event(3), event(4)] }], async (url, seen) => {
    const waits: number[] = [];
    const items = await collect(new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000, sleep: async (ms) => void waits.push(ms) }), 6);
    assert.deepEqual(sequences(items), ["snapshot", "1", "2", "3r", "4r", "5"]);
    assert.deepEqual(seen.queries, ["/api/v1/events?boot_id=boot-1&sequence=2"]);
    assert.deepEqual(waits, [500]);
  });
});

test("a server with another boot gives a new snapshot and no replay", async () => {
  const scripts: Step[][] = [
    [["send", snapshot()], ["send", { type: "event", event: event(7) }], ["drop"]],
    [["send", snapshot("boot-2")], ["send", { type: "event", event: event(1, "boot-2") }], ["hold"]],
  ];
  await withServer(scripts, [], async (url, seen) => {
    const items = await collect(new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000, sleep: async () => undefined }), 4);
    assert.deepEqual(sequences(items), ["snapshot", "7", "snapshot", "1"]);
    const second = items[2];
    assert.ok(second?.kind === "snapshot" && second.reason === "restarted" && second.data.boot_id === "boot-2");
    assert.deepEqual(seen.queries, []);
  });
});

test("when the server cannot give every event it says so with a snapshot", async () => {
  const scripts: Step[][] = [[["send", snapshot()], ["send", { type: "event", event: event(1) }], ["drop"]], [["send", snapshot()], ["hold"]]];
  await withServer(scripts, [{ snapshot_required: true, events: [] }], async (url) => {
    const items = await collect(new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000, sleep: async () => undefined }), 3);
    assert.deepEqual(sequences(items), ["snapshot", "1", "snapshot"]);
    const last = items[2];
    assert.ok(last?.kind === "snapshot" && last.reason === "events_lost");
  });
});

test("a jump in the sequence fetches what is missing first", async () => {
  const scripts: Step[][] = [[["send", snapshot()], ["send", { type: "event", event: event(1) }], ["send", { type: "event", event: event(4) }], ["hold"]]];
  await withServer(scripts, [{ snapshot_required: false, events: [event(2), event(3), event(4)] }], async (url) => {
    const items = await collect(new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000 }), 5);
    assert.deepEqual(sequences(items), ["snapshot", "1", "2r", "3r", "4"]);
  });
});

test("a refused token is an error and is not retried", async () => {
  await withServer([[["close", 1008]]], [], async (url) => {
    const waits: number[] = [];
    await assert.rejects(
      collect(new SynwaveClient(url, "bad").follow({ idleTimeoutMs: 2000, sleep: async (ms) => void waits.push(ms) }), 1),
      (error: unknown) => error instanceof ApiError && error.status === 401 && error.code === "UNAUTHENTICATED",
    );
    assert.deepEqual(waits, []);
  });
});

test("the wait doubles up to its limit and the failures end in an error", async () => {
  const closed = createServer();
  await new Promise<void>((resolve) => closed.listen(0, "127.0.0.1", resolve));
  const port = (closed.address() as AddressInfo).port;
  await new Promise<void>((resolve) => closed.close(() => resolve()));
  const waits: number[] = [];
  const client = new SynwaveClient(`http://127.0.0.1:${port}`, "good");
  await assert.rejects(collect(client.follow({ backoffMs: [1, 3], maxFailures: 5, sleep: async (ms) => void waits.push(ms) }), 1));
  assert.deepEqual(waits, [1, 2, 3, 3]);
});

test("the stream ends when it is aborted", async () => {
  await withServer([[["send", snapshot()], ["hold"]]], [], async (url) => {
    const controller = new AbortController();
    const items: FollowItem[] = [];
    for await (const item of new SynwaveClient(url, "good").follow({ idleTimeoutMs: 2000, signal: controller.signal })) {
      items.push(item);
      controller.abort();
      break;
    }
    assert.equal(items.length, 1);
  });
});

test("it needs a token", async () => {
  await assert.rejects(collect(new SynwaveClient("http://127.0.0.1:1").follow(), 1), /needs a token/);
});
