// SPDX-License-Identifier: Apache-2.0
// bollardeck.dock: the JavaScript twin of bollardeck.device.dock, held to the same behaviour vectors
// (conformance/dock/behaviour.json) that tests/test_dock.py runs against Python.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { CONFORMANCE, readJson, bollardeck } = require("./support.js");

const dock = bollardeck.dock;
const behaviour = readJson(CONFORMANCE, "dock", "behaviour.json");
const pairtree = readJson(CONFORMANCE, "dock-descriptor", "valid", "pairtree.json");

test("apply gives every vector's descriptor and never changes its argument", () => {
  for (const v of behaviour.apply) {
    const before = JSON.stringify(v.desc);
    assert.deepEqual(dock.apply(v.desc, v.msg), v.want, v.name);
    assert.equal(JSON.stringify(v.desc), before, v.name + ": apply changed its argument");
  }
});

test("peerMayHaveChanged answers every vector as Python does", () => {
  for (const v of behaviour.peer) assert.equal(dock.peerMayHaveChanged(v.msg), v.want, v.why);
});

test("no dock can say two carts are one person's", () => {
  for (const other of ["same_person", "other_person", "guest", ""]) {
    const slot = { index: 1, active: false, other: other };
    assert.ok(dock.problems(Object.assign({}, pairtree, { slot: slot })).length, other);
    for (const msg of [dock.hello(Object.assign({}, pairtree, { slot: slot })), { t: "swap", by: "button", slot: slot },
                       { t: "link", link: { via: "bridge", up: true }, slot: slot }]) {
      assert.ok(dock.messageProblems(msg, "dock").length, other + " " + msg.t);
      assert.deepEqual(dock.apply(pairtree, msg), pairtree);
    }
  }
  assert.equal(dock.withVerdict, undefined);
});

test("isActive and other answer every vector as Python does", () => {
  for (const v of behaviour.active) assert.deepEqual({ active: dock.isActive(v.desc), other: dock.other(v.desc) }, v.want, v.why);
});

test("numbers every reader holds, and nothing that is not an object", () => {
  assert.ok(dock.messageProblems({ t: "knob", knob: "volume", delta: 1, x: NaN }).length);
  assert.ok(dock.problems({ v: 2, "class": "speaker", x: [2 ** 53] }).length);
  assert.deepEqual(dock.problems({ v: 2, "class": "speaker", x: [2 ** 53 - 1, 2.5] }), []);
  assert.throws(() => dock.line(dock.hello({ v: 2, "class": "speaker", x: Infinity })), RangeError);
  const deep = '{"t":"a","x":' + "[".repeat(30000) + "]".repeat(30000) + "}";
  assert.equal(dock.parseLine(deep), null);
  for (const desc of [null, [1], "speaker", 7]) {
    assert.deepEqual([dock.chargeBudgetW(desc), dock.roleFor(desc), dock.isActive(desc)], [0, "pocket", false]);
  }
  assert.equal(dock.chargeBudgetW({}), dock.DEFAULT_CHARGE_W);
});

test("parseLine reads every line as Python does, as a string and as bytes", () => {
  for (const v of behaviour.lines) {
    assert.deepEqual(dock.parseLine(v.line), v.want, JSON.stringify(v.line));
    assert.deepEqual(dock.parseLine(new TextEncoder().encode(v.line)), v.want, JSON.stringify(v.line) + " as bytes");
  }
  for (const raw of [null, 7, new Uint8Array([0xff, 0xfe]), "x".repeat(70000)]) assert.equal(dock.parseLine(raw), null);
});

test("suggestArt places the art as Python does, and refuses what does not fit", () => {
  for (const v of behaviour.art) {
    if (v.want === null) assert.throws(() => dock.suggestArt(v.w, v.h, v.scale), RangeError);
    else assert.deepEqual(dock.suggestArt(v.w, v.h, v.scale), v.want);
  }
});

test("a sender sends only its own messages", () => {
  assert.deepEqual(dock.messageProblems(dock.colour("#000000"), "cart"), []);
  assert.ok(dock.messageProblems(dock.colour("#000000"), "dock").length);
  assert.ok(dock.messageProblems(dock.knob(1), "cart").length);
  assert.deepEqual(dock.messageProblems(dock.knob(1), "dock"), []);
  assert.throws(() => dock.messageProblems({ t: "knob" }, "hub"), RangeError);
});

test("the builders make valid messages and refuse bad values", () => {
  assert.deepEqual(dock.knob(-3), { t: "knob", knob: "volume", delta: -3 });
  assert.deepEqual(dock.knob(1, "volume", 40), { t: "knob", knob: "volume", delta: 1, t_ms: 40 });
  for (const bad of [0, 128, -128, 1.5, true, "1"]) assert.throws(() => dock.knob(bad), RangeError);
  assert.deepEqual(dock.colour("#1E90FF"), { t: "colour", rgb: "#1e90ff" });
  for (const bad of ["blue", "#0af", null]) assert.throws(() => dock.colour(bad), RangeError);
  assert.equal(dock.line(dock.swapRequest()), '{"t":"swap_request"}\n');
  assert.throws(() => dock.line({ t: "knob", knob: "volume", delta: 0 }), RangeError);
  assert.deepEqual(dock.parseLine(dock.line(dock.knob(5))), dock.knob(5));
});

test("who is seen, and what is in the other slot", () => {
  assert.equal(dock.isActive(pairtree), false);
  assert.equal(dock.isActive(Object.assign({}, pairtree, { slot: { index: 0, active: true, other: "empty" } })), true);
  assert.equal(dock.isActive({ v: 2, "class": "speaker" }), true);
  assert.equal(dock.isActive(dock.PLAIN), true);
  assert.equal(dock.isActive(dock.NO_DOCK), false);
  assert.equal(dock.isActive(null), false);
  assert.equal(dock.other(pairtree), "unknown");
  assert.equal(dock.roleFor(pairtree), "primary");
  assert.equal(dock.roleFor(pairtree, true), "guest");
  assert.equal(dock.roleFor(dock.PLAIN), "tv");
  assert.equal(dock.roleFor(null), "pocket");
  assert.equal(dock.chargeBudgetW(pairtree), 5);
  assert.equal(dock.chargeBudgetW({ v: 2, "class": "speaker", charge_w: NaN }), 5);
  assert.equal(dock.chargeBudgetW(dock.NO_DOCK), 0);
  assert.deepEqual(dock.problems(dock.NO_DOCK), []);
  assert.ok(dock.problems({ v: 1, "class": "speaker" }).length);
});

test("hello and descriptor are inverse", () => {
  assert.deepEqual(dock.descriptor(dock.hello(pairtree)), pairtree);
});
