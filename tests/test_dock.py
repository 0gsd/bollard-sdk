# SPDX-License-Identifier: Apache-2.0
"""bollardeck.device.dock: the dock link of dock descriptor 2. The behaviour vectors in
conformance/dock/behaviour.json are the contract the JavaScript twin (js/bollardeck.dock.js) is held
to as well; the schema vectors are run in tests/test_schemas.py."""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from bollardeck import constants  # noqa: E402
from bollardeck.device import dock  # noqa: E402

BEHAVIOUR = json.loads((ROOT / "conformance" / "dock" / "behaviour.json").read_text(encoding="utf-8"))
PAIRTREE = json.loads((ROOT / "conformance" / "dock-descriptor" / "valid" / "pairtree.json").read_text(encoding="utf-8"))


class Vectors(unittest.TestCase):
    def test_apply(self):
        for v in BEHAVIOUR["apply"]:
            with self.subTest(v["name"]):
                before = json.loads(json.dumps(v["desc"]))
                self.assertEqual(dock.apply(v["desc"], v["msg"]), v["want"])
                self.assertEqual(v["desc"], before, "apply changed its argument")

    def test_peer(self):
        for v in BEHAVIOUR["peer"]:
            with self.subTest(v["why"]):
                self.assertIs(dock.peer_may_have_changed(v["msg"]), v["want"])

    def test_active(self):
        for v in BEHAVIOUR["active"]:
            with self.subTest(v["why"]):
                self.assertEqual({"active": dock.is_active(v["desc"]), "other": dock.other(v["desc"])}, v["want"])

    def test_lines(self):
        for v in BEHAVIOUR["lines"]:
            with self.subTest(v["line"]):
                self.assertEqual(dock.parse_line(v["line"]), v["want"])
                self.assertEqual(dock.parse_line(v["line"].encode("utf-8")), v["want"])

    def test_art(self):
        for v in BEHAVIOUR["art"]:
            with self.subTest(v):
                if v["want"] is None:
                    with self.assertRaises(ValueError):
                        dock.suggest_art(v["w"], v["h"], v["scale"])
                else:
                    self.assertEqual(dock.suggest_art(v["w"], v["h"], v["scale"]), v["want"])

    def test_every_vector_is_explained(self):
        for kind in ("apply", "peer", "active", "lines", "art"):
            self.assertTrue(BEHAVIOUR[kind])
            for v in BEHAVIOUR[kind]:
                self.assertTrue(v.get("why"), v)


class Values(unittest.TestCase):
    def test_the_constants_are_the_ones_the_module_uses(self):
        self.assertEqual(dock.PORT, "bollard-dock")
        self.assertEqual(dock.FROM_DOCK, tuple(constants.DOCK_FROM_DOCK))
        self.assertEqual(dock.FROM_CART, tuple(constants.DOCK_FROM_CART))
        self.assertEqual(dock.SLOT_OTHERS, ("empty", "unknown"))
        self.assertEqual((dock.ART_W, dock.ART_H), (150, 100))
        schema = json.loads((ROOT / "schema" / "dock-message.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["t"]["enum"], list(dock.FROM_DOCK + dock.FROM_CART))

    def test_the_c_header_agrees(self):
        import re
        header = (ROOT / "c" / "bollardeck.h").read_text(encoding="utf-8")
        values = dict(re.findall(r"#define (BOLLARDECK_DOCK_\w+) (\S+)", header))
        self.assertEqual(values, {
            "BOLLARDECK_DOCK_PORT": '"%s"' % dock.PORT, "BOLLARDECK_DOCK_DESCRIPTOR_VERSION": str(dock.VERSION),
            "BOLLARDECK_DOCK_MAX_LINE": str(dock.MAX_LINE), "BOLLARDECK_DOCK_KNOB_DELTA_MAX": str(dock.KNOB_DELTA_MAX),
            "BOLLARDECK_DOCK_SWAP_WAIT_MS": str(dock.SWAP_WAIT_MS), "BOLLARDECK_DOCK_SWAP_SOON_MS": str(dock.SWAP_SOON_MS),
            "BOLLARDECK_DOCK_FORCE_HOLD_MS": str(dock.FORCE_HOLD_MS)})
        for t in dock.FROM_DOCK + dock.FROM_CART:
            self.assertIn(t, header)

    def test_a_sender_sends_only_its_own_messages(self):
        self.assertEqual(dock.message_problems(dock.colour("#000000"), "cart"), [])
        self.assertTrue(dock.message_problems(dock.colour("#000000"), "dock"))
        self.assertTrue(dock.message_problems(dock.knob(1), "cart"))
        self.assertEqual(dock.message_problems(dock.knob(1), "dock"), [])
        with self.assertRaises(ValueError):
            dock.message_problems({"t": "knob"}, "hub")

    def test_builders(self):
        self.assertEqual(dock.knob(-3), {"t": "knob", "knob": "volume", "delta": -3})
        self.assertEqual(dock.knob(1, t_ms=40), {"t": "knob", "knob": "volume", "delta": 1, "t_ms": 40})
        for bad in (0, 128, -128, 1.0, True, "1"):
            with self.assertRaises(ValueError):
                dock.knob(bad)
        with self.assertRaises(ValueError):
            dock.knob(1, "Volume")
        self.assertEqual(dock.colour("#1E90FF"), {"t": "colour", "rgb": "#1e90ff"})
        for bad in ("blue", "#0af", None):
            with self.assertRaises(ValueError):
                dock.colour(bad)
        self.assertEqual(dock.line(dock.swap_request()), '{"t":"swap_request"}\n')
        with self.assertRaises(ValueError):
            dock.line({"t": "knob", "knob": "volume", "delta": 0})
        self.assertEqual(dock.parse_line(dock.line(dock.knob(5))), dock.knob(5))

    def test_hello_and_descriptor_are_inverse(self):
        msg = dock.hello(PAIRTREE)
        self.assertEqual(msg["t"], "hello")
        self.assertNotIn("t", PAIRTREE)
        self.assertEqual(dock.message_problems(msg, "dock"), [])
        self.assertEqual(dock.descriptor(msg), PAIRTREE)

    def test_who_is_seen(self):
        self.assertTrue(dock.is_active(PAIRTREE | {"slot": {"index": 0, "active": True, "other": "empty"}}))
        self.assertFalse(dock.is_active(PAIRTREE))                  # the pairtree vector is the unseen cart
        self.assertTrue(dock.is_active({"v": 2, "class": "speaker"}))   # one slot: nothing to share
        self.assertTrue(dock.is_active(dock.PLAIN))
        self.assertFalse(dock.is_active(dock.NO_DOCK))
        self.assertFalse(dock.is_active(None))
        self.assertEqual(dock.other(PAIRTREE), "unknown")
        self.assertEqual(dock.other({"v": 2, "class": "speaker"}), "empty")

    def test_no_dock_can_say_two_carts_are_one_persons(self):
        # A dock is in the threat model: anything can be plugged into a slot. If a descriptor could
        # carry "same_person", a rogue dock could grant what only the carts' own proof may grant.
        for other in ("same_person", "other_person", "guest", ""):
            slot = {"index": 1, "active": False, "other": other}
            self.assertTrue(dock.problems(PAIRTREE | {"slot": slot}), other)
            for msg in (dock.hello(PAIRTREE | {"slot": slot}), {"t": "swap", "by": "button", "slot": slot},
                        {"t": "link", "link": {"via": "bridge", "up": True}, "slot": slot}):
                self.assertTrue(dock.message_problems(msg, "dock"), (other, msg["t"]))
                self.assertEqual(dock.apply(PAIRTREE, msg), PAIRTREE)
        self.assertFalse(hasattr(dock, "with_verdict"))

    def test_parse_line_never_raises(self):
        deep = '{"t":"a","x":' + "[" * 30000 + "]" * 30000 + "}"
        for raw in (None, 7, b"\xff\xfe", "x" * 70000, b"{" * 70000, "{" + "[" * 5000 + "}", deep, deep.encode()):
            self.assertIsNone(dock.parse_line(raw))

    def test_numbers_every_reader_holds(self):
        self.assertTrue(dock.message_problems({"t": "knob", "knob": "volume", "delta": 1, "x": float("nan")}))
        self.assertTrue(dock.problems({"v": 2, "class": "speaker", "x": [2 ** 53]}))
        self.assertEqual(dock.problems({"v": 2, "class": "speaker", "x": [2 ** 53 - 1, 2.5]}), [])
        with self.assertRaises(ValueError):
            dock.line(dock.hello({"v": 2, "class": "speaker", "x": float("inf")}))
        self.assertEqual(dock.line({"t": "hello", "v": 2, "class": "speaker", "model": "\ud800"}),
                         '{"t":"hello","v":2,"class":"speaker","model":"\\ud800"}\n')

    def test_anything_but_a_mapping_is_nothing_on_the_bollport(self):
        for desc in (None, [1], "speaker", 7):
            self.assertEqual((dock.charge_budget_w(desc), dock.role_for(desc), dock.is_active(desc)), (0.0, "pocket", False))
        self.assertEqual(dock.charge_budget_w({}), dock.DEFAULT_CHARGE_W)       # something said nothing: P4


class Sim(unittest.TestCase):
    def apply_all(self, d, i, desc=None):
        for msg in d.drain(i):
            self.assertEqual(dock.message_problems(msg, "dock") if msg["t"] != "key" else [], [], msg)
            desc = dock.apply(desc, msg)
        return desc

    def both(self, **kw):
        d = dock.SimDock(seated=(0, 1), **kw)
        d.open_port(0); d.open_port(1)
        return d, self.apply_all(d, 0), self.apply_all(d, 1)

    def test_a_lone_cart_is_on_screen_and_slot_0_is_not_special(self):
        d = dock.SimDock()
        d.seat(1); d.open_port(1)
        desc = self.apply_all(d, 1)
        self.assertEqual(desc["slot"], {"index": 1, "active": True, "other": "empty"})
        self.assertEqual(desc["link"], {"via": "bridge", "up": False})
        d.seat(0); d.open_port(0)
        self.assertFalse(dock.is_active(self.apply_all(d, 0)))
        desc = self.apply_all(d, 1, desc)
        self.assertEqual(desc["slot"]["other"], "unknown")
        self.assertTrue(desc["link"]["up"])

    def test_a_lamp_warns_the_cart_on_screen_then_swaps_for_both(self):
        d, a, b = self.both()
        self.assertTrue(d.press_lamp(1))
        self.assertEqual(d.drain(0), [{"t": "swap_soon", "by": "lamp", "wait_ms": dock.SWAP_SOON_MS}])
        self.assertEqual(d.drain(1), [])                          # nothing moved yet
        self.assertTrue(d.receive(0, dock.line(dock.swap_ready())))
        sent = d.drain(0)
        self.assertFalse(any(dock.peer_may_have_changed(m) for m in sent))     # a swap keeps the carts' proof
        for m in sent:
            a = dock.apply(a, m)
        b = self.apply_all(d, 1, b)
        self.assertEqual((dock.is_active(a), dock.is_active(b)), (False, True))
        self.assertEqual(d.lamps()[1]["lit"], True)

    def test_no_answer_in_time_swaps_anyway(self):
        d, a, b = self.both()
        d.press_lamp(0)
        d.drain(0)
        d.tick(dock.SWAP_SOON_MS - 1)
        self.assertEqual(d.active, 0)
        d.tick(1)
        self.assertEqual(d.active, 1)
        self.assertEqual([m["by"] for m in d.drain(1)], ["lamp"])

    def test_a_lamp_held_two_seconds_swaps_at_once(self):
        d, a, b = self.both()
        self.assertTrue(d.press_lamp(1, hold_ms=dock.FORCE_HOLD_MS))
        self.assertEqual([(m["t"], m["by"]) for m in d.drain(0)], [("swap", "forced")])

    def test_a_request_from_the_cart_on_screen_and_from_the_other(self):
        d, a, b = self.both()
        self.assertTrue(d.receive(1, dock.line(dock.swap_request())))           # not on screen: its lamp blinks
        self.assertEqual((d.active, d.lamps()[1]["blink"]), (0, True))
        self.assertEqual(d.drain(0), [])
        self.assertTrue(d.receive(0, dock.line(dock.swap_request())))           # on screen: the swap starts
        self.assertEqual(d.drain(0)[0]["by"], "request")
        d.tick(dock.SWAP_SOON_MS)
        self.assertEqual((d.active, d.lamps()[1]["blink"]), (1, False))
        d2, _, _ = self.both(swap=("lamp", "forced"))
        self.assertFalse(d2.receive(0, dock.line(dock.swap_request())))         # the dock does not honour requests
        self.assertFalse(d2.receive(0, dock.line(dock.swap_ready())))           # nothing to be ready for

    def test_no_swap_to_an_empty_slot_or_a_cart_without_a_picture(self):
        d = dock.SimDock()
        d.seat(0); d.open_port(0)
        self.assertFalse(d.press_lamp(0))
        self.assertFalse(d.press_lamp(0, hold_ms=5000))
        d.seat(1, picture=False); d.open_port(1)
        self.assertFalse(d.press_lamp(1))
        self.assertFalse(dock.is_active(self.apply_all(d, 1)))

    def test_the_screen_leaves_with_the_cart_on_screen(self):
        d, a, b = self.both()
        d.press_lamp(1)                                          # a swap under way is dropped with the cart
        d.leave(0)
        msgs = d.drain(1)
        self.assertEqual([m["t"] for m in msgs], ["link"])        # no swap message: nothing was asked
        self.assertTrue(dock.peer_may_have_changed(msgs[0]))
        b = dock.apply(b, msgs[0])
        self.assertEqual(b["slot"], {"index": 1, "active": True, "other": "empty"})
        self.assertIsNone(d.pending)

    def test_buttons_go_to_the_cart_on_screen_and_knobs_to_their_own(self):
        d, a, b = self.both()
        self.assertEqual(d.press(2, 120, 900), "2 120 900")
        d.turn(1, 300)
        self.assertEqual(d.drain(0), [{"t": "key", "i": 2, "down": 0, "hold_ms": 120, "t_ms": 900}])
        self.assertEqual([m["delta"] for m in d.drain(1)], [127, 127, 46])

    def test_a_closed_port_hears_nothing_and_the_hello_says_everything(self):
        d = dock.SimDock()
        d.seat(0)
        d.turn(0, 1)
        d.seat(1); d.open_port(1)
        self.assertEqual(d.drain(0), [])
        d.open_port(0)
        (h,) = d.drain(0)
        self.assertEqual(h["t"], "hello")
        self.assertEqual(h["slot"], {"index": 0, "active": True, "other": "unknown"})
        self.assertTrue(h["link"]["up"])

    def test_closing_a_port_drops_what_was_waiting(self):
        d, a, b = self.both()
        d.press_lamp(1, hold_ms=dock.FORCE_HOLD_MS)
        d.close_port(0)
        self.assertFalse(d.receive(0, dock.line(dock.swap_request())))          # a closed port cannot send
        d.open_port(0)
        self.assertEqual([m["t"] for m in d.drain(0)], ["hello"])

    def test_power_up_with_both_in_gives_slot_0_the_screen(self):
        self.assertEqual(dock.SimDock(seated=(1, 0)).active, 0)
        d = dock.SimDock()
        d.seat(1); d.seat(0)
        self.assertEqual(d.active, 1)                                           # one at a time: the first to arrive

    def test_colours_go_to_the_lamps_and_to_the_other_cart(self):
        d, a, b = self.both()
        self.assertTrue(d.receive(0, '{"t":"colour","rgb":"#FFAA00"}\n'))
        self.assertFalse(d.receive(0, '{"t":"colour","rgb":"orange"}'))
        self.assertFalse(d.receive(0, '{"t":"knob","knob":"volume","delta":1}'))   # a cart does not send knob
        self.assertEqual(d.lamps()[0], {"rgb": "#ffaa00", "lit": True, "blink": False})
        msgs = d.drain(1)
        self.assertEqual(msgs, [{"t": "other_colour", "rgb": "#ffaa00"}])
        self.assertFalse(dock.peer_may_have_changed(msgs[0]))
        b = dock.apply(b, msgs[0])
        self.assertEqual(b["slot"]["other_colour"], "#ffaa00")
        d.close_port(1); d.open_port(1)
        self.assertEqual(d.drain(1)[0]["slot"]["other_colour"], "#ffaa00")      # the hello says it too

    def test_the_display_changes_reach_every_open_cart(self):
        d, a, b = self.both()
        d.set_display(on=False)
        for i, desc in ((0, a), (1, b)):
            self.assertFalse(self.apply_all(d, i, desc)["display"]["on"])

    def test_bad_input_raises_value_error(self):
        d = dock.SimDock(seated=(0,))
        for call in (lambda: d.turn(5, 1), lambda: d.turn(0, 0), lambda: d.seat(2), lambda: d.open_port(-1),
                     lambda: d.press_lamp(3), lambda: d.set_display(on="yes"), lambda: dock.SimDock(display={"w": 0}),
                     lambda: dock.SimDock(swap=("button",))):
            with self.assertRaises(ValueError):
                call()
        self.assertTrue(d.display["on"])

    def test_a_one_slot_docks_cart_is_always_the_one_served(self):
        d = dock.SimDock(slots=1)
        d.seat(0, picture=False); d.open_port(0)
        (h,) = d.drain(0)
        self.assertNotIn("slot", h)
        self.assertNotIn("link", h)
        self.assertTrue(dock.is_active(dock.descriptor(h)))
        self.assertEqual(d.press(1, 100), "1 100")
        self.assertEqual(len(d.drain(0)), 1)
        self.assertFalse(d.press_lamp(0))


if __name__ == "__main__":
    unittest.main()
