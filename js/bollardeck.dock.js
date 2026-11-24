// SPDX-License-Identifier: Apache-2.0
/*
 * bollardeck.dock: what a dock tells a cart, and what a cart tells its dock (dock descriptor 2, a
 * draft for Bollard v2).
 *
 * The twin of python/bollardeck/device/dock.py, held to conformance/dock/behaviour.json and to the
 * dock-descriptor and dock-message vectors. It needs the schema part (bollardeck.schema).
 *
 *   bollardeck.dock.problems({v: 2, "class": "speaker"})       // [] : fine
 *   var msg = bollardeck.dock.parseLine(line);                 // a JSON line or a key line; null for neither
 *   desc = bollardeck.dock.apply(desc, msg);                   // the descriptor after hello, swap, link, display
 *   bollardeck.dock.isActive(desc);                            // is this cart the one the dock shows?
 *   bollardeck.dock.line(bollardeck.dock.colour("#1E90FF"));   // '{"t":"colour","rgb":"#1e90ff"}\n'
 *
 * The rules, as in Python:
 *  - slot.active is the only truth for "am I seen": the cart that is not shown keeps rendering. The
 *    active cart has the screen, its touch and the three buttons; each cart has its own knob.
 *  - A dock says "empty" or "unknown" for the other slot, and nothing else is valid there: a dock
 *    can never claim two carts are one person's. That is proved between the carts over the link and
 *    kept by them, never in a descriptor; peerMayHaveChanged(msg) says when a cart drops its proof.
 *  - apply returns a new object and never changes the one it was given. A message that fails
 *    messageProblems(msg, "dock"), anything that is not a dock message, and anything but a hello
 *    before the dock has described itself leave the descriptor as it was.
 *  - parseLine never throws. Bad sizes, scales, deltas and colours throw a RangeError.
 * The simulated dock (Python's SimDock) has no twin here.
 */
(function (root) {
  "use strict";

  var VERSION = 2, MAX_LINE = 65536, MAX_DEPTH = 64, MAX_SAFE_INT = Number.MAX_SAFE_INTEGER;
  var DOCK_CLASSES = ["speaker", "screen"], CART_MADE_CLASSES = ["none", "plain"];
  var SWAP_TRIGGERS = ["lamp", "request", "forced"];
  var DEFAULT_CHARGE_W = 5;
  var KEY_LINE = /^[123](?:[ \t]+down(?:[ \t]+[0-9]{1,15})?|[ \t]+[0-9]{1,15}(?:[ \t]+[0-9]{1,15})?)$/;
  var bollardeck;                   // set at the bottom of this file

  function constant(name) {
    var k = bollardeck.constants;
    if (!k || k[name] === undefined) throw new Error("bollardeck.dock: no " + name + " (load bollardeck.js)");
    return k[name];
  }
  function isObject(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  // A deep copy that keeps every value as it is (a JSON round trip would turn NaN into null), so a
  // bad number is still there for messageProblems to refuse, as in Python.
  function copy(v) {
    if (Array.isArray(v)) return v.map(copy);
    if (v !== null && typeof v === "object") {
      var out = {};
      Object.keys(v).forEach(function (k) { Object.defineProperty(out, k, { value: copy(v[k]), enumerable: true, writable: true, configurable: true }); });
      return out;
    }
    return v;
  }
  function text(found) {
    return found.map(function (p) { return (p.pointer || "(document)") + ": " + p.message; });
  }
  function bytes(s) { return new TextEncoder().encode(s).length; }

  // A number no reader can share: not finite, or whole and beyond MAX_SAFE_INT either way.
  function badNumber(v) { return typeof v === "number" && (!isFinite(v) || (Number.isInteger(v) && !Number.isSafeInteger(v))); }
  function numbers(value) {
    var out = [], stack = [["", value]];
    while (stack.length) {
      var top = stack.pop(), at = top[0], v = top[1];
      if (badNumber(v)) out.push((at || "(document)") + ": " + v + " is not a number every reader holds exactly");
      else if (v !== null && typeof v === "object") {
        Object.keys(v).forEach(function (k) { stack.push([at + "/" + String(k).replace(/~/g, "~0").replace(/\//g, "~1"), v[k]]); });
      }
    }
    return out.sort();
  }

  function problems(desc) { return text(bollardeck.schema.validate("dock-descriptor", desc)).concat(numbers(desc)); }

  function messageProblems(msg, sender) {
    if (sender !== undefined && sender !== null && sender !== "dock" && sender !== "cart") {
      throw new RangeError("bollardeck.dock: sender is \"dock\", \"cart\" or null, not " + JSON.stringify(sender));
    }
    var out = text(bollardeck.schema.validate("dock-message", msg)).concat(numbers(msg));
    if (sender && !out.length) {
      var allowed = constant(sender === "dock" ? "DOCK_FROM_DOCK" : "DOCK_FROM_CART");
      if (allowed.indexOf(msg.t) < 0) out.push("/t: a " + sender + " does not send " + JSON.stringify(msg.t));
    }
    return out;
  }

  function isDock(desc) { return isObject(desc) && DOCK_CLASSES.indexOf(desc["class"]) >= 0; }

  function chargeBudgetW(desc) {
    if (!isObject(desc) || desc["class"] === "none") return 0;
    var w = desc.charge_w;
    return (typeof w !== "number" || w !== w || w < 0) ? DEFAULT_CHARGE_W : w;
  }

  function roleFor(desc, usbDevice) {
    if (usbDevice) return "guest";
    if (isDock(desc)) return "primary";
    if (isObject(desc) && desc["class"] === "plain") return "tv";
    return "pocket";
  }

  function isActive(desc) {
    if (!isObject(desc) || (DOCK_CLASSES.indexOf(desc["class"]) < 0 && desc["class"] !== "plain")) return false;
    if (!isObject(desc.slot)) return true;
    return desc.slot.active === true;
  }

  function other(desc) {
    var value = isObject(desc) && isObject(desc.slot) ? desc.slot.other : null;
    return constant("DOCK_SLOT_OTHERS").indexOf(value) >= 0 ? value : "empty";
  }

  function hello(desc) { var out = copy(desc); out.t = "hello"; return out; }
  function descriptor(msg) { var out = copy(msg); delete out.t; return out; }

  function apply(desc, msg) {
    var before = isObject(desc) ? copy(desc) : null;
    if (!isObject(msg) || messageProblems(msg, "dock").length) return before;
    if (msg.t === "hello") return descriptor(msg);
    if (!isDock(before) || ["swap", "link", "display", "other_colour"].indexOf(msg.t) < 0) return before;
    if (msg.t === "display") { before.display = copy(msg.display); return before; }
    if (msg.t === "other_colour") {
      if (isObject(before.slot) && before.slot.other === "unknown") {
        if (msg.rgb === null) delete before.slot.other_colour; else before.slot.other_colour = msg.rgb;
      }
      return before;
    }
    // A cart changes slots only by leaving, which closes its port: another index is refused.
    if (!isObject(before.slot) || before.slot.index !== msg.slot.index) return before;
    if (msg.t === "link") before.link = copy(msg.link);
    before.slot = copy(msg.slot);
    return before;
  }

  // Must a cart drop what it has proved about the cart in the other slot? At every hello and link.
  function peerMayHaveChanged(msg) { return isObject(msg) && (msg.t === "hello" || msg.t === "link"); }

  // More than MAX_DEPTH objects and arrays inside one another, counted outside strings.
  function tooDeep(s) {
    var depth = 0, inString = false, escaped = false;
    for (var i = 0; i < s.length; i++) {
      var ch = s.charAt(i);
      if (inString) {
        if (escaped) escaped = false;
        else if (ch === "\\") escaped = true;
        else if (ch === '"') inString = false;
      } else if (ch === '"') inString = true;
      else if (ch === "[" || ch === "{") { if (++depth > MAX_DEPTH) return true; }
      else if (ch === "]" || ch === "}") depth--;
    }
    return false;
  }

  function trim(s) { return s.replace(/^[ \t\r\n]+/, "").replace(/[ \t\r\n]+$/, ""); }

  function parseLine(raw) {
    try {
      if (raw instanceof Uint8Array) {
        if (raw.length > MAX_LINE) return null;
        raw = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(raw);   // a BOM is a character, as in Python
      }
      if (typeof raw !== "string" || bytes(raw) > MAX_LINE) return null;
      var s = trim(raw);
      if (s.charAt(0) === "{") {
        if (tooDeep(s)) return null;
        var doc = JSON.parse(s, function (k, v) { if (badNumber(v)) throw new RangeError("number"); return v; });
        return isObject(doc) && typeof doc.t === "string" ? doc : null;
      }
      if (!KEY_LINE.test(s)) return null;
      var parts = s.split(/[ \t]+/);
      var i = Number(parts[0]);
      if (parts[1] === "down") return { t: "key", i: i, down: 1, t_ms: parts.length > 2 ? Number(parts[2]) : null };
      return { t: "key", i: i, down: 0, hold_ms: Number(parts[1]), t_ms: parts.length > 2 ? Number(parts[2]) : null };
    } catch (e) {
      return null;
    }
  }

  function line(msg) {
    var found = messageProblems(msg);
    if (found.length) throw new RangeError("bollardeck.dock: not a dock message: " + found.join("; "));
    var out = JSON.stringify(msg) + "\n";
    if (bytes(out) > MAX_LINE) throw new RangeError("bollardeck.dock: a dock message is at most " + MAX_LINE + " bytes");
    return out;
  }

  function knob(delta, name, tMs) {
    var max = constant("DOCK_KNOB_DELTA_MAX");
    if (!Number.isInteger(delta) || delta === 0 || Math.abs(delta) > max) {
      throw new RangeError("bollardeck.dock: delta is a whole number of detents, 1 to " + max + " either way, not " + JSON.stringify(delta));
    }
    var msg = { t: "knob", knob: name === undefined ? "volume" : name, delta: delta };
    if (tMs !== undefined && tMs !== null) msg.t_ms = tMs;
    var found = messageProblems(msg);
    if (found.length) throw new RangeError("bollardeck.dock: " + found.join("; "));
    return msg;
  }

  function colour(rgb) {
    var msg = { t: "colour", rgb: typeof rgb === "string" ? rgb.toLowerCase() : rgb };
    if (messageProblems(msg).length) throw new RangeError("bollardeck.dock: a colour is #rrggbb, not " + JSON.stringify(rgb));
    return msg;
  }

  function swapRequest() { return { t: "swap_request" }; }
  function swapReady() { return { t: "swap_ready" }; }

  function suggestArt(w, h, scale, artW, artH) {
    var art = constant("DOCK_ART");
    artW = artW === undefined ? art.w : artW;
    artH = artH === undefined ? art.h : artH;
    var nums = [w, h, artW, artH].concat(scale === undefined || scale === null ? [] : [scale]);
    nums.forEach(function (v) {
      if (!Number.isInteger(v) || v < 1) throw new RangeError("bollardeck.dock: sizes and scales are whole numbers of at least 1, not " + JSON.stringify(v));
    });
    var s = (scale === undefined || scale === null) ? Math.min(Math.floor(w / artW), Math.floor(h / artH)) : scale;
    if (s < 1 || artW * s > w || artH * s > h) {
      throw new RangeError("bollardeck.dock: " + artW + " x " + artH + " art at scale " + Math.max(s, 1) + " does not fit " + w + " x " + h);
    }
    return { x: Math.floor((w - artW * s) / 2), y: Math.floor((h - artH * s) / 2), scale: s };
  }

  var api = {
    VERSION: VERSION, MAX_LINE: MAX_LINE, MAX_DEPTH: MAX_DEPTH, MAX_SAFE_INT: MAX_SAFE_INT, DOCK_CLASSES: DOCK_CLASSES, CART_MADE_CLASSES: CART_MADE_CLASSES,
    SWAP_TRIGGERS: SWAP_TRIGGERS, DEFAULT_CHARGE_W: DEFAULT_CHARGE_W,
    NO_DOCK: { v: VERSION, "class": "none" }, PLAIN: { v: VERSION, "class": "plain" },
    problems: problems, messageProblems: messageProblems, isDock: isDock, chargeBudgetW: chargeBudgetW,
    roleFor: roleFor, isActive: isActive, other: other, hello: hello, descriptor: descriptor, apply: apply,
    peerMayHaveChanged: peerMayHaveChanged, parseLine: parseLine, line: line, knob: knob, colour: colour,
    swapRequest: swapRequest, swapReady: swapReady, suggestArt: suggestArt
  };
  [api.DOCK_CLASSES, api.CART_MADE_CLASSES, api.SWAP_TRIGGERS, api.NO_DOCK, api.PLAIN].forEach(Object.freeze);

  bollardeck = (typeof root.bollardeck === "object" && root.bollardeck) ||
    ((typeof module === "object" && module.exports && typeof require === "function") ? require("./bollardeck.js") : (root.bollardeck = {}));
  var dock = bollardeck.dock || (bollardeck.dock = {});
  Object.keys(api).forEach(function (k) { dock[k] = api[k]; });
  (bollardeck.parts || (bollardeck.parts = {})).dock = true;
  if (typeof module === "object" && module.exports) module.exports = dock;
})(typeof globalThis !== "undefined" ? globalThis : this);
