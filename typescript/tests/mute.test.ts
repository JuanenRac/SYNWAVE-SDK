// =============================================================================
// SYNWAVE - typescript/tests/mute.test.ts
// Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
// GPL-3.0-or-later - see LICENSE
// =============================================================================
import assert from "node:assert/strict";
import { test } from "node:test";
import { muteStatus, transmitOrderStatus } from "../src/client.ts";

const view = (status?: unknown, rf: unknown = "MUTED") => ({
  state: "STOPPED", rf_condition: rf, ...(status === undefined ? {} : { mute_request: { status } }),
});

test("the mute status is read from every shape that carries a transmitter", () => {
  for (const shape of [view("REQUESTED"), { transmitter: view("REQUESTED") }, { command: {}, resource: view("REQUESTED") }]) {
    assert.equal(muteStatus(shape), "REQUESTED");
  }
});

test("what the server does not say is unknown, and a confirmation needs a muted RF condition", () => {
  for (const shape of [null, undefined, [], {}, view(), { mute_request: null }, view("DONE"), view(1)]) assert.equal(muteStatus(shape), "UNKNOWN");
  assert.equal(muteStatus(view("CONFIRMED")), "CONFIRMED");
  assert.equal(muteStatus(view("CONFIRMED", "FAULT-MUTED")), "CONFIRMED");
  for (const rf of ["ACTIVE", "UNKNOWN", undefined]) assert.equal(muteStatus(view("CONFIRMED", rf ?? null)), "UNCONFIRMED");
  assert.equal(muteStatus(view("UNCONFIRMED")), "UNCONFIRMED");
});

test("the status of an arm or an activate is only what the server says", () => {
  for (const status of ["REQUESTED", "CONFIRMED", "UNCONFIRMED", "REFUSED"]) {
    assert.equal(transmitOrderStatus({ resource: { tx_request: { status } } }), status);
  }
  for (const shape of [null, {}, { tx_request: null }, { tx_request: { status: "DONE" } }]) assert.equal(transmitOrderStatus(shape), "UNKNOWN");
});
