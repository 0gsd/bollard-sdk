# SPDX-License-Identifier: Apache-2.0
"""
bollardeck.opups.client: a sender's side of popboll.com's opups API (popbollard docs/OPUPS.md §17.1, §3.2).

    from bollardeck.opups.client import Client, load_link
    c = Client()                                    # the agent key from $OPUPS_KEY, the keychain or ~/.config/opups/key
    rec = c.send({"v": 1, "type": "request", "notice": {"title": "Merge PR 1112 to main?"},
                  "subject": {...}, "respoptions": {"kind": "approve"}, "min_assurance": "passkey"})
    rec = c.wait(rec["id"], timeout_s=1800)         # long-polls (25 s a request) until the opup is final
    c.cancel(rec["id"])

`send` checks the body first (`bollardeck.opups.problems`) and raises `UsageError` naming every problem, never
shortening anything. HTTP failures raise `ApiError` with the server's `error` code and `detail`. The key is sent
only in the Authorization header to the base URL, and never appears in an error, a repr or a log line.

**Linking an agent** (the device grant, RFC 8628): `start_link(name)` returns the code the person types at
popboll.com/opups/link; `poll_link(...)` returns the key once they press Link. The CLI's `opups login` then shows
the account the key was linked to (`Client.grant()`), asks the person to confirm it, and saves the key and the pinned
`sub` (`save_link`). `verify_receipt` refuses a receipt for any other `sub`.

Where the key is read, in order (§19.2): $OPUPS_KEY; the OS keychain (macOS `security`, service "opups-agent-key";
Linux `secret-tool`, service "opups-agent-key"); ~/.config/opups/key (mode 0600, refused if others can read it).
The pinned link (key id, sub, account name, base URL) is ~/.config/opups/link.json. $OPUPS_HOME moves both.
A routine may not import this module.
"""

import json
import os
import shutil
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from . import FINAL_STATES, problems

__all__ = ["BASE", "ApiError", "UsageError", "LinkPending", "Client", "start_link", "poll_link", "load_key",
           "load_link", "save_link", "home"]

BASE = "https://popboll.com"
ENV_KEY = "OPUPS_KEY"
ENV_HOME = "OPUPS_HOME"
ENV_BASE = "OPUPS_BASE"
KEYCHAIN_SERVICE = "opups-agent-key"
CLIENT_ID = "opups-agent"
MAX_POLL_S = 25
USER_AGENT = "bollardeck-opups"


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def local_base(base: str) -> bool:
    """Is `base` a test server on this machine (http to exactly localhost, 127.0.0.1 or [::1])?"""
    u = urllib.parse.urlsplit(base)
    return u.scheme == "http" and u.hostname in LOCAL_HOSTS and "@" not in u.netloc


def check_base(base: str) -> str:
    """The base URL without a trailing slash, or UsageError: https with no userinfo, or a local test server."""
    u = urllib.parse.urlsplit(base or "")
    ok = (u.scheme == "https" and u.hostname and "@" not in u.netloc) or local_base(base)
    if not ok or u.query or u.fragment:
        raise UsageError("the base URL is https://<host> (or http://localhost for a test server), not %r" % (base,))
    return base.rstrip("/")


def keys_for(base: str):
    """The key set receipts are checked with: popboll.com's, always, unless `base` is a local test server (then
    that server's). A receipt's trust never follows a base URL someone else chose."""
    from .service import KEYS_URL, KeySet
    return KeySet(url=check_base(base) + "/.well-known/opups-keys.json" if local_base(base) else KEYS_URL)


class UsageError(ValueError):
    """The caller asked for something the contract does not allow (a body with problems, a bad argument)."""


class ApiError(Exception):
    """popboll.com answered with an error: `status`, `code` (its machine code), `detail`, `retry_after`."""

    def __init__(self, status: int, code: str, detail: str = "", retry_after: Optional[float] = None) -> None:
        super().__init__("%s %s%s" % (status, code, (": " + detail) if detail else ""))
        self.status, self.code, self.detail, self.retry_after = status, code, detail, retry_after


class LinkPending(Exception):
    """The person has not typed the code yet (authorization_pending), or asked to slow down (slow_down)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def home() -> Path:
    return Path(os.environ.get(ENV_HOME) or (Path.home() / ".config" / "opups"))


def _keychain() -> Optional[str]:
    try:
        if shutil.which("security"):
            run = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                                 capture_output=True, text=True, timeout=10)
        elif shutil.which("secret-tool"):
            run = subprocess.run(["secret-tool", "lookup", "service", KEYCHAIN_SERVICE],
                                 capture_output=True, text=True, timeout=10)
        else:
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    key = run.stdout.strip() if run.returncode == 0 else ""
    return key or None


def load_key(env: Optional[Mapping[str, str]] = None, keychain: bool = True) -> Optional[str]:
    """The agent key: $OPUPS_KEY, else the keychain, else the key file. None when there is none. A key file that
    group or others can read is refused (ValueError), as ssh refuses a private key left open."""
    env = os.environ if env is None else env
    if env.get(ENV_KEY):
        return env[ENV_KEY].strip()
    if keychain:
        found = _keychain()
        if found:
            return found
    path = home() / "key"
    if not path.exists():
        return None
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise ValueError("%s can be read by others (mode %o): chmod 600 it" % (path, mode))
    return path.read_text(encoding="utf-8").strip() or None


def load_link() -> Optional[Dict[str, Any]]:
    """What `opups login` pinned: {"key_id", "sub", "name", "base"}; None before a login."""
    try:
        doc = json.loads((home() / "link.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("sub") and doc.get("key_id") else None


def save_link(key: str, key_id: str, sub: str, name: str, base: str = BASE) -> Path:
    """Store the key (mode 0600, its folder 0700) and pin the account it was linked to."""
    d = home()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    for fname, text in (("key", key + "\n"), ("link.json", json.dumps({"key_id": key_id, "sub": sub, "name": name,
                                                                         "base": base}, indent=1) + "\n")):
        path = d / fname
        tmp = d / (".%s.%s.tmp" % (fname, os.urandom(6).hex()))
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)     # a fresh file: never a planted one
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    return d


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):       # never follow: the Authorization header would go along
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _request(method: str, url: str, *, token: Optional[str] = None, body: Any = None, form: Optional[Mapping] = None,
             timeout: float = 30, opener: Optional[Callable] = None) -> Any:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with (opener or _OPENER.open)(req, timeout=timeout) as resp:
            raw = resp.read(4 << 20)
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            doc = json.loads(e.read(65536).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            doc = {}
        retry = e.headers.get("Retry-After") if e.headers else None
        raise ApiError(e.code, str(doc.get("error") or "http_%d" % e.code), str(doc.get("detail") or doc.get("error_description") or ""),
                       float(retry) if retry and retry.isdigit() else None) from None


class Client:
    """A sender's client. `key` defaults to `load_key()`; `base` to $OPUPS_BASE, the pinned link's, or BASE."""

    def __init__(self, key: Optional[str] = None, base: Optional[str] = None, timeout: float = 30,
                 opener: Optional[Callable] = None) -> None:
        link = load_link() or {}
        self.base = check_base(base or os.environ.get(ENV_BASE) or link.get("base") or BASE)
        self._key = key if key is not None else load_key()
        if not self._key:
            raise UsageError("no agent key: run `opups login`, or set %s" % ENV_KEY)
        self.timeout, self._opener = timeout, opener

    def __repr__(self) -> str:
        return "Client(base=%r, key=<hidden>)" % self.base

    def _call(self, method: str, path: str, body: Any = None, timeout: Optional[float] = None) -> Any:
        return _request(method, self.base + path, token=self._key, body=body, timeout=timeout or self.timeout,
                        opener=self._opener)

    def send(self, body: Mapping[str, Any], sender_kind: str = "agent") -> Dict[str, Any]:
        """POST /api/opups: the record (state queued, or declined). UsageError when the body has problems."""
        found = problems(body, "send", sender_kind=sender_kind)
        if found:
            raise UsageError("the opup has problems (nothing was sent; shorten or fix them): " + "; ".join(found))
        return self._call("POST", "/api/opups", body)["opup"]

    def get(self, opup_id: str, wait: Optional[int] = None) -> Dict[str, Any]:
        """GET /api/opups/<id>; `wait` (at most 25 s) long-polls for a change."""
        q = "" if not wait else "?wait=%d" % max(1, min(MAX_POLL_S, int(wait)))
        return self._call("GET", "/api/opups/%s%s" % (urllib.parse.quote(opup_id, safe=""), q),
                          timeout=self.timeout + (wait or 0))["opup"]

    def wait(self, opup_id: str, timeout_s: float, final: tuple = FINAL_STATES,
             clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
        """The record once its state is final, or as it stands when `timeout_s` runs out."""
        end = clock() + timeout_s
        while True:
            left = end - clock()
            try:
                rec = self.get(opup_id, wait=int(min(MAX_POLL_S, max(1, left))) if left > 1 else None)
            except ApiError as e:
                if e.status != 429:
                    raise
                sleep(min(max(e.retry_after or 5, 1), max(left, 0)))
                rec = None
            if rec is not None and rec.get("state") in final:
                return rec
            if clock() >= end:
                return rec if rec is not None else self.get(opup_id)

    def cancel(self, opup_id: str) -> Dict[str, Any]:
        return self._call("POST", "/api/opups/%s/cancel" % urllib.parse.quote(opup_id, safe=""), {})["opup"]

    def list(self, since_ms: Optional[int] = None, limit: Optional[int] = None) -> list:
        q = urllib.parse.urlencode({k: v for k, v in (("since_ms", since_ms), ("limit", limit)) if v is not None})
        return self._call("GET", "/api/opups" + ("?" + q if q else ""))["opups"]

    def keys(self):
        """The key set receipts are checked with (`keys_for`): popboll.com's, unless this client's base is a
        local test server. Fetched when first needed and cached."""
        if getattr(self, "_keyset", None) is None:
            self._keyset = keys_for(self.base)
        return self._keyset

    def grant(self) -> Dict[str, Any]:
        """GET /api/opups/grant: {sender: {kind, id, name}, sub, scope, granted_ms, floor, recipient_name?}."""
        return self._call("GET", "/api/opups/grant")


def start_link(name: str, base: str = BASE, opener: Optional[Callable] = None) -> Dict[str, Any]:
    """POST /api/oauth/device: {device_code, user_code, verification_uri, expires_in, interval} (§3.2)."""
    if not isinstance(name, str) or not 1 <= len(name) <= 40:
        raise UsageError("an agent's name is 1 to 40 characters")
    return _request("POST", check_base(base) + "/api/oauth/device",
                    form={"client_id": CLIENT_ID, "scope": "opups.send", "name": name}, opener=opener)


def poll_link(device_code: str, base: str = BASE, opener: Optional[Callable] = None) -> Dict[str, Any]:
    """One poll of POST /api/oauth/token. The token answer ({access_token, key_id, scope}) once linked;
    LinkPending("authorization_pending" | "slow_down") while waiting; ApiError for access_denied and
    expired_token."""
    try:
        return _request("POST", check_base(base) + "/api/oauth/token", opener=opener,
                        form={"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                              "device_code": device_code, "client_id": CLIENT_ID})
    except ApiError as e:
        if e.code in ("authorization_pending", "slow_down"):
            raise LinkPending(e.code) from None
        raise
