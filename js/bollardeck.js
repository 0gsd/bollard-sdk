// SPDX-License-Identifier: Apache-2.0
// bollardeck.js: the Bollawax Bollard SDK for browsers and Node. No build step: load it with a
// <script> tag (it defines globalThis.bollardeck), require() it, or import bollardeck.mjs.
//
// One tag is enough:   <script src="js/bollardeck.js"></script>
// The binding is this file and twelve parts beside it, and this file loads the parts:
//   bollardeck.schemas.js   bollardeck.schemas   the JSON Schemas (generated)
//   bollardeck.schema.js    bollardeck.schema    validate(name, value)
//   bollardeck.cues.js      bollardeck.cues      what each button shows at a time
//   bollardeck.matrix.js    bollardeck.matrix    the LED matrix frame engine
//   bollardeck.gestures.js  bollardeck.gestures  button presses in, gestures out
//   bollardeck.keymap.js    bollardeck.keymap    what a gesture means
//   bollardeck.corpus.js    bollardeck.corpus    the corpus gate and a hub client
//   bollardeck.help.js      bollardeck.help      help packs, struggle detection, director scripts
//   bollardeck.popsnip.js   bollardeck.popsnip   Pop Snip apps: the signed records and their canonical bytes
//   bollardeck.dock.js      bollardeck.dock      the dock link: a dock's descriptor and messages, and a cart's
//   bollardeck.opups.js     bollardeck.opups     opups: checks, hashes, the card's layout and buttons, receipts
//   bollardeck.dom.js       cues.apply, cues.run, matrix.canvas, gestures.listen, help.listen/cta/modal/spot/ui: the optional page helpers
// A plain tag in the page's HTML loads them in step, so the next <script> can use everything.
// A tag that is async, deferred or added by script loads them in order after itself: wait for
// bollardeck.ready, a promise of the bollardeck object (it rejects, naming the part, if one did
// not load). To load some of the parts, name them on the tag: data-parts="cues matrix" (spaces or
// commas) loads those and no others, the same way, and bollardeck.ready waits for them only; a
// name that is not a part rejects bollardeck.ready and loads nothing; an empty data-parts loads
// every part, as no data-parts does. To choose for yourself,
// write data-parts="none" on the tag (it then writes and adds nothing) and add a <script> for each
// part you want, in any order, before or after this file. In a worker, importScripts() them.
//
// The values below are checked against python/bollardeck/_version.py by the test suite, and
// bollardeck.constants is written by tools/generate.py from constants/constants.json.
(function (root) {
  "use strict";
  // A part loaded before this file has already made the object: fill it in, do not replace it.
  var bollardeck = (root.bollardeck && typeof root.bollardeck === "object") ? root.bollardeck : {};
  var core = {
    version: "0.8.0",
    speaks: {
      bollardeck: "bollardeck/1",
      routine_api: 1,
      licence: "popboll.licence/1",
      mrph5: "mrph5/1",
      wbol: "wbol/1",
      help_pack: "help-pack/1",
      help_director: "help-director/1",
      pxs: "pxs/1",
      popsnip: "popsnip/1",
      dock_descriptor: 2,
      opup: 1,
      decision: "decision/1",
    },
    minBollawax: "0.5.0",
  };
  Object.keys(core).forEach(function (k) { bollardeck[k] = core[k]; });
  // BEGIN GENERATED CONSTANTS (tools/generate.py writes this block from constants/constants.json)
  var deepFreeze = function (value) {
    // Freeze a constant all the way down, so no caller can change what the others read.
    var freeze = function (v) {
      if (v && typeof v === "object") { Object.keys(v).forEach(function (k) { freeze(v[k]); }); Object.freeze(v); }
      return v;
    };
    return freeze(value);
  };
  bollardeck.constants = deepFreeze({
    // A press this long or longer is a hold, not a tap.
    HOLD_MS: 800,
    // Taps on one button chain when the next press begins within this long of the last release.
    TAP_FOLLOW_MS: 500,
    // A release that states its own time belongs to an announced press when the press it describes
    // began within this long of the announcement.
    PRESS_MATCH_MS: 100,
    // A press a key source announced is forgotten when its release has not come after this long.
    PRESS_LOST_MS: 5000,
    // The longest chain of taps that is one gesture: a triple. A fourth tap starts a new chain.
    TAP_CHAIN_MAX: 3,
    // The states a button cue can be in.
    CUE_STATES: ["off", "on", "pulse", "chase"],
    // What a lit button can stand for. A cue may also carry no role (null).
    CUE_ROLES: ["a", "b", "c", "live", "go", "warn"],
    // One breath of a pulse cue: 2 Hz.
    PULSE_PERIOD_MS: 500,
    // One turn of a chase cue.
    CHASE_PERIOD_MS: 1000,
    // How bright a pulse cue is at its dimmest, where full is 1.
    PULSE_FLOOR: 0.35,
    // How bright the lamps behind a chase cue's head are, where the head is 1.
    CHASE_TAIL: 0.25,
    // The lamps in a button's arc: a chase cue's head visits each once per turn.
    CHASE_STEPS: 3,
    // The three buttons. A button is its number everywhere on the SDK's surface: cues, key events,
    // gesture names.
    BUTTON_NUMBERS: [1, 2, 3],
    // One row per button. "button" is the one vocabulary (1, 2, 3). "label" is a name for people
    // and describes the Boll's medallion only. "wire" is the word the bollardeck/1 wire uses for
    // the button under "btn" (spec/bollardeck.md, 6.2), and "id" is its wire id; both are for
    // translating at the wire, stay for as long as the wire is bollardeck/1, and are not a second
    // vocabulary.
    BUTTONS: [{"button": 1, "label": "inner", "wire": "inner", "id": "BTN_1_PLAY_PAUSE", "job": "play/pause"}, {"button": 2, "label": "middle", "wire": "middle", "id": "BTN_2_ONLINE_UPLOAD", "job": "online/upload"}, {"button": 3, "label": "outer", "wire": "outer", "id": "BTN_3_POWER", "job": "power"}],
    // Every gesture name: tap<button> for one tap, tap<button>x<count> for a chain of 2 or 3 taps,
    // hold<button> for a hold, and tap<button>x2hold for two taps and then a third press held (a
    // tap hold, which an engine reports only on the buttons it is asked to: its tap_holds).
    GESTURES: ["tap1", "tap2", "tap3", "tap1x2", "tap2x2", "tap3x2", "tap1x3", "tap2x3", "tap3x3", "hold1", "hold2", "hold3", "tap1x2hold", "tap2x2hold", "tap3x2hold"],
    // The kinds of prompt the keymap gives meanings for.
    PROMPT_KINDS: ["abc", "spectrum", "game"],
    // The engagement keymap, version 3: what each gesture means. "prompt" applies while a prompt is
    // showing and gives one meaning per kind of prompt: {"choice": x} answers the prompt with x,
    // {"do": name} is a verb ("raw": this kind wants press and release times, not gestures), null
    // takes the gesture and does nothing. "idle" (no prompt showing) and "always" (both, and first)
    // map a gesture to a verb. "pocket" (optional) maps a gesture to a player verb when no prompt
    // is showing and the device is in the pocket context (a cart with no dock), and is looked at
    // before "idle". "opup" (optional) maps a gesture to a card verb while an opup card is up
    // (OPUPS.md §15). "switcher" (optional) maps a gesture to a switcher verb while the app
    // switcher is open (App Boll; tap2x2hold opens it, from "always"). Version 3 adds the tap holds
    // and the switcher context to version 2, which a reader still accepts. It fits
    // schema/keymap.schema.json.
    KEYMAP: {"v": 3, "prompt": {"tap1": {"abc": {"choice": "A"}, "spectrum": {"choice": -1}, "game": {"do": "raw"}}, "tap2": {"abc": {"choice": "B"}, "spectrum": {"choice": 0}, "game": {"do": "raw"}}, "tap3": {"abc": {"choice": "C"}, "spectrum": {"choice": 1}, "game": {"do": "raw"}}, "tap1x3": {"abc": {"choice": "A"}, "spectrum": {"choice": -2}, "game": {"do": "raw"}}, "tap3x3": {"abc": {"choice": "C"}, "spectrum": {"choice": 2}, "game": {"do": "raw"}}, "hold1": {"abc": {"do": "replay"}, "spectrum": {"do": "replay"}, "game": null}, "hold2": {"abc": {"do": "pass"}, "spectrum": {"do": "pass"}, "game": {"do": "forfeit"}}}, "idle": {"tap1": "skip_to_frontier", "tap1x3": "leave_us_alone"}, "always": {"hold3": "power", "tap2x2hold": "switcher"}, "pocket": {"tap1": "play_pause", "hold1": "stop", "tap1x2": "volume_down", "tap2": "whats_on", "tap2x2": "prev", "tap2x3": "pair", "hold2": "share", "tap3": "next", "tap3x2": "volume_up"}, "opup": {"tap1": "prev", "tap3": "next", "tap2": "select", "hold2": "dismiss", "hold1": "exits"}, "switcher": {"tap1": "prev", "tap3": "next", "tap2": "select", "hold2": "back"}},
    // The device contexts a keymap may give meanings for besides idle; a resolver is told the
    // context, and with none given only prompt, idle and always apply. pocket: a cart with no dock.
    // opup: an opup card is up (OPUPS.md §15). switcher: the app switcher is open (App Boll).
    KEYMAP_CONTEXTS: ["pocket", "opup", "switcher"],
    // What the buttons do while the app switcher is open (KEYMAP's switcher context): move the
    // focus one app back or on (wrapping at the ends), bring the focused app to the front, close
    // the switcher and change nothing. hold3 stays power.
    SWITCHER_VERBS: ["prev", "next", "select", "back"],
    // The app switcher closes by itself, changing nothing, after this long with no press.
    SWITCHER_QUIET_MS: 8000,
    // Where a cart's sound can go: the dock's audio, the headphone jack, a Bluetooth headset or
    // speaker, USB-C headphones on the side port, or nowhere. One route plays at a time.
    AUDIO_ROUTES: ["dock", "jack", "bt", "usb", "none"],
    // Where a device's power comes from now: a mains adapter, a dock's Bollport, a USB-C charger or
    // computer on a side port, its own battery pack, or a board that cannot tell.
    POWER_SOURCES: ["mains", "dock", "usb", "pack", "unknown"],
    // The role a cart picks from what is on its Bollport (spec v0.3 §5.3): in a dock that described
    // itself (whichever slot it is in: the dock's slot.active says whether it is the one shown), a
    // USB device under another host (no Pop Boll dock makes one since dock descriptor 2), a screen
    // or hub with no dock descriptor, nothing at all (pocket), or off. A computer on either port is
    // an overlay, not a role.
    CART_ROLES: ["primary", "guest", "tv", "pocket", "off"],
    // The interface string of a dock slot controller's CDC interface: a cart finds its dock's port
    // by this name, never by USB port number or VID and PID.
    DOCK_PORT: "bollard-dock",
    // The JSON messages a dock sends a cart on its bollard-dock port (the dock-message schema). The
    // dock's buttons are not among them: they stay key lines in the hal's grammar, sent to the cart
    // on screen only.
    DOCK_FROM_DOCK: ["hello", "swap_soon", "swap", "link", "display", "other_colour", "knob"],
    // The JSON messages a cart sends its dock on the bollard-dock port: its colour, a request to
    // hand the screen over (from the cart on screen only), and swap_ready, the answer to swap_soon
    // once it has let go of the drive and any signing.
    DOCK_FROM_CART: ["colour", "swap_request", "swap_ready"],
    // What a two-slot dock says is in the other slot: nothing, or a cart it cannot name. A dock
    // never says whose cart it is; whether it is the same person's is proved between the carts over
    // the link and kept by them, never in a descriptor.
    DOCK_SLOT_OTHERS: ["empty", "unknown"],
    // How two carts in one dock reach each other: the dock's host-to-host USB bridge (a USB network
    // device on each cart), or the slot controllers relaying a slower network link over their own
    // serial line.
    DOCK_LINK_VIAS: ["bridge", "relay"],
    // What moved the screen: a press on a slot's lit lamp, a swap_request from the cart on screen,
    // or a lamp held DOCK_FORCE_HOLD_MS (no warning, no wait). When the cart on screen leaves, the
    // screen goes to the other with its link message, not a swap.
    DOCK_SWAP_BY: ["lamp", "request", "forced"],
    // How long a dock waits, after swap_soon, for the cart on screen to answer swap_ready (it lets
    // go of the drive and any signing) before it swaps anyway.
    DOCK_SWAP_SOON_MS: 1500,
    // A slot's lamp held this long swaps at once, with no swap_soon: the screen can be taken from a
    // cart that has hung.
    DOCK_FORCE_HOLD_MS: 2000,
    // A cart on screen that sent swap_request and has had neither swap_soon nor swap this long
    // after it takes the request as refused. A dock never answers a refusal; a request from the
    // cart not on screen only blinks its lamp.
    DOCK_SWAP_WAIT_MS: 2000,
    // The most detents one knob message may carry either way. A dock coalesces faster turns into
    // several messages.
    DOCK_KNOB_DELTA_MAX: 127,
    // The band's art in pixels at scale 1: the size a dock's display.art suggests a place for, at a
    // whole-number scale.
    DOCK_ART: {"w": 150, "h": 100},
    // What the buttons do while an opup card is up (KEYMAP's opup context, OPUPS.md §15): move the
    // focus back or on, act on the focused control, dismiss, open the exits. hold3 stays power.
    OPUP_VERBS: ["prev", "next", "select", "dismiss", "exits"],
    // An opup is for the person's information (notice) or wants a decision (request) (OPUPS.md §1).
    OPUP_TYPES: ["notice", "request"],
    // Respoptions kinds (OPUPS.md §4.2): ack and none for notices; choice, scale and approve for
    // requests.
    OPUP_KINDS: ["ack", "none", "choice", "scale", "approve"],
    // An opup's states (OPUPS.md §11.1). Every state but queued and shown is final.
    OPUP_STATES: ["queued", "shown", "answered", "dismissed", "expired", "cancelled", "declined"],
    // The coarse reason on a declined or expired opup (OPUPS.md §11.1).
    OPUP_REASONS: ["user_settings", "unavailable", "rate_limited", "revoked"],
    // Pop Boll's own ways out of every opup, never removable; the sender is told dismissed for each
    // (OPUPS.md §4.6).
    OPUP_EXITS: ["dismiss", "silence_sender", "silence_all", "report"],
    // The events a sender's webhook gets (OPUPS.md §11.2).
    OPUP_EVENTS: ["opup.shown", "opup.items_answered", "opup.answered", "opup.dismissed", "opup.expired", "opup.declined", "opup.cancelled", "opup.link_requested"],
    // Who sends opups (OPUPS.md §3): a person's own agent, another person, an app, a module on the
    // device, Pop Boll itself.
    SENDER_KINDS: ["agent", "person", "app", "local", "popboll"],
    // Assurance levels by rank (OPUPS.md §7.1). The list is open: a level a reader does not know
    // ranks below every minimum (it fails closed).
    ASSURANCE: {"tap": 10, "device": 20, "passkey": 30, "security_key": 40},
    // The lengths and counts of OPUPS.md §4, in Unicode code points (send_bytes and subject_bytes
    // in UTF-8 bytes of the canonical form). The SDK never truncates: a member over its limit is a
    // problem to fix, never shortened.
    OPUP_LIMITS: {"title": 60, "body": 280, "body_newlines": 2, "image_alt": 120, "details": 16000, "details_lines": 400, "facts": 12, "fact_label": 24, "fact_value": 120, "subject_bytes": 4096, "subject_depth": 8, "subject_key": 64, "options_min": 2, "options_max": 6, "option_label": 24, "scale_positions_min": 2, "scale_positions_max": 11, "scale_label": 20, "button_label": 16, "items_min": 2, "items_max": 50, "item_title": 60, "item_body": 140, "item_facts": 4, "dedupe_key": 64, "locale": 35, "url": 512, "sender_name": 40, "send_bytes": 65536},
    // An opup's lifetime in seconds by type and sender kind (OPUPS.md §4.4).
    OPUP_TTL: {"min": 60, "notice": {"max": 86400, "default": 900}, "request": {"max": {"agent": 604800, "person": 604800, "app": 86400, "popboll": 86400, "local": 86400}, "default": 3600}},
    // The opup card's layouts by screen (OPUPS.md §15, all estimates until the rig). On a Pairtree,
    // dock-hd is laid out first: the 1920 x 1080 mode its 1024 x 600 panel scales down (any other
    // mode but 1024 x 600 takes dock-hd scaled to it); dock is a native 1024 x 600 mode, if the
    // cart drives one. hd for a 1080p screen dock; tv at a sink; phone below 600 CSS px; web above.
    // Pixels are the mode's (CSS px on the web).
    OPUP_LAYOUTS: {"dock-hd": {"mode": {"w": 1920, "h": 1080}, "card": {"w": 1540, "h": 940}, "bands": {"top": 70, "bottom": 70}, "art_scale": 9, "font": {"title": 52, "body": 41, "small": 34}, "touch_min": 120, "image_max": 180, "facts_rows": 4, "subject_lines": 6, "focus_ring": 4}, "dock": {"mode": {"w": 1024, "h": 600}, "card": {"w": 820, "h": 500}, "bands": {"top": 50, "bottom": 50}, "art_scale": 5, "font": {"title": 28, "body": 22, "small": 18}, "touch_min": 64, "image_max": 96, "facts_rows": 4, "subject_lines": 6, "focus_ring": 4}, "hd": {"card": {"w": 1100, "h": 700}, "font": {"title": 36, "body": 26, "small": 22}, "touch_min": 56, "image_max": 160, "facts_rows": 12, "subject_lines": 12, "focus_ring": 4}, "tv": {"card": {"w": 960, "h": 600}, "safe": 0.9, "font": {"title": 48, "body": 34, "small": 30}, "touch_min": 0, "image_max": 192, "facts_rows": 6, "subject_lines": 8, "focus_ring": 6}, "phone": {"max_w": 599, "font": {"title": 22, "body": 17, "small": 15}, "touch_min": 48, "image_max": 72, "focus_ring": 4}, "web": {"card": {"w": 560}, "font": {"title": 22, "body": 16, "small": 14}, "touch_min": 40, "image_max": 96, "focus_ring": 4}},
    // The endings that make a dotted name an address in an opup's text (OPUPS.md §5, rule 3; any
    // xn-- ending counts too): the contract's list, then the internationalised endings popbollard's
    // meaning/check.py lists. One rule for the SDK and popboll.com; for people, apps and popboll,
    // popboll.com's word screens may refuse more.
    OPUP_URL_TLDS: ["com", "net", "org", "io", "co", "app", "dev", "me", "ai", "gg", "xyz", "info", "biz", "us", "uk", "ca", "de", "fr", "jp", "cn", "ru", "tv", "fm", "ly", "to", "so", "sh", "site", "online", "link", "page", "рф", "рус", "москва", "онлайн", "сайт", "орг", "ком", "срб", "бел", "укр", "қаз", "мкд", "мон", "бг", "ею", "ελ", "ευ", "中国", "中國", "公司", "网络", "网址", "在线", "中文网", "香港", "台湾", "台灣", "みんな", "コム", "한국", "닷컴", "ไทย", "السعودية", "مصر", "امارات", "عمان", "قطر", "ایران", "भारत", "இந்தியா"],
    // The player verbs of the pocket context: what a player (Pompa on a cart) does for each.
    // whats_on shows the title, the audio route and the battery; share queues a share until the
    // device is online; pair starts pairing the cart with a person's Pop Boll account (HAMS
    // pairing).
    POCKET_VERBS: ["play_pause", "stop", "next", "prev", "volume_up", "volume_down", "whats_on", "share", "pair"],
    // The struggle detectors bollardeck.help ships (help-pack/1 scenarios name one of these, or a
    // detector a page registers with a name starting x-). Each is a pure function of the event
    // stream and the clock.
    HELP_DETECTORS: ["blocked-repeat", "rage", "error-code", "signal-repeat", "dwell", "idle-after-landing", "bounce", "abandon"],
    // How many help offers (the small HELP? button by a control) a page shows at once.
    HELP_PILLS_AT_ONCE: 1,
    // The most help offers one page view makes, however many struggles are detected (an offer
    // withdrawn because a quiet zone began does not count).
    HELP_OFFERS_PER_VIEW: 1,
    // Offers in a row, of any topic, left to fade that make the whole engine back off.
    HELP_BACKOFF_IGNORES: 2,
    // The first back-off: no offers at all for this long (a day). Each back-off after it doubles,
    // until an offer is opened.
    HELP_BACKOFF_MS: 86400000,
    // The longest back-off (thirty days).
    HELP_BACKOFF_MAX_MS: 2592000000,
    // The most events an engine keeps, whatever its window: a page left open for hours stays as
    // cheap as a new one.
    HELP_EVENTS_MAX: 2000,
    // After a topic is offered, it is not offered again for this long (one day).
    HELP_TOPIC_COOLDOWN_MS: 86400000,
    // NOT NOW on a help box, or HELP_IGNORES_TO_SNOOZE ignored offers, keep its topic quiet this
    // long (seven days).
    HELP_SNOOZE_MS: 604800000,
    // Offers of one topic left to fade on their own that snooze the topic.
    HELP_IGNORES_TO_SNOOZE: 3,
    // How long an offer stays up before it fades by itself (counted as ignored).
    HELP_OFFER_MS: 12000,
    // No offers this soon after a page loads, except from the idle-after-landing detector.
    HELP_LANDING_QUIET_MS: 10000,
    // A help box open this long (or its tour or video watched halfway) counts as read: its topic is
    // not offered again unless the struggle comes back.
    HELP_READ_MS: 4000,
    // A read topic is offered again once its struggle has been detected on this many different
    // later days (UTC days), or when its rev rises.
    HELP_RECUR_DAYS: 3,
    // A director script's say step stays up this long per word, unless the step gives its own ms.
    HELP_SAY_MS_PER_WORD: 330,
    // The shortest a say step stays up.
    HELP_SAY_MIN_MS: 2500,
    // The longest text one say step may carry.
    HELP_SAY_MAX_CHARS: 280,
    // The longest caption line, in characters; a caption cue is at most two lines.
    HELP_CAPTION_LINE: 42,
    // The longest a director script may run in recorded time (every say, wait and hold, not cut).
    HELP_SCRIPT_MAX_MS: 240000,
    // The steps a help-director/1 script may take.
    HELP_DIRECTOR_VERBS: ["chapter", "say", "spot", "cue", "unspot", "hide", "module", "open", "close", "wait", "cut", "act", "mark"],
    // Each director verb's default hold after it is done, in ms (a say step's hold is its reading
    // time instead).
    HELP_HOLD_MS: {"chapter": 0, "say": 0, "spot": 300, "cue": 300, "unspot": 0, "hide": 300, "module": 400, "open": 300, "close": 300, "wait": 0, "cut": 0, "act": 600, "mark": 0},
  });
  // END GENERATED CONSTANTS
  root.bollardeck = bollardeck;

  // ── the parts ──────────────────────────────────────────────────────────────────────────
  var PARTS = ["schemas", "schema", "cues", "matrix", "gestures", "keymap", "corpus", "help", "popsnip", "dock", "opups", "dom"];
  bollardeck.parts = bollardeck.parts || {};
  var wanted = PARTS;               // narrowed by data-parts="cues matrix" on the tag
  var missing = function () { return wanted.filter(function (p) { return !bollardeck.parts[p]; }); };
  var settled = function () { return Promise.resolve(bollardeck); };

  if (typeof module === "object" && module.exports) {
    module.exports = bollardeck;          // set before the parts load: each of them requires this file
    if (typeof require === "function") PARTS.forEach(function (p) { require("./bollardeck." + p + ".js"); });
    bollardeck.ready = settled();
    return;
  }

  var doc = root.document;
  var script = doc && doc.currentScript;  // null when this file is imported as a module: bollardeck.mjs imports the parts
  // data-parts on the tag: absent loads every part; "none" loads nothing (and writes nothing);
  // a list of part names, separated by spaces or commas, loads those and no others.
  var asked = script && script.src ? script.getAttribute("data-parts") : null;
  // An empty data-parts says nothing, as it always has: every part.
  if (typeof asked === "string" && asked.trim() !== "" && asked.trim() !== "none") {
    var list = asked.split(/[\s,]+/).filter(function (p) { return p; });
    var unknown = list.filter(function (p) { return PARTS.indexOf(p) < 0; });
    if (unknown.length) {
      bollardeck.ready = Promise.reject(new Error("bollardeck: data-parts names no such part: " + unknown.join(", ") +
        " (the parts are " + PARTS.join(", ") + ', or "none")'));
      bollardeck.ready.catch(function () {});       // a page that never reads ready gets no unhandled rejection
      return;
    }
    wanted = PARTS.filter(function (p) { return list.indexOf(p) >= 0; });
  }
  if (!script || !script.src || (typeof asked === "string" && asked.trim() === "none") || !missing().length) {
    bollardeck.ready = settled();
    return;
  }
  var cut = script.src.search(/[?#]/);
  var path = cut < 0 ? script.src : script.src.slice(0, cut);
  var query = cut < 0 ? "" : script.src.slice(cut).replace(/#.*$/, "");       // keep a cache-busting ?v=
  var urls = missing().map(function (p) { return path.replace(/[^\/]*$/, "") + "bollardeck." + p + ".js" + query; });
  bollardeck.ready = new Promise(function (resolve, reject) {
    var settle = function () {
      var m = missing();
      if (m.length) reject(new Error("bollardeck: could not load " + m.map(function (p) { return "bollardeck." + p + ".js"; }).join(", ")));
      else resolve(bollardeck);
    };
    if (doc.readyState === "loading" && !script.async && !script.defer && script.type !== "module") {
      // The page is still being read: written tags run in order before the next tag in the page.
      urls.forEach(function (u) { doc.write('<script src="' + u.replace(/&/g, "&amp;").replace(/"/g, "&quot;") + '"><\/script>'); });
      doc.addEventListener("DOMContentLoaded", settle);
    } else {
      var left = urls.length;
      urls.forEach(function (u) {
        var s = doc.createElement("script");
        s.src = u;
        s.async = false;                  // run in the order added
        s.onload = s.onerror = function () { left -= 1; if (!left) settle(); };
        (doc.head || doc.documentElement).appendChild(s);
      });
    }
  });
})(typeof globalThis !== "undefined" ? globalThis : this);
