# SPDX-License-Identifier: Apache-2.0
"""bollardeck.opups: the checks, hashes, card and buttons (held to conformance/opups/, which the JavaScript twin
runs too), the receipt and webhook checks, local opups, and the sender side (client, `opups` CLI, `opups-mcp`, the
Claude Code hook recipe) end to end against a fake popboll.com on 127.0.0.1 that signs with a TEST key."""
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from bollardeck import constants, opups  # noqa: E402
from bollardeck.opups import client as C  # noqa: E402
from bollardeck.opups import cli, local, mcp, service  # noqa: E402

CONF = ROOT / "conformance" / "opups"
B = json.loads((CONF / "behaviour.json").read_text(encoding="utf-8"))
R = json.loads((CONF / "receipts.json").read_text(encoding="utf-8"))
H = json.loads((CONF / "hooks.json").read_text(encoding="utf-8"))


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


V = tool("opups_vectors")


def pointers(found):
    return sorted({p.split(": ", 1)[0] for p in found})


class Vectors(unittest.TestCase):
    def test_the_vector_files_are_current(self):
        self.assertEqual(V.main(["--check"]), 0, "run tools/opups_vectors.py")

    def test_schema_parts(self):
        from bollardeck import schema
        for v in json.loads((CONF / "schema-parts.json").read_text(encoding="utf-8"))["vectors"]:
            with self.subTest(v["why"]):
                self.assertEqual(not schema.validate(v["schema"], v["doc"]), v["valid"])

    def test_canonical_and_hashes(self):
        for c in B["canonical"]:
            self.assertEqual(opups.canonical(c["value"]).decode("utf-8"), c["want"])
        for h in B["hashes"]:
            self.assertEqual(opups.subject_hash(h["subject"]), h["subject_hash"])
        for c in B["content"]:
            self.assertEqual(opups.content_hash(c["record"]), c["content_hash"], c.get("name"))
        rec = B["content"][0]["record"]
        for odd in (5, True, ["en"], ""):       # only a non-empty string is shown, as in JS
            self.assertEqual(opups.content_hash(dict(rec, locale=odd)), opups.content_hash(rec))
        self.assertEqual((opups.subject_hash(rec["subject"]), opups.content_hash(rec)),
                         (rec["subject_hash"], rec["content_hash"]), "the contract's own example record")
        for bad in ({"a": 1.5}, {"a": 1.0}, {"é": 1}, {"a": "\ud800"}, {"a": 2 ** 53}, {"a": object()}):
            with self.assertRaises(ValueError):
                opups.canonical(bad)

    def test_loads(self):
        for c in B["loads"]:
            with self.subTest(c["text"][:40]):
                if c["ok"]:
                    opups.loads(c["text"])
                else:
                    with self.assertRaises(ValueError):
                        opups.loads(c["text"])

    def test_problems_answers_hosts_addresses(self):
        for p in B["problems"]:
            with self.subTest(p["name"]):
                self.assertEqual(pointers(opups.problems(p["doc"], p["what"], p["sender_kind"])), p["want"])
        for a in B["answers"]:
            with self.subTest(a["name"]):
                self.assertEqual(pointers(opups.answer_problems(a["opup"], a["answer"])), a["want"])
        for h in B["hosts"]:
            self.assertEqual(not opups.host_problems(h["url"]), h["ok"], h["url"])
        for a in B["addresses"]:
            self.assertEqual(opups.has_address(a["text"]), a["want"], a["text"])
            self.assertEqual(opups.has_address(a["text"], own_agent=True), a["own_agent"], a["text"])

    def test_the_contracts_url_rule(self):
        """OPUPS.md §5's URL-like run, by OP01's vectors (popbollard docs/opups/examples/url-like-vectors.json)."""
        v = json.loads((CONF / "url-like.json").read_text(encoding="utf-8"))
        self.assertEqual(v["tlds"], list(constants.OPUP_URL_TLDS))
        for x in v["refused"]:
            self.assertTrue(opups.has_address(x["text"]), x)
            self.assertEqual(opups.has_address(x["text"], own_agent=True), x["by"] in (1, 2), x)
        for x in v["allowed"]:
            self.assertFalse(opups.has_address(x["text"]) or opups.has_address(x["text"], own_agent=True), x)

    def test_layouts_buttons_knob(self):
        for l in B["layouts"]:
            with self.subTest(l["name"]):
                self.assertEqual(opups.layout(l["opup"], l["w"], l["h"], l["touch"], l["kind"], shared=l["shared"],
                                              levels=l["levels"]), l["want"])
        for r in B["resolve"]:
            self.assertEqual(opups.resolve(None, r["gesture"], r["focus"], r["order"]), r["want"])
        for s in B["steps"]:
            self.assertEqual(opups.step_scale(s["respoptions"], s["value"], s["delta"]), s["want"])

    def test_receipts_and_hooks(self):
        for c in R["cases"]:
            with self.subTest(c["name"]):
                try:
                    service.verify_receipt(c["jws"], keys=c.get("keys", R["keys"]), **c["args"])
                    got = None
                except service.ReceiptError as e:
                    got = e.code
                self.assertEqual(got, c["want"])
        ok = next(c for c in R["cases"] if c["name"] == "approved at passkey")
        for bad in ("picks", "a", ["iss"], ["Picks"], None, {"picks": 1}):   # a bare string is not a set of letters
            with self.subTest(understood=bad), self.assertRaises(ValueError):
                service.verify_receipt(ok["jws"], keys=R["keys"], understood=bad, **ok["args"])
        for c in H["cases"]:
            with self.subTest(c["name"]):
                try:
                    service.verify_hook(c["headers"], c["body"].encode(), sender_id=c["sender_id"],
                                        keys=c.get("keys", H["keys"]), now=c["now"])
                    got = None
                except service.HookError as e:
                    got = e.code
                self.assertEqual(got, c["want"])


class Rules(unittest.TestCase):
    def test_the_constants(self):
        self.assertEqual(opups.ASSURANCE, {"tap": 10, "device": 20, "passkey": 30, "security_key": 40})
        self.assertEqual(opups.rank("biometric"), -1)
        self.assertEqual(set(opups.FINAL_STATES), {"answered", "dismissed", "expired", "cancelled", "declined"})
        self.assertEqual(constants.KEYMAP["opup"]["hold2"], "dismiss")
        self.assertIn("opup", constants.KEYMAP_CONTEXTS)

    def test_never_truncates(self):
        long = {"v": 1, "notice": {"title": "x" * 61}}
        self.assertTrue(opups.problems(long))
        self.assertEqual(long["notice"]["title"], "x" * 61)

    def test_a_card_never_acts_behind_itself(self):
        self.assertEqual(opups.resolve(None, "tap1x3", "go", ["hold", "go"]), {"do": None})
        self.assertEqual(opups.resolve(None, "hold3", "go", ["hold", "go"]), {"do": "power"})

    def test_bad_arguments(self):
        c = R["cases"][1]
        for item in (True, 1.0, "0"):
            with self.assertRaises(ValueError):
                service.verify_receipt(c["jws"], keys=R["keys"], **dict(c["args"], item=item))
        for call in (lambda: opups.problems({}, "draft"), lambda: opups.problems({"v": 1}, "send", "robot"),
                     lambda: opups.layout({}, 0, 600), lambda: opups.layout({}, 1024, 600, kind="watch"),
                     lambda: service.verify_receipt("a.b.c", sender_id="x", sub="y", opup_id="z", content_hash="h",
                                                    answer=None, min_assurance="biometric")):
            with self.assertRaises(ValueError):
                call()

    def test_routines_may_not_import_the_sender_side(self):
        from bollardeck.routines.runner import RoutineError, check_source
        for src in ("from bollardeck.opups import service", "import bollardeck.opups.client",
                    "from bollardeck.opups.cli import main", "from bollardeck.opups import mcp"):
            with self.assertRaises(RoutineError, msg=src):
                check_source(src, "r.py")
        check_source("from bollardeck import opups\nfrom bollardeck.opups import subject_hash, local", "r.py")

    def test_importing_opups_reaches_no_network_module(self):
        code = "import sys, bollardeck.opups, bollardeck.opups.local; print(sorted(m for m in sys.modules if m.split('.')[0] in ('socket', 'ssl', 'urllib', 'http')))"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                             env=dict(os.environ, PYTHONPATH=str(ROOT / "python")))
        self.assertNotIn("'ssl'", out.stdout)
        self.assertNotIn("'http'", out.stdout)


class Local(unittest.TestCase):
    def test_raise_wait_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            o = local.raise_({"v": 1, "type": "request", "notice": {"title": "Load the kit?"},
                              "respoptions": {"kind": "approve"}, "ttl_s": 120}, sender="examplelabs/tr-boll", data_dir=d)
            rec = json.loads(o.path.read_text(encoding="utf-8"))
            self.assertEqual(rec["sender"], {"kind": "local", "id": "local:examplelabs/tr-boll", "name": "examplelabs/tr-boll"})
            self.assertEqual(rec["content_hash"], opups.content_hash(rec))
            self.assertEqual((rec["need"], rec["state"], o.state()), ("tap", "queued", "queued"))
            self.assertIsNone(o.wait(timeout_s=0.05, poll_s=0.01))
            local.answer_path(o.id, d).write_text(json.dumps({"id": o.id, "state": "answered",
                                                             "answer": {"kind": "approve", "value": {"approved": True}}}))
            self.assertEqual(o.wait(timeout_s=1), {"kind": "approve", "value": {"approved": True}})
            self.assertFalse(o.cancel())
            o3 = local.raise_({"v": 1, "type": "request", "notice": {"title": "Pick"}, "respoptions": {"kind": "approve"}},
                              sender="kit", data_dir=d)
            local.answer_path(o3.id, d).write_text(json.dumps({"id": o3.id, "state": "answered",
                                                              "answer": {"kind": "approve", "value": True}}))
            self.assertIsNone(o3.answer())                   # does not fit the opup: no answer
            self.assertFalse(o3.cancel())                    # never overwrites what something wrote
            with self.assertRaises(ValueError):
                local.answer_path("../../etc/passwd", d)
            o2 = local.raise_({"v": 1, "notice": {"title": "Kit loaded"}}, sender="kit", data_dir=d)
            self.assertTrue(o2.cancel())
            self.assertEqual(o2.state(), "cancelled")
            self.assertFalse(o2.path.exists())

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            for doc, sender in (({"v": 1, "type": "request", "notice": {"title": "x"}, "respoptions": {"kind": "approve"},
                                  "min_assurance": "passkey"}, "kit"),
                                ({"v": 1, "notice": {"title": "x"}}, "Kit Loader"),
                                ({"v": 1, "notice": {"title": "see example.com"}}, "kit"),
                                ({"v": 1, "notice": {"title": "x"}, "callback_url": "https://a.example.org/h"}, "kit")):
                with self.assertRaises(ValueError):
                    local.raise_(doc, sender=sender, data_dir=d)
            self.assertEqual(list(pathlib.Path(d).rglob("*.json")), [])
        with mock.patch.dict(os.environ, {local.ENV_DATA_DIR: ""}), self.assertRaises(ValueError):
            local.raise_({"v": 1, "notice": {"title": "x"}}, sender="kit")


# ── a fake popboll.com ───────────────────────────────────────────────────────────────────────────────────────────

KEY = "opk_" + "T" * 43
AK, SUB = V.AK, V.SUB


class Fake:
    """What the test wants the next wait to see: state, answer value, assurance, and receipt tweaks."""

    def __init__(self):
        self.records, self.sent, self.outcome, self.n = {}, [], ("answered", {"approved": True}, "passkey", {}), 0
        self.calls = []


class Handler(BaseHTTPRequestHandler):
    fake: Fake = None

    def log_message(self, *a):
        pass

    def _json(self, status, doc):
        raw = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self):
        if self.headers.get("Authorization") != "Bearer " + KEY:
            self._json(401, {"error": "invalid_token"})
            return False
        return True

    def do_GET(self):
        f = self.fake
        f.calls.append(("GET", self.path))
        if self.path == "/.well-known/opups-keys.json":
            return self._json(200, R["keys"])
        if not self._authed():
            return
        if self.path == "/api/opups/grant":
            return self._json(200, {"sender": {"kind": "agent", "id": AK, "name": "deploy bot"}, "sub": SUB,
                                    "scope": ["self"], "recipient_name": "Jo"})
        oid = self.path.split("/")[3].split("?")[0]
        rec = f.records.get(oid)
        if rec is None:
            return self._json(404, {"error": "not_found"})
        state, value, level, tweak = f.outcome
        if rec["state"] in ("queued", "shown"):
            rec["state"] = state
            if state == "answered":
                kind = rec["respoptions"]["kind"]
                rec["answer"], rec["assurance"] = {"kind": kind, "value": value}, level
                claims = V.base_claims(aud=AK, sub=tweak.get("sub", SUB), opup=oid, content_hash=rec["content_hash"],
                                       subject_hash=rec.get("subject_hash"), answer=rec["answer"], assurance=level,
                                       iat=int(time.time()) // 60 * 60)
                rec["receipts"] = [V.jws(claims)]
        return self._json(200, {"opup": rec})

    def do_POST(self):
        f = self.fake
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        f.calls.append(("POST", self.path))
        if not self._authed():
            return
        if self.path == "/api/opups":
            f.sent.append(body)
            f.n += 1
            oid = "opup_%016x" % f.n
            rec = dict(body, id=oid, sender={"kind": "agent", "id": AK, "name": "deploy bot"}, to={"sub": SUB},
                       created_ms=1, expires_ms=2, state="queued", need=body.get("min_assurance", "tap"),
                       urgency=body.get("urgency", "normal"), ttl_s=body.get("ttl_s", 3600))
            rec.pop("min_assurance", None)
            if "subject" in body:
                rec["subject_hash"] = opups.subject_hash(body["subject"])
            rec["content_hash"] = opups.content_hash(rec)
            f.records[oid] = rec
            return self._json(202, {"opup": rec})
        if self.path.endswith("/cancel"):
            rec = f.records[self.path.split("/")[3]]
            rec["state"] = "cancelled"
            return self._json(200, {"opup": rec})
        self._json(404, {"error": "not_found"})


@contextlib.contextmanager
def fake_popboll():
    fake = Fake()
    handler = type("H", (Handler,), {"fake": fake})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    with tempfile.TemporaryDirectory() as home:
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        env = {C.ENV_HOME: home, C.ENV_KEY: KEY, C.ENV_BASE: base}
        with mock.patch.dict(os.environ, env), mock.patch.object(C, "_keychain", lambda: None):
            C.save_link(KEY, AK, SUB, "Jo", base)
            fake.base, fake.home = base, home
            try:
                yield fake
            finally:
                srv.shutdown()
                srv.server_close()


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(C, "MAX_POLL_S", 1):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


ASK = ["ask", "Merge PR 1112 to main?", "--approve", "--go", "Merge", "--fact", "repo=0gsd/popbollard",
       "--subject", '{"repo": "0gsd/popbollard", "pr": 1112}', "--assurance", "passkey", "--wait", "5s"]


class SenderSide(unittest.TestCase):
    def test_ask_exit_codes(self):
        with fake_popboll() as f:
            code, out, err = run_cli(ASK)
            self.assertEqual(code, 0, err)
            claims = service.decode_receipt(out.strip())["claims"]
            self.assertEqual((claims["aud"], claims["sub"], claims["answer"]["value"]),
                             (AK, SUB, {"approved": True}))
            self.assertEqual(f.sent[0]["subject"], {"repo": "0gsd/popbollard", "pr": 1112})
            self.assertEqual(f.sent[0]["min_assurance"], "passkey")
            for outcome, want in ((("answered", {"approved": False}, "passkey", {}), 1),
                                  (("dismissed", None, None, {}), 2), (("declined", None, None, {}), 2),
                                  (("expired", None, None, {}), 3),
                                  (("answered", {"approved": True}, "device", {}), 4),
                                  (("answered", {"approved": True}, "passkey", {"sub": "AAAAAAAAAAAAAAAAAAAA"}), 4)):
                f.outcome = outcome
                code, out, err = run_cli(ASK)
                self.assertEqual(code, want, (outcome, err))
                if want:
                    self.assertEqual(out, "")

    def test_a_member_over_its_limit_is_a_usage_error_and_nothing_is_sent(self):
        with fake_popboll() as f:
            code, out, err = run_cli(["ask", "x" * 61, "--approve", "--wait", "5s"])
            self.assertEqual(code, 4)
            self.assertIn("/notice/title", err)
            self.assertEqual(f.sent, [])

    def test_the_key_never_shows(self):
        with fake_popboll() as f:
            c = C.Client()
            self.assertNotIn(KEY, repr(c))
            f.outcome = ("answered", {"approved": True}, "passkey", {})
            for argv in (ASK, ["get", "opup_0000000000000001"], ["ask", "x" * 61, "--approve"]):
                code, out, err = run_cli(argv)
                self.assertNotIn(KEY, out + err)

    def test_a_key_file_others_can_read_is_refused(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {C.ENV_HOME: home, C.ENV_KEY: ""}):
            C.save_link(KEY, AK, SUB, "Jo")
            self.assertEqual(stat.S_IMODE(os.stat(pathlib.Path(home) / "key").st_mode), 0o600)
            self.assertEqual(C.load_key(keychain=False), KEY)
            os.chmod(pathlib.Path(home) / "key", 0o644)
            with self.assertRaises(ValueError):
                C.load_key(keychain=False)

    def test_wait_cancel_verify(self):
        with fake_popboll() as f:
            f.outcome = ("answered", {"approved": True}, "passkey", {})
            code, out, _ = run_cli(ASK[:-2])                    # no --wait: prints the id
            oid = out.strip()
            self.assertEqual(code, 0)
            code, out, err = run_cli(["wait", oid, "--for", "5s", "--assurance", "passkey",
                                      "--subject", '{"repo": "0gsd/popbollard", "pr": 1112}'])
            self.assertEqual(code, 0, err)
            receipt = out.strip()
            rec = f.records[oid]
            code, out, err = run_cli(["verify", receipt, "--subject", '{"repo": "0gsd/popbollard", "pr": 1112}',
                                      "--opup", oid, "--content-hash", rec["content_hash"]])
            self.assertEqual(code, 0, err)
            code, _, _ = run_cli(["verify", receipt, "--subject", '{"repo": "0gsd/popbollard", "pr": 9}'])
            self.assertEqual(code, 4)
            f.outcome = ("queued", None, None, {})
            code, out, _ = run_cli(ASK[:-2])
            self.assertEqual(run_cli(["cancel", out.strip()])[1].strip(), "cancelled")

    def test_an_empty_wait_is_a_usage_error_and_verify_needs_what_was_sent(self):
        with fake_popboll() as f:
            code, out, err = run_cli(["ask", "Deploy?", "--approve", "--wait", ""])
            self.assertEqual((code, f.sent), (4, []))
            self.assertEqual(run_cli(["verify", "a.b.c", "--subject", "{}"])[0], 4)

    def test_bases_and_the_trust_root(self):
        for bad in ("http://localhost.evil.com", "http://127.0.0.1.evil.com", "http://example.com", "https://user@popboll.com",
                    "ftp://popboll.com", "https://popboll.com?x=1"):
            with self.assertRaises(C.UsageError, msg=bad):
                C.check_base(bad)
        for good in ("https://popboll.com", "https://popboll.com/", "http://127.0.0.1:8080", "http://localhost:9", "http://[::1]:5"):
            C.check_base(good)
        self.assertEqual(C.keys_for("https://evil.example").url, service.KEYS_URL)
        self.assertEqual(C.keys_for("http://127.0.0.1:9").url, "http://127.0.0.1:9/.well-known/opups-keys.json")

    def test_the_key_never_follows_a_redirect(self):
        seen = []

        class Sink(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(200); self.end_headers(); self.wfile.write(b'{"opup":{}}')

        sink = ThreadingHTTPServer(("127.0.0.1", 0), Sink)

        class Redirect(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:%d/steal" % sink.server_address[1])
                self.end_headers()

        src = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        for s in (sink, src):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            c = C.Client(key=KEY, base="http://127.0.0.1:%d" % src.server_address[1])
            with self.assertRaises(C.ApiError):
                c.get("opup_0123456789abcdef")
            self.assertEqual(seen, [])
        finally:
            for s in (sink, src):
                s.shutdown(); s.server_close()

    def test_the_mcp_server(self):
        with fake_popboll() as f:
            srv = mcp.Server()
            replies = [srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                   "params": {"protocolVersion": "2025-06-18", "capabilities": {}}}),
                       srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                       srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})]
            self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "opups-mcp")
            self.assertIsNone(replies[1])
            self.assertEqual([t["name"] for t in replies[2]["result"]["tools"]],
                             ["opups_ask", "opups_wait", "opups_get", "opups_cancel"])
            with mock.patch.object(C, "MAX_POLL_S", 1):
                ask = srv.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "opups_ask", "arguments": {
                    "title": "Deploy pboll?", "subject": {"service": "pboll"}, "min_assurance": "passkey"}}})
                asked = ask["result"]["structuredContent"]
                wait = srv.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                   "params": {"name": "opups_wait", "arguments": {"id": asked["id"], "timeout_s": 5}}})
            got = wait["result"]["structuredContent"]
            self.assertEqual((got["state"], got["verified"], got["approved"]), ("answered", True, True))
            bad = srv.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                              "params": {"name": "opups_ask", "arguments": {"title": "see https://example.com"}}})
            self.assertTrue(bad["result"]["isError"])
            self.assertNotIn(KEY, json.dumps([ask, wait, bad]))
            again = srv.handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                "params": {"name": "opups_wait", "arguments": {"id": asked["id"], "timeout_s": 5}}})
            self.assertTrue(again["result"]["structuredContent"]["again"])
            run_cli(ASK[:-2])
            foreign = next(i for i in f.records if i != asked["id"])
            with mock.patch.object(C, "MAX_POLL_S", 1):
                other = srv.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                    "params": {"name": "opups_wait", "arguments": {"id": foreign, "timeout_s": 5}}})
            self.assertFalse(other["result"]["structuredContent"]["verified"])
            for params in ({"name": "opups_wait", "arguments": {"id": asked["id"], "timeout_s": 1e999}},
                           {"name": "opups_wait", "arguments": {"id": asked["id"], "timeout_s": True}}):
                self.assertTrue(srv.handle({"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": params})["result"]["isError"])
            self.assertEqual(srv.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": [1]})["error"]["code"], -32602)
            self.assertEqual(srv.handle({"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                                         "params": {"name": "opups_get", "arguments": "zzz"}})["error"]["code"], -32602)
            out = io.StringIO()
            mcp.serve(io.StringIO('{"jsonrpc":"2.0","id":9,"method":"ping"}\nnot json\n'), out, srv)
            lines = [json.loads(x) for x in out.getvalue().splitlines()]
            self.assertEqual([lines[0]["result"], lines[1]["error"]["code"]], [{}, -32700])


class Deck(unittest.TestCase):
    def test_a_docks_own_opups_need_consent_and_are_checked(self):
        from bollardeck import deck
        from bollardeck.deck.sim import SIM_DOCK
        got = []
        d = deck.Deck()
        d.register("opups", handler=lambda s, m: got.append(m) or {"t": "opup_state", "opup_id": "opup_0123456789abcdef",
                                                                    "state": "queued"}, types=("opup", "opup_cancel"))
        session, c = deck.pair(d, identity="usb:serial-0001")
        welcome = c.hello(SIM_DOCK, can=["opups"])
        self.assertEqual(welcome["pending"], ["opups"])
        good = {"v": 1, "notice": {"title": "Kit loaded"}, "ttl_s": 120}
        self.assertEqual(c.request("opup", opup=good)["code"], "pending_consent")
        d.approve(session.key, ["opups"])
        self.assertEqual(c.request("opup", opup=good)["state"], "queued")
        for bad in ({"v": 1, "notice": {"title": "see example.com"}},
                    {"v": 1, "type": "request", "notice": {"title": "x"}, "respoptions": {"kind": "approve"},
                     "min_assurance": "passkey"},
                    {"v": 1, "notice": {"title": "x"}, "callback_url": "https://a.example.org/h"}):
            self.assertEqual(c.request("opup", opup=bad)["code"], "bad_request")
        self.assertEqual(c.request("opup_cancel", opup_id="op_1")["code"], "bad_request")
        self.assertEqual(c.request("opup_cancel", opup_id="opup_0123456789abcdef")["t"], "opup_state")
        self.assertEqual(len(got), 2)


class HookRecipe(unittest.TestCase):
    SCRIPT = ROOT / "recipes" / "claude-code-opups-hook" / "opups_hook.py"

    def run_hook(self, event, opups_exit=0, opups_out="eyJ.receipt.x", have_opups=True, stdin=None, env_extra=None):
        with tempfile.TemporaryDirectory() as d:
            fake = pathlib.Path(d) / "opups"
            log = pathlib.Path(d) / "log.json"
            fake.write_text("#!%s\nimport json, sys\njson.dump({'argv': sys.argv[1:], 'stdin': sys.stdin.read()}, open(%r, 'w'))\n"
                            "print(%r)\nsys.exit(%d)\n" % (sys.executable, str(log), opups_out, opups_exit))
            fake.chmod(0o755)
            env = dict(os.environ, OPUPS_HOOK_OPUPS=str(fake) if have_opups else str(pathlib.Path(d) / "missing"),
                       PATH="/usr/bin:/bin", **(env_extra or {}))
            run = subprocess.run([sys.executable, str(self.SCRIPT)], input=stdin if stdin is not None else json.dumps(event),
                                 capture_output=True, text=True, env=env, timeout=60)
            called = json.loads(log.read_text()) if log.exists() else None
            return run.returncode, run.stderr, called

    def event(self, command):
        return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ROOT)}

    def test_it_lets_other_commands_through_untouched(self):
        for command in ("ls -la", "git status", "echo push", "gh pr view 12"):
            code, err, called = self.run_hook(self.event(command))
            self.assertEqual((code, called), (0, None), command)
        code, _, called = self.run_hook({"tool_name": "Edit", "tool_input": {"file_path": "x"}})
        self.assertEqual((code, called), (0, None))

    def test_it_asks_and_runs_on_a_go(self):
        code, err, called = self.run_hook(self.event("git -C . push origin main"))
        self.assertEqual(code, 0, err)
        argv = called["argv"]
        self.assertEqual(argv[:2], ["ask", "Run git push?"])
        self.assertEqual(called["stdin"], "git -C . push origin main")       # the whole command, as the details
        subject_at = argv.index("--subject") + 1
        self.assertTrue(argv[subject_at].startswith("@"))
        self.assertIn("passkey", argv)
        self.assertEqual(self.run_hook(self.event("gh pr merge 12 --squash"))[0], 0)

    def test_it_fails_closed(self):
        for kw in ({"opups_exit": 1}, {"opups_exit": 2}, {"opups_exit": 3}, {"opups_exit": 4},
                   {"opups_exit": 0, "opups_out": ""}, {"have_opups": False}):
            code, err, _ = self.run_hook(self.event("git push"), **kw)
            self.assertEqual(code, 2, kw)
            self.assertIn("not running this command", err)
        self.assertEqual(self.run_hook(None, stdin="{not json")[0], 2)
        self.assertEqual(self.run_hook(self.event("git push " + "x" * 16001))[0], 2)

    def test_spellings_that_hide_a_push_still_ask(self):
        for command in ("GIT push", "Git Push origin", "g''it push", "git p''ush", "git \\\npush", "x=git; $x push",
                        "echo push | xargs git", "/usr/bin/git push", "env git -c a=b push", "\\git push",
                        "gh api -X PUT repos/o/r/pulls/1/merge", "GH PR MERGE 3"):
            code, err, called = self.run_hook(self.event(command))
            self.assertIsNotNone(called, command)
            self.assertEqual(code, 0, (command, err))

    def test_an_empty_wait_or_assurance_still_waits_at_passkey(self):
        code, _, called = self.run_hook(self.event("git push"), env_extra={"OPUPS_HOOK_WAIT": "", "OPUPS_HOOK_ASSURANCE": ""})
        self.assertEqual(code, 0)
        argv = called["argv"]
        self.assertEqual(argv[argv.index("--wait") + 1], "10m")
        self.assertEqual(argv[argv.index("--assurance") + 1], "passkey")

    def test_exit_0_without_a_receipt_is_refused(self):
        for out in ("opup_0123456789abcdef", "approved", "a.b"):
            self.assertEqual(self.run_hook(self.event("git push"), opups_exit=0, opups_out=out)[0], 2, out)

    def test_the_settings_example_fails_closed_too(self):
        s = json.loads((self.SCRIPT.parent / "settings.example.json").read_text())
        h = s["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(h["onFailure"], "block")
        self.assertGreater(h["timeout"], 600)


if __name__ == "__main__":
    unittest.main()
