# SPDX-License-Identifier: Apache-2.0
"""
bollardeck.opups.service: a sender's checks on what popboll.com sends back (popbollard docs/OPUPS.md §9.4, §11.3).

    from bollardeck.opups import service
    claims = service.verify_receipt(jws, sender_id="ak_0123456789abcdef", sub="K3QFZ7WBNM2XDYP4RA6T",
                                    opup_id="opup_9f2c41d07a1be3c5", content_hash=sent["content_hash"],
                                    subject_hash=opups.subject_hash(subject), answer={"approved": True},
                                    min_assurance="passkey", seen=acted_on)
    event = service.verify_hook(request.headers, request.body, sender_id="cores-fyi")

`verify_receipt` follows §9.4 in order and raises `ReceiptError` (its `code` says which check) on the first
miss; a receipt that passes says the person decided `answer`, at `min_assurance` or above, for exactly this opup,
this content and this subject (or this bundle item), within `max_age_s`. Given a `seen` store (a set, or anything
with `in` and `add`), it refuses a receipt whose `jti` it has acted on and remembers the one it passes, so a
caller that acts once per receipt can't be made to act twice.

`verify_hook` follows §11.3: the `Opups-Signature` header, Ed25519 over "opups-hook/1\\n" t "\\n" aud "\\n" body
with the caller's own sender id as aud, a webhook key, t within 300 s, and a body whose aud is the caller's.

Keys: `keys` is the key set (`{"keys": [...]}`, the JWKS of /.well-known/opups-keys.json), a `KeySet`, or None to
fetch popboll.com's (cached an hour; an unknown kid fetches again at most once a minute). A key is used only for its
`opups_use`, and only when it has exactly the shape of decision.schema.json#/$defs/key: a key of another kind, use or
shape (a member this SDK does not know) is skipped, never used, so a new kind of key in the set fails closed for that
key alone (RFC 7517 §5). A set that is not an object with a `keys` array, or with two usable keys of one kid, is
refused (`keyset`); a set with no usable key is refused (`no_usable_key`). A kid shared by a usable and a skipped
entry is never used.

Receipt claims (§9.2): the claims this SDK knows keep their strict checks; any other claim is ignored, unless the
receipt's `crit` claim lists it, in which case the receipt is refused (`crit`) unless the caller says, with
`understood`, that it checks that claim itself. This is opups' own payload rule, shaped like RFC 7515 §4.1.11; the
JWS protected header stays closed, so a header `crit` (or any member it does not know) is refused (`header`). Ed25519 is the SDK's own (`bollardeck.corpus._ed25519`, RFC 8032 verify, standard library only; the
same equation as `bollardeck.popsnip`). A routine may not import this module.
"""

import base64
import json
import re
import threading
import time
from typing import Any, Callable, Dict, Mapping, Optional

from .. import schema as _schema
from ..corpus import _ed25519
from . import ASSURANCE, canonical, loads, rank

__all__ = ["ReceiptError", "HookError", "KeySet", "KEYS_URL", "ISSUER", "RECEIPT_TYP", "BASE_CLAIMS",
           "usable_keys", "verify_receipt", "verify_hook", "decode_receipt"]

KEYS_URL = "https://popboll.com/.well-known/opups-keys.json"
ISSUER = "https://popboll.com"
RECEIPT_TYP = "opups-decision+jwt"
HOOK_HEADER = "Opups-Signature"
HOOK_TOLERANCE_S = 300
_B64URL = re.compile(r"[A-Za-z0-9_-]*\Z")
MAX_JWS = 65536                                 # characters: a receipt is a few hundred
# The claims of decision/1 as §9.2 defines them (and `crit` itself): never named in `crit`.
BASE_CLAIMS = frozenset({"iss", "aud", "sub", "jti", "iat", "ver", "opup", "sender_kind", "assurance", "content_hash",
                         "subject_hash", "answer", "items", "crit"})
_CLAIM_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")


class ReceiptError(ValueError):
    """A receipt that must not be acted on. `code`: malformed, header, keyset, no_usable_key, unknown_key,
    signature, claims, crit, issuer, audience, subject, opup, content, subject_hash, item, answer, assurance, stale
    or replayed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code


class HookError(ValueError):
    """A webhook delivery that must not be trusted. `code`: header, keyset, no_usable_key, unknown_key, signature,
    stale, body or audience."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code


def _b64(s: str, what: str, err=ReceiptError) -> bytes:
    if not isinstance(s, str) or not _B64URL.match(s) or len(s) % 4 == 1:
        raise err("malformed" if err is ReceiptError else "header", "%s is not base64url" % what)
    raw = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != s:
        raise err("malformed" if err is ReceiptError else "header", "%s is not base64url in its one spelling" % what)
    return raw


class KeySetError(ValueError):
    """A key set no key can be taken from. `code`: keyset (not an object with a `keys` array, or two usable keys
    with one kid) or no_usable_key."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code


def usable_keys(jwks: Any) -> Dict[str, Dict[str, Any]]:
    """{kid: key} of the keys this SDK can use: exactly the shape of decision.schema.json#/$defs/key (an Ed25519 OKP
    key for `receipt` or `webhook`, with no member this SDK does not know). Every other entry is skipped (RFC 7517
    §5), and a kid that a skipped entry also carries is not used. KeySetError when nothing can be used."""
    if not isinstance(jwks, Mapping) or not isinstance(jwks.get("keys"), list):
        raise KeySetError("keyset", "a key set is a JSON object with a \"keys\" array")
    out: Dict[str, Dict[str, Any]] = {}
    skipped = set()
    for k in jwks["keys"]:
        if _schema.validate("decision#/$defs/key", k):
            if isinstance(k, Mapping) and isinstance(k.get("kid"), str):
                skipped.add(k["kid"])
            continue
        if k["kid"] in out:
            raise KeySetError("keyset", "two usable keys are named %s" % k["kid"])
        out[k["kid"]] = dict(k)
    for kid in skipped:                         # one name, two shapes: never guess which one signed
        out.pop(kid, None)
    if not out:
        raise KeySetError("no_usable_key", "the key set has no key this SDK can use")
    return out


class KeySet:
    """popboll.com's key set. `KeySet(jwks)` holds a fixed one; `KeySet()` fetches KEYS_URL when first asked and
    again after an hour, or at most once a minute when asked for a kid it does not have."""

    def __init__(self, jwks: Optional[Mapping[str, Any]] = None, url: str = KEYS_URL,
                 fetch: Optional[Callable[[str], Mapping[str, Any]]] = None, clock: Callable[[], float] = time.time):
        self.url, self._fetch, self._clock = url, fetch, clock
        self._lock = threading.Lock()
        self._keys: Dict[str, Dict[str, Any]] = {}
        self._fixed = jwks is not None
        self._fetched_at = -1e18
        self._problem: Optional[KeySetError] = None
        if jwks is not None:
            try:
                self._load(jwks)
            except KeySetError as e:            # a fixed set that can't be used: every check says why
                self._problem = e

    def _load(self, jwks: Any) -> None:
        self._keys = usable_keys(jwks)

    def _refresh(self) -> None:
        fetch = self._fetch or _https_json
        self._fetched_at = self._clock()          # a failed fetch waits its minute too: no refetch storm
        self._load(fetch(self.url))

    def key(self, kid: str, use: str) -> Optional[bytes]:
        """The 32 public key bytes of `kid` for `use` ("receipt" or "webhook"), or None."""
        if self._problem is not None:
            raise self._problem
        with self._lock:
            now = self._clock()
            if not self._fixed and (now - self._fetched_at > 3600 or (kid not in self._keys and now - self._fetched_at > 60)):
                try:
                    self._refresh()
                except (OSError, ValueError):
                    if not self._keys:
                        raise
            k = self._keys.get(kid)
        if not k or k.get("opups_use") != use:
            return None
        return _b64(k["x"], "the key's x")


def _https_json(url: str) -> Any:
    import urllib.request

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):    # the key set is read where it was asked for, never elsewhere
            return None

    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "bollardeck-opups"})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=10) as resp:
        return json.loads(resp.read(1 << 20).decode("utf-8"))


_DEFAULT_KEYS: Optional[KeySet] = None


def _keyset(keys: Any) -> KeySet:
    global _DEFAULT_KEYS
    if isinstance(keys, KeySet):
        return keys
    if keys is not None:
        return KeySet(keys)
    if _DEFAULT_KEYS is None:
        _DEFAULT_KEYS = KeySet()
    return _DEFAULT_KEYS


def decode_receipt(jws: str) -> Dict[str, Any]:
    """{"header", "claims"} of a receipt, unverified: for showing one, never for acting on it."""
    parts = jws.split(".") if isinstance(jws, str) and len(jws) <= MAX_JWS else []
    if len(parts) != 3:
        raise ReceiptError("malformed", "a receipt is a compact JWS: three base64url parts, at most %d characters" % MAX_JWS)
    try:   # strictly: a repeated key, a fraction or a lone surrogate would let two readers see different claims
        header = loads(_b64(parts[0], "the header"))
        claims = loads(_b64(parts[1], "the claims"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ReceiptError("malformed", "a part is not strict JSON") from None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise ReceiptError("malformed", "the header and the claims are JSON objects")
    return {"header": header, "claims": claims}


def _same(a: Any, b: Any) -> bool:
    try:
        return canonical(a) == canonical(b)
    except ValueError:
        return False


def verify_receipt(jws: str, *, sender_id: str, sub: str, opup_id: str, content_hash: str,
                   subject_hash: Optional[str] = None, answer: Any, item: Optional[int] = None,
                   min_assurance: str = "tap", max_age_s: Optional[int] = 3600, keys: Any = None,
                   seen: Any = None, now: Optional[float] = None, understood: Any = ()) -> Dict[str, Any]:
    """The receipt's claims, after OPUPS.md §9.4's checks in order; ReceiptError on the first miss.

    `subject_hash` is required whenever the opup had a subject (the hash of the action about to be taken).
    `answer` is what the caller needs to act: the answer's value ({"approved": True} for approve, a list of option
    ids, a scale position) or the whole answer {"kind", "value"}. `item` is the bundle index, required for a bundle
    receipt. `min_assurance` must be a level this SDK knows. `max_age_s=None` only for audit reads of old receipts.
    `understood` names claims beyond §9.2's that the caller checks itself: a receipt whose `crit` lists any other
    claim is refused. Claims the receipt carries that are neither known nor listed in `crit` are ignored."""
    if isinstance(understood, (str, bytes)) or not isinstance(understood, (list, tuple, set, frozenset)):
        raise ValueError("understood is a list of claim names, not %r" % (understood,))
    understood = frozenset(understood)
    if not all(isinstance(n, str) and _CLAIM_NAME.match(n) and n not in BASE_CLAIMS for n in understood):
        raise ValueError("understood names claims beyond §9.2's (lowercase, 1-32 characters)")
    if rank(min_assurance) < 0:
        raise ValueError("min_assurance %r is not a level this SDK knows (%s)" % (min_assurance, ", ".join(ASSURANCE)))
    if item is not None and (isinstance(item, bool) or not isinstance(item, int)):
        raise ValueError("item is a bundle index (a whole number), not %r" % (item,))
    decoded = decode_receipt(jws)
    parts = jws.split(".")
    header, claims = decoded["header"], decoded["claims"]
    # 1. the header
    if _schema.validate("decision#/$defs/header", header) or header.get("alg") != "Ed25519" or header.get("typ") != RECEIPT_TYP:
        raise ReceiptError("header", 'alg must be "Ed25519" and typ "%s"' % RECEIPT_TYP)
    # 2. the key and the signature
    try:
        pub = _keyset(keys).key(header["kid"], "receipt")
    except KeySetError as e:
        raise ReceiptError(e.code, str(e).split(": ", 1)[-1]) from None
    if pub is None:
        raise ReceiptError("unknown_key", "%s is not a receipt key in the key set" % header["kid"])
    sig = _b64(parts[2], "the signature")
    if len(sig) != 64 or not _ed25519.verify(pub, (parts[0] + "." + parts[1]).encode("ascii"), sig):
        raise ReceiptError("signature", "the signature does not verify")
    if _schema.validate("decision", claims):
        raise ReceiptError("claims", "the claims do not fit decision.schema.json")
    if "crit" in claims:                         # opups' own payload rule (§9.2), not the JWS header parameter
        crit = claims["crit"]
        if len(set(crit)) != len(crit) or any(n in BASE_CLAIMS or n not in claims for n in crit):
            raise ReceiptError("crit", "crit lists each extra claim of this receipt once, and no claim of §9.2")
        unknown = [n for n in crit if n not in understood]
        if unknown:
            raise ReceiptError("crit", "this receipt needs %s understood" % ", ".join(sorted(unknown)))
    # 3. who issued it, for whom, about whom
    if claims["iss"] != ISSUER:
        raise ReceiptError("issuer", "not issued by %s" % ISSUER)
    if claims["aud"] != sender_id:
        raise ReceiptError("audience", "this receipt is for another sender")
    if claims["sub"] != sub:
        raise ReceiptError("subject", "this receipt is for another person (not the sub pinned at login)")
    # 4. which opup and what it showed
    if claims["opup"] != opup_id:
        raise ReceiptError("opup", "this receipt is for another opup")
    if claims["content_hash"] != content_hash:
        raise ReceiptError("content", "the person was shown something else")
    # 5. the subject (or the bundle item)
    if "items" in claims:
        if item is None:
            raise ReceiptError("item", "a bundle receipt: name the item (its index)")
        entry = next((e for e in claims["items"] if e["i"] == item), None)
        if entry is None:
            raise ReceiptError("item", "this act did not decide item %r" % (item,))
        if entry.get("subject_hash") != subject_hash:
            raise ReceiptError("subject_hash", "item %d's subject is not the one about to be acted on" % item)
        whole, value = None, entry["value"]                 # an item's value: a bundle has one kind
    else:
        if item is not None:
            raise ReceiptError("item", "not a bundle receipt, but an item was named")
        if claims.get("subject_hash") != subject_hash:
            raise ReceiptError("subject_hash", "the subject is not the one about to be acted on")
        whole, value = claims["answer"], claims["answer"].get("value")
    # 6. the answer the caller needs: its value, or (for a single opup) the whole answer {"kind", "value"}
    if whole is not None and isinstance(answer, Mapping) and set(answer) == {"kind", "value"}:
        ok = _same(whole, answer)
    else:
        ok = _same(value, answer)
    if not ok:
        raise ReceiptError("answer", "the person did not give that answer")
    # 7. the level reached
    if rank(claims["assurance"]) < rank(min_assurance):
        raise ReceiptError("assurance", "given at %s, below %s" % (claims["assurance"], min_assurance))
    # 8. how old
    t = time.time() if now is None else now
    if max_age_s is not None and not (t - max_age_s <= claims["iat"] <= t + 60):
        raise ReceiptError("stale", "made at %d, outside %d s of now" % (claims["iat"], max_age_s))
    if seen is not None:
        if claims["jti"] in seen:
            raise ReceiptError("replayed", "already acted on %s" % claims["jti"])
        seen.add(claims["jti"])
    return claims


def _header(headers: Any, name: str) -> Optional[str]:
    if hasattr(headers, "get"):
        v = headers.get(name)
        if v is not None:
            return v
    items = headers.items() if hasattr(headers, "items") else headers
    for k, v in items or ():
        if isinstance(k, str) and k.lower() == name.lower():
            return v
    return None


def verify_hook(headers: Any, body: bytes, *, sender_id: str, keys: Any = None,
                now: Optional[float] = None, tolerance_s: int = HOOK_TOLERANCE_S) -> Dict[str, Any]:
    """The event of a webhook delivery, after OPUPS.md §11.3's checks; HookError on the first miss. `body` is the
    raw bytes as received (never a re-serialised object). Deduplicate on the event's event_id yourself."""
    raw = _header(headers, HOOK_HEADER)
    if not isinstance(raw, str):
        raise HookError("header", "no %s header" % HOOK_HEADER)
    fields: Dict[str, str] = {}
    for part in raw.split(","):
        k, eq, v = part.strip().partition("=")
        if not eq or k in fields or k not in ("t", "kid", "sig"):
            raise HookError("header", "the header is t=..,kid=..,sig=.., each once")
        fields[k] = v
    if set(fields) != {"t", "kid", "sig"} or not re.fullmatch(r"[0-9]{1,12}", fields["t"]):
        raise HookError("header", "the header is t=<seconds>,kid=..,sig=..")
    if isinstance(body, str):
        raise TypeError("body is the raw bytes received")
    try:
        pub = _keyset(keys).key(fields["kid"], "webhook")
    except KeySetError as e:
        raise HookError(e.code, str(e).split(": ", 1)[-1]) from None
    if pub is None:
        raise HookError("unknown_key", "%s is not a webhook key in the key set" % fields["kid"])
    sig = _b64(fields["sig"], "sig", HookError)
    signed = b"opups-hook/1\n" + fields["t"].encode("ascii") + b"\n" + str(sender_id).encode("utf-8") + b"\n" + bytes(body)
    if len(sig) != 64 or not _ed25519.verify(pub, signed, sig):
        raise HookError("signature", "the signature does not verify (or the event is for another sender)")
    t = time.time() if now is None else now
    if abs(t - int(fields["t"])) > tolerance_s:
        raise HookError("stale", "signed at %s, more than %d s from now" % (fields["t"], tolerance_s))
    try:
        event = json.loads(bytes(body).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HookError("body", "the body is not JSON") from None
    if _schema.validate("opup-event", event):
        raise HookError("body", "the body does not fit opup-event.schema.json")
    if event["aud"] != sender_id:
        raise HookError("audience", "this event is for another sender")
    return event
