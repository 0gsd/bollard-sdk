# SPDX-License-Identifier: Apache-2.0
"""
bollardeck.opups: opups, the polite modals a sender puts in front of one person (popbollard docs/OPUPS.md,
the contract; SDK 0.7.0).

An opup carries a notice (title, body, an optional image), optional details, facts and a machine-readable
subject, and respoptions: the answers the sender offers (`ack`, `none`, `choice`, `scale`, `approve`). A
request's answer comes back with a decision receipt signed by popboll.com (`bollardeck.opups.service`).

    from bollardeck import opups
    send = {"v": 1, "type": "request", "notice": {"title": "Merge PR 1112 to main?"},
            "subject": {"repo": "0gsd/popbollard", "pr": 1112}, "respoptions": {"kind": "approve"}}
    opups.problems(send, sender_kind="agent")     # [] : every rule a schema cannot say, and the schema's
    opups.subject_hash(send["subject"])          # what a receipt will attest (OPUPS.md §6.3)
    opups.content_hash(record)                   # what the person was shown (§6.2)
    opups.layout(record, 1024, 600, kind="pairtree")   # the card's place and sizes on a Pairtree (§15)
    opups.resolve(None, "tap3", "go", opups.focus_order(record))   # what a button does on the card

What this module checks that a schema cannot (OPUPS.md §19.1): NFC text; at most 2 newlines in a body and 400
lines in details; no URL-like run in text (§5: one rule, the SDK's and popboll.com's; a person's own agent is
held to its first two parts, and may put URLs in details and fact values); unique option ids and picks that fit; a scale of 2 to 11 positions with its start on it; unique item
subjects; the subject's keys, integers, depth and size; a lifetime that fits the sender's kind; a level the SDK
knows; a URL's host (§11.4: a DNS name, never an address in any spelling, never a local name); and, through
`loads`, a JSON text with no repeated key and no number that is not a whole number every reader holds. It
never truncates or rewrites anything: a problem names the member, and the sender fixes it. The word screens are
popboll.com's alone.

Submodules, imported only when used: `bollardeck.opups.local` (an opup raised by a module on the device, through
the device's files), `bollardeck.opups.service` (checking receipts and webhooks), `bollardeck.opups.client` (the
sender API), `bollardeck.opups.cli` (the `opups` command) and `bollardeck.opups.mcp` (the `opups-mcp` server).
A routine may import none of service, client, cli or mcp (`bollardeck.routines` refuses them).

Standard library only.
"""

import hashlib
import json
import math
import re
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .. import constants as _c
from .. import schema as _schema

__all__ = ["TYPES", "KINDS", "STATES", "FINAL_STATES", "REASONS", "EXITS", "EVENTS", "SENDER_KINDS", "ASSURANCE",
           "LIMITS", "TTL", "LAYOUTS", "VERBS", "MAX_SAFE_INT", "rank", "loads", "canonical", "subject_hash",
           "shown", "content_hash", "problems", "answer_problems", "host_problems", "ttl_bounds", "layout",
           "focus_order", "resolve", "step_scale"]

TYPES = tuple(_c.OPUP_TYPES)
KINDS = tuple(_c.OPUP_KINDS)
STATES = tuple(_c.OPUP_STATES)
FINAL_STATES = tuple(s for s in STATES if s not in ("queued", "shown"))
REASONS = tuple(_c.OPUP_REASONS)
EXITS = tuple(_c.OPUP_EXITS)
EVENTS = tuple(_c.OPUP_EVENTS)
SENDER_KINDS = tuple(_c.SENDER_KINDS)
ASSURANCE: Dict[str, int] = dict(_c.ASSURANCE)
LIMITS: Dict[str, int] = dict(_c.OPUP_LIMITS)
TTL = _c.OPUP_TTL
LAYOUTS = _c.OPUP_LAYOUTS
VERBS = tuple(_c.OPUP_VERBS)
MAX_SAFE_INT = 2 ** 53 - 1
MAX_DEPTH = 64                                  # objects and arrays in one another, in a JSON text loads reads

SUBJECT_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")
# OPUPS.md §5's URL-like run (Ruled (O!, 2026-11-23)), case-insensitive. A label character is an ASCII letter, digit,
# - or _, or any non-ASCII character but whitespace and U+00A0-U+00BF, U+2000-U+206F, U+3000-U+303F, U+FF00-U+FF0F.
# The whitespace is spelt out (U+0085, U+1680, U+180E, U+FEFF besides the ranges) because Python's \s and
# JavaScript's differ on some of it, and this rule must read every text alike in both.
LABEL = "(?:[0-9A-Za-z_-]|[^\x00-\x7f\x85\u1680\u180e\ufeff\u00a0-\u00bf\u2000-\u206f\u3000-\u303f\uff00-\uff0f])"
_NOT_AFTER = "(?<!" + LABEL + "|\\.)"
_TLD_ALT = "|".join(re.escape(x) for x in sorted(_c.OPUP_URL_TLDS, key=lambda x: (-len(x), x)))
_RULES = ("[a-z][a-z0-9+.\\-]*://",
          _NOT_AFTER + "www\\.",
          _NOT_AFTER + "(?:" + LABEL + "+\\.)+(?:" + _TLD_ALT + "|xn--[a-z0-9-]+)(?!" + LABEL + ")")
_URL_ALL = re.compile("|".join(_RULES), re.IGNORECASE)
_URL_OWN_AGENT = re.compile("|".join(_RULES[:2]), re.IGNORECASE)
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_LOCAL_NAMES = ("localhost", "local", "internal", "arpa")


def rank(level: Any) -> int:
    """A level's rank (OPUPS.md §7.1); -1 for a name the SDK does not know, below every minimum (fails closed)."""
    return ASSURANCE.get(level, -1) if isinstance(level, str) else -1


# ── the JSON text and the canonical form (OPUPS.md §6.1) ─────────────────────────────────────────────────────────

def _too_deep(text: str) -> bool:
    depth, in_string, escaped = 0, False, False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif ch in "]}":
            depth -= 1
    return False


def _pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("the key %r is repeated in one object" % k)
        out[k] = v
    return out


def _int(text: str) -> int:
    if text in ("-0",):
        raise ValueError("-0 is not a whole number the canonical form keeps")
    value = int(text)
    if abs(value) > MAX_SAFE_INT:
        raise ValueError("%s is beyond %d" % (text if len(text) < 40 else text[:37] + "...", MAX_SAFE_INT))
    return value


def _float(text: str) -> float:
    raise ValueError("%s: numbers are whole, written without a fraction or an exponent" % text[:40])


def _constant(name: str) -> Any:
    raise ValueError("%s is not JSON" % name)


def loads(text: Any) -> Any:
    """A JSON text as an opup member or body is read (OPUPS.md §6.1, §19.1): no repeated key in any object, no
    number but a whole number within ±(2^53 - 1) written as one (`1.0`, `1e2` and `-0` are refused, never
    converted), no NaN or Infinity, no lone surrogate, at most 64 deep. Raises ValueError naming the reason."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    if not isinstance(text, str):
        raise ValueError("a JSON text is a string or UTF-8 bytes")
    if _too_deep(text):
        raise ValueError("nested more than %d deep" % MAX_DEPTH)
    try:
        doc = json.loads(text, object_pairs_hook=_pairs, parse_int=_int, parse_float=_float, parse_constant=_constant)
    except RecursionError:
        raise ValueError("nested too deep") from None
    bad = _lone_surrogates(doc)
    if bad:
        raise ValueError("%s holds a lone surrogate" % bad)
    return doc


def _walk(value: Any, at: str = ""):
    """(pointer, value) for every value in a document, without recursion."""
    stack = [(at, value)]
    while stack:
        here, v = stack.pop()
        yield here, v
        if isinstance(v, Mapping):
            stack.extend(("%s/%s" % (here, str(k).replace("~", "~0").replace("/", "~1")), x) for k, x in v.items())
        elif isinstance(v, (list, tuple)):
            stack.extend(("%s/%d" % (here, i), x) for i, x in enumerate(v))


def _lone_surrogates(doc: Any) -> Optional[str]:
    for at, v in _walk(doc):
        if isinstance(v, str) and _LONE_SURROGATE.search(v):
            return at or "(document)"
        if isinstance(v, Mapping):
            for k in v:
                if isinstance(k, str) and _LONE_SURROGATE.search(k):
                    return at or "(document)"
    return None


def _canonical_problems(obj: Any) -> List[str]:
    out = []
    for at, v in _walk(obj):
        where = at or "(document)"
        if isinstance(v, bool) or v is None or isinstance(v, str):
            if isinstance(v, str) and _LONE_SURROGATE.search(v):
                out.append("%s: a lone surrogate" % where)
        elif isinstance(v, int):
            if abs(v) > MAX_SAFE_INT:
                out.append("%s: %d is beyond %d" % (where, v, MAX_SAFE_INT))
        elif isinstance(v, float):
            out.append("%s: %r: numbers are whole (the canonical form keeps no fraction)" % (where, v))
        elif isinstance(v, Mapping):
            for k in v:
                if not isinstance(k, str) or not k.isascii():
                    out.append("%s: the key %r is not ASCII" % (where, k))
        elif not isinstance(v, (list, tuple)):
            out.append("%s: %r is not JSON" % (where, type(v).__name__))
    return out


def canonical(obj: Any) -> bytes:
    """RFC 8785 (JCS) bytes of a document inside OPUPS.md §6.1's subset: whole numbers within ±(2^53 - 1), ASCII
    keys, valid Unicode. Inside it, sorted keys and Python's escapes are exactly JCS's. ValueError outside it."""
    found = _canonical_problems(obj)
    if found:
        raise ValueError("not in the canonical subset: " + "; ".join(sorted(found)[:5]))
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha(obj: Any) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def subject_hash(subject: Any) -> str:
    """hex(SHA-256(JCS({"t": "opups-subject/1", "subject": subject}))) of a subject exactly as sent (§6.3)."""
    return _sha({"t": "opups-subject/1", "subject": subject})


def _host(url: str) -> Optional[str]:
    m = re.match(r"https://([^/?#]*)", url)
    if not m:
        return None
    host = m.group(1)
    return host[:-4] if host.endswith(":443") else host


def shown(record: Mapping[str, Any]) -> Dict[str, Any]:
    """The part of a record the person was shown, as §6.2 hashes it: members left out when absent, an empty body,
    details or facts list dropped, defaults not filled in, each subject as its hash."""
    out: Dict[str, Any] = {"t": "opups-content/1"}
    sender = record.get("sender") or {}
    out["sender"] = {k: sender[k] for k in ("kind", "id", "name") if k in sender}
    out["type"] = record.get("type", "notice")
    notice = record.get("notice") or {}
    out["notice"] = {k: notice[k] for k in ("title", "body", "image_alt", "image_sha256") if k in notice and notice[k] != ""}
    if record.get("details"):
        out["details"] = record["details"]
    if record.get("facts"):
        out["facts"] = record["facts"]
    if "respoptions" in record:
        out["respoptions"] = record["respoptions"]
    if isinstance(record.get("locale"), str) and record["locale"]:                    # the language of the sender's text is part of what was shown
        out["locale"] = record["locale"]
    if "subject" in record:
        out["subject_hash"] = subject_hash(record["subject"])
    if record.get("items"):
        items = []
        for it in record["items"]:
            one = {k: it[k] for k in ("title", "body") if k in it and it[k] != ""}
            if it.get("facts"):
                one["facts"] = it["facts"]
            if "subject" in it:
                one["subject_hash"] = subject_hash(it["subject"])
            items.append(one)
        out["items"] = items
    if record.get("clickthru_url"):
        out["clickthru_host"] = _host(record["clickthru_url"])
    return out


def content_hash(record: Mapping[str, Any]) -> str:
    """hex(SHA-256(JCS(shown(record)))): what the person was shown (§6.2). Receipts carry it."""
    return _sha(shown(record))


# ── the rules a schema cannot say (OPUPS.md §19.1) ──────────────────────────────────────────────────────────────

def has_address(text: str, own_agent: bool = False) -> bool:
    """Does the text hold a URL-like run (OPUPS.md §5)? (1) a scheme and ://; (2) www. at a word's start; (3) a
    dotted name ending in one of OPUP_URL_TLDS or in xn--, with no label character before it or after it. A
    person's own agent (`own_agent`) is held to rules 1 and 2 only. One rule, the SDK's and popboll.com's, pinned
    by conformance/opups/url-like.json; popboll.com's word screens may refuse more from people, apps and popboll."""
    return bool((_URL_OWN_AGENT if own_agent else _URL_ALL).search(text))


def host_problems(url: str) -> List[str]:
    """Why a URL's host may not be fetched or linked (§11.4), as far as text can tell: https on port 443, no
    userinfo, a DNS name of two or more labels; never an address in any spelling (an all-numeric last label, a hex
    label), an IPv6 literal, a trailing dot, an empty label, localhost or a name under .localhost, .local,
    .internal or .arpa. Resolving the name is popboll.com's fetcher's (it refuses private addresses)."""
    out = []
    if not isinstance(url, str) or not url.startswith("https://"):
        return ["not an https URL"]
    authority = re.match(r"https://([^/?#]*)", url).group(1)
    if "@" in authority:
        out.append("userinfo in the URL")
    if authority.startswith("["):
        return out + ["an IPv6 address"]
    host, _, port = authority.partition(":")
    if port and port != "443":
        out.append("port %s: only 443" % port)
    labels = host.split(".")
    if host.endswith("."):
        out.append("a trailing dot")
    elif any(not lab for lab in labels):
        out.append("an empty label")
    elif len(labels) < 2:
        out.append("one label: a DNS name has two or more")
    else:
        low = host.lower()
        if re.fullmatch(r"[0-9]+", labels[-1]):
            out.append("an address, not a name")
        if any(re.fullmatch(r"0x[0-9a-f]*", lab, re.I | re.A) for lab in labels):
            out.append("a hex label (an address in another spelling)")
        if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", lab, re.I | re.A) for lab in labels):
            out.append("a label that is not letters, digits and inner hyphens")
        if low.split(".")[-1] in _LOCAL_NAMES or low == "localhost":
            out.append("a local name")
    return out


def ttl_bounds(kind: str, sender_kind: Optional[str] = None) -> Tuple[int, int, int]:
    """(least, most, default) ttl_s for a type and a sender kind (§4.4). With no sender kind, a request's most is
    the largest any kind may have; popboll.com checks the real kind."""
    if kind == "notice":
        return TTL["min"], TTL["notice"]["max"], TTL["notice"]["default"]
    most = TTL["request"]["max"]
    return TTL["min"], (most.get(sender_kind, 0) if sender_kind else max(most.values())), TTL["request"]["default"]


def _texts(doc: Mapping[str, Any]):
    """(pointer, text, may it hold an address for an own agent) for every text member a person reads."""
    notice = doc.get("notice") if isinstance(doc.get("notice"), Mapping) else {}
    for k in ("title", "body", "image_alt"):
        if isinstance(notice.get(k), str):
            yield "/notice/" + k, notice[k], False
    if isinstance(doc.get("details"), str):
        yield "/details", doc["details"], True
    for i, f in enumerate(doc["facts"] if isinstance(doc.get("facts"), list) else []):
        if isinstance(f, Mapping):
            if isinstance(f.get("label"), str):
                yield "/facts/%d/label" % i, f["label"], False
            if isinstance(f.get("value"), str):
                yield "/facts/%d/value" % i, f["value"], True
    r = doc.get("respoptions") if isinstance(doc.get("respoptions"), Mapping) else {}
    for k in ("label", "go_label", "hold_label"):
        if isinstance(r.get(k), str):
            yield "/respoptions/" + k, r[k], False
    for i, o in enumerate(r["options"] if isinstance(r.get("options"), list) else []):
        if isinstance(o, Mapping) and isinstance(o.get("label"), str):
            yield "/respoptions/options/%d/label" % i, o["label"], False
    labels = r.get("labels") if isinstance(r.get("labels"), Mapping) else {}
    for k in ("min", "max"):
        if isinstance(labels.get(k), str):
            yield "/respoptions/labels/" + k, labels[k], False
    for i, it in enumerate(doc["items"] if isinstance(doc.get("items"), list) else []):
        if not isinstance(it, Mapping):
            continue
        for k in ("title", "body"):
            if isinstance(it.get(k), str):
                yield "/items/%d/%s" % (i, k), it[k], False
        for j, f in enumerate(it["facts"] if isinstance(it.get("facts"), list) else []):
            if isinstance(f, Mapping):
                if isinstance(f.get("label"), str):
                    yield "/items/%d/facts/%d/label" % (i, j), f["label"], False
                if isinstance(f.get("value"), str):
                    yield "/items/%d/facts/%d/value" % (i, j), f["value"], True


def _subject_problems(subject: Any, at: str) -> List[str]:
    out = []
    if not isinstance(subject, Mapping):
        return ["%s: a subject is an object" % at]
    stack = [(at, subject, 1)]
    while stack:
        here, v, depth = stack.pop()
        if depth > LIMITS["subject_depth"]:
            out.append("%s: deeper than %d" % (here, LIMITS["subject_depth"]))
            continue
        if isinstance(v, Mapping):
            for k, x in v.items():
                if not isinstance(k, str) or not SUBJECT_KEY.match(k):
                    out.append("%s: the key %r is not 1-64 of A-Z a-z 0-9 _ . : -" % (here, k))
                stack.append(("%s/%s" % (here, str(k).replace("~", "~0").replace("/", "~1")), x, depth + 1))
        elif isinstance(v, (list, tuple)):
            stack.extend(("%s/%d" % (here, i), x, depth + 1) for i, x in enumerate(v))
        elif isinstance(v, float):
            out.append("%s: numbers in a subject are whole" % here)
        elif isinstance(v, int) and not isinstance(v, bool) and abs(v) > MAX_SAFE_INT:
            out.append("%s: beyond %d" % (here, MAX_SAFE_INT))
        elif isinstance(v, str) and _LONE_SURROGATE.search(v):
            out.append("%s: a lone surrogate" % here)
    if not out:
        size = len(canonical(subject))
        if size > LIMITS["subject_bytes"]:
            out.append("%s: %d bytes in its canonical form; at most %d" % (at, size, LIMITS["subject_bytes"]))
    return out


def _respoptions_problems(r: Mapping[str, Any]) -> List[str]:
    out = []
    kind = r.get("kind")
    if kind == "choice":
        opts = [o for o in r.get("options") or [] if isinstance(o, Mapping)]
        ids = [o.get("id") for o in opts]
        if len(set(ids)) != len(ids):
            out.append("/respoptions/options: option ids are unique")
        multi = r.get("multi") is True
        for k in ("min_picks", "max_picks"):
            if k in r and not multi:
                out.append("/respoptions/%s: only with multi" % k)
        lo, hi = r.get("min_picks", 1), r.get("max_picks", len(opts))
        if multi and isinstance(lo, int) and isinstance(hi, int) and not 1 <= lo <= hi <= len(opts):
            out.append("/respoptions: 1 <= min_picks <= max_picks <= the options (%d)" % len(opts))
    elif kind == "scale":
        lo, hi, step = r.get("min"), r.get("max"), r.get("step", 1)
        if all(isinstance(x, int) and not isinstance(x, bool) for x in (lo, hi, step)):
            if hi <= lo:
                out.append("/respoptions/max: more than min")
            elif step < 1 or (hi - lo) % step:
                out.append("/respoptions/step: a whole number of steps from min to max")
            else:
                n = (hi - lo) // step + 1
                if not LIMITS["scale_positions_min"] <= n <= LIMITS["scale_positions_max"]:
                    out.append("/respoptions: %d positions; %d to %d" % (n, LIMITS["scale_positions_min"],
                                                                        LIMITS["scale_positions_max"]))
                start = r.get("start")
                if start is not None and (not isinstance(start, int) or isinstance(start, bool)
                                          or not lo <= start <= hi or (start - lo) % step):
                    out.append("/respoptions/start: a position on the scale")
    return out


def problems(doc: Any, what: str = "send", sender_kind: Optional[str] = None) -> List[str]:
    """Every reason `doc` is not a good opup ([] = fine), as text: the schema's (`opup#/$defs/send` for a send
    body, `opup` for a record) and then every rule of OPUPS.md that a schema cannot say (the module's docstring).
    `sender_kind` (a record says its own) decides the lifetime and whether details and facts' values may hold
    an address (only for a person's own agent)."""
    if what not in ("send", "record"):
        raise ValueError("what is 'send' or 'record', not %r" % (what,))
    out = ["%s: %s" % (p.pointer or "(document)", p.message)
           for p in _schema.validate("opup#/$defs/send" if what == "send" else "opup", doc)]
    if not isinstance(doc, Mapping):
        return out
    if what == "record" and isinstance(doc.get("sender"), Mapping):
        sender_kind = doc["sender"].get("kind", sender_kind)
    if sender_kind is not None and sender_kind not in SENDER_KINDS:
        raise ValueError("sender_kind is one of %s, not %r" % (", ".join(SENDER_KINDS), sender_kind))
    for at, text, agent_may in _texts(doc):
        if unicodedata.normalize("NFC", text) != text:
            out.append("%s: not NFC (normalise it before sending)" % at)
        own = sender_kind == "agent"
        if not (own and agent_may) and has_address(text, own_agent=own):
            out.append("%s: a URL-like run (links go in clickthru_url)" % at)
    notice = doc.get("notice") if isinstance(doc.get("notice"), Mapping) else {}
    if isinstance(notice.get("body"), str) and notice["body"].count("\n") > LIMITS["body_newlines"]:
        out.append("/notice/body: at most %d newlines" % LIMITS["body_newlines"])
    if isinstance(doc.get("details"), str) and doc["details"].count("\n") + 1 > LIMITS["details_lines"]:
        out.append("/details: at most %d lines" % LIMITS["details_lines"])
    if isinstance(doc.get("respoptions"), Mapping):
        out += _respoptions_problems(doc["respoptions"])
    if "subject" in doc:
        out += _subject_problems(doc["subject"], "/subject")
    hashes = []
    for i, it in enumerate(doc.get("items") or []):
        if isinstance(it, Mapping) and "subject" in it:
            found = _subject_problems(it["subject"], "/items/%d/subject" % i)
            out += found
            if not found:
                hashes.append(subject_hash(it["subject"]))
    if len(set(hashes)) != len(hashes):
        out.append("/items: every item's subject is different")
    kind = doc.get("type", "notice")
    if isinstance(doc.get("ttl_s"), int) and kind in TYPES:
        lo, hi, _ = ttl_bounds(kind, sender_kind)
        if not lo <= doc["ttl_s"] <= hi:
            out.append("/ttl_s: %d to %d for a %s from %s" % (lo, hi, kind, sender_kind or "any sender"))
    if isinstance(doc.get("min_assurance"), str) and doc["min_assurance"] not in ASSURANCE:
        out.append("/min_assurance: %r is not a level this SDK knows" % doc["min_assurance"])
    for at, url in (("/notice/image_url", notice.get("image_url")), ("/clickthru_url", doc.get("clickthru_url")),
                    ("/callback_url", doc.get("callback_url"))):
        if isinstance(url, str):
            out += ["%s: %s" % (at, why) for why in host_problems(url)]
    bad = _canonical_problems(doc)
    out += bad
    if what == "send" and not bad and len(canonical(doc)) > LIMITS["send_bytes"]:
        out.append("(document): more than %d bytes" % LIMITS["send_bytes"])
    return list(dict.fromkeys(out))


def _value_problems(r: Mapping[str, Any], value: Any, at: str) -> List[str]:
    kind = r.get("kind")
    if kind == "ack":
        return [] if value is None else ["%s: an ack's value is null" % at]
    if kind == "choice":
        ids = [o.get("id") for o in r.get("options") or [] if isinstance(o, Mapping)]
        if not isinstance(value, list) or any(v not in ids for v in value) or len(set(value)) != len(value):
            return ["%s: option ids of this opup, each once" % at]
        if r.get("multi") is True:
            lo, hi = r.get("min_picks", 1), r.get("max_picks", len(ids))
            return [] if lo <= len(value) <= hi else ["%s: %d to %d picks" % (at, lo, hi)]
        return [] if len(value) == 1 else ["%s: one pick" % at]
    if kind == "scale":
        lo, hi, step = r.get("min"), r.get("max"), r.get("step", 1)
        ok = isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi and (value - lo) % step == 0
        return [] if ok else ["%s: a position on the scale" % at]
    if kind == "approve":
        ok = isinstance(value, Mapping) and set(value) == {"approved"} and isinstance(value["approved"], bool)
        return [] if ok else ['%s: {"approved": true or false}' % at]
    return ["%s: a %s opup takes no answer" % (at, kind)]


def answer_problems(opup: Mapping[str, Any], answer: Any) -> List[str]:
    """Why an answer does not fit this opup's respoptions ([] = it fits): the schema's, then the opup's own
    options, scale and items. A bundle's answer is {"kind": "items", "items": [{"i", "value"}, ...]}."""
    out = ["%s: %s" % (p.pointer or "(answer)", p.message) for p in _schema.validate("opup-answer", answer)]
    if out or not isinstance(opup, Mapping):
        return out
    r = opup.get("respoptions") or {"kind": "ack"}
    items = opup.get("items") or []
    if items:
        if answer.get("kind") != "items":
            return ["/kind: a bundle is answered item by item (kind items)"]
        seen = set()
        for j, entry in enumerate(answer["items"]):
            i = entry.get("i")
            if not isinstance(i, int) or not 0 <= i < len(items) or i in seen:
                out.append("/items/%d/i: an item of this bundle, once" % j)
                continue
            seen.add(i)
            out += _value_problems(r, entry.get("value"), "/items/%d/value" % j)
        return out
    if answer.get("kind") != r.get("kind"):
        return ["/kind: this opup's respoptions are %s" % r.get("kind")]
    return _value_problems(r, answer.get("value"), "/value")


# ── the card (OPUPS.md §15) and its buttons ─────────────────────────────────────────────────────────────────────

def _round(x: float) -> int:
    """Half up, as JavaScript's Math.round (Python's round() takes halves to even)."""
    return int(math.floor(x + 0.5))


def _scaled(base: Mapping[str, Any], sx: float, sy: float) -> Dict[str, Any]:
    return {"x": _round(base["x"] * sx), "y": _round(base["y"] * sy), "w": _round(base["w"] * sx), "h": _round(base["h"] * sy)}


def layout(opup: Optional[Mapping[str, Any]], w: int, h: int, touch: bool = True, kind: Optional[str] = None, *,
           shared: bool = False, levels: Sequence[str] = ("tap",)) -> Dict[str, Any]:
    """Where the card goes and how big its parts are on a w x h picture (§15), picked by size, never by a device's
    name. `kind` is the display's class (§14.2): "pairtree", "snipler", "tv" or "web" (a browser page, in CSS px).
    The pixels are the mode the cart drives. On a Pairtree, `dock-hd` comes first: the 1920 x 1080 mode its panel
    scales down (any mode but a native 1024 x 600 takes it, scaled to the mode); `dock` is a native 1024 x 600 mode.

    `shared` (two people's carts in the dock, §16) shows only the sender, the title and the "for" line, and a
    request is answered on the phone. `levels` are the levels this display can give: a request whose need is
    above them is answered on the phone (§7.3); Hold stays answerable here. The answer is a plain dict:

        layout, card {x, y, w, h} (phone: a sheet from the bottom, h None), art {x, y, scale} or None (the band's
        art while the card is up), bands {top, bottom}, font {title, body, small}, touch_min, image_max,
        focus_ring, facts_rows (None: all), subject_lines (None: all), details ("scroll" or "full"),
        choice_rows (a list of rows of option counts), show (the members drawn), answer_here, badge (a level
        name the display can't reach, or None), for_line."""
    for v in (w, h):
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise ValueError("w and h are whole numbers of pixels, at least 1")
    if kind not in (None, "pairtree", "snipler", "tv", "web"):
        raise ValueError("kind is pairtree, snipler, tv, web or None, not %r" % (kind,))
    L = LAYOUTS
    art = None
    if kind == "web" or (kind is None and w < 600 and touch):
        name = "phone" if w <= L["phone"]["max_w"] else "web"
        spec = L[name]
        cw = w if name == "phone" else min(L["web"]["card"]["w"], w)
        card = {"x": (w - cw) // 2, "y": None, "w": cw, "h": None}
        bands = {"top": 0, "bottom": 0}
        facts_rows, subject_lines, details = None, None, "full"
    elif kind == "tv":
        name, spec = "tv", L["tv"]
        cw, ch = spec["card"]["w"], spec["card"]["h"]
        sx, sy = w / 1920, h / 1080
        cw, ch = _round(cw * sx), _round(ch * sy)
        card = {"x": (w - cw) // 2, "y": (h - ch) // 2, "w": cw, "h": ch}
        bands = {"top": 0, "bottom": 0}
        facts_rows, subject_lines, details = spec["facts_rows"], spec["subject_lines"], "scroll"
    elif kind == "pairtree" or (kind is None and (w, h) == (1024, 600)):
        # dock-hd first (§15): the 1080p mode the panel scales down; any other mode but a native 1024 x 600 takes it,
        # scaled to the mode on each axis
        name = "dock" if (w, h) == (1024, 600) else "dock-hd"
        spec = L[name]
        sx, sy = w / spec["mode"]["w"], h / spec["mode"]["h"]
        cw, ch = spec["card"]["w"], spec["card"]["h"]
        top, bottom = spec["bands"]["top"], spec["bands"]["bottom"]
        base_w, base_h = spec["mode"]["w"], spec["mode"]["h"]
        card = _scaled({"x": (base_w - cw) // 2, "y": top, "w": cw, "h": ch}, sx, sy)
        bands = {"top": _round(top * sy), "bottom": _round(bottom * sy)}
        scale = spec["art_scale"] if (w, h) == (base_w, base_h) else max(1, min(
            int(card["w"] // _c.DOCK_ART["w"]), int((h - bands["top"] - bands["bottom"]) // _c.DOCK_ART["h"])))
        aw, ah = _c.DOCK_ART["w"] * scale, _c.DOCK_ART["h"] * scale
        art = {"x": (w - aw) // 2, "y": bands["top"] + (h - bands["top"] - bands["bottom"] - ah) // 2, "scale": scale}
        facts_rows, subject_lines, details = spec["facts_rows"], spec["subject_lines"], "scroll"
    else:
        name, spec = "hd", L["hd"]
        cw, ch = min(spec["card"]["w"], w), min(spec["card"]["h"], h)
        card = {"x": (w - cw) // 2, "y": (h - ch) // 2, "w": cw, "h": ch}
        bands = {"top": 0, "bottom": 0}
        facts_rows, subject_lines, details = spec["facts_rows"], spec["subject_lines"], "scroll"
    opup = opup if isinstance(opup, Mapping) else {}
    r = opup.get("respoptions") if isinstance(opup.get("respoptions"), Mapping) else {}
    n = len(r.get("options") or []) if r.get("kind") == "choice" else 0
    if n and name in ("dock", "dock-hd") and n > 3:
        rows = [3, n - 3]
    else:
        rows = [n] if n else []
    request = opup.get("type") == "request"
    need = opup.get("need") or opup.get("min_assurance") or "tap"
    reach = max((rank(x) for x in levels), default=-1)
    badge = need if request and rank(need) > reach else None
    on_screen = name not in ("phone", "web")
    is_shared = bool(shared) and on_screen
    show = ["sender", "title", "for"] if is_shared else \
        [k for k in ("sender", "title", "body", "image", "details", "facts", "subject", "items", "respoptions", "exits")]
    if is_shared:
        show.append("exits")
    return {"layout": name, "card": card, "art": art, "bands": bands, "font": dict(spec["font"]),
            "touch_min": spec["touch_min"] if touch else 0, "image_max": spec["image_max"],
            "focus_ring": spec["focus_ring"], "facts_rows": facts_rows, "subject_lines": subject_lines,
            "details": details, "choice_rows": rows, "show": show,
            "answer_here": not (request and (is_shared or badge is not None)), "badge": badge,
            "for_line": is_shared}


def focus_order(opup: Mapping[str, Any]) -> List[str]:
    """The card's controls in the order the buttons move through them: each item (a bundle), each option, the
    scale, Hold then Go, or OK; then the exits. Control ids: item:<i>, option:<id>, scale, hold, go, ack,
    all_hold, all_go, exits."""
    r = opup.get("respoptions") if isinstance(opup.get("respoptions"), Mapping) else {"kind": "ack"}
    out = []
    if opup.get("items"):
        out += ["item:%d" % i for i in range(len(opup["items"]))]
        if r.get("kind") == "approve":
            out += ["all_hold", "all_go"]
    elif r.get("kind") == "choice":
        out += ["option:%s" % o.get("id") for o in r.get("options") or [] if isinstance(o, Mapping)]
    elif r.get("kind") == "scale":
        out.append("scale")
    elif r.get("kind") == "approve":
        out += ["hold", "go"]
    elif r.get("kind", "ack") == "ack":
        out.append("ack")
    return out + ["exits"]


def resolve(keymap: Optional[Mapping[str, Any]], gesture: str, focus: Optional[str],
            order: Sequence[str] = ()) -> Dict[str, Any]:
    """What a gesture does while a card is up (§15), with the keymap's opup context (the platform's when None):
    {"do": "focus", "to": control} for prev and next (inside `order`; past either end, {"do": "scroll", "by": -1 or
    1} to scroll the details), {"do": "select", "on": focus}, {"do": "dismiss"}, {"do": "exits"}, a verb from always
    (power) as {"do": verb}, or {"do": None}: the keymap does not claim the gesture, or only idle does, and nothing
    acts behind a card."""
    from ..device import keymap as _keymap
    res = _keymap.resolve(gesture, None, _c.KEYMAP if keymap is None else keymap, context="opup")
    verb = res.action
    if verb is None or res.source == "idle":            # nothing acts behind a card
        return {"do": None}
    if res.source != "opup" or verb not in ("prev", "next", "select"):
        return {"do": verb}
    if verb == "select":
        return {"do": "select", "on": focus}
    order = list(order)
    if not order:
        return {"do": "scroll", "by": -1 if verb == "prev" else 1}
    if focus not in order:
        return {"do": "focus", "to": order[0]}
    i = order.index(focus) + (-1 if verb == "prev" else 1)
    if not 0 <= i < len(order):
        return {"do": "scroll", "by": -1 if verb == "prev" else 1}
    return {"do": "focus", "to": order[i]}


def step_scale(respoptions: Mapping[str, Any], value: Optional[int], delta: int) -> int:
    """A scale's value after a knob turns `delta` detents (§14.4): one step a detent, held at the ends. With no
    value yet, from start (else the middle position)."""
    lo, hi, step = respoptions["min"], respoptions["max"], respoptions.get("step", 1)
    if value is None:
        value = respoptions.get("start", lo + ((hi - lo) // step // 2) * step)
    return max(lo, min(hi, value + delta * step))
