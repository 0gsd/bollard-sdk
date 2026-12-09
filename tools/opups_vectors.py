#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
opups_vectors.py: write conformance/opups/receipts.json and conformance/opups/hooks.json, the cases
bollardeck.opups.service (Python) and bollardeck.opups (JavaScript) must answer the same way.

    tools/opups_vectors.py            write them
    tools/opups_vectors.py --check    write nothing; exit 1 when they are stale

Signatures are real Ed25519 by TEST keys whose seeds are printed in the files (sha256 of "opups-test-key/<role>"),
signed with the verifier's own curve arithmetic (tools/popsnip_vectors.py's signer). The contract's own example
receipt (popbollard docs/opups/examples/, kid opr-20000101) is carried as it is, with its public key. Never trust
any of these keys. Standard library only.
"""
import base64
import hashlib
import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))
OUT_RECEIPTS = ROOT / "conformance" / "opups" / "receipts.json"
OUT_HOOKS = ROOT / "conformance" / "opups" / "hooks.json"
OUT_BEHAVIOUR = ROOT / "conformance" / "opups" / "behaviour.json"

_spec = importlib.util.spec_from_file_location("popsnip_vectors", ROOT / "tools" / "popsnip_vectors.py")
_pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pv)
SIGN = _pv.sign_release

from bollardeck import opups  # noqa: E402

# The contract's example (popbollard docs/opups/examples/record-answered-approve.json and keys.json at 2ab5c7b73).
EXAMPLE_KEY = {"kty": "OKP", "crv": "Ed25519", "x": "FMqgn23sHwgiYHwZKx-vedynZmY2uKq5aL_uDXgo89o", "kid": "opr-20000101",
               "alg": "Ed25519", "use": "sig", "opups_use": "receipt"}


def seed(role: str) -> bytes:
    return hashlib.sha256(("opups-test-key/" + role).encode("ascii")).digest()


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def jwk(role: str, kid: str, use: str) -> dict:
    return {"kty": "OKP", "crv": "Ed25519", "x": b64u(SIGN.public_key(seed(role))), "kid": kid, "alg": "Ed25519",
            "use": "sig", "opups_use": use}


def jws(claims: dict, role: str = "receipt", header: dict = None) -> str:
    header = header or {"alg": "Ed25519", "kid": "opr-20000102", "typ": "opups-decision+jwt"}
    h = b64u(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
    c = b64u(json.dumps(claims, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode())
    return h + "." + c + "." + b64u(SIGN.sign(seed(role), (h + "." + c).encode("ascii")))


def example_jws() -> str:
    """The contract's own receipt, from the SDK's copy of its example record (conformance/opup/valid/)."""
    rec = json.loads((ROOT / "conformance" / "opup" / "valid" / "answered-approve.json").read_text(encoding="utf-8"))
    return rec["receipts"][0]


SUB = "K3QFZ7WBNM2XDYP4RA6T"
AK = "ak_0123456789abcdef"
OPUP = "opup_1a2b3c4d5e6f7081"
SUBJECT = {"action": "deploy", "service": "pboll", "region": "us-central1", "image": "sha256:" + "ab" * 32}
CH = "c" * 64
IAT = 1795200000
NOW = IAT + 120


def base_claims(**kw) -> dict:
    c = {"iss": "https://popboll.com", "aud": AK, "sub": SUB, "jti": "rcpt_00112233445566778899", "iat": IAT, "ver": 1,
         "opup": OPUP, "sender_kind": "agent", "assurance": "passkey", "content_hash": CH,
         "subject_hash": opups.subject_hash(SUBJECT), "answer": {"kind": "approve", "value": {"approved": True}}}
    c.update(kw)
    return {k: v for k, v in c.items() if v is not None}


def args(**kw) -> dict:
    a = {"sender_id": AK, "sub": SUB, "opup_id": OPUP, "content_hash": CH, "subject_hash": opups.subject_hash(SUBJECT),
         "answer": {"approved": True}, "item": None, "min_assurance": "passkey", "max_age_s": 3600, "now": NOW}
    a.update(kw)
    return a


def receipts() -> dict:
    keys = {"keys": [EXAMPLE_KEY, jwk("receipt", "opr-20000102", "receipt"), jwk("webhook", "oph-20000102", "webhook")]}
    ex = example_jws()
    ex_claims = json.loads(base64.urlsafe_b64decode(ex.split(".")[1] + "=="))
    cases = [{"name": "the contract's example", "jws": ex,
              "args": {"sender_id": AK, "sub": SUB, "opup_id": "opup_9f2c41d07a1be3c5",
                       "content_hash": ex_claims["content_hash"], "subject_hash": ex_claims["subject_hash"],
                       "answer": {"approved": True}, "item": None, "min_assurance": "passkey", "max_age_s": 3600,
                       "now": ex_claims["iat"] + 30}, "want": None}]

    def case(name, token, want, keyset=None, **kw):
        one = {"name": name, "jws": token, "args": args(**kw), "want": want}
        if keyset is not None:
            one["keys"] = keyset                    # this case's own key set (else the file's)
        cases.append(one)

    good = jws(base_claims())
    case("approved at passkey", good, None)
    case("the whole answer instead of its value", good, None, answer={"kind": "approve", "value": {"approved": True}})
    case("at passkey for a device minimum", good, None, min_assurance="device")
    case("for another sender", good, "audience", sender_id="ak_ffffffffffffffff")
    case("for another person", good, "subject", sub="AAAAAAAAAAAAAAAAAAAA")
    case("for another opup", good, "opup", opup_id="opup_0000000000000000")
    case("showing something else", good, "content", content_hash="d" * 64)
    case("for another subject", good, "subject_hash", subject_hash=opups.subject_hash(dict(SUBJECT, region="eu")))
    case("a subject the caller did not name", good, "subject_hash", subject_hash=None)
    case("a hold is not an approval", jws(base_claims(answer={"kind": "approve", "value": {"approved": False}})), "answer")
    case("a hold, checked as a hold", jws(base_claims(answer={"kind": "approve", "value": {"approved": False}}, assurance="tap")),
         None, answer={"approved": False}, min_assurance="tap")
    case("below the minimum", jws(base_claims(assurance="device")), "assurance")
    case("a level this SDK does not know", jws(base_claims(assurance="biometric")), "assurance", min_assurance="tap")
    case("an hour and a minute old", good, "stale", now=IAT + 3660)
    case("an audit read of an old receipt", good, None, now=IAT + 10 ** 7, max_age_s=None)
    case("made in the future", good, "stale", now=IAT - 3600)
    case("an item named for a single opup", good, "item", item=0)
    bundle = base_claims(answer=None, subject_hash=None, items=[
        {"i": 0, "subject_hash": opups.subject_hash({"pkg": "left-pad", "to": "1.3.0"}), "value": {"approved": True}},
        {"i": 2, "subject_hash": opups.subject_hash({"pkg": "is-odd", "to": "3.0.1"}), "value": {"approved": False}}])
    btok = jws(bundle)
    case("a bundle act, item 0", btok, None, item=0, subject_hash=opups.subject_hash({"pkg": "left-pad", "to": "1.3.0"}))
    case("a bundle act, item 2 was held", btok, "answer", item=2, subject_hash=opups.subject_hash({"pkg": "is-odd", "to": "3.0.1"}))
    case("a bundle act did not decide item 1", btok, "item", item=1, subject_hash=opups.subject_hash({"pkg": "x"}))
    case("a bundle act replayed for another item's subject", btok, "subject_hash", item=0,
         subject_hash=opups.subject_hash({"pkg": "is-odd", "to": "3.0.1"}))
    case("a bundle receipt with no item named", btok, "item")
    sh = opups.subject_hash({"n": 1})
    case("a bundle of scales", jws(base_claims(answer=None, subject_hash=None, items=[{"i": 0, "subject_hash": sh, "value": 7}])),
         None, item=0, subject_hash=sh, answer=7)
    case("a bundle of choices, one id named kind", jws(base_claims(answer=None, subject_hash=None, items=[{"i": 0, "subject_hash": sh, "value": ["kind"]}])),
         None, item=0, subject_hash=sh, answer=["kind"])
    case("a bundle item checked against a whole answer", jws(base_claims(answer=None, subject_hash=None, items=[{"i": 0, "subject_hash": sh, "value": 7}])),
         "answer", item=0, subject_hash=sh, answer={"kind": "scale", "value": 7})
    hdr = b64u(json.dumps({"alg": "Ed25519", "kid": "opr-20000102", "typ": "opups-decision+jwt"}, separators=(",", ":"), sort_keys=True).encode())
    dup = b64u(json.dumps(base_claims(), separators=(",", ":"), sort_keys=True).encode()[:-1] + b',"aud":"ak_ffffffffffffffff"}')
    case("a key repeated in the claims", hdr + "." + dup + "." + b64u(SIGN.sign(seed("receipt"), (hdr + "." + dup).encode())), "malformed")
    case("a header nested deep", b64u(b"[" * 5000 + b"]" * 5000) + "." + dup + ".AA", "malformed")
    case("signed by the webhook key", jws(base_claims(), "webhook", {"alg": "Ed25519", "kid": "oph-20000102", "typ": "opups-decision+jwt"}),
         "header")
    case("a webhook key's kid under a receipt kid's name", jws(base_claims(), "webhook"), "signature")
    case("a kid the key set does not have", jws(base_claims(), "receipt", {"alg": "Ed25519", "kid": "opr-20991231", "typ": "opups-decision+jwt"}),
         "unknown_key")
    case("alg EdDSA", jws(base_claims(), "receipt", {"alg": "EdDSA", "kid": "opr-20000102", "typ": "opups-decision+jwt"}), "header")
    case("another typ", jws(base_claims(), "receipt", {"alg": "Ed25519", "kid": "opr-20000102", "typ": "JWT"}), "header")
    # the extension rule (§9.2): a claim this SDK does not know is ignored unless crit lists it
    case("an unknown claim (a device) is ignored", jws(base_claims(dev="hd_0123")), None)
    case("an unknown claim holding an object is ignored", jws(base_claims(note={"any": ["thing", 1]})), None)
    picks = {"cadence": "weekly"}
    case("crit lists a claim this SDK does not understand", jws(base_claims(picks=picks, crit=["picks"])), "crit")
    case("crit lists a claim the caller understands", jws(base_claims(picks=picks, crit=["picks"])), None,
         understood=["picks"])
    case("crit lists a claim the receipt does not carry", jws(base_claims(crit=["picks"])), "crit", understood=["picks"])
    case("crit lists a claim of the base set", jws(base_claims(crit=["answer"])), "crit")
    case("crit lists itself", jws(base_claims(crit=["crit"])), "crit")
    case("crit names one claim twice", jws(base_claims(picks=picks, crit=["picks", "picks"])), "crit", understood=["picks"])
    case("crit is empty", jws(base_claims(crit=[])), "claims")
    case("crit is not a list", jws(base_claims(picks=picks, crit="picks")), "claims", understood=["picks"])
    many = {"x%d" % i: 1 for i in range(17)}
    case("crit lists 17 claims (malformed: the schema's limit)", jws(base_claims(crit=sorted(many), **many)), "claims",
         understood=sorted(many))
    case("crit names a claim in capitals (malformed)", jws(dict(base_claims(crit=["Picks"]), Picks=picks)), "claims",
         understood=["picks"])
    case("a known claim keeps its type: ver 2", jws(base_claims(ver=2)), "claims")
    case("a known claim keeps its type: iat as text", jws(base_claims(iat=str(IAT))), "claims")
    case("a crit in the protected header", jws(base_claims(), "receipt", {"alg": "Ed25519", "kid": "opr-20000102",
         "typ": "opups-decision+jwt", "crit": ["exp"], "exp": IAT}), "header")
    case("an unknown member in the protected header", jws(base_claims(), "receipt", {"alg": "Ed25519", "kid": "opr-20000102",
         "typ": "opups-decision+jwt", "x5u": "https://cores.fyi/k"}), "header")
    # the key set (§9.3): a verifier uses only keys of the exact shape it knows and skips the rest (RFC 7517 §5)
    rk, wk = jwk("receipt", "opr-20000102", "receipt"), jwk("webhook", "oph-20000102", "webhook")
    p256 = {"kty": "EC", "crv": "P-256", "kid": "opr-20000103", "alg": "ES256", "use": "sig", "opups_use": "receipt",
            "x": b64u(b"\x01" * 32), "y": b64u(b"\x02" * 32)}
    stamp = dict(jwk("stamp", "ots-20000102", "receipt"), opups_use="timestamp")
    case("a set with a P-256 key it does not know", good, None, keyset={"keys": [p256, rk, wk]})
    case("a set with a key of a use it does not know", good, None, keyset={"keys": [rk, stamp, wk]})
    case("a set with members beside keys", good, None, keyset={"keys": [rk, wk], "next_update": "2027-01-01"})
    case("a receipt key with a member it does not know is skipped", good, "unknown_key",
         keyset={"keys": [dict(rk, exp=IAT + 86400), wk]})
    case("a kid shared by a usable key and a skipped one is not used", good, "unknown_key",
         keyset={"keys": [rk, dict(rk, exp=IAT + 86400), wk]})
    case("a set of keys it does not know", good, "no_usable_key", keyset={"keys": [p256, stamp]})
    case("an empty set", good, "no_usable_key", keyset={"keys": []})
    case("two usable keys of one kid", good, "keyset", keyset={"keys": [rk, dict(rk, x=wk["x"]), wk]})
    case("a set that is a list", good, "keyset", keyset=[rk, wk])
    case("a set whose keys is not a list", good, "keyset", keyset={"keys": {"opr-20000102": rk}})
    case("a webhook key under the receipt's kid", good, "unknown_key", keyset={"keys": [dict(wk, kid="opr-20000102"), rk, wk]})
    case("another issuer", jws(base_claims(iss="https://pboll.com")), "claims")
    h, c, s = good.split(".")
    case("a changed signature", h + "." + c + "." + s[:-4] + ("AAAA" if not s.endswith("AAAA") else "BBBB"), "signature")
    case("a padded part", h + "=." + c + "." + s, "malformed")
    case("two parts", h + "." + c, "malformed")
    other = b64u(json.dumps(base_claims(subject_hash=opups.subject_hash({"action": "rm -rf"})), separators=(",", ":"), sort_keys=True).encode())
    case("claims swapped under a good signature", h + "." + other + "." + s, "signature")
    return {"version": 1,
            "about": "verify_receipt cases (OPUPS.md §9.4). args are the keyword arguments (now in seconds); want is null "
                     "when the receipt passes, else the ReceiptError code of the first check that refuses it; args.understood, when "
                     "present, is verify_receipt's understood. A case's own keys, when present, replace the file's. The keys: "
                     "the contract's example key (opr-20000101) and TEST keys whose seeds are sha256 of "
                     "\"opups-test-key/receipt\" and \"opups-test-key/webhook\". Never trust any of them.",
            "keys": keys, "cases": cases}


def hook_header(t: int, body: bytes, aud: str, role: str = "webhook", kid: str = "oph-20000102") -> str:
    msg = b"opups-hook/1\n" + str(t).encode() + b"\n" + aud.encode() + b"\n" + body
    return "t=%d,kid=%s,sig=%s" % (t, kid, b64u(SIGN.sign(seed(role), msg)))


def hooks() -> dict:
    keys = {"keys": [jwk("receipt", "opr-20000102", "receipt"), jwk("webhook", "oph-20000102", "webhook")]}
    ev = {"v": 1, "event": "opup.answered", "event_id": "ev_0011223344556677", "aud": "cores-fyi", "id": OPUP,
          "sub": SUB, "state": "answered", "answer": {"kind": "choice", "value": ["weekly"]}, "assurance": "tap",
          "receipt": jws(base_claims(aud="cores-fyi", answer={"kind": "choice", "value": ["weekly"]}, assurance="tap")),
          "at_ms": NOW * 1000, "link_requested": False}
    body = json.dumps(ev, separators=(",", ":")).encode()
    cases = []

    def case(name, header, raw, want, sender_id="cores-fyi", now=NOW, keyset=None):
        one = {"name": name, "headers": {"Opups-Signature": header} if header is not None else {},
               "body": raw.decode("utf-8"), "sender_id": sender_id, "now": now, "want": want}
        if keyset is not None:
            one["keys"] = keyset
        cases.append(one)

    case("a good delivery", hook_header(NOW, body, "cores-fyi"), body, None)
    case("a retry, signed again later", hook_header(NOW + 600, body, "cores-fyi"), body, None, now=NOW + 610)
    case("replayed at another sender's endpoint", hook_header(NOW, body, "cores-fyi"), body, "signature", sender_id="other-app")
    case("signed for another sender", hook_header(NOW, body, "other-app"), body, "signature")
    other = json.dumps(dict(ev, aud="other-app"), separators=(",", ":")).encode()
    case("a body for another sender, signed for this one", hook_header(NOW, other, "cores-fyi"), other, "audience")
    case("signed more than 300 s ago", hook_header(NOW - 301, body, "cores-fyi"), body, "stale")
    case("signed by the receipt key", hook_header(NOW, body, "cores-fyi", "receipt", "opr-20000102"), body, "unknown_key")
    case("a kid the key set does not have", hook_header(NOW, body, "cores-fyi", kid="oph-20991231"), body, "unknown_key")
    case("no header", None, body, "header")
    case("a field twice", hook_header(NOW, body, "cores-fyi") + ",t=%d" % NOW, body, "header")
    case("a changed body", hook_header(NOW, body, "cores-fyi"), body.replace(b"weekly", b"never!"), "signature")
    wk = jwk("webhook", "oph-20000102", "webhook")
    case("a set with a key of a use it does not know", hook_header(NOW, body, "cores-fyi"), body, None,
         keyset={"keys": [dict(jwk("stamp", "ots-20000102", "receipt"), opups_use="timestamp"), wk]})
    case("a webhook key with a member it does not know is skipped", hook_header(NOW, body, "cores-fyi"), body,
         "unknown_key", keyset={"keys": [dict(wk, exp=NOW + 86400), jwk("receipt", "opr-20000102", "receipt")]})
    case("a set of keys it does not know", hook_header(NOW, body, "cores-fyi"), body, "no_usable_key",
         keyset={"keys": [dict(wk, exp=NOW + 86400)]})
    bad = b'{"v":1,"event":"opup.snoozed"}'
    case("a body that is not an event", hook_header(NOW, bad, "cores-fyi"), bad, "body")
    return {"version": 1,
            "about": "verify_hook cases (OPUPS.md §11.3). body is the raw body (UTF-8); want is null when the delivery "
                     "passes, else the HookError code of the first check that refuses it. A case's own keys, when present, "
                     "replace the file's. TEST keys as in receipts.json.",
            "keys": keys, "cases": cases}


def conf(*parts: str):
    return json.loads(ROOT.joinpath("conformance", *parts).read_text(encoding="utf-8"))


def pointers(found):
    return sorted({p.split(": ", 1)[0] for p in found})


def behaviour() -> dict:
    """Cases for the pure functions, from the SDK's own copies of the contract's examples."""
    rec = conf("opup", "valid", "answered-approve.json")
    parts = {v["why"]: v["doc"] for v in conf("opups", "schema-parts.json")["vectors"] if v["valid"]}
    send = parts["OPUPS.md's example send body send-approve-agent.json."]
    bundle = parts["OPUPS.md's example send body send-bundle-agent.json."]
    choice = parts["OPUPS.md's example send body send-choice-app.json."]
    notice = parts["OPUPS.md's example send body send-person-notice.json."]
    out = {"version": 1, "about": "Behaviour vectors for bollardeck.opups (Python) and its JavaScript twin. canonical: the "
           "UTF-8 text of canonical(value). hashes: subject_hash and content_hash. loads: whether loads(text) reads it. "
           "problems: the sorted set of places (the text before \": \") problems(doc, what, sender_kind) reports. "
           "answers: the places answer_problems reports. hosts and addresses: host_problems is empty, has_address. "
           "layouts: layout(opup, w, h, touch, kind, shared, levels). resolve: resolve(None, gesture, focus, order). "
           "steps: step_scale. Every document is made up."}
    out["canonical"] = [{"value": v, "want": opups.canonical(v).decode("utf-8")} for v in (
        {"b": [1, True, None], "a": "é\n\u001f\"\\", "A": {"z": -9007199254740991}},
        {"t": "opups-subject/1", "subject": {"pr": 1112, "repo": "0gsd/popbollard"}},
        {"z": "\u2028\u007f\u0000", "a": [], "m": {}}, "plain", 0, [[[]]])]
    out["hashes"] = [{"subject": rec["subject"], "subject_hash": opups.subject_hash(rec["subject"])},
                     {"subject": {"emoji": "\U0001F39B", "n": -1, "list": [True, None]}, "subject_hash": opups.subject_hash({"emoji": "\U0001F39B", "n": -1, "list": [True, None]})}]
    out["content"] = [{"record": rec, "content_hash": opups.content_hash(rec)}]
    # §6.2: locale is part of what was shown; a record without one hashes as it always did (the example, pinned)
    assert opups.content_hash(rec) == rec["content_hash"], "the example record's hash moved"
    for loc in ("en", "pt-BR"):
        out["content"].append({"name": "the example in " + loc, "record": dict(rec, locale=loc),
                               "content_hash": opups.content_hash(dict(rec, locale=loc))})
    for name, doc in (("bundle", dict(bundle, id="opup_0011223344556677", sender={"kind": "agent", "id": "ak_0123456789abcdef", "name": "deps bot"}, type="request")),
                      ("choice with a link", dict(choice, sender={"kind": "app", "id": "cores-fyi", "name": "cores.fyi"}, clickthru_url="https://cores.fyi:443/t/42"))):
        out["content"].append({"name": name, "record": doc, "content_hash": opups.content_hash(doc)})
    out["loads"] = [{"text": s, "ok": ok} for s, ok in (
        ('{"a":1}', True), ('{"a":1,"a":2}', False), ('{"a":{"b":1,"b":1}}', False), ('{"a":1,"b":{"a":1}}', True),
        ('[{"a":1},{"a":1}]', True), ('{"a":1.0}', False), ('{"a":1e2}', False), ('{"a":-0}', False), ('{"a":-1}', True),
        ('{"a":9007199254740991}', True), ('{"a":9007199254740992}', False), ('{"a":-9007199254740992}', False),
        ('{"a":"\\ud800"}', False), ('{"a":"\\ud83c\\udf9b"}', True), ('{"a":NaN}', False), ('{"a":"1.0"}', True),
        ('{"k\\"ey":1,"k\\u0022ey":2}', False), ('{"a":[' * 0 + '1]}', False), ("[" * 65 + "]" * 65, False),
        ("[" * 64 + "]" * 64, True))]
    for case in out["loads"]:
        try:
            opups.loads(case["text"])
            assert case["ok"], case
        except ValueError:
            assert not case["ok"], case
    P = []

    def prob(name, doc, what="send", kind=None):
        P.append({"name": name, "doc": doc, "what": what, "sender_kind": kind, "want": pointers(opups.problems(doc, what, kind))})
    prob("the example approve", send, kind="agent")
    prob("the example bundle", bundle, kind="agent")
    prob("the example choice", choice, kind="app")
    prob("the example notice", notice, kind="person")
    prob("the example record", rec, "record")
    prob("an address in the title", dict(send, notice={"title": "See example.com"}), kind="agent")
    prob("www in the body", dict(send, notice={"title": "Hi", "body": "go to www.x"}), kind="agent")
    prob("a scheme in a label", dict(send, respoptions={"kind": "approve", "go_label": "ftp://a"}), kind="agent")
    prob("a file name is not an address", dict(send, notice={"title": "Edit RELEASING.md for 0.4.2"}), kind="agent")
    prob("an own agent's details may hold an address", dict(send, details="Logs at https://ci.example.org/run/1"), kind="agent")
    prob("an own agent may name socket.io in a title", dict(send, notice={"title": "Bump socket.io to 4.8"}), kind="agent")
    prob("but not a scheme", dict(send, notice={"title": "See https://ci.example.org"}), kind="agent")
    prob("an app may not name socket.io", dict(choice, notice={"title": "Bump socket.io to 4.8"}), kind="app")
    prob("nor anyone, untold the kind", dict(send, notice={"title": "Bump socket.io to 4.8"}))
    prob("another sender's details may not", dict(send, details="Logs at https://ci.example.org/run/1"), kind="app")
    prob("not NFC", dict(send, notice={"title": "Cafe\u0301"}), kind="agent")
    prob("three newlines in the body", dict(send, notice={"title": "Hi", "body": "a\nb\nc\nd"}), kind="agent")
    prob("401 lines of details", dict(send, details="x\n" * 400 + "x"), kind="agent")
    prob("repeated option ids", dict(choice, respoptions={"kind": "choice", "options": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]}), kind="app")
    prob("picks without multi", dict(choice, respoptions={"kind": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "min_picks": 1}), kind="app")
    prob("too many picks", dict(choice, respoptions={"kind": "choice", "multi": True, "max_picks": 3, "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}), kind="app")
    prob("a scale of 12 positions", {"v": 1, "type": "request", "notice": {"title": "Rate it"}, "respoptions": {"kind": "scale", "min": 0, "max": 11, "step": 1, "labels": {"min": "low", "max": "high"}}}, kind="agent")
    prob("a scale that steps past max", {"v": 1, "type": "request", "notice": {"title": "Rate it"}, "respoptions": {"kind": "scale", "min": 0, "max": 10, "step": 3, "labels": {"min": "low", "max": "high"}}}, kind="agent")
    prob("a start off the scale", {"v": 1, "type": "request", "notice": {"title": "Rate it"}, "respoptions": {"kind": "scale", "min": 0, "max": 10, "step": 2, "start": 3, "labels": {"min": "low", "max": "high"}}}, kind="agent")
    prob("a good scale", {"v": 1, "type": "request", "notice": {"title": "Rate it"}, "respoptions": {"kind": "scale", "min": 1, "max": 7, "step": 1, "start": 4, "labels": {"min": "low", "max": "high"}}}, kind="agent")
    prob("a subject key with a space", dict(send, subject={"a key": 1}), kind="agent")
    prob("a subject nine deep", dict(send, subject={"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": 1}}}}}}}}}), kind="agent")
    prob("a subject over 4 KiB", dict(send, subject={"blob": "x" * 4100}), kind="agent")
    prob("a fraction in a subject", dict(send, subject={"n": 1.5}), kind="agent")
    prob("two items with one subject", dict(bundle, items=[{"title": "a", "subject": {"n": 1}}, {"title": "b", "subject": {"n": 1}}]), kind="agent")
    prob("a request living a week from an app", dict(choice, ttl_s=604800), kind="app")
    prob("a request living a week from an agent", dict(send, ttl_s=604800), kind="agent")
    prob("a level the SDK does not know", dict(send, min_assurance="biometric"), kind="agent")
    prob("an image on a hex address", dict(send, notice={"title": "Hi", "image_url": "https://0x7f.0.0.1/i.png", "image_alt": "x"}), kind="agent")
    prob("a click-through to a local name", dict(send, clickthru_url="https://printer.local/x"), kind="agent")
    out["problems"] = P
    A = []
    for name, op, ans in (("approve", rec, {"kind": "approve", "value": {"approved": True}}),
                          ("approve as a bare boolean", rec, {"kind": "approve", "value": True}),
                          ("the wrong kind", rec, {"kind": "ack", "value": None}),
                          ("a choice", choice, {"kind": "choice", "value": [choice["respoptions"]["options"][0]["id"]]}),
                          ("two picks without multi", choice, {"kind": "choice", "value": [o["id"] for o in choice["respoptions"]["options"][:2]]}),
                          ("an id the opup does not have", choice, {"kind": "choice", "value": ["nope"]}),
                          ("bundle items", bundle, {"kind": "items", "items": [{"i": 0, "value": {"approved": True}}, {"i": 1, "value": {"approved": False}}]}),
                          ("a bundle item twice", bundle, {"kind": "items", "items": [{"i": 0, "value": {"approved": True}}, {"i": 0, "value": {"approved": False}}]}),
                          ("an item past the end", bundle, {"kind": "items", "items": [{"i": 9, "value": {"approved": True}}]}),
                          ("a bundle answered as one", bundle, {"kind": "approve", "value": {"approved": True}}),
                          ("a scale position", {"respoptions": {"kind": "scale", "min": 0, "max": 10, "step": 2}}, {"kind": "scale", "value": 4}),
                          ("between scale positions", {"respoptions": {"kind": "scale", "min": 0, "max": 10, "step": 2}}, {"kind": "scale", "value": 5}),
                          ("an ack", {"respoptions": {"kind": "ack"}}, {"kind": "ack", "value": None})):
        A.append({"name": name, "opup": op, "answer": ans, "want": pointers(opups.answer_problems(op, ans))})
    out["answers"] = A
    out["hosts"] = [{"url": u, "ok": not opups.host_problems(u)} for u in (
        "https://cores.fyi/x", "https://cores.fyi:443/x", "https://a.b.example.org/i.png?x=1", "https://127.0.0.1/i", "https://127.1/i",
        "https://2130706433/i", "https://0x7f.1/i", "https://0x7f.example.com/i", "https://localhost/i", "https://a.localhost/i",
        "https://printer.local/i", "https://metadata.google.internal/i", "https://1.0.0.127.in-addr.arpa/i", "https://cores.fyi./i",
        "https://a..b/i", "https://.cores.fyi/i", "https://user@cores.fyi/i", "https://cores.fyi:8443/i", "https://[::1]/i",
        "http://cores.fyi/i", "https://cores/i", "https://-a.example.com/i", "https://xn--bcher-kva.example/i")]
    out["addresses"] = [{"text": s, "want": opups.has_address(s), "own_agent": opups.has_address(s, own_agent=True)} for s in (
        "See example.com", "see EXAMPLE.COM now", "www.x", "WWW.x", "ftp://a", "mailto:x", "Edit docs/RELEASING.md",
        "0.4.2 is out", "Wait.What", "a.b.c.io", "x@example.com", "e.g. this", "the end.com", "\u017fee.com",
        "caf\u00e9.com", "node.js", "foo.dev2", "my-app.dev", "v1.2.co", "a\u0085b.com", "x\ufeffy.com",
        "z\u180ew.io", "a\u00a0b.com", "\u300cexample.com\u300d", "Bump socket.io to 4.8", "http://x")]
    L = []
    for name, op, w, h, touch, kind, shared, levels in (
            ("a Pairtree", rec, 1024, 600, True, "pairtree", False, ["tap"]),
            ("a Pairtree at 1080p", rec, 1920, 1080, True, "pairtree", False, ["tap"]),
            ("a Pairtree at 1280 x 720", choice, 1280, 720, True, "pairtree", False, ["tap", "device"]),
            ("a Pop Snipler", rec, 1920, 1080, True, "snipler", False, ["tap", "device"]),
            ("a TV", notice, 1920, 1080, False, "tv", False, ["tap"]),
            ("a 4K TV", notice, 3840, 2160, False, "tv", False, ["tap"]),
            ("a phone", rec, 390, 844, True, "web", False, ["tap", "device", "passkey"]),
            ("a laptop page", rec, 1280, 800, True, "web", False, ["tap", "passkey"]),
            ("a shared Pairtree", rec, 1024, 600, True, "pairtree", True, ["tap"]),
            ("a shared phone", rec, 390, 844, True, "web", True, ["passkey"]),
            ("six options on a Pairtree", dict(choice, respoptions={"kind": "choice", "options": [{"id": str(i), "label": str(i)} for i in range(6)]}), 1024, 600, True, "pairtree", False, ["tap"]),
            ("no kind, 1024 x 600", notice, 1024, 600, True, None, False, ["tap"])):
        L.append({"name": name, "opup": op, "w": w, "h": h, "touch": touch, "kind": kind, "shared": shared, "levels": levels,
                  "want": opups.layout(op, w, h, touch, kind, shared=shared, levels=levels)})
    out["layouts"] = L
    R = []
    for op in (rec, choice, bundle, notice, {"respoptions": {"kind": "scale", "min": 0, "max": 4}}):
        order = opups.focus_order(op)
        for g, f in (("tap1", order[0]), ("tap3", order[0]), ("tap3", order[-1]), ("tap1", None), ("tap2", order[-1]),
                     ("hold2", None), ("hold1", None), ("hold3", None), ("tap1x3", None), ("tap2x2", None)):
            R.append({"order": order, "gesture": g, "focus": f, "want": opups.resolve(None, g, f, order)})
    out["resolve"] = R
    S = []
    for r, v, dlt in (({"min": 0, "max": 10, "step": 2}, None, 1), ({"min": 0, "max": 10, "step": 2}, 10, 3),
                      ({"min": 1, "max": 7, "start": 4}, None, -1), ({"min": -5, "max": 5}, -5, -2), ({"min": 0, "max": 9, "step": 3}, None, 0)):
        S.append({"respoptions": r, "value": v, "delta": dlt, "want": opups.step_scale(r, v, dlt)})
    out["steps"] = S
    return out


def main(argv) -> int:
    out = {OUT_RECEIPTS: receipts(), OUT_HOOKS: hooks(), OUT_BEHAVIOUR: behaviour()}
    stale = False
    for path, doc in out.items():
        text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
        if "--check" in argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print("opups_vectors: %s is stale" % path.relative_to(ROOT))
                stale = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print("opups_vectors: wrote %s (%d cases)" % (path.relative_to(ROOT), sum(len(v) for v in doc.values() if isinstance(v, list))))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
