# SPDX-License-Identifier: Apache-2.0
"""
opups: ask your own person for a decision from a script, and get a signed receipt back (popbollard docs/OPUPS.md §19.2).

    opups login [--name "deploy bot"]                 link this agent to your account (you type a code at popboll.com)
    opups ask "Merge PR 1112 to main?" --approve --go Merge --hold Hold --fact repo=0gsd/popbollard \\
              --subject @subject.json --assurance passkey --wait 30m
    opups get <opup id> · opups wait <opup id> --for 10m · opups cancel <opup id>
    opups verify <receipt> --subject @subject.json --opup <opup id> --content-hash <hash>

`ask --wait` and `wait` exit 0 with the verified receipt on stdout when the person approved (or answered, for other
kinds) at or above --assurance; 1 on Hold; 2 when it was dismissed, declined or cancelled; 3 when it expired or the
wait ran out; 4 on a usage or network error (a member over its limit is a usage error naming it: opups never
shortens anything). The receipt is always checked against the account pinned at `opups login` before exit 0.

The key comes from $OPUPS_KEY, the OS keychain or ~/.config/opups/key, and is never printed.
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import ASSURANCE, FINAL_STATES, subject_hash
from . import client as _client
from . import service as _service

EXIT_OK, EXIT_HOLD, EXIT_ENDED, EXIT_EXPIRED, EXIT_USAGE = 0, 1, 2, 3, 4


class Usage(Exception):
    pass


def duration(text: str) -> int:
    """Seconds in "90", "90s", "10m", "2h" or "1d"."""
    m = re.fullmatch(r"\s*([0-9]+)\s*([smhd]?)\s*", str(text))
    if not m:
        raise Usage("a duration is a number with s, m, h or d: %r" % text)
    return int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def _json_arg(text: str, what: str) -> Any:
    from . import loads
    raw = Path(text[1:]).read_text(encoding="utf-8") if text.startswith("@") else text
    try:
        return loads(raw)
    except ValueError as e:
        raise Usage("%s: %s" % (what, e)) from None


def _text_arg(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    if text == "@-":
        return sys.stdin.read()
    return Path(text[1:]).read_text(encoding="utf-8") if text.startswith("@") else text


def build(a: argparse.Namespace) -> Dict[str, Any]:
    """The send body for `opups ask`'s arguments."""
    kinds = [k for k in ("approve", "choice", "scale", "ack", "none") if getattr(a, k)]
    if len(kinds) > 1:
        raise Usage("one of --approve, --choice, --scale, --ack, --none")
    kind = kinds[0] if kinds else "ack"
    body: Dict[str, Any] = {"v": 1, "type": "request" if kind in ("approve", "choice", "scale") else "notice",
                            "notice": {"title": a.title}}
    if a.body:
        body["notice"]["body"] = _text_arg(a.body)
    details = _text_arg(a.details)
    if details:
        body["details"] = details
    if a.fact:
        facts = []
        for f in a.fact:
            label, eq, value = f.partition("=")
            if not eq:
                raise Usage("--fact is label=value: %r" % f)
            facts.append({"label": label, "value": value})
        body["facts"] = facts
    if a.subject:
        body["subject"] = _json_arg(a.subject, "--subject")
    if kind == "approve":
        r: Dict[str, Any] = {"kind": "approve"}
        if a.go:
            r["go_label"] = a.go
        if a.hold:
            r["hold_label"] = a.hold
    elif kind == "choice":
        opts = []
        for o in a.choice:
            oid, eq, label = o.partition("=")
            opts.append({"id": oid, "label": label if eq else oid})
        r = {"kind": "choice", "options": opts}
        if a.multi:
            r["multi"] = True
    elif kind == "scale":
        lo, hi = a.scale
        r = {"kind": "scale", "min": lo, "max": hi, "step": a.step, "labels": {"min": a.min_label or str(lo), "max": a.max_label or str(hi)}}
    elif kind == "none":
        r = {"kind": "none"}
    else:
        r = {"kind": "ack"}
        if a.ok:
            r["label"] = a.ok
    body["respoptions"] = r
    if body["type"] == "request" and a.assurance:
        body["min_assurance"] = a.assurance
    for k in ("urgency", "dedupe_key", "locale", "clickthru_url"):
        v = getattr(a, k, None)
        if v:
            body[k] = v
    if a.ttl:
        body["ttl_s"] = duration(a.ttl)
    return body


def _needed(rec: Dict[str, Any]) -> Any:
    """The answer the agent acts on: approved true for approve, else whatever the person answered."""
    r = rec.get("respoptions") or {}
    if r.get("kind") == "approve":
        return {"approved": True}
    return (rec.get("answer") or {}).get("value")


def finish(rec: Dict[str, Any], *, link: Dict[str, Any], min_assurance: str, subject: Any, content_hash: str,
           keys: Any = None, out=None, err=None) -> int:
    """The exit code for a record after a wait, printing the verified receipt for exit 0."""
    out, err = out or sys.stdout, err or sys.stderr
    state = rec.get("state")
    if state == "answered":
        answer = rec.get("answer") or {}
        if answer.get("kind") == "approve" and answer.get("value", {}).get("approved") is not True:
            print("held: the person pressed Hold", file=err)
            return EXIT_HOLD
        receipts = rec.get("receipts") or []
        if not receipts:
            print("answered, but no receipt came back: not acting on it", file=err)
            return EXIT_USAGE
        try:
            _service.verify_receipt(receipts[-1], sender_id=link["key_id"], sub=link["sub"], opup_id=rec["id"],
                                    content_hash=content_hash, subject_hash=subject_hash(subject) if subject is not None else None,
                                    answer=_needed(rec), min_assurance=min_assurance, keys=keys)
        except _service.ReceiptError as e:
            print("the receipt does not check out (%s): not acting on it" % e, file=err)
            return EXIT_USAGE
        print(receipts[-1], file=out)
        return EXIT_OK
    if state in ("dismissed", "declined", "cancelled"):
        print("%s%s" % (state, (" (%s)" % rec["reason"]) if rec.get("reason") else ""), file=err)
        return EXIT_ENDED
    print("%s: no answer" % ("expired" if state == "expired" else "the wait ran out (%s)" % state), file=err)
    return EXIT_EXPIRED


def _link() -> Dict[str, Any]:
    link = _client.load_link()
    if not link:
        raise Usage("this agent is not linked: run `opups login`")
    return link


def cmd_login(a: argparse.Namespace) -> int:
    if not sys.stdin.isatty():
        raise Usage("opups login asks you to confirm the account: run it in a terminal")
    base = _client.check_base(a.base or os.environ.get(_client.ENV_BASE) or _client.BASE)
    start = _client.start_link(a.name, base)
    print("Open %s and type %s" % (start["verification_uri"], start["user_code"]))
    print("(only type a code your own agent showed you; it expires in %d minutes)" % (start.get("expires_in", 600) // 60))
    interval, deadline = int(start.get("interval", 5)), time.monotonic() + int(start.get("expires_in", 600))
    token = None
    while time.monotonic() < deadline:
        time.sleep(interval)
        try:
            token = _client.poll_link(start["device_code"], base)
            break
        except _client.LinkPending as p:
            if p.code == "slow_down":
                interval += 5
    if token is None:
        raise Usage("the code expired before it was typed")
    c = _client.Client(key=token["access_token"], base=base)
    g = c.grant()
    who = g.get("recipient_name") or "(no name given)"
    answer = input("Link this agent to %s? [y/N] " % who).strip().lower()
    if answer not in ("y", "yes"):
        print("Not linked. Revoke the key at popboll.com/opups (Agents) if you did not mean to make it.")
        return EXIT_ENDED
    path = _client.save_link(token["access_token"], token.get("key_id") or g["sender"]["id"], g["sub"], who, base)
    print("Linked to %s. The key is in %s (or set %s)." % (who, path, _client.ENV_KEY))
    return EXIT_OK


def cmd_ask(a: argparse.Namespace) -> int:
    body = build(a)
    c = _client.Client(base=a.base)
    link = _link() if a.wait else None
    if a.wait is not None:
        duration(a.wait)                            # an empty or bad --wait is a usage error, never "no wait"
    rec = c.send(body, sender_kind="agent")
    print(json.dumps({"id": rec["id"], "content_hash": rec["content_hash"], "need": rec.get("need")}), file=sys.stderr)
    if a.wait is None:
        print(rec["id"])
        return EXIT_OK
    sent_hash = rec["content_hash"]                 # what the send returned: the receipt must attest this
    rec = c.wait(rec["id"], duration(a.wait))
    return finish(rec, link=link, min_assurance=a.assurance or "tap", subject=body.get("subject"),
                  content_hash=sent_hash, keys=c.keys())


def cmd_wait(a: argparse.Namespace) -> int:
    c = _client.Client(base=a.base)
    link = _link()
    rec = c.wait(a.id, duration(a.for_))
    if not (a.subject and a.content_hash):
        print("opups: checking the receipt against the server's own record: pass --subject and --content-hash to bind "
              "it to what you sent", file=sys.stderr)
    subject = _json_arg(a.subject, "--subject") if a.subject else rec.get("subject")
    return finish(rec, link=link, min_assurance=a.assurance or "tap", subject=subject,
                  content_hash=a.content_hash or rec["content_hash"], keys=c.keys())


def cmd_get(a: argparse.Namespace) -> int:
    print(json.dumps(_client.Client(base=a.base).get(a.id), ensure_ascii=False, indent=1))
    return EXIT_OK


def cmd_cancel(a: argparse.Namespace) -> int:
    rec = _client.Client(base=a.base).cancel(a.id)
    print(rec.get("state"))
    return EXIT_OK


def cmd_verify(a: argparse.Namespace) -> int:
    if not (a.opup and a.content_hash):
        raise Usage("verify needs --opup and --content-hash (what you sent and what its send returned): without them "
                    "the receipt would only be checked against itself")
    link = _link()
    jws = _text_arg(a.receipt).strip()
    answer = _json_arg(a.answer, "--answer") if a.answer else {"approved": True}
    subject = _json_arg(a.subject, "--subject") if a.subject else None
    try:
        got = _service.verify_receipt(jws, sender_id=link["key_id"], sub=link["sub"], opup_id=a.opup,
                                      content_hash=a.content_hash,
                                      subject_hash=subject_hash(subject) if subject is not None else None,
                                      answer=answer, item=a.item, min_assurance=a.assurance or "tap",
                                      max_age_s=None if a.any_age else duration(a.max_age),
                                      keys=_client.keys_for(a.base or link.get("base") or _client.BASE))
    except _service.ReceiptError as e:
        print("refused: %s" % e, file=sys.stderr)
        return EXIT_HOLD if e.code == "answer" else EXIT_USAGE
    print(json.dumps(got, ensure_ascii=False, indent=1))
    return EXIT_OK


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="opups", description="Ask your own person for a decision; get a signed receipt.")
    p.add_argument("--base", help="popboll.com, or a test server ($OPUPS_BASE)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("login", help="link this agent to your account")
    s.add_argument("--name", default="opups CLI", help="what this agent calls itself (1-40 characters)")
    s.set_defaults(fn=cmd_login)
    s = sub.add_parser("ask", help="send an opup (and wait for the answer)")
    s.add_argument("title")
    s.add_argument("--body", help="text, @file or @- for stdin")
    s.add_argument("--details", help="text, @file or @- for stdin")
    s.add_argument("--fact", action="append", metavar="LABEL=VALUE")
    s.add_argument("--subject", help="JSON or @file: what is being decided")
    s.add_argument("--approve", action="store_true")
    s.add_argument("--go", help="the Go button's label")
    s.add_argument("--hold", help="the Hold button's label")
    s.add_argument("--choice", nargs="+", metavar="ID=LABEL")
    s.add_argument("--multi", action="store_true")
    s.add_argument("--scale", nargs=2, type=int, metavar=("MIN", "MAX"))
    s.add_argument("--step", type=int, default=1)
    s.add_argument("--min-label")
    s.add_argument("--max-label")
    s.add_argument("--ack", action="store_true")
    s.add_argument("--ok", help="the ack button's label")
    s.add_argument("--none", action="store_true")
    s.add_argument("--assurance", choices=sorted(ASSURANCE, key=ASSURANCE.get))
    s.add_argument("--urgency", choices=("low", "normal", "high"))
    s.add_argument("--ttl", help="how long it lives (default 1h for a request, 15m for a notice)")
    s.add_argument("--dedupe-key", dest="dedupe_key")
    s.add_argument("--locale")
    s.add_argument("--clickthru", dest="clickthru_url")
    s.add_argument("--wait", help="wait this long for the answer (e.g. 30m)")
    s.set_defaults(fn=cmd_ask)
    s = sub.add_parser("get", help="an opup's record")
    s.add_argument("id")
    s.set_defaults(fn=cmd_get)
    s = sub.add_parser("wait", help="wait for an opup's answer")
    s.add_argument("id")
    s.add_argument("--for", dest="for_", default="10m")
    s.add_argument("--assurance", choices=sorted(ASSURANCE, key=ASSURANCE.get))
    s.add_argument("--subject", help="JSON or @file: check the receipt is for this subject")
    s.add_argument("--content-hash", dest="content_hash", help="the hash the send returned")
    s.set_defaults(fn=cmd_wait)
    s = sub.add_parser("cancel", help="withdraw an opup")
    s.add_argument("id")
    s.set_defaults(fn=cmd_cancel)
    s = sub.add_parser("verify", help="check a receipt")
    s.add_argument("receipt", help="the JWS, @file or @-")
    s.add_argument("--subject", help="JSON or @file")
    s.add_argument("--opup")
    s.add_argument("--content-hash", dest="content_hash")
    s.add_argument("--answer", help='the answer you need, as JSON (default {"approved": true})')
    s.add_argument("--item", type=int)
    s.add_argument("--assurance", choices=sorted(ASSURANCE, key=ASSURANCE.get))
    s.add_argument("--max-age", dest="max_age", default="1h")
    s.add_argument("--any-age", dest="any_age", action="store_true", help="an audit read of an old receipt")
    s.set_defaults(fn=cmd_verify)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    p = parser()
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    try:
        return a.fn(a)
    except (Usage, _client.UsageError) as e:
        print("opups: %s" % e, file=sys.stderr)
        return EXIT_USAGE
    except _client.ApiError as e:
        print("opups: popboll.com said %s" % e, file=sys.stderr)
        return EXIT_USAGE
    except (OSError, ValueError) as e:
        print("opups: %s" % e, file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return EXIT_USAGE
    except Exception as e:  # noqa: BLE001 - never exit 1 (Hold) or 0 by accident: anything unforeseen is a 4
        print("opups: internal error (%s); nothing is approved" % type(e).__name__, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
