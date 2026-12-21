// =============================================================================
// SYNWAVE - typescript/tests/client.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { ApiError, SynwaveClient } from "../src/client.ts";

interface Seen {
  method: string;
  path: string;
  auth: string | undefined;
  body: Record<string, unknown> | undefined;
}

async function withServer(run: (url: string, seen: Seen[]) => Promise<void>): Promise<void> {
  const seen: Seen[] = [];
  const server = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      const text = Buffer.concat(chunks).toString();
      const path = request.url ?? "";
      seen.push({
        method: request.method ?? "",
        path,
        auth: request.headers.authorization,
        body: text === "" ? undefined : (JSON.parse(text) as Record<string, unknown>),
      });
      response.setHeader("Content-Type", "application/json");
      if (path.startsWith("/api/v1/") && request.headers.authorization !== "Bearer good") {
        response.statusCode = 401;
        response.end(JSON.stringify({ status: "error", error: { code: "UNAUTHENTICATED", message: "No token", retryable: false } }));
      } else if (path === "/api/v1/broken") {
        response.statusCode = 500;
        response.end(JSON.stringify({ oops: true }));
      } else if (path === "/api/v1/me") {
        response.end(JSON.stringify({ data: { actor: "maria", role: "operator", permissions: ["read", "inhibit"] } }));
      } else if (request.method === "POST") {
        response.end(JSON.stringify({ data: { command: { outcome: "ACCEPTED" } } }));
      } else {
        response.statusCode = path === "/api/info" ? 404 : 200;
        response.end(JSON.stringify(path.startsWith("/api/v1/") ? { data: { path } } : { path }));
      }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    await run(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`, seen);
  } finally {
    server.closeAllConnections();
    server.close();
  }
}

test("asks the health endpoint and reports a refusal", async () => {
  await withServer(async (url) => {
    const client = new SynwaveClient(url);
    assert.deepEqual(await client.health(), { path: "/api/health" });
    await assert.rejects(client.info(), /404/);
  });
});

test("refuses other schemes", () => {
  assert.throws(() => new SynwaveClient("file:///etc/passwd"));
});

test("reads send the token and return the data", async () => {
  await withServer(async (url, seen) => {
    const client = new SynwaveClient(url, "good");
    assert.equal((await client.me()).actor, "maria");
    assert.deepEqual(await client.alarms(), { path: "/api/v1/alarms" });
    assert.deepEqual(await client.events("boot 1", 7), { path: "/api/v1/events?boot_id=boot+1&sequence=7" });
    assert.deepEqual(await client.events(), { path: "/api/v1/events" });
    assert.deepEqual(new Set(seen.map((item) => item.auth)), new Set(["Bearer good"]));
  });
});

test("a refusal becomes an ApiError", async () => {
  await withServer(async (url) => {
    await assert.rejects(new SynwaveClient(url).alarms(), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.deepEqual([error.status, error.code, error.retryable], [401, "UNAUTHENTICATED", false]);
      return true;
    });
  });
});

test("an answer that is not an envelope is unknown", async () => {
  await withServer(async (url) => {
    const client = new SynwaveClient(url, "good") as unknown as { data(path: string): Promise<unknown> };
    await assert.rejects(client.data("/broken"), (error: unknown) => error instanceof ApiError && error.code === "UNKNOWN" && error.status === 500);
  });
});

test("inhibit is a command with the actor of the token, asked once", async () => {
  await withServer(async (url, seen) => {
    const client = new SynwaveClient(url, "good");
    await client.inhibitRf("test", "c-1");
    await client.inhibitRf();
    assert.equal(seen.filter((item) => item.path === "/api/v1/me").length, 1);
    const posts = seen.filter((item) => item.method === "POST");
    assert.equal(posts[0]?.path, "/api/v1/rf/inhibit");
    const body = posts[0]?.body ?? {};
    assert.deepEqual([body.command_id, body.actor, body.target, body.action, body.reason], ["c-1", "maria", "rf", "rf.inhibit", "test"]);
    assert.match(String(body.timestamp_utc), /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/);
    assert.notEqual(posts[1]?.body?.command_id, "c-1");
  });
});

test("acknowledge and clear-fault match the routes", async () => {
  await withServer(async (url, seen) => {
    const client = new SynwaveClient(url, "good");
    await client.acknowledgeAlarm("a/1");
    await client.clearFault("a-2", "checked");
    const [acknowledge, clear] = seen.filter((item) => item.method === "POST");
    assert.equal(acknowledge?.path, "/api/v1/alarms/a%2F1/acknowledge");
    assert.deepEqual([acknowledge?.body?.action, acknowledge?.body?.target, acknowledge?.body?.parameters], ["alarm.acknowledge", "a/1", undefined]);
    assert.equal(clear?.path, "/api/v1/maintenance/clear-fault");
    assert.deepEqual([clear?.body?.action, clear?.body?.target, clear?.body?.parameters], ["fault.clear", "a-2", { alarm_id: "a-2" }]);
  });
});

test("there is no call that arms or transmits", () => {
  const names = Object.getOwnPropertyNames(SynwaveClient.prototype).filter((name) => name !== "constructor");
  assert.deepEqual(names.filter((name) => /^(arm|start|transmit[A-Z_]|commit)/.test(name)), []);
});
