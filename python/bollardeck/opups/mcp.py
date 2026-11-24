# SPDX-License-Identifier: Apache-2.0
"""
opups-mcp: an MCP server that lets an agent ask its own person for a Go (popbollard docs/OPUPS.md §19.3).

It runs locally over stdio (JSON-RPC 2.0, one message a line) with the person's agent key from the same places as
the `opups` CLI ($OPUPS_KEY, the OS keychain, ~/.config/opups/key) and the account pinned at `opups login`. Tools:

    opups_ask     send an opup; answers at once with its id, content_hash, subject_hash and need
    opups_wait    wait (timeout_s at most 600) for it to end; answers the state, the answer, the level and the
                  receipt, checked against the pinned account and against what this server asked
    opups_get     an opup's record
    opups_cancel  withdraw an opup

A tool result never contains the key. A receipt that does not check out is reported with verified false and the
reason; an agent acts only on verified true. Add it to an MCP client as the command `opups-mcp` (or
`python -m bollardeck.opups.mcp`). Standard library only.
"""

import json
import sys
from typing import Any, Callable, Dict, Optional

from .. import _version
from . import ASSURANCE, FINAL_STATES, KINDS, problems, subject_hash
from . import client as _client
from . import service as _service

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_WAIT_S = 600

_FACT = {"type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
         "required": ["label", "value"]}
TOOLS = [
    {"name": "opups_ask",
     "description": "Ask your person (the one who linked this agent) a question on their own devices: a decision "
                    "(approve, choice, scale) or a notice (ack, none). The subject is shown to them under 'What "
                    "exactly' and the receipt attests its hash, so put there exactly what you will do. Nothing is "
                    "shortened: a member over its limit is an error. Returns at once; then call opups_wait.",
     "inputSchema": {"type": "object", "required": ["title"], "properties": {
         "title": {"type": "string", "description": "1-60 characters, one line, no links"},
         "body": {"type": "string", "description": "up to 280 characters, at most 2 newlines"},
         "details": {"type": "string", "description": "long plain text, up to 16,000 characters"},
         "facts": {"type": "array", "items": _FACT, "description": "up to 12 label/value rows"},
         "subject": {"type": "object", "description": "what exactly is being decided, as JSON"},
         "kind": {"type": "string", "enum": list(KINDS), "description": "default approve"},
         "go_label": {"type": "string"}, "hold_label": {"type": "string"},
         "options": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"},
                                                                                 "label": {"type": "string"}}}},
         "multi": {"type": "boolean"},
         "scale": {"type": "object", "properties": {"min": {"type": "integer"}, "max": {"type": "integer"},
                                                    "step": {"type": "integer"}, "labels": {"type": "object"}}},
         "min_assurance": {"type": "string", "enum": list(ASSURANCE)},
         "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
         "ttl_s": {"type": "integer"}, "dedupe_key": {"type": "string"}, "locale": {"type": "string"}}}},
    {"name": "opups_wait",
     "description": "Wait for an opup to end (at most 600 s a call; call again to wait longer). Returns state "
                    "(answered, dismissed, declined, expired, cancelled, or still queued/shown), the answer, the "
                    "assurance level reached, the receipt, and verified: act only when verified is true.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {
         "id": {"type": "string"}, "timeout_s": {"type": "integer", "minimum": 1, "maximum": MAX_WAIT_S}}}},
    {"name": "opups_get", "description": "An opup's record as popboll.com keeps it.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}},
    {"name": "opups_cancel", "description": "Withdraw an opup that is still open; it leaves the person's screen.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}},
]


class Server:
    """The tools, over a client made when first needed (so `initialize` works with no key)."""

    def __init__(self, make_client: Callable[[], Any] = _client.Client,
                 load_link: Callable[[], Optional[Dict[str, Any]]] = _client.load_link, keys: Any = None) -> None:
        self._make, self._load_link, self._keys = make_client, load_link, keys
        self._client = None
        self.asked: Dict[str, Dict[str, Any]] = {}       # id -> what this server sent: content_hash, subject, min

    def client(self):
        if self._client is None:
            self._client = self._make()
        return self._client

    def ask(self, a: Dict[str, Any]) -> Dict[str, Any]:
        kind = a.get("kind", "approve")
        body: Dict[str, Any] = {"v": 1, "type": "request" if kind in ("approve", "choice", "scale") else "notice",
                                "notice": {"title": a.get("title")}}
        if a.get("body"):
            body["notice"]["body"] = a["body"]
        for k in ("details", "facts", "subject", "urgency", "ttl_s", "dedupe_key", "locale"):
            if a.get(k) not in (None, "", []):
                body[k] = a[k]
        r: Dict[str, Any] = {"kind": kind}
        if kind == "approve":
            r.update({k: a[k] for k in ("go_label", "hold_label") if a.get(k)})
        elif kind == "choice":
            r["options"] = a.get("options") or []
            if a.get("multi"):
                r["multi"] = True
        elif kind == "scale":
            r.update(a.get("scale") or {})
        body["respoptions"] = r
        if body["type"] == "request" and a.get("min_assurance"):
            body["min_assurance"] = a["min_assurance"]
        found = problems(body, "send", sender_kind="agent")
        if found:
            raise _client.UsageError("; ".join(found))
        rec = self.client().send(body)
        self.asked[rec["id"]] = {"content_hash": rec["content_hash"], "subject": body.get("subject"),
                                 "min": body.get("min_assurance", "tap"), "kind": kind}
        return {"id": rec["id"], "content_hash": rec["content_hash"], "subject_hash": rec.get("subject_hash"),
                "need": rec.get("need"), "state": rec.get("state")}

    def wait(self, a: Dict[str, Any]) -> Dict[str, Any]:
        raw = a.get("timeout_s", MAX_WAIT_S)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError("timeout_s is a whole number of seconds, 1 to %d" % MAX_WAIT_S)
        t = max(1, min(MAX_WAIT_S, raw))
        rec = self.client().wait(a["id"], t)
        out: Dict[str, Any] = {"id": rec["id"], "state": rec.get("state"), "final": rec.get("state") in FINAL_STATES}
        for k in ("reason", "answer", "assurance"):
            if k in rec:
                out[k] = rec[k]
        if rec.get("state") != "answered":
            return out
        receipts = rec.get("receipts") or []
        out["receipt"] = receipts[-1] if receipts else None
        asked = self.asked.get(rec["id"])
        if asked is None:
            out["verified"] = False
            out["verify_error"] = "this server did not send %s, so it can't check the receipt against what was asked" % rec["id"]
            return out
        if asked.get("reported"):
            out["again"] = True                     # the same decision as before: act on it once
        link = self._load_link()
        answer = rec.get("answer") or {}
        try:
            if not receipts:
                raise _service.ReceiptError("malformed", "no receipt came back")
            if not link:
                raise _service.ReceiptError("subject", "this agent is not linked (run `opups login`): no pinned account")
            held = answer.get("kind") == "approve" and (answer.get("value") or {}).get("approved") is not True
            subject = asked["subject"]
            _service.verify_receipt(receipts[-1], sender_id=link["key_id"], sub=link["sub"], opup_id=rec["id"],
                                    content_hash=asked["content_hash"],
                                    subject_hash=subject_hash(subject) if subject is not None else None,
                                    answer=answer, min_assurance="tap" if held else asked.get("min", "tap"),
                                    keys=self._keys if self._keys is not None else self.client().keys())
            out["verified"] = True
            asked["reported"] = True
            if answer.get("kind") == "approve":
                out["approved"] = not held
        except _service.ReceiptError as e:
            out["verified"], out["verify_error"] = False, str(e)
        return out

    def call(self, name: str, a: Dict[str, Any]) -> Dict[str, Any]:
        if name == "opups_ask":
            return self.ask(a)
        if name == "opups_wait":
            return self.wait(a)
        if name == "opups_get":
            return self.client().get(a["id"])
        if name == "opups_cancel":
            rec = self.client().cancel(a["id"])
            return {"id": rec["id"], "state": rec.get("state")}
        raise KeyError(name)

    def handle(self, msg: Any) -> Optional[Dict[str, Any]]:
        """The answer to one JSON-RPC message; None for a notification."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a JSON-RPC 2.0 request"}}
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        if "id" not in msg:
            return None
        if not isinstance(params, dict):
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "params is an object"}}
        if method == "initialize":
            asked = params.get("protocolVersion")
            version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            result: Any = {"protocolVersion": version, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "opups-mcp", "version": _version.__version__}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in TOOLS} or not isinstance(args, dict):
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "no tool %r with those arguments" % (name,)}}
            try:
                data = self.call(name, args)
                result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                          "structuredContent": data, "isError": False}
            except (_client.UsageError, _client.ApiError, _service.ReceiptError, KeyError, ValueError, TypeError, OSError) as e:
                result = {"content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}], "isError": True}
            except Exception as e:  # noqa: BLE001 - one bad call never ends the server
                result = {"content": [{"type": "text", "text": "internal error (%s)" % type(e).__name__}], "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no method %r" % method}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None, server: Optional[Server] = None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    server = server or Server()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply: Optional[Dict[str, Any]] = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                reply = server.handle(msg)
            except Exception as e:  # noqa: BLE001 - the server keeps serving
                reply = {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                         "error": {"code": -32603, "message": "internal error (%s)" % type(e).__name__}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main() -> int:
    return serve()


if __name__ == "__main__":
    sys.exit(main())
