# SPDX-License-Identifier: Apache-2.0
"""
bollardeck.device.dock: what a dock tells a cart, and what a cart tells its dock (dock descriptor 2,
a draft for Bollard v2).

A dock is what a cart sits in: a Pairtree, a Pop Snipler, or something a third party builds. Each
slot of a dock has a small controller that is a USB device on its own cart's hub. The cart finds it
by the interface string of its CDC interface, `bollard-dock` (`PORT`), and the two talk in JSON
lines, one object per line, each with a `"t"` (the `dock-message` schema):

    from the dock   hello         the dock descriptor, sent every time the cart opens the port
                    swap_soon     the cart on screen is about to lose it: let go of the drive and any
                                  signing, then answer swap_ready (the dock swaps anyway after wait_ms)
                    swap          the screen moved; each cart gets its own slot
                    link          the other slot gained or lost a cart, or that cart opened or closed its port
                    display       the screen changed (powered or not)
                    other_colour  the other cart's colour, or null
                    knob          this cart's own knob turned: {"t": "knob", "knob": "volume", "delta": -2}
    from the cart   colour        {"t": "colour", "rgb": "#1e90ff"}: show it on my lamp and my knob's ring
                    swap_request  {"t": "swap_request"}: from the cart on screen, hand the screen over
                    swap_ready    the answer to swap_soon: I have let go

The dock's three buttons are not JSON: they stay key lines in the hal's grammar
(`bollardeck.device.hal.base.parse_key_line`), sent only to the cart on screen.

## Two carts in one dock

Both carts run everything: their bands play and sound (the dock sums them), and the cart that is not
shown keeps rendering, because the dock holds its video link up behind a copy of the screen's EDID.
So a cart cannot tell from its video whether anyone sees it. **`slot.active` is the only truth.** The
cart on screen has the screen and, on one bus that moves with it, the screen's touch, the dock's
security-key ports and (on a Pop Snipler) its drive; the three buttons and the Pop Snipler's force and
air events go to it alone. Each cart has its own knob, on screen or not. The first cart with a picture
to arrive is on screen (slot index 0 when both are in at power-up); a cart sending its picture up its
top port is never put on screen; a one-slot dock's cart always is. When the cart on screen leaves, the
other gets the screen with its `link` message.

**The swap** (the slot controllers run it, so the screen can be taken from a cart that has hung): a
press on a slot's lit lamp, or a `swap_request` from the cart on screen, starts it. The dock sends that
cart `swap_soon` and waits up to `SWAP_SOON_MS` for `swap_ready`, then swaps anyway; both carts get
`swap` with `by` "lamp" or "request". A lamp held `FORCE_HOLD_MS` swaps at once ("forced"). A
`swap_request` from the cart not on screen does not swap: it blinks that slot's lamp. Touch, keys and
the drive leave one cart and reach the other about a second after the swap, so treat a swap as
cancelling any signing in progress.

`slot.other` says what is in the other slot: `"empty"`, or `"unknown"` when a cart is there. A dock
cannot know who owns a cart, and nothing else is valid in that place, so a dock (or anything plugged
into a slot) can never claim that two carts are one person's. Whether they are is proved between the
two carts over the link and kept by the carts themselves, never in a descriptor. A cart drops that
proof whenever `peer_may_have_changed(msg)` says so: at every `link` and every `hello`.

## The values

    from bollardeck.device import dock
    dock.problems({"v": 2, "class": "speaker", "charge_w": 8})     # [] : fine
    dock.NO_DOCK                      # {"v": 2, "class": "none"}: nothing on the Bollport (pocket)
    dock.PLAIN                        # {"v": 2, "class": "plain"}: a hub or screen with no descriptor (TV)
    dock.charge_budget_w(desc)        # P4: what the cart may draw to charge; 5 W when a dock says nothing
    dock.role_for(desc)               # "primary", "tv" or "pocket"; "guest" when the cart is a USB device
    dock.is_active(desc)              # is this cart the one the dock shows?

    msg = dock.parse_line(raw)        # a JSON line or a key line, as a dict; None for neither
    desc = dock.apply(desc, msg)      # the descriptor after a hello, swap, link or display
    port.write(dock.line(dock.colour("#1E90FF")))

"none" and "plain" are never sent by a dock: the cart makes them for itself. `SimDock` is a dock
with one or two slots and no transport, for tests and simulators.

Not here yet: the `Dock` protocol as a transport (`AVAILABLE` is False and `WAITS_ON` says why),
EJECT, and the C header's structs.
"""

import copy
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .. import constants as _c
from .. import schema as _schema
from .hal.base import key_line as _key_line
from .hal.base import parse_key_line as _parse_key_line

__all__ = ["AVAILABLE", "WAITS_ON", "VERSION", "PORT", "DOCK_CLASSES", "CART_MADE_CLASSES", "NO_DOCK", "PLAIN",
           "DEFAULT_CHARGE_W", "FROM_DOCK", "FROM_CART", "SLOT_OTHERS", "LINK_VIAS",
           "SWAP_BY", "SWAP_TRIGGERS", "SWAP_WAIT_MS", "SWAP_SOON_MS", "FORCE_HOLD_MS", "KNOB_DELTA_MAX", "ART_W", "ART_H", "MAX_LINE",
           "problems", "message_problems", "is_dock", "charge_budget_w", "role_for", "is_active", "other",
           "hello", "descriptor", "apply", "peer_may_have_changed", "parse_line", "line", "knob", "colour",
           "swap_request", "swap_ready", "suggest_art", "SimDock"]

AVAILABLE = False
WAITS_ON = ("Bollard v2 (the normative dock descriptor)",
            "a dock's firmware: no slot controller speaks these messages yet")

VERSION = 2
PORT = _c.DOCK_PORT                         # "bollard-dock"
DOCK_CLASSES = ("speaker", "screen")        # what a dock sends
CART_MADE_CLASSES = ("none", "plain")       # what the cart makes for itself: no dock, a dock that said nothing
NO_DOCK = {"v": VERSION, "class": "none"}
PLAIN = {"v": VERSION, "class": "plain"}
DEFAULT_CHARGE_W = 5.0                      # rule P4: a dock that states no budget allows 5 W

FROM_DOCK = tuple(_c.DOCK_FROM_DOCK)        # hello, swap, link, display, knob
FROM_CART = tuple(_c.DOCK_FROM_CART)        # colour, swap_request
SLOT_OTHERS = tuple(_c.DOCK_SLOT_OTHERS)   # "empty", "unknown": all a dock can know about the other slot
LINK_VIAS = tuple(_c.DOCK_LINK_VIAS)
SWAP_BY = tuple(_c.DOCK_SWAP_BY)
SWAP_TRIGGERS = ("lamp", "request", "forced")
SWAP_WAIT_MS = _c.DOCK_SWAP_WAIT_MS
SWAP_SOON_MS = _c.DOCK_SWAP_SOON_MS
FORCE_HOLD_MS = _c.DOCK_FORCE_HOLD_MS
KNOB_DELTA_MAX = _c.DOCK_KNOB_DELTA_MAX
ART_W, ART_H = _c.DOCK_ART["w"], _c.DOCK_ART["h"]
MAX_LINE = 65536                            # bytes, the newline included
MAX_DEPTH = 64                              # objects and arrays inside one another, in a line
MAX_SAFE_INT = 2 ** 53 - 1                  # the largest whole number every reader holds exactly


def _text(found: List[Any]) -> List[str]:
    return ["%s: %s" % (p.pointer or "(document)", p.message) for p in found]


def _numbers(value: Any) -> List[str]:
    """Numbers no reader can share: not finite, or whole and beyond MAX_SAFE_INT either way (a
    JavaScript reader would round it). Anywhere in the document, members the schema does not name
    included."""
    out: List[str] = []
    stack = [("", value)]
    while stack:
        at, v = stack.pop()
        if isinstance(v, bool):
            continue
        if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
            out.append("%s: %r is not a finite number" % (at or "(document)", v))
        elif isinstance(v, (int, float)) and abs(v) > MAX_SAFE_INT and float(v).is_integer():
            out.append("%s: %r is beyond %d either way" % (at or "(document)", v, MAX_SAFE_INT))
        elif isinstance(v, Mapping):
            stack.extend(("%s/%s" % (at, str(k).replace("~", "~0").replace("/", "~1")), x) for k, x in v.items())
        elif isinstance(v, (list, tuple)):
            stack.extend(("%s/%d" % (at, k), x) for k, x in enumerate(v))
    return sorted(out)


def problems(desc: Any) -> List[str]:
    """Every reason a document is not a dock descriptor ([] = fine), as text."""
    return _text(_schema.validate("dock-descriptor", desc)) + _numbers(desc)


def message_problems(msg: Any, sender: Optional[str] = None) -> List[str]:
    """Every reason `msg` is not a message on a bollard-dock port ([] = fine), as text. With
    sender "dock" or "cart", a message that side never sends is a problem too."""
    if sender not in (None, "dock", "cart"):
        raise ValueError("sender is 'dock', 'cart' or None, not %r" % (sender,))
    out = _text(_schema.validate("dock-message", msg)) + _numbers(msg)
    if sender and not out:
        allowed = FROM_DOCK if sender == "dock" else FROM_CART
        if msg["t"] not in allowed:
            out.append("/t: a %s does not send %r" % (sender, msg["t"]))
    return out


def is_dock(desc: Optional[Mapping[str, Any]]) -> bool:
    """Is this a dock that described itself (not none, not plain, not missing)?"""
    return isinstance(desc, Mapping) and desc.get("class") in DOCK_CLASSES


def charge_budget_w(desc: Optional[Mapping[str, Any]]) -> float:
    """What the cart may draw to charge its own battery here (spec v0.3 rule P4): the dock's
    charge_w, or DEFAULT_CHARGE_W when a dock or a plain hub states none; 0 with nothing on the
    Bollport (the cart then charges only from its side port)."""
    if not isinstance(desc, Mapping) or desc.get("class") == "none":
        return 0.0
    w = desc.get("charge_w")
    if isinstance(w, bool) or not isinstance(w, (int, float)) or w != w or w < 0:
        return DEFAULT_CHARGE_W
    return float(w)


def role_for(desc: Optional[Mapping[str, Any]], usb_device: bool = False) -> str:
    """The cart role for what is on the Bollport (spec v0.3 §5.3): "guest" when the cart was given
    the USB device role behind another host (it learns that from USB, not from a descriptor; no Pop
    Boll dock does this since descriptor 2); else "primary" in a dock that described itself,
    whichever slot it is in (`is_active` says whether it is the one shown), "tv" with a plain hub or
    screen, "pocket" with nothing (no descriptor at all reads as nothing)."""
    if usb_device:
        return "guest"
    if is_dock(desc):
        return "primary"
    if isinstance(desc, Mapping) and desc.get("class") == "plain":
        return "tv"
    return "pocket"


def is_active(desc: Optional[Mapping[str, Any]]) -> bool:
    """Is this cart the one the dock shows, with the screen's touch and the dock's buttons? True in
    a dock that gives no slot (one cart, nothing to share) and on a plain hub or screen; False with
    nothing on the Bollport; else the dock's slot.active."""
    if not isinstance(desc, Mapping) or desc.get("class") not in DOCK_CLASSES + ("plain",):
        return False
    slot = desc.get("slot")
    if not isinstance(slot, Mapping):
        return True
    return slot.get("active") is True


def other(desc: Optional[Mapping[str, Any]]) -> str:
    """What is in the other slot: one of SLOT_OTHERS. "empty" when the dock gives no slot."""
    slot = desc.get("slot") if isinstance(desc, Mapping) else None
    value = slot.get("other") if isinstance(slot, Mapping) else None
    return value if value in SLOT_OTHERS else "empty"


def hello(desc: Mapping[str, Any]) -> Dict[str, Any]:
    """The hello line's object for a descriptor: the descriptor with "t": "hello"."""
    return dict(copy.deepcopy(dict(desc)), t="hello")


def descriptor(msg: Mapping[str, Any]) -> Dict[str, Any]:
    """The descriptor a hello carries: the hello without "t"."""
    out = copy.deepcopy(dict(msg))
    out.pop("t", None)
    return out


def apply(desc: Optional[Mapping[str, Any]], msg: Any) -> Optional[Dict[str, Any]]:
    """The descriptor after a message from the dock, as a new dict (`desc` is not changed).

    hello replaces everything. swap replaces slot. link replaces link and slot. display replaces
    display. other_colour sets (or, with null, removes) slot.other_colour while a cart is in the other
    slot. Any other message (swap_soon, knob, a key line, anything from a cart), a message that fails
    `message_problems`, anything but a hello before the dock has described itself, and a swap or
    link that gives another slot index than the descriptor's (a cart changes slots only by leaving,
    which closes its port) leave the descriptor as it was."""
    before = copy.deepcopy(dict(desc)) if isinstance(desc, Mapping) else None
    if not isinstance(msg, Mapping) or message_problems(msg, "dock"):
        return before
    kind = msg["t"]
    if kind == "hello":
        return descriptor(msg)
    if not is_dock(before) or kind not in ("swap", "link", "display", "other_colour"):
        return before
    out = before
    if kind == "display":
        out["display"] = copy.deepcopy(dict(msg["display"]))
        return out
    if kind == "other_colour":
        held = out.get("slot")
        if isinstance(held, dict) and held.get("other") == "unknown":
            if msg["rgb"] is None:
                held.pop("other_colour", None)
            else:
                held["other_colour"] = msg["rgb"]
        return out
    held = out.get("slot")
    if not isinstance(held, Mapping) or held.get("index") != msg["slot"]["index"]:
        return out
    if kind == "link":
        out["link"] = copy.deepcopy(dict(msg["link"]))
    out["slot"] = copy.deepcopy(dict(msg["slot"]))
    return out


def peer_may_have_changed(msg: Any) -> bool:
    """Must a cart drop what it has proved about the cart in the other slot? True for a hello and
    for every link message (a cart came or went, or opened or closed its port: it may be another
    cart now), whether or not the message is valid; False for anything else. The proof itself
    lives with the carts, never in a descriptor."""
    return isinstance(msg, Mapping) and msg.get("t") in ("hello", "link")


def parse_line(raw: Any) -> Optional[Dict[str, Any]]:
    """One line off a bollard-dock port, as a message: a JSON object with a string "t", or a key
    line as the hal reads it ({"t": "key", ...}). None for anything else: blank, longer than
    MAX_LINE bytes, not UTF-8 (a byte order mark is a character, not dropped), not strict JSON
    (NaN and Infinity are not), nested deeper than MAX_DEPTH, holding a number that is not finite or
    is whole and beyond MAX_SAFE_INT, not an object, no "t", or a key line with anything but ASCII
    digits and nothing after its times. Only spaces, tabs, CR and LF around a line are dropped. It
    does not check the message otherwise (that is `message_problems`), and never raises."""
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MAX_LINE:
            return None
        try:
            raw = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str) or len(raw.encode("utf-8", "surrogatepass")) > MAX_LINE:
        return None
    text = raw.strip(_SPACE)
    if text.startswith("{"):
        if _too_deep(text):
            return None
        try:
            doc = json.loads(text, parse_constant=_no_constant, parse_int=_int, parse_float=_float)
        except (ValueError, RecursionError):
            return None
        return doc if isinstance(doc, dict) and isinstance(doc.get("t"), str) else None
    if not _KEY_LINE.match(text):
        return None
    ev = _parse_key_line(text)
    return dict(ev) if ev is not None else None


_SPACE = " \t\r\n"
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
# The key lines a dock writes, exactly: a button, then "down" and an optional time, or a hold and an
# optional release time; at most 15 ASCII digits each (every reader holds them exactly), and nothing
# after, so every reader agrees.
_KEY_LINE = re.compile(r"[123](?:[ \t]+down(?:[ \t]+[0-9]{1,15})?|[ \t]+[0-9]{1,15}(?:[ \t]+[0-9]{1,15})?)\Z")


def _no_constant(name: str) -> Any:
    raise ValueError("%s is not JSON" % name)


def _int(text: str) -> int:
    value = int(text)                       # Python's own digit limit raises ValueError too
    if abs(value) > MAX_SAFE_INT:
        raise ValueError("a whole number beyond %d" % MAX_SAFE_INT)
    return value


def _float(text: str) -> float:
    value = float(text)
    if value != value or value in (float("inf"), float("-inf")) or (abs(value) > MAX_SAFE_INT and value.is_integer()):
        raise ValueError("a number no reader can share: %s" % text)
    return value


def _too_deep(text: str) -> bool:
    """More than MAX_DEPTH objects and arrays inside one another, counted outside strings, before
    any parser recurses into them."""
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


def line(msg: Mapping[str, Any]) -> str:
    """A message as the line to write: compact JSON and a newline, with a lone surrogate escaped as
    JavaScript's JSON.stringify escapes it. Raises ValueError for a message that fails
    `message_problems`, or a line longer than MAX_LINE bytes. Another reader's line for the same
    message may differ in spelling (2.0 and 2), never in what `parse_line` gives back."""
    found = message_problems(msg)
    if found:
        raise ValueError("not a dock message: " + "; ".join(found))
    text = json.dumps(msg, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    text = _LONE_SURROGATE.sub(lambda m: "\\u%04x" % ord(m.group()), text)
    if len(text.encode("utf-8")) > MAX_LINE:
        raise ValueError("a dock message is at most %d bytes" % MAX_LINE)
    return text


def knob(delta: int, name: str = "volume", t_ms: Optional[int] = None) -> Dict[str, Any]:
    """A knob message: `delta` detents, clockwise positive, 1 to KNOB_DELTA_MAX either way."""
    if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0 or abs(delta) > KNOB_DELTA_MAX:
        raise ValueError("delta is a whole number of detents, 1 to %d either way, not %r" % (KNOB_DELTA_MAX, delta))
    msg: Dict[str, Any] = {"t": "knob", "knob": name, "delta": delta}
    if t_ms is not None:
        msg["t_ms"] = t_ms
    found = message_problems(msg)
    if found:
        raise ValueError("; ".join(found))
    return msg


def colour(rgb: str) -> Dict[str, Any]:
    """A colour message, "#rrggbb" in lower case."""
    msg = {"t": "colour", "rgb": rgb.lower() if isinstance(rgb, str) else rgb}
    if message_problems(msg):
        raise ValueError("a colour is #rrggbb, not %r" % (rgb,))
    return msg


def swap_ready() -> Dict[str, Any]:
    """The answer to swap_soon: this cart has let go of the drive and any signing; swap now."""
    return {"t": "swap_ready"}


def swap_request() -> Dict[str, Any]:
    """From the cart on screen: hand the screen to the other cart. The answer is swap_soon (or a swap)
    within SWAP_WAIT_MS, or nothing: the dock does not answer a refusal. From the cart not on screen it
    only blinks that slot's lamp, for a person to press."""
    return {"t": "swap_request"}


def suggest_art(w: int, h: int, scale: Optional[int] = None, art_w: int = ART_W, art_h: int = ART_H) -> Dict[str, int]:
    """Where art of art_w x art_h goes on a w x h picture: centred, at `scale` or else the largest
    whole-number scale that fits. {"x", "y", "scale"}; ValueError when it does not fit."""
    for v in (w, h, art_w, art_h) + (() if scale is None else (scale,)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise ValueError("sizes and scales are whole numbers of at least 1, not %r" % (v,))
    s = min(w // art_w, h // art_h) if scale is None else scale
    if s < 1 or art_w * s > w or art_h * s > h:
        raise ValueError("%d x %d art at scale %d does not fit %d x %d" % (art_w, art_h, max(s, 1), w, h))
    return {"x": (w - art_w * s) // 2, "y": (h - art_h * s) // 2, "scale": s}


class SimDock:
    """A dock with one or two slots and no transport: what its slot controllers would send each
    cart, for tests and simulators. Nothing here touches a device.

        d = SimDock(seated=(0, 1))          # a two-slot speaker dock with a 1024 x 600 touch screen, both carts in
        d.open_port(0); d.open_port(1)      # the carts open bollard-dock: each gets a hello
        d.press_lamp(1)                     # cart 0 (on screen) gets swap_soon
        d.receive(0, dock.line(dock.swap_ready()))   # ...answers: both carts get swap (by "lamp")
        d.press_lamp(0, hold_ms=2000)       # forced: swap at once, no swap_soon
        d.turn(1, -3)                       # cart 1 gets {"t": "knob", "knob": "volume", "delta": -3}
        d.receive(0, '{"t":"colour","rgb":"#1e90ff"}')   # cart 1 gets other_colour
        d.lamps()                           # {0: {"rgb": "#1e90ff", "lit": False, "blink": False}, 1: {...}}

    Time is the simulator's (`tick(ms)`): a swap_soon not answered within SWAP_SOON_MS swaps anyway.
    Messages for a cart whose port is closed are dropped, as a real port drops them (closing a port
    drops what was waiting too): the hello sent when it opens says everything. A cart whose port is
    closed cannot send. The rules are the ones this module states: the first cart with a picture to
    arrive is on screen, and `seated=(0, 1)` powers the dock up with both in, slot 0 on screen; when
    the cart on screen leaves, the other gets the screen with its link message; a cart with no
    picture is never on screen; a one-slot dock's cart always is; buttons go to the cart on screen
    and each knob to its own. Bad slot numbers, turns of 0 and displays that fail the schema raise
    ValueError."""

    def __init__(self, cls: str = "speaker", slots: int = 2, model: str = "Sim dock", fw: str = "sim",
                 display: Optional[Mapping[str, Any]] = None, via: str = "bridge",
                 knobs: Sequence[str] = ("volume",), swap: Sequence[str] = SWAP_TRIGGERS,
                 charge_w: float = DEFAULT_CHARGE_W, seated: Sequence[int] = ()) -> None:
        if cls not in DOCK_CLASSES or slots not in (1, 2) or via not in LINK_VIAS:
            raise ValueError("a SimDock is a speaker or screen dock with 1 or 2 slots and a bridge or relay link")
        if any(t not in SWAP_TRIGGERS for t in swap):
            raise ValueError("swap triggers are %s" % ", ".join(SWAP_TRIGGERS))
        self.cls, self.slots, self.model, self.fw = cls, slots, model, fw
        self.display = copy.deepcopy(dict(display)) if display is not None else {"w": 1024, "h": 600, "touch": True, "on": True}
        self.via, self.knobs, self.swap, self.charge_w = via, list(knobs), list(swap), charge_w
        self.seated = [False] * slots
        self.picture = [False] * slots
        self.opened = [False] * slots
        self.colours: List[Optional[str]] = [None] * slots
        self.blinking = [False] * slots
        self.active: Optional[int] = None
        self.pending: Optional[Dict[str, Any]] = None       # a swap waiting for swap_ready: {"by", "until_ms"}
        self.now_ms = 0
        self.outbox: List[List[Dict[str, Any]]] = [[] for _ in range(slots)]
        self._check_display(self.display)
        for i in sorted(seated):                # power-up with carts already in: slot 0 first
            self.seat(i)

    def _index(self, i: Any) -> int:
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < self.slots:
            raise ValueError("this dock's slots are %s, not %r" % (list(range(self.slots)), i))
        return i

    @staticmethod
    def _check_display(display: Mapping[str, Any]) -> None:
        found = message_problems({"t": "display", "display": display})
        if found:
            raise ValueError("not a display: " + "; ".join(found))

    # ── what each cart is told ───────────────────────────────────────────────────────────────

    def _other_index(self, i: int) -> Optional[int]:
        return None if self.slots == 1 else 1 - i

    def _slot(self, i: int) -> Dict[str, Any]:
        j = self._other_index(i)
        there = j is not None and self.seated[j]
        slot: Dict[str, Any] = {"index": i, "active": self.active == i, "other": "unknown" if there else "empty"}
        if there and self.colours[j]:
            slot["other_colour"] = self.colours[j]
        return slot

    def _link(self, i: int) -> Dict[str, Any]:
        j = self._other_index(i)
        return {"via": self.via, "up": j is not None and self.seated[j] and self.opened[j]}

    def descriptor_for(self, i: int) -> Dict[str, Any]:
        """The descriptor the dock's slot i controller sends its cart."""
        desc: Dict[str, Any] = {
            "v": VERSION, "class": self.cls, "model": self.model, "fw": self.fw,
            "slots": [{"index": k, "occupied": self.seated[k]} for k in range(self.slots)],
            "charge_w": self.charge_w, "inputs": ["buttons", "encoder"] if self.knobs else ["buttons"],
            "display": copy.deepcopy(self.display), "knobs": list(self.knobs)}
        if self.slots == 2:
            desc.update(slot=self._slot(i), link=self._link(i), swap=list(self.swap))
        return desc

    def _send(self, i: int, msg: Dict[str, Any]) -> None:
        if self.opened[i]:
            self.outbox[i].append(msg)

    def _send_link(self, i: Optional[int]) -> None:
        if i is not None and self.seated[i]:
            self._send(i, {"t": "link", "link": self._link(i), "slot": self._slot(i)})

    def drain(self, i: int) -> List[Dict[str, Any]]:
        """The messages sent to the cart in slot i since the last drain."""
        out, self.outbox[i] = self.outbox[i], []
        return out

    # ── carts coming and going ───────────────────────────────────────────────────────────────

    def seat(self, i: int, picture: bool = True) -> None:
        """A cart arrives in slot i. picture=False: it sends its video up its top port instead."""
        if self.seated[self._index(i)]:
            return
        self.seated[i], self.picture[i] = True, bool(picture)
        if self.active is None and (picture or self.slots == 1):
            self.active = i
        self._send_link(self._other_index(i))

    def open_port(self, i: int) -> None:
        """The cart in slot i opens bollard-dock (DTR rises): it gets a hello."""
        if not self.seated[self._index(i)]:
            raise ValueError("no cart in slot %d" % i)
        self.opened[i] = True
        self._send(i, hello(self.descriptor_for(i)))
        self._send_link(self._other_index(i))

    def close_port(self, i: int) -> None:
        """The cart in slot i closes bollard-dock: what was waiting for it is dropped."""
        if self.opened[self._index(i)]:
            self.opened[i] = False
            self.outbox[i] = []
            self._send_link(self._other_index(i))

    def leave(self, i: int) -> None:
        """The cart in slot i is pulled out. If it was on screen, the other gets the screen with its link
        message (no swap message: nothing was asked)."""
        if not self.seated[self._index(i)]:
            return
        self.seated[i] = self.opened[i] = self.picture[i] = self.blinking[i] = False
        self.colours[i] = None
        self.outbox[i] = []
        self.pending = None
        j = self._other_index(i)
        if self.active == i:
            self.active = j if j is not None and self.seated[j] and self.picture[j] else None
        self._send_link(j)

    # ── the swap ─────────────────────────────────────────────────────────────────────────────

    def _can_swap(self) -> bool:
        if self.slots == 1 or self.active is None:
            return False
        j = 1 - self.active
        return self.seated[j] and self.picture[j]

    def _complete(self, by: str) -> None:
        self.pending = None
        self.active = 1 - self.active
        self.blinking = [False] * self.slots
        for k in range(self.slots):
            if self.seated[k]:
                self._send(k, {"t": "swap", "by": by, "slot": self._slot(k)})

    def _start(self, by: str) -> bool:
        if not self._can_swap():
            return False
        if self.pending is not None:
            return True
        if not self.opened[self.active]:                    # no one to warn: swap now
            self._complete(by)
            return True
        self.pending = {"by": by, "until_ms": self.now_ms + SWAP_SOON_MS}
        self._send(self.active, {"t": "swap_soon", "by": by, "wait_ms": SWAP_SOON_MS})
        return True

    def press_lamp(self, i: int, hold_ms: int = 150) -> bool:
        """A press on slot i's lamp. Held FORCE_HOLD_MS or longer, it swaps at once ("forced"); else it starts a
        swap ("lamp"): the cart on screen gets swap_soon. True when a swap started or happened."""
        self._index(i)
        self.blinking[i] = False
        if hold_ms >= FORCE_HOLD_MS and "forced" in self.swap:
            if not self._can_swap():
                return False
            self._complete("forced")
            return True
        return "lamp" in self.swap and self._start("lamp")

    def tick(self, ms: int) -> None:
        """Let `ms` of the dock's time pass: a swap_soon not answered in time swaps anyway."""
        self.now_ms += ms
        if self.pending is not None and self.now_ms >= self.pending["until_ms"]:
            self._complete(self.pending["by"])

    # ── controls ─────────────────────────────────────────────────────────────────────────────

    def turn(self, i: int, delta: int, name: str = "volume") -> None:
        """Slot i's knob turns `delta` detents; a big turn goes as several messages. The cart gets it on
        screen or not."""
        self._index(i)
        if name not in self.knobs:
            raise ValueError("this dock has no knob %r" % (name,))
        if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
            raise ValueError("delta is a whole number of detents, never 0, not %r" % (delta,))
        sign = 1 if delta > 0 else -1
        left = abs(delta)
        while left > 0:
            step = min(left, KNOB_DELTA_MAX)
            self._send(i, knob(sign * step, name))
            left -= step

    def press(self, button: int, hold_ms: int, release_ms: Optional[int] = None) -> Optional[str]:
        """A press of one of the dock's three buttons: the key line, sent to the cart on screen only.
        None when no cart is on screen."""
        text = _key_line(button, hold_ms, release_ms)
        if self.active is None:
            return None
        self._send(self.active, dict(_parse_key_line(text)))
        return text

    def set_display(self, **changes: Any) -> None:
        """Change the screen (on=False, ...): every open cart gets a display message. ValueError, and no
        change, when the new display fails the schema."""
        display = dict(self.display, **copy.deepcopy(changes))
        self._check_display(display)
        self.display = display
        for k in range(self.slots):
            if self.seated[k]:
                self._send(k, {"t": "display", "display": copy.deepcopy(self.display)})

    def receive(self, i: int, raw: Any) -> bool:
        """A line (or message) from the cart in slot i. True when the dock acted on it (a colour shown, a
        swap started or finished, a lamp set blinking)."""
        msg = parse_line(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
        if not self.opened[self._index(i)] or not isinstance(msg, Mapping) or message_problems(msg, "cart"):
            return False
        kind = msg["t"]
        if kind == "colour":
            self.colours[i] = msg["rgb"].lower()
            j = self._other_index(i)
            if j is not None and self.seated[j]:
                self._send(j, {"t": "other_colour", "rgb": self.colours[i]})
            return True
        if kind == "swap_ready":
            if self.pending is None or self.active != i:
                return False
            self._complete(self.pending["by"])
            return True
        if self.active != i:                                # swap_request from the cart not on screen
            if self.slots == 2 and self.active is not None:
                self.blinking[i] = True
                return True
            return False
        return "request" in self.swap and self._start("request")

    def lamps(self) -> Dict[int, Dict[str, Any]]:
        """Each slot's lamp (and the ring under its knob): the cart's colour (None until it says one), lit
        while that cart is on screen, blinking while it asks for the screen."""
        return {k: {"rgb": self.colours[k], "lit": self.active == k, "blink": self.blinking[k]} for k in range(self.slots)}
