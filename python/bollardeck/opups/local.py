# SPDX-License-Identifier: Apache-2.0
"""
bollardeck.opups.local: an opup raised by a module on the device (popbollard docs/OPUPS.md §18.3).

    from bollardeck.opups import local
    o = local.raise_({"v": 1, "notice": {"title": "Kit loaded"}, "ttl_s": 120}, sender="examplelabs/tr-boll")
    answer = o.wait(timeout_s=120)      # the answer, or None when dismissed, declined, cancelled, expired or the wait ran out

The sender is `local:<name>`; the person allows or blocks it in their settings (it starts as "ask first"). Local
opups never leave the device, never reach the hub and get no receipts, so their level is `tap` and a local request
may not ask for more. They go through the device's files (OPUPS.md §17.4), under the data folder
($POPBOLLARD_DATA_DIR, or `data_dir`):

    <data>/opups/inbox/<id>.json      the record, written here (or by hams_sync for the person's other senders)
    <data>/opups/answer.<id>.json     {"id", "state", "answer"?}: written by whatever answered or ended it (the
                                      button daemon, touch, the remote page); `state` is one of OPUP_STATES' finals

A local record is an `opup` record without `to` (a local sender has no pairwise subject) and without receipts.
Standard library only; nothing here touches the network.
"""

import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from . import FINAL_STATES, answer_problems, content_hash, problems, subject_hash, ttl_bounds

__all__ = ["ENV_DATA_DIR", "Raised", "raise_", "inbox_dir", "answer_path"]

ENV_DATA_DIR = "POPBOLLARD_DATA_DIR"
NAME = re.compile(r"[a-z0-9][a-z0-9._/-]{0,63}\Z")
OPUP_ID = re.compile(r"opup_[0-9a-f]{16}\Z")


def _data(data_dir: Optional[os.PathLike]) -> Path:
    d = data_dir if data_dir is not None else os.environ.get(ENV_DATA_DIR)
    if not d:
        raise ValueError("no data folder: pass data_dir or set %s" % ENV_DATA_DIR)
    return Path(d)


def inbox_dir(data_dir: Optional[os.PathLike] = None) -> Path:
    return _data(data_dir) / "opups" / "inbox"


def answer_path(opup_id: str, data_dir: Optional[os.PathLike] = None) -> Path:
    if not isinstance(opup_id, str) or not OPUP_ID.match(opup_id):
        raise ValueError("an opup id is opup_ and 16 hex, not %r" % (opup_id,))
    return _data(data_dir) / "opups" / ("answer.%s.json" % opup_id)


def _write(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%s.tmp" % (path.name, secrets.token_hex(4)))
    tmp.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


class Raised:
    """A local opup that was raised: its `id`, its `record` and where it is."""

    def __init__(self, record: Dict[str, Any], data_dir: Path) -> None:
        self.record, self.id, self._data = record, record["id"], data_dir

    @property
    def path(self) -> Path:
        return self._data / "opups" / "inbox" / ("%s.json" % self.id)

    def state(self) -> str:
        """queued, or the final state written to its answer file (expired once its time has passed)."""
        p = answer_path(self.id, self._data)
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        if isinstance(doc, Mapping) and doc.get("id") == self.id and doc.get("state") in FINAL_STATES + ("shown",):
            return doc["state"]
        return "expired" if time.time() * 1000 >= self.record["expires_ms"] else "queued"

    def answer(self) -> Optional[Dict[str, Any]]:
        p = answer_path(self.id, self._data)
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if isinstance(doc, Mapping) and doc.get("id") == self.id and doc.get("state") == "answered":
            a = doc.get("answer")
            if isinstance(a, Mapping) and not answer_problems(self.record, a):
                return dict(a)
        return None                                 # an answer that does not fit the opup is no answer

    def wait(self, timeout_s: Optional[float] = None, poll_s: float = 0.25) -> Optional[Dict[str, Any]]:
        """The answer once the opup is answered; None when it ends otherwise or `timeout_s` passes first."""
        end = None if timeout_s is None else time.monotonic() + timeout_s
        while True:
            st = self.state()
            if st == "answered":
                return self.answer()
            if st in FINAL_STATES:
                return None
            if end is not None and time.monotonic() >= end:
                return None
            time.sleep(poll_s)

    def cancel(self) -> bool:
        """Withdraw it if it is still open: the inbox file goes and the answer file says cancelled."""
        if self.state() in FINAL_STATES:
            return False
        p = answer_path(self.id, self._data)
        try:                                        # only if nothing answered it meanwhile: never overwrite an answer
            fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"id": self.id, "state": "cancelled"}, f)
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        return True


def raise_(doc: Mapping[str, Any], sender: str, data_dir: Optional[os.PathLike] = None,
           now_ms: Optional[int] = None) -> Raised:
    """Put an opup in the device's inbox from the module `sender` (a name like "examplelabs/tr-boll"). `doc` is a
    send body (OPUPS.md §4); ValueError names every problem, and nothing is written."""
    if not isinstance(sender, str) or not NAME.match(sender):
        raise ValueError("sender is 1-64 of a-z 0-9 . _ / - starting with a letter or digit, not %r" % (sender,))
    found = problems(doc, "send", sender_kind="local")
    if isinstance(doc, Mapping) and doc.get("min_assurance", "tap") != "tap":
        found.append("/min_assurance: local opups get no receipts, so their level is tap")
    if isinstance(doc, Mapping) and "to" in doc:
        found.append("/to: a local opup is for the device's own people")
    if isinstance(doc, Mapping) and "callback_url" in doc:
        found.append("/callback_url: local opups never leave the device")
    if found:
        raise ValueError("not a local opup: " + "; ".join(found))
    data = _data(data_dir)
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    kind = doc.get("type", "notice")
    _lo, _hi, default = ttl_bounds(kind, "local")
    ttl = doc.get("ttl_s", default)
    record: Dict[str, Any] = {k: v for k, v in doc.items() if k != "min_assurance"}
    record.update(v=1, type=kind, id="opup_" + secrets.token_hex(8),
                  sender={"kind": "local", "id": "local:" + sender, "name": sender[:40]},
                  respoptions=doc.get("respoptions", {"kind": "ack"}), urgency=doc.get("urgency", "normal"),
                  ttl_s=ttl, created_ms=now, expires_ms=now + ttl * 1000, state="queued", need="tap")
    for k in ("details", "facts"):
        if not record.get(k):
            record.pop(k, None)
    if "subject" in record:
        record["subject_hash"] = subject_hash(record["subject"])
    record["content_hash"] = content_hash(record)
    _write(data / "opups" / "inbox" / ("%s.json" % record["id"]), record)
    return Raised(record, data)
