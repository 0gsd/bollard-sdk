// SPDX-License-Identifier: Apache-2.0
// bollardeck.opups: the JavaScript twin of python/bollardeck/opups and bollardeck.opups.service, held to the vectors
// tests/test_opups.py runs against Python (conformance/opups/).
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { CONFORMANCE, readJson, bollardeck } = require("./support.js");

const O = bollardeck.opups;
const B = readJson(CONFORMANCE, "opups", "behaviour.json");
const pointers = (found) => Array.from(new Set(found.map((p) => p.split(": ")[0]))).sort();

test("the schema parts give the index's verdicts", () => {
  for (const v of readJson(CONFORMANCE, "opups", "schema-parts.json").vectors) {
    assert.equal(bollardeck.schema.validate(v.schema, v.doc).length === 0, v.valid, v.why);
  }
});

test("canonical writes RFC 8785 as Python does", () => {
  for (const c of B.canonical) assert.equal(new TextDecoder().decode(O.canonical(c.value)), c.want);
  assert.throws(() => O.canonical({ a: 1.5 }), RangeError);
  assert.throws(() => O.canonical({ a: -0 }), RangeError);
  assert.throws(() => O.canonical({ "é": 1 }), RangeError);
  assert.throws(() => O.canonical({ a: "\ud800" }), RangeError);
});

test("the subject and content hashes are Python's", async () => {
  for (const h of B.hashes) assert.equal(await O.subjectHash(h.subject), h.subject_hash);
  for (const c of B.content) assert.equal(await O.contentHash(c.record), c.content_hash, c.name || "the example");
  const rec = B.content[0].record;
  for (const odd of [5, true, ["en"], ""]) {        // only a non-empty string is shown, as in Python
    assert.equal(await O.contentHash(Object.assign({}, rec, { locale: odd })), await O.contentHash(rec));
  }
});

test("loads reads and refuses every text as Python does", () => {
  for (const c of B.loads) {
    let ok = true;
    try { O.loads(c.text); } catch (e) { ok = false; assert.ok(e instanceof RangeError || e instanceof SyntaxError, String(e)); }
    assert.equal(ok, c.ok, c.text.slice(0, 60));
  }
});

test("problems reports the places Python reports", () => {
  for (const p of B.problems) assert.deepEqual(pointers(O.problems(p.doc, p.what, p.sender_kind)), p.want, p.name);
});

test("answerProblems reports the places Python reports", () => {
  for (const a of B.answers) assert.deepEqual(pointers(O.answerProblems(a.opup, a.answer)), a.want, a.name);
});

test("hosts and addresses", () => {
  for (const h of B.hosts) assert.equal(O.hostProblems(h.url).length === 0, h.ok, h.url);
  for (const a of B.addresses) {
    assert.equal(O.hasAddress(a.text), a.want, a.text);
    assert.equal(O.hasAddress(a.text, true), a.own_agent, a.text);
  }
});

test("the contract's URL rule, by OP01's vectors", () => {
  const v = readJson(CONFORMANCE, "opups", "url-like.json");
  assert.deepEqual(v.tlds, bollardeck.constants.OPUP_URL_TLDS);
  for (const x of v.refused) {
    assert.equal(O.hasAddress(x.text), true, x.text);
    assert.equal(O.hasAddress(x.text, true), x.by !== 3, x.text);
  }
  for (const x of v.allowed) assert.equal(O.hasAddress(x.text) || O.hasAddress(x.text, true), false, x.text);
});

test("the card's layout is Python's", () => {
  for (const l of B.layouts) {
    assert.deepEqual(O.layout(l.opup, l.w, l.h, l.touch, l.kind, { shared: l.shared, levels: l.levels }), l.want, l.name);
  }
  assert.throws(() => O.layout({}, 0, 600), RangeError);
  assert.throws(() => O.layout({}, 1024, 600, true, "watch"), RangeError);
});

test("the buttons and the knob", () => {
  for (const r of B.resolve) assert.deepEqual(O.resolve(null, r.gesture, r.focus, r.order), r.want, r.gesture + " on " + r.focus);
  for (const s of B.steps) assert.equal(O.stepScale(s.respoptions, s.value, s.delta), s.want);
});

test("verifyReceipt answers every receipt case as Python does", async () => {
  const R = readJson(CONFORMANCE, "opups", "receipts.json");
  for (const c of R.cases) {
    const a = c.args;
    let got = null;
    try {
      await O.verifyReceipt(c.jws, { senderId: a.sender_id, sub: a.sub, opupId: a.opup_id, contentHash: a.content_hash,
        subjectHash: a.subject_hash, answer: a.answer, item: a.item, minAssurance: a.min_assurance, maxAgeS: a.max_age_s,
        now: a.now, keys: "keys" in c ? c.keys : R.keys, understood: a.understood });
    } catch (e) { got = e.code || String(e); }
    assert.equal(got, c.want, c.name);
  }
});

test("a receipt is acted on once when a store is given", async () => {
  const R = readJson(CONFORMANCE, "opups", "receipts.json");
  const c = R.cases.find((x) => x.name === "approved at passkey"), a = c.args, seen = new Set();
  const o = { senderId: a.sender_id, sub: a.sub, opupId: a.opup_id, contentHash: a.content_hash, subjectHash: a.subject_hash,
    answer: a.answer, minAssurance: a.min_assurance, now: a.now, keys: R.keys, seen };
  await O.verifyReceipt(c.jws, o);
  await assert.rejects(O.verifyReceipt(c.jws, o), (e) => e.code === "replayed");
  await assert.rejects(O.verifyReceipt(c.jws, Object.assign({}, o, { minAssurance: "biometric", seen: null })), RangeError);
  for (const bad of ["picks", "a", ["iss"], ["Picks"], null, { picks: 1 }]) {   // a bare string is not a set of letters
    await assert.rejects(O.verifyReceipt(c.jws, Object.assign({}, o, { understood: bad, seen: null })), RangeError);
  }
});

test("verifyHook answers every delivery as Python does", async () => {
  const H = readJson(CONFORMANCE, "opups", "hooks.json");
  for (const c of H.cases) {
    let got = null;
    try {
      await O.verifyHook(c.headers, new TextEncoder().encode(c.body), { senderId: c.sender_id, keys: "keys" in c ? c.keys : H.keys, now: c.now });
    } catch (e) { got = e.code || String(e); }
    assert.equal(got, c.want, c.name);
  }
});
