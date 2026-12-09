// SPDX-License-Identifier: Apache-2.0
/*
 * bollardeck.opups: opups (popbollard docs/OPUPS.md), the twin of python/bollardeck/opups (its checks, hashes,
 * card layout and buttons) and of bollardeck.opups.service (receipt and webhook checks). Held to
 * conformance/opups/*.json. It needs the schema part, and the popsnip part for Ed25519.
 *
 *   bollardeck.opups.problems(send, "send", "agent")             // [] : every rule, the schema's and the code's
 *   await bollardeck.opups.subjectHash(subject)                  // hex, what a receipt attests (§6.3)
 *   await bollardeck.opups.contentHash(record)                   // hex, what was shown (§6.2)
 *   bollardeck.opups.layout(record, 1024, 600, true, "pairtree") // the card on a Pairtree (§15)
 *   bollardeck.opups.resolve(null, "tap3", "hold", bollardeck.opups.focusOrder(record))
 *   await bollardeck.opups.verifyReceipt(jws, {senderId, sub, opupId, contentHash, subjectHash, answer, keys})
 *
 * Hashes and the checks that verify signatures are Promises (crypto.subtle). Ed25519 is the SDK's own
 * (bollardeck.popsnip.verify: the same equation in every browser and in Node), never the platform's.
 * Bad arguments throw a RangeError; a receipt or delivery that fails a check rejects with an Error whose `code`
 * says which (the same codes as Python). The sender client, the CLI and the MCP server are Python only.
 */
(function (root) {
  "use strict";

  var MAX_SAFE = Number.MAX_SAFE_INTEGER, MAX_DEPTH = 64;
  var ISSUER = "https://popboll.com", RECEIPT_TYP = "opups-decision+jwt";
  // the claims of decision/1 as §9.2 defines them (and crit itself): never named in crit
  var BASE_CLAIMS = ["iss", "aud", "sub", "jti", "iat", "ver", "opup", "sender_kind", "assurance", "content_hash",
    "subject_hash", "answer", "items", "crit"];
  var KEYS_URL = "https://popboll.com/.well-known/opups-keys.json";
  var SUBJECT_KEY = /^[A-Za-z0-9_.:-]{1,64}$/;
  // OPUPS.md §5's URL-like run, the same rule as Python's (whitespace spelt out: \s differs between the two)
  var LABEL = "(?:[0-9A-Za-z_-]|[^\\x00-\\x7f\\x85\\u1680\\u180e\\ufeff\\u00a0-\\u00bf\\u2000-\\u206f\\u3000-\\u303f\\uff00-\\uff0f])";
  var urlRules = null;
  function rules() {
    if (urlRules) return urlRules;
    var esc = function (s) { return s.replace(/[.*+?^${}()|[\]\\\/-]/g, "\\$&"); };
    var alt = k("OPUP_URL_TLDS").slice().sort(function (a, b) { return b.length - a.length || (a < b ? -1 : a > b ? 1 : 0); }).map(esc).join("|");
    var notAfter = "(?<!" + LABEL + "|\\.)";
    var r = ["[a-z][a-z0-9+.\\-]*:\\/\\/", notAfter + "www\\.",
             notAfter + "(?:" + LABEL + "+\\.)+(?:" + alt + "|xn--[a-z0-9-]+)(?!" + LABEL + ")"];
    urlRules = { all: new RegExp(r.join("|"), "iu"), ownAgent: new RegExp(r.slice(0, 2).join("|"), "iu") };
    return urlRules;
  }
  var LONE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?:^|[^\uD800-\uDBFF])[\uDC00-\uDFFF]/;
  var LOCAL_NAMES = ["localhost", "local", "internal", "arpa"];
  var bollardeck;                   // set at the bottom of this file

  function k(name) {
    var c = bollardeck.constants;
    if (!c || c[name] === undefined) throw new Error("bollardeck.opups: no " + name + " (load bollardeck.js)");
    return c[name];
  }
  function isObject(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function has(o, key) { return Object.prototype.hasOwnProperty.call(o, key); }
  function fail(code, message) { var e = new Error(code + ": " + message); e.code = code; return e; }
  function cp(s) { return Array.from(s).length; }   // code points, as Python counts
  function finals() { return k("OPUP_STATES").filter(function (s) { return s !== "queued" && s !== "shown"; }); }
  function rank(level) { var a = k("ASSURANCE"); return typeof level === "string" && has(a, level) ? a[level] : -1; }

  // ── the JSON text and the canonical form (§6.1) ────────────────────────────────────────────────────────────
  function loads(text) {
    if (text instanceof Uint8Array) text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(text);
    if (typeof text !== "string") throw new RangeError("a JSON text is a string or UTF-8 bytes");
    // one pass over the tokens: depth, repeated keys, and every number written as a whole number every reader holds
    var i = 0, n = text.length, stack = [], expectKey = false;
    function str() {
      var start = i; i++;
      while (i < n) {
        var c = text.charAt(i);
        if (c === "\\") { i += 2; continue; }
        if (c === '"') { i++; return JSON.parse(text.slice(start, i)); }
        i++;
      }
      throw new RangeError("an unfinished string");
    }
    while (i < n) {
      var c = text.charAt(i);
      if (c === '"') {
        var s = str();
        var top = stack[stack.length - 1];
        if (top && top.obj && expectKey) {
          if (has(top.keys, s)) throw new RangeError("the key " + JSON.stringify(s) + " is repeated in one object");
          top.keys[s] = true; expectKey = false;
        }
        continue;
      }
      if (c === "{" || c === "[") {
        stack.push({ obj: c === "{", keys: Object.create(null) });
        if (stack.length > MAX_DEPTH) throw new RangeError("nested more than " + MAX_DEPTH + " deep");
        expectKey = c === "{"; i++; continue;
      }
      if (c === "}" || c === "]") { stack.pop(); expectKey = false; i++; continue; }
      if (c === ",") { var t2 = stack[stack.length - 1]; expectKey = !!(t2 && t2.obj); i++; continue; }
      if (c === "-" || (c >= "0" && c <= "9")) {
        var m = /^-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?/.exec(text.slice(i));
        if (!m) throw new RangeError("not JSON");
        var tok = m[0];
        if (m[1] || m[2]) throw new RangeError(tok.slice(0, 40) + ": numbers are whole, written without a fraction or an exponent");
        if (tok === "-0") throw new RangeError("-0 is not a whole number the canonical form keeps");
        var digits = tok.replace("-", "").replace(/^0+(?=[0-9])/, "");
        if (digits.length > 16 || Math.abs(Number(tok)) > MAX_SAFE) throw new RangeError(tok.slice(0, 40) + " is beyond " + MAX_SAFE);
        i += tok.length; continue;
      }
      i++;
    }
    var doc = JSON.parse(text);
    var bad = loneSurrogates(doc);
    if (bad) throw new RangeError(bad + " holds a lone surrogate");
    return doc;
  }

  function walk(value, fn) {
    var stack = [["", value]];
    while (stack.length) {
      var top = stack.pop(), at = top[0], v = top[1];
      fn(at, v);
      if (Array.isArray(v)) v.forEach(function (x, j) { stack.push([at + "/" + j, x]); });
      else if (isObject(v)) Object.keys(v).forEach(function (key) { stack.push([at + "/" + key.replace(/~/g, "~0").replace(/\//g, "~1"), v[key]]); });
    }
  }

  function loneSurrogates(doc) {
    var found = null;
    walk(doc, function (at, v) {
      if (found) return;
      if (typeof v === "string" && LONE.test(v)) found = at || "(document)";
      if (isObject(v) && Object.keys(v).some(function (key) { return LONE.test(key); })) found = at || "(document)";
    });
    return found;
  }

  function canonicalProblems(obj) {
    var out = [];
    walk(obj, function (at, v) {
      var where = at || "(document)";
      if (typeof v === "string") { if (LONE.test(v)) out.push(where + ": a lone surrogate"); }
      else if (typeof v === "number") {
        if (!Number.isInteger(v) || Object.is(v, -0)) out.push(where + ": numbers are whole (the canonical form keeps no fraction)");
        else if (Math.abs(v) > MAX_SAFE) out.push(where + ": " + v + " is beyond " + MAX_SAFE);
      } else if (isObject(v)) {
        Object.keys(v).forEach(function (key) { if (!/^[\x00-\x7f]*$/.test(key)) out.push(where + ": the key " + JSON.stringify(key) + " is not ASCII"); });
      } else if (!(v === null || typeof v === "boolean" || Array.isArray(v))) out.push(where + ": not JSON");
    });
    return out;
  }

  function jcs(v) {
    if (Array.isArray(v)) return "[" + v.map(jcs).join(",") + "]";
    if (isObject(v)) return "{" + Object.keys(v).sort().map(function (key) { return JSON.stringify(key) + ":" + jcs(v[key]); }).join(",") + "}";
    return JSON.stringify(v);
  }

  function canonical(obj) {
    var found = canonicalProblems(obj);
    if (found.length) throw new RangeError("not in the canonical subset: " + found.sort().slice(0, 5).join("; "));
    return new TextEncoder().encode(jcs(obj));
  }

  function hex(buf) { return Array.from(new Uint8Array(buf), function (b) { return (b < 16 ? "0" : "") + b.toString(16); }).join(""); }
  function sha(obj) {
    var bytes;
    try { bytes = canonical(obj); } catch (e) { return Promise.reject(e); }
    var subtle = root.crypto && root.crypto.subtle;
    if (!subtle) return Promise.reject(new Error("bollardeck.opups: hashes need crypto.subtle (a secure context, or Node 19+)"));
    return subtle.digest("SHA-256", bytes).then(hex);
  }
  function subjectHash(subject) { return sha({ t: "opups-subject/1", subject: subject }); }

  function host(url) {
    var m = /^https:\/\/([^\/?#]*)/.exec(url);
    if (!m) return null;
    return /:443$/.test(m[1]) ? m[1].slice(0, -4) : m[1];
  }

  function shown(record) {
    var subjects = [];
    var out = { t: "opups-content/1" };
    var sender = record.sender || {};
    out.sender = {};
    ["kind", "id", "name"].forEach(function (key) { if (has(sender, key)) out.sender[key] = sender[key]; });
    out.type = has(record, "type") ? record.type : "notice";
    var notice = record.notice || {};
    out.notice = {};
    ["title", "body", "image_alt", "image_sha256"].forEach(function (key) { if (has(notice, key) && notice[key] !== "") out.notice[key] = notice[key]; });
    if (record.details) out.details = record.details;
    if (record.facts && record.facts.length) out.facts = record.facts;
    if (has(record, "respoptions")) out.respoptions = record.respoptions;
    if (typeof record.locale === "string" && record.locale) out.locale = record.locale;   // the language of the sender's text
    if (has(record, "subject")) subjects.push([out, "subject_hash", record.subject]);
    if (record.items && record.items.length) {
      out.items = record.items.map(function (it) {
        var one = {};
        ["title", "body"].forEach(function (key) { if (has(it, key) && it[key] !== "") one[key] = it[key]; });
        if (it.facts && it.facts.length) one.facts = it.facts;
        if (has(it, "subject")) subjects.push([one, "subject_hash", it.subject]);
        return one;
      });
    }
    if (record.clickthru_url) out.clickthru_host = host(record.clickthru_url);
    return Promise.all(subjects.map(function (s) { return subjectHash(s[2]).then(function (h) { s[0][s[1]] = h; }); }))
      .then(function () { return out; });
  }
  function contentHash(record) { return shown(record).then(sha); }

  // ── the rules a schema cannot say (§19.1) ──────────────────────────────────────────────────────────────────
  function hasAddress(text, ownAgent) { return (ownAgent ? rules().ownAgent : rules().all).test(text); }

  function hostProblems(url) {
    if (typeof url !== "string" || url.indexOf("https://") !== 0) return ["not an https URL"];
    var out = [], authority = /^https:\/\/([^\/?#]*)/.exec(url)[1];
    if (authority.indexOf("@") >= 0) out.push("userinfo in the URL");
    if (authority.charAt(0) === "[") return out.concat(["an IPv6 address"]);
    var colon = authority.indexOf(":"), hostname = colon < 0 ? authority : authority.slice(0, colon), port = colon < 0 ? "" : authority.slice(colon + 1);
    if (port && port !== "443") out.push("port " + port + ": only 443");
    var labels = hostname.split(".");
    if (/\.$/.test(hostname)) out.push("a trailing dot");
    else if (labels.some(function (l) { return !l; })) out.push("an empty label");
    else if (labels.length < 2) out.push("one label: a DNS name has two or more");
    else {
      var low = hostname.toLowerCase();
      if (/^[0-9]+$/.test(labels[labels.length - 1])) out.push("an address, not a name");
      if (labels.some(function (l) { return /^0x[0-9a-f]*$/i.test(l); })) out.push("a hex label (an address in another spelling)");
      if (labels.some(function (l) { return !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(l); })) out.push("a label that is not letters, digits and inner hyphens");
      var lowLabels = low.split(".");
      if (LOCAL_NAMES.indexOf(lowLabels[lowLabels.length - 1]) >= 0 || low === "localhost") out.push("a local name");
    }
    return out;
  }

  function ttlBounds(kind, senderKind) {
    var T = k("OPUP_TTL");
    if (kind === "notice") return [T.min, T.notice.max, T.notice["default"]];
    var most = T.request.max;
    return [T.min, senderKind ? (has(most, senderKind) ? most[senderKind] : 0) : Math.max.apply(null, Object.keys(most).map(function (x) { return most[x]; })), T.request["default"]];
  }

  function texts(doc) {
    var out = [];
    var notice = isObject(doc.notice) ? doc.notice : {};
    ["title", "body", "image_alt"].forEach(function (key) { if (typeof notice[key] === "string") out.push(["/notice/" + key, notice[key], false]); });
    if (typeof doc.details === "string") out.push(["/details", doc.details, true]);
    (Array.isArray(doc.facts) ? doc.facts : []).forEach(function (f, j) {
      if (isObject(f)) {
        if (typeof f.label === "string") out.push(["/facts/" + j + "/label", f.label, false]);
        if (typeof f.value === "string") out.push(["/facts/" + j + "/value", f.value, true]);
      }
    });
    var r = isObject(doc.respoptions) ? doc.respoptions : {};
    ["label", "go_label", "hold_label"].forEach(function (key) { if (typeof r[key] === "string") out.push(["/respoptions/" + key, r[key], false]); });
    (Array.isArray(r.options) ? r.options : []).forEach(function (o, j) { if (isObject(o) && typeof o.label === "string") out.push(["/respoptions/options/" + j + "/label", o.label, false]); });
    var labels = isObject(r.labels) ? r.labels : {};
    ["min", "max"].forEach(function (key) { if (typeof labels[key] === "string") out.push(["/respoptions/labels/" + key, labels[key], false]); });
    (Array.isArray(doc.items) ? doc.items : []).forEach(function (it, j) {
      if (!isObject(it)) return;
      ["title", "body"].forEach(function (key) { if (typeof it[key] === "string") out.push(["/items/" + j + "/" + key, it[key], false]); });
      (Array.isArray(it.facts) ? it.facts : []).forEach(function (f, m) {
        if (isObject(f)) {
          if (typeof f.label === "string") out.push(["/items/" + j + "/facts/" + m + "/label", f.label, false]);
          if (typeof f.value === "string") out.push(["/items/" + j + "/facts/" + m + "/value", f.value, true]);
        }
      });
    });
    return out;
  }

  function isInt(v) { return typeof v === "number" && Number.isInteger(v); }

  function subjectProblems(subject, at) {
    var L = k("OPUP_LIMITS"), out = [];
    if (!isObject(subject)) return [at + ": a subject is an object"];
    var stack = [[at, subject, 1]];
    while (stack.length) {
      var top = stack.pop(), here = top[0], v = top[1], depth = top[2];
      if (depth > L.subject_depth) { out.push(here + ": deeper than " + L.subject_depth); continue; }
      if (isObject(v)) {
        Object.keys(v).forEach(function (key) {
          if (!SUBJECT_KEY.test(key)) out.push(here + ": the key " + JSON.stringify(key) + " is not 1-64 of A-Z a-z 0-9 _ . : -");
          stack.push([here + "/" + key.replace(/~/g, "~0").replace(/\//g, "~1"), v[key], depth + 1]);
        });
      } else if (Array.isArray(v)) v.forEach(function (x, j) { stack.push([here + "/" + j, x, depth + 1]); });
      else if (typeof v === "number" && (!Number.isInteger(v) || Object.is(v, -0))) out.push(here + ": numbers in a subject are whole");
      else if (typeof v === "number" && Math.abs(v) > MAX_SAFE) out.push(here + ": beyond " + MAX_SAFE);
      else if (typeof v === "string" && LONE.test(v)) out.push(here + ": a lone surrogate");
    }
    if (!out.length) {
      var size = canonical(subject).length;
      if (size > L.subject_bytes) out.push(at + ": " + size + " bytes in its canonical form; at most " + L.subject_bytes);
    }
    return out;
  }

  function respoptionsProblems(r) {
    var L = k("OPUP_LIMITS"), out = [];
    if (r.kind === "choice") {
      var opts = (Array.isArray(r.options) ? r.options : []).filter(isObject);
      var ids = opts.map(function (o) { return o.id; });
      if (new Set(ids).size !== ids.length) out.push("/respoptions/options: option ids are unique");
      var multi = r.multi === true;
      ["min_picks", "max_picks"].forEach(function (key) { if (has(r, key) && !multi) out.push("/respoptions/" + key + ": only with multi"); });
      var lo = has(r, "min_picks") ? r.min_picks : 1, hi = has(r, "max_picks") ? r.max_picks : opts.length;
      if (multi && isInt(lo) && isInt(hi) && !(1 <= lo && lo <= hi && hi <= opts.length)) out.push("/respoptions: 1 <= min_picks <= max_picks <= the options (" + opts.length + ")");
    } else if (r.kind === "scale") {
      var min = r.min, max = r.max, step = has(r, "step") ? r.step : 1;
      if (isInt(min) && isInt(max) && isInt(step)) {
        if (max <= min) out.push("/respoptions/max: more than min");
        else if (step < 1 || (max - min) % step) out.push("/respoptions/step: a whole number of steps from min to max");
        else {
          var count = (max - min) / step + 1;
          if (count < L.scale_positions_min || count > L.scale_positions_max) out.push("/respoptions: " + count + " positions; " + L.scale_positions_min + " to " + L.scale_positions_max);
          var start = r.start;
          if (start !== undefined && start !== null && (!isInt(start) || start < min || start > max || (start - min) % step)) out.push("/respoptions/start: a position on the scale");
        }
      }
    }
    return out;
  }

  function problems(doc, what, senderKind) {
    what = what === undefined || what === null ? "send" : what;
    if (what !== "send" && what !== "record") throw new RangeError("what is \"send\" or \"record\", not " + JSON.stringify(what));
    var out = bollardeck.schema.validate(what === "send" ? "opup#/$defs/send" : "opup", doc)
      .map(function (p) { return (p.pointer || "(document)") + ": " + p.message; });
    if (!isObject(doc)) return out;
    if (what === "record" && isObject(doc.sender) && has(doc.sender, "kind")) senderKind = doc.sender.kind;
    senderKind = senderKind === undefined ? null : senderKind;
    if (senderKind !== null && k("SENDER_KINDS").indexOf(senderKind) < 0) throw new RangeError("senderKind is one of " + k("SENDER_KINDS").join(", "));
    var L = k("OPUP_LIMITS");
    texts(doc).forEach(function (t) {
      if (t[1].normalize("NFC") !== t[1]) out.push(t[0] + ": not NFC (normalise it before sending)");
      var own = senderKind === "agent";
      if (!(own && t[2]) && hasAddress(t[1], own)) out.push(t[0] + ": a URL-like run (links go in clickthru_url)");
    });
    var notice = isObject(doc.notice) ? doc.notice : {};
    if (typeof notice.body === "string" && notice.body.split("\n").length - 1 > L.body_newlines) out.push("/notice/body: at most " + L.body_newlines + " newlines");
    if (typeof doc.details === "string" && doc.details.split("\n").length > L.details_lines) out.push("/details: at most " + L.details_lines + " lines");
    if (isObject(doc.respoptions)) out = out.concat(respoptionsProblems(doc.respoptions));
    if (has(doc, "subject")) out = out.concat(subjectProblems(doc.subject, "/subject"));
    var hashes = [];
    (Array.isArray(doc.items) ? doc.items : []).forEach(function (it, j) {
      if (isObject(it) && has(it, "subject")) {
        var found = subjectProblems(it.subject, "/items/" + j + "/subject");
        out = out.concat(found);
        if (!found.length) hashes.push(jcs({ t: "opups-subject/1", subject: it.subject }));
      }
    });
    if (new Set(hashes).size !== hashes.length) out.push("/items: every item's subject is different");
    var kind = has(doc, "type") ? doc.type : "notice";
    if (isInt(doc.ttl_s) && k("OPUP_TYPES").indexOf(kind) >= 0) {
      var b = ttlBounds(kind, senderKind);
      if (doc.ttl_s < b[0] || doc.ttl_s > b[1]) out.push("/ttl_s: " + b[0] + " to " + b[1] + " for a " + kind + " from " + (senderKind || "any sender"));
    }
    if (typeof doc.min_assurance === "string" && rank(doc.min_assurance) < 0) out.push("/min_assurance: " + JSON.stringify(doc.min_assurance) + " is not a level this SDK knows");
    [["/notice/image_url", notice.image_url], ["/clickthru_url", doc.clickthru_url], ["/callback_url", doc.callback_url]].forEach(function (u) {
      if (typeof u[1] === "string") hostProblems(u[1]).forEach(function (why) { out.push(u[0] + ": " + why); });
    });
    var bad = canonicalProblems(doc);
    out = out.concat(bad);
    if (what === "send" && !bad.length && canonical(doc).length > L.send_bytes) out.push("(document): more than " + L.send_bytes + " bytes");
    return out.filter(function (x, j) { return out.indexOf(x) === j; });
  }

  function valueProblems(r, value, at) {
    var kind = r.kind;
    if (kind === "ack") return value === null ? [] : [at + ": an ack's value is null"];
    if (kind === "choice") {
      var ids = (Array.isArray(r.options) ? r.options : []).filter(isObject).map(function (o) { return o.id; });
      if (!Array.isArray(value) || value.some(function (v) { return ids.indexOf(v) < 0; }) || new Set(value).size !== value.length) return [at + ": option ids of this opup, each once"];
      if (r.multi === true) {
        var lo = has(r, "min_picks") ? r.min_picks : 1, hi = has(r, "max_picks") ? r.max_picks : ids.length;
        return value.length >= lo && value.length <= hi ? [] : [at + ": " + lo + " to " + hi + " picks"];
      }
      return value.length === 1 ? [] : [at + ": one pick"];
    }
    if (kind === "scale") {
      var step = has(r, "step") ? r.step : 1;
      return isInt(value) && value >= r.min && value <= r.max && (value - r.min) % step === 0 ? [] : [at + ": a position on the scale"];
    }
    if (kind === "approve") {
      return isObject(value) && Object.keys(value).length === 1 && typeof value.approved === "boolean" ? [] : [at + ': {"approved": true or false}'];
    }
    return [at + ": a " + kind + " opup takes no answer"];
  }

  function answerProblems(opup, answer) {
    var out = bollardeck.schema.validate("opup-answer", answer).map(function (p) { return (p.pointer || "(answer)") + ": " + p.message; });
    if (out.length || !isObject(opup)) return out;
    var r = opup.respoptions || { kind: "ack" }, items = opup.items || [];
    if (items.length) {
      if (answer.kind !== "items") return ["/kind: a bundle is answered item by item (kind items)"];
      var seen = {};
      answer.items.forEach(function (entry, j) {
        var i = entry.i;
        if (!isInt(i) || i < 0 || i >= items.length || seen[i]) { out.push("/items/" + j + "/i: an item of this bundle, once"); return; }
        seen[i] = true;
        out = out.concat(valueProblems(r, entry.value, "/items/" + j + "/value"));
      });
      return out;
    }
    if (answer.kind !== r.kind) return ["/kind: this opup's respoptions are " + r.kind];
    return valueProblems(r, answer.value, "/value");
  }

  // ── the card (§15) and its buttons ─────────────────────────────────────────────────────────────────────────
  function round(x) { return Math.floor(x + 0.5); }

  function layout(opup, w, h, touch, kind, opts) {
    touch = touch === undefined ? true : touch;
    kind = kind === undefined ? null : kind;
    opts = opts || {};
    var shared = !!opts.shared, levels = opts.levels || ["tap"];
    [w, h].forEach(function (v) { if (!Number.isInteger(v) || v < 1) throw new RangeError("w and h are whole numbers of pixels, at least 1"); });
    if ([null, "pairtree", "snipler", "tv", "web"].indexOf(kind) < 0) throw new RangeError("kind is pairtree, snipler, tv, web or null");
    var L = k("OPUP_LAYOUTS"), A = k("DOCK_ART"), name, spec, card, bands, art = null, factsRows, subjectLines, details;
    if (kind === "web" || (kind === null && w < 600 && touch)) {
      name = w <= L.phone.max_w ? "phone" : "web";
      spec = L[name];
      var cw = name === "phone" ? w : Math.min(L.web.card.w, w);
      card = { x: Math.floor((w - cw) / 2), y: null, w: cw, h: null };
      bands = { top: 0, bottom: 0 }; factsRows = null; subjectLines = null; details = "full";
    } else if (kind === "tv") {
      name = "tv"; spec = L.tv;
      var tw = round(spec.card.w * (w / 1920)), th = round(spec.card.h * (h / 1080));
      card = { x: Math.floor((w - tw) / 2), y: Math.floor((h - th) / 2), w: tw, h: th };
      bands = { top: 0, bottom: 0 }; factsRows = spec.facts_rows; subjectLines = spec.subject_lines; details = "scroll";
    } else if (kind === "pairtree" || (kind === null && w === 1024 && h === 600)) {
      // dock-hd first (§15): the 1080p mode the panel scales down; any mode but a native 1024 x 600 takes it, scaled
      name = (w === 1024 && h === 600) ? "dock" : "dock-hd";
      spec = L[name];
      var bw = spec.mode.w, bh = spec.mode.h, sx = w / bw, sy = h / bh;
      card = { x: round(Math.floor((bw - spec.card.w) / 2) * sx), y: round(spec.bands.top * sy), w: round(spec.card.w * sx), h: round(spec.card.h * sy) };
      bands = { top: round(spec.bands.top * sy), bottom: round(spec.bands.bottom * sy) };
      var scale = (w === bw && h === bh) ? spec.art_scale : Math.max(1, Math.min(Math.floor(card.w / A.w), Math.floor((h - bands.top - bands.bottom) / A.h)));
      var aw = A.w * scale, ah = A.h * scale;
      art = { x: Math.floor((w - aw) / 2), y: bands.top + Math.floor((h - bands.top - bands.bottom - ah) / 2), scale: scale };
      factsRows = spec.facts_rows; subjectLines = spec.subject_lines; details = "scroll";
    } else {
      name = "hd"; spec = L.hd;
      var hw = Math.min(spec.card.w, w), hh = Math.min(spec.card.h, h);
      card = { x: Math.floor((w - hw) / 2), y: Math.floor((h - hh) / 2), w: hw, h: hh };
      bands = { top: 0, bottom: 0 }; factsRows = spec.facts_rows; subjectLines = spec.subject_lines; details = "scroll";
    }
    opup = isObject(opup) ? opup : {};
    var r = isObject(opup.respoptions) ? opup.respoptions : {};
    var n = r.kind === "choice" ? (r.options || []).length : 0;
    var rows = n && (name === "dock" || name === "dock-hd") && n > 3 ? [3, n - 3] : (n ? [n] : []);
    var request = opup.type === "request";
    var need = opup.need || opup.min_assurance || "tap";
    var reach = Math.max.apply(null, [-1].concat(levels.map(rank)));
    var badge = request && rank(need) > reach ? need : null;
    var onScreen = name !== "phone" && name !== "web";
    var isShared = shared && onScreen;
    var show = isShared ? ["sender", "title", "for", "exits"] : ["sender", "title", "body", "image", "details", "facts", "subject", "items", "respoptions", "exits"];
    return {
      layout: name, card: card, art: art, bands: bands, font: Object.assign({}, spec.font),
      touch_min: touch ? spec.touch_min : 0, image_max: spec.image_max, focus_ring: spec.focus_ring,
      facts_rows: factsRows, subject_lines: subjectLines, details: details, choice_rows: rows, show: show,
      answer_here: !(request && (isShared || badge !== null)), badge: badge, for_line: isShared
    };
  }

  function focusOrder(opup) {
    var r = isObject(opup.respoptions) ? opup.respoptions : { kind: "ack" }, out = [];
    if (opup.items && opup.items.length) {
      opup.items.forEach(function (it, j) { out.push("item:" + j); });
      if (r.kind === "approve") out.push("all_hold", "all_go");
    } else if (r.kind === "choice") (r.options || []).filter(isObject).forEach(function (o) { out.push("option:" + o.id); });
    else if (r.kind === "scale") out.push("scale");
    else if (r.kind === "approve") out.push("hold", "go");
    else if ((r.kind || "ack") === "ack") out.push("ack");
    return out.concat(["exits"]);
  }

  function resolve(keymap, gesture, focus, order) {
    var res = bollardeck.keymap.resolve(gesture, null, keymap === null || keymap === undefined ? k("KEYMAP") : keymap, "opup");
    var verb = res.action;
    if (verb === null || verb === undefined || res.source === "idle") return { "do": null };
    if (res.source !== "opup" || ["prev", "next", "select"].indexOf(verb) < 0) return { "do": verb };
    if (verb === "select") return { "do": "select", on: focus === undefined ? null : focus };
    order = order || [];
    if (!order.length) return { "do": "scroll", by: verb === "prev" ? -1 : 1 };
    var at = order.indexOf(focus);
    if (at < 0) return { "do": "focus", to: order[0] };
    var i = at + (verb === "prev" ? -1 : 1);
    if (i < 0 || i >= order.length) return { "do": "scroll", by: verb === "prev" ? -1 : 1 };
    return { "do": "focus", to: order[i] };
  }

  function stepScale(r, value, delta) {
    var lo = r.min, hi = r.max, step = has(r, "step") ? r.step : 1;
    if (value === null || value === undefined) value = has(r, "start") ? r.start : lo + Math.floor(Math.floor((hi - lo) / step) / 2) * step;
    return Math.max(lo, Math.min(hi, value + delta * step));
  }

  // ── receipts and webhooks (§9.4, §11.3) ────────────────────────────────────────────────────────────────────
  function b64(s, what, code) {
    if (typeof s !== "string" || !/^[A-Za-z0-9_-]*$/.test(s) || s.length % 4 === 1) throw fail(code, what + " is not base64url");
    var std = s.replace(/-/g, "+").replace(/_/g, "/"), bin = atob(std + "===".slice((std.length + 3) % 4));
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    var back = btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    if (back !== s) throw fail(code, what + " is not base64url in its one spelling");
    return out;
  }

  function decodeReceipt(jws) {
    var parts = typeof jws === "string" && jws.length <= 65536 ? jws.split(".") : [];
    if (parts.length !== 3) throw fail("malformed", "a receipt is a compact JWS: three base64url parts, at most 65536 characters");
    var header, claims;
    try {   // strictly, as Python: a repeated key, a fraction or a lone surrogate would let two readers see different claims
      header = loads(b64(parts[0], "the header", "malformed"));
      claims = loads(b64(parts[1], "the claims", "malformed"));
    } catch (e) {
      if (e.code) throw e;
      throw fail("malformed", "a part is not strict JSON");
    }
    if (!isObject(header) || !isObject(claims)) throw fail("malformed", "the header and the claims are JSON objects");
    return { header: header, claims: claims };
  }

  // popboll.com's key set, cached an hour; an unknown kid fetches again at most once a minute; one fetch in flight
  var fetched = { keys: null, at: -1e18, inflight: null };
  // {kid: key} of the keys this SDK can use (Python's usable_keys): exactly decision.schema.json#/$defs/key; every other
  // entry is skipped (RFC 7517 §5), and a kid a skipped entry also carries is not used. Throws keyset or no_usable_key.
  function usableKeys(j) {
    if (!isObject(j) || !Array.isArray(j.keys)) throw fail("keyset", "a key set is a JSON object with a \"keys\" array");
    var out = {}, skipped = {};
    j.keys.forEach(function (k) {
      if (bollardeck.schema.validate("decision#/$defs/key", k).length) {
        if (isObject(k) && typeof k.kid === "string") skipped[k.kid] = true;
        return;
      }
      if (has(out, k.kid)) throw fail("keyset", "two usable keys are named " + k.kid);
      out[k.kid] = k;
    });
    Object.keys(skipped).forEach(function (kid) { delete out[kid]; });   // one name, two shapes: never guess
    if (!Object.keys(out).length) throw fail("no_usable_key", "the key set has no key this SDK can use");
    return out;
  }
  function keyFor(keys, kid, use, code) {
    var get;
    if (keys !== undefined && keys !== null && typeof keys !== "function") get = Promise.resolve().then(function () { return usableKeys(keys); });
    else if (typeof keys === "function") get = Promise.resolve(keys(kid)).then(usableKeys);
    else {
      var now = Date.now() / 1000;
      var known = fetched.keys && has(fetched.keys, kid);
      if (fetched.keys && now - fetched.at < 3600 && (known || now - fetched.at < 60)) get = Promise.resolve(fetched.keys);
      else if (fetched.inflight) get = fetched.inflight;
      else if (now - fetched.at < 60 && !fetched.keys) get = Promise.reject(fail(code, "the key set could not be fetched; trying again within a minute"));
      else {
        fetched.at = now;                                 // a failed fetch waits its minute too
        get = fetched.inflight = fetch(KEYS_URL, { headers: { Accept: "application/json" }, redirect: "error" })
          .then(function (r) { return r.json(); })
          .then(function (j) { var u = usableKeys(j); fetched.keys = u; return u; })
          .catch(function (e) { if (fetched.keys) return fetched.keys; throw e; })   // as Python: a bad refetch keeps the keys it had
          .finally(function () { fetched.inflight = null; });
      }
    }
    return get.then(function (usable) {
      var key = has(usable, kid) ? usable[kid] : null;
      return key && key.opups_use === use ? b64(key.x, "the key's x", code) : null;
    });
  }

  function same(a, b) { try { return jcs(a) === jcs(b) && !canonicalProblems(a).length && !canonicalProblems(b).length; } catch (e) { return false; } }

  function verifyReceipt(jws, o) {
    return Promise.resolve().then(function () {
      o = o || {};
      var minAssurance = o.minAssurance === undefined ? "tap" : o.minAssurance;
      if (rank(minAssurance) < 0) throw new RangeError("minAssurance is not a level this SDK knows");
      var maxAge = o.maxAgeS === undefined ? 3600 : o.maxAgeS, item = o.item === undefined ? null : o.item;
      if (item !== null && !Number.isInteger(item)) throw new RangeError("item is a bundle index (a whole number)");
      var subjectHashArg = o.subjectHash === undefined ? null : o.subjectHash;
      var understood = o.understood === undefined ? [] : o.understood;
      if (!Array.isArray(understood) || !understood.every(function (n) { return typeof n === "string" && /^[a-z][a-z0-9_]{0,31}$/.test(n) && BASE_CLAIMS.indexOf(n) < 0; })) {
        throw new RangeError("understood names claims beyond §9.2's (lowercase, 1-32 characters)");
      }
      var d = decodeReceipt(jws), header = d.header, claims = d.claims, parts = jws.split(".");
      if (bollardeck.schema.validate("decision#/$defs/header", header).length || header.alg !== "Ed25519" || header.typ !== RECEIPT_TYP) {
        throw fail("header", "alg must be \"Ed25519\" and typ \"" + RECEIPT_TYP + "\"");
      }
      return keyFor(o.keys, header.kid, "receipt", "unknown_key").then(function (pub) {
        if (!pub) throw fail("unknown_key", header.kid + " is not a receipt key in the key set");
        var sig = b64(parts[2], "the signature", "malformed");
        return bollardeck.popsnip.verify(pub, new TextEncoder().encode(parts[0] + "." + parts[1]), sig);
      }).then(function (ok) {
        if (!ok) throw fail("signature", "the signature does not verify");
        if (bollardeck.schema.validate("decision", claims).length) throw fail("claims", "the claims do not fit decision.schema.json");
        if (has(claims, "crit")) {                        // opups' own payload rule (§9.2), not the JWS header parameter
          var crit = claims.crit, seenNames = {};
          crit.forEach(function (n) {
            if (has(seenNames, n) || BASE_CLAIMS.indexOf(n) >= 0 || !has(claims, n)) throw fail("crit", "crit lists each extra claim of this receipt once, and no claim of §9.2");
            seenNames[n] = true;
          });
          var unknown = crit.filter(function (n) { return understood.indexOf(n) < 0; }).sort();
          if (unknown.length) throw fail("crit", "this receipt needs " + unknown.join(", ") + " understood");
        }
        if (claims.iss !== ISSUER) throw fail("issuer", "not issued by " + ISSUER);
        if (claims.aud !== o.senderId) throw fail("audience", "this receipt is for another sender");
        if (claims.sub !== o.sub) throw fail("subject", "this receipt is for another person (not the sub pinned at login)");
        if (claims.opup !== o.opupId) throw fail("opup", "this receipt is for another opup");
        if (claims.content_hash !== o.contentHash) throw fail("content", "the person was shown something else");
        var whole, value;
        if (has(claims, "items")) {
          if (item === null) throw fail("item", "a bundle receipt: name the item (its index)");
          var entry = claims.items.filter(function (e) { return e.i === item; })[0];
          if (!entry) throw fail("item", "this act did not decide item " + item);
          if ((has(entry, "subject_hash") ? entry.subject_hash : null) !== subjectHashArg) throw fail("subject_hash", "item " + item + "'s subject is not the one about to be acted on");
          whole = null; value = entry.value;              // an item's value: a bundle has one kind
        } else {
          if (item !== null) throw fail("item", "not a bundle receipt, but an item was named");
          if ((has(claims, "subject_hash") ? claims.subject_hash : null) !== subjectHashArg) throw fail("subject_hash", "the subject is not the one about to be acted on");
          whole = claims.answer; value = has(claims.answer, "value") ? claims.answer.value : null;
        }
        var answer = o.answer, ok;
        if (whole !== null && isObject(answer) && Object.keys(answer).sort().join(",") === "kind,value") ok = same(whole, answer);
        else ok = same(value, answer);
        if (!ok) throw fail("answer", "the person did not give that answer");
        if (rank(claims.assurance) < rank(minAssurance)) throw fail("assurance", "given at " + claims.assurance + ", below " + minAssurance);
        var t = o.now === undefined || o.now === null ? Date.now() / 1000 : o.now;
        if (maxAge !== null && !(t - maxAge <= claims.iat && claims.iat <= t + 60)) throw fail("stale", "made at " + claims.iat + ", outside " + maxAge + " s of now");
        if (o.seen) {
          if (o.seen.has(claims.jti)) throw fail("replayed", "already acted on " + claims.jti);
          o.seen.add(claims.jti);
        }
        return claims;
      });
    });
  }

  function headerValue(headers, name) {
    if (!headers) return null;
    if (typeof headers.get === "function") return headers.get(name);
    var found = null;
    Object.keys(headers).forEach(function (key) { if (key.toLowerCase() === name.toLowerCase()) found = headers[key]; });
    return found;
  }

  function verifyHook(headers, body, o) {
    return Promise.resolve().then(function () {
      o = o || {};
      if (!(body instanceof Uint8Array)) throw new RangeError("body is the raw bytes received (a Uint8Array)");
      var raw = headerValue(headers, "Opups-Signature");
      if (typeof raw !== "string") throw fail("header", "no Opups-Signature header");
      var fields = {};
      raw.split(",").forEach(function (part) {
        var p = part.trim(), eq = p.indexOf("=");
        var key = eq < 0 ? p : p.slice(0, eq);
        if (eq < 0 || has(fields, key) || ["t", "kid", "sig"].indexOf(key) < 0) throw fail("header", "the header is t=..,kid=..,sig=.., each once");
        fields[key] = p.slice(eq + 1);
      });
      if (Object.keys(fields).length !== 3 || !/^[0-9]{1,12}$/.test(fields.t)) throw fail("header", "the header is t=<seconds>,kid=..,sig=..");
      return keyFor(o.keys, fields.kid, "webhook", "unknown_key").then(function (pub) {
        if (!pub) throw fail("unknown_key", fields.kid + " is not a webhook key in the key set");
        var sig = b64(fields.sig, "sig", "header");
        var head = new TextEncoder().encode("opups-hook/1\n" + fields.t + "\n" + String(o.senderId) + "\n");
        var signed = new Uint8Array(head.length + body.length);
        signed.set(head, 0); signed.set(body, head.length);
        return bollardeck.popsnip.verify(pub, signed, sig);
      }).then(function (ok) {
        if (!ok) throw fail("signature", "the signature does not verify (or the event is for another sender)");
        var t = o.now === undefined || o.now === null ? Date.now() / 1000 : o.now, tol = o.toleranceS === undefined ? 300 : o.toleranceS;
        if (Math.abs(t - Number(fields.t)) > tol) throw fail("stale", "signed at " + fields.t + ", more than " + tol + " s from now");
        var event;
        try { event = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(body)); } catch (e) { throw fail("body", "the body is not JSON"); }
        if (bollardeck.schema.validate("opup-event", event).length) throw fail("body", "the body does not fit opup-event.schema.json");
        if (event.aud !== o.senderId) throw fail("audience", "this event is for another sender");
        return event;
      });
    });
  }

  var api = {
    KEYS_URL: KEYS_URL, ISSUER: ISSUER, RECEIPT_TYP: RECEIPT_TYP, MAX_SAFE_INT: MAX_SAFE, BASE_CLAIMS: BASE_CLAIMS.slice(),
    usableKeys: usableKeys,
    rank: rank, finals: finals, loads: loads, canonical: canonical, subjectHash: subjectHash, shown: shown,
    contentHash: contentHash, hasAddress: hasAddress, hostProblems: hostProblems, ttlBounds: ttlBounds,
    problems: problems, answerProblems: answerProblems, layout: layout, focusOrder: focusOrder, resolve: resolve,
    stepScale: stepScale, decodeReceipt: decodeReceipt, verifyReceipt: verifyReceipt, verifyHook: verifyHook
  };

  bollardeck = (typeof root.bollardeck === "object" && root.bollardeck) ||
    ((typeof module === "object" && module.exports && typeof require === "function") ? require("./bollardeck.js") : (root.bollardeck = {}));
  var opups = bollardeck.opups || (bollardeck.opups = {});
  Object.keys(api).forEach(function (key) { opups[key] = api[key]; });
  (bollardeck.parts || (bollardeck.parts = {})).opups = true;
  if (typeof module === "object" && module.exports) module.exports = opups;
})(typeof globalThis !== "undefined" ? globalThis : this);
