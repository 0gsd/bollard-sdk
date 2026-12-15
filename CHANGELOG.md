# Changelog

What each version of the Bollawax Bollard SDK added and changed. The SDK has its own version, and
its tags are the version number (`0.1.0`, `0.2.0`, `0.3.0`, `0.4.0`, `0.5.0`, `0.6.0`, `0.7.0`, `0.7.1`, `0.7.2`, `0.8.0`, `0.9.0`); it is not the Bollawax image version.

## 0.9.0 (2026-12-15)

For Bollawax 0.5.1. **Breaks first; the SDK has no outside users yet.** `MIN_BOLLAWAX` is 0.5.1. `SPEAKS` is unchanged.

- **Changed: an announced tap hold is reported while the button is still down** (gesture engine, rule 11). A host that
  feeds key events (a cart) used to get `tap2x2hold` at the release. Now the second `tick` past `HOLD_MS` with no
  release read reports it, with the same `t_ms` (the third press plus `HOLD_MS`), `hold_ms` `HOLD_MS`, and the release
  means nothing. One late tick is not enough, so a host catching up after a stall still reads a late tap as a tap.
  `next_deadline_ms` / `nextDeadlineMs` then names the tick that finds the press, and after it the next one.
  A host with no `tap_holds` sees no change. Four new vectors in `conformance/gestures/timelines.json`.
- **Changed: `on_part_candidate` and `on_verdict` now need the set's factory** even where no note is checked, because
  `ctx.part` says how long a bar is.
- **Added: a routine can read a part's meter.** `ctx.bar_ticks(part)` is one bar of a part in ticks and
  `ctx.meter(part)` its time signature, `(6, 8)` for example, for any part a hook was given (so `on_plan` and
  `on_overdub` can ask for each of `plan.parts`). `ctx.part` gains the same two, `bar_ticks` and `meter`, for the
  current part. A routine that counts bars should use them and not 1,920.
- **Added: `Factory.part_meter`,** optional: `part_meter(part)` returns `(numerator, denominator)`. `None`, or no
  `part_meter`, means every part is `(4, 4)`. Anything else that is not two whole numbers above 0 raises
  `RoutineSetupError`.

## 0.8.0 (2026-12-09)

For Bollawax 0.5.0, the App Boll. **Breaks first; the SDK has no outside users yet.** `MIN_BOLLAWAX` is 0.5.0, the
only Bollawax it is tested against. `SPEAKS` is unchanged.

- **Changed: `GESTURES` has 15 names,** the 12 it had and `tap1x2hold`, `tap2x2hold`, `tap3x2hold`. Code that holds
  the list's length, or that treats every name as `tap<b>`, `tap<b>x<n>` or `hold<b>`, must change. `parse_gesture`
  / `parseGesture` returns kind `"taphold"` (count 2) for the new names; `gesture_name("taphold", b, 2)` makes them.
- **Changed: the keymap is version 3** (`"v": 3`), and the platform keymap's `always` map binds `tap2x2hold` to
  `"switcher"` beside `hold3` `"power"`. A host that runs every `always` verb it is handed now sees `"switcher"`.
  Version 3 reads version 2 the same way (`READS` is `(2, 3)` / `[2, 3]`); a keymap whose `"v"` is 4 is refused,
  where version 3 was. The keymap vector `invalid/v-3.json` is now `invalid/v-4.json`.
- **Changed: `KEYMAP_CONTEXTS` is `["pocket", "opup", "switcher"]`.** The `switcher` context maps `tap1` to `prev`,
  `tap3` to `next`, `tap2` to `select` and `hold2` to `back` (`SWITCHER_VERBS`). It binds no combo and no tap hold,
  so inside the switcher every press answers at once.
- **Changed: `bollardeck.matrix.PRIORITIES` gains `switcher` 400,** above `pairing`. Code that held the table to four
  keys must change.
- **Changed: `GestureEngine.set_combos(combos=None, tap_holds=<keep>)` and `engine.setCombos(combos, tapHolds)`** take
  the tap holds as a second argument (left out: kept). `bollardeck.dom.listen`'s handle's `setCombos` passes it on.
- **Added: the tap hold, rule 11 of the gesture engine.** On a button the host lists in `tap_holds` / `tapHolds`
  (`{2: [2]}`), tap, tap, hold is one gesture, `tap<b>x2hold`, at the moment the hold is certain: never `tap<b>x2`
  and then `hold<b>`, from button edges and from key sources that announce a press's beginning (`"down": 1`). A key
  source that only reports complete presses, with a `tick` past the follow window before the held press is read, still
  gets the double and then the hold (the chain was already over). It is opt-in per engine and per button, and the
  default is none, so every engine that does not ask behaves as before. A button whose combos go past two (`[3]` or
  `[2, 3]`) adds no delay to any gesture. On one whose longest combo is `[2]`, tap, tap now waits the follow window
  before it is a double (about 500 ms later), and on one with no combos a single tap waits the window, as a combo does.
  An announced press whose release never comes holds a pending double up to `PRESS_LOST_MS` (5 s), not `HOLD_MS`, on a
  button where that press could be a tap hold. `tap_holds_from_keymap` /
  `tapHoldsFromKeymap` (and `bollardeck.keymap.tapHolds`) read them from a keymap. A `combos` event in a timeline may
  carry `tap_holds`. 17 new timelines (80) and 25 new resolver cases pin it.
- **Added: the switcher overlay.** `bollardeck.matrix.switcher_frame(apps, index, t_ms, calm)` /
  `switcher(apps, index, tMs, calm)` draws the focused app's two-letter mark (or an 11 x 7 bitmap), a dot per app
  on the bottom row (a rail past six) with the focused one breathing, LED1 in `SWITCHER_RGB` and LED3 in the app's
  colour. `Overlays.switcher(apps, index=, ttl_s=)` / `overlays().switcher(apps, {index, ttl_s})` puts it over
  everything for `SWITCHER_TTL_S` (8) seconds, and `handle` takes `{"op": "switcher", "apps", "index"}`.
  A mark that is neither text nor a list of rows draws nothing. `conformance/matrix/switcher.json` (16 vectors) and
  two more overlay vectors pin it.
- **Added: the keymap schema checks the switcher context's verbs** (`prev`, `next`, `select`, `back`). It does not hold
  `"v"` against the contents: a version 2 document that names a tap hold is read as version 3 reads it.
- **Added: `SWITCHER_VERBS` and `SWITCHER_QUIET_MS` (8000)** in the constants, Python and JavaScript.
- **Changed: opups key sets are read entry by entry** (popbollard OPUPS.md §9.3, track OPX).
  - What changed: a receipt or webhook check used to refuse the whole key set when any entry didn't fit
    `decision.schema.json#/$defs/key`. It now uses only entries of exactly that shape and skips the rest (RFC 7517
    §5): another `kty`, `crv` or `opups_use`, or a member it doesn't know.
  - A kid carried by a usable entry and a skipped one is not used.
  - New refusal codes on `ReceiptError` and `HookError`:
    - `keyset`: not an object with a `keys` array, or two usable keys of one kid;
    - `no_usable_key`.
  - `#/$defs/keyset` no longer constrains its entries. `service.usable_keys(jwks)` / `opups.usableKeys(jwks)` return
    the usable keys.
  - Code that counted on the old refusal must change.
- **Changed: receipt claims beyond §9.2's are ignored, unless `crit` lists them** (OPUPS.md §9.2, the extension rule).
  - What changed: `decision.schema.json` no longer refuses an unknown claim, and the claims it names keep their strict
    checks. A receipt that names the device used to be refused at `claims`; it now passes (popboll.com never sends
    one), and `decision/invalid/a-device-inside.json` is now `decision/valid/an-unknown-claim.json`.
  - `crit` is new: a non-empty list of claim names. Each must be carried by the receipt and must not be one of §9.2's.
    `verify_receipt(…, understood=())` / `verifyReceipt(jws, {understood: []})` names the extra claims the caller
    checks itself.
  - A receipt whose `crit` lists any other name is refused (`crit`).
  - `BASE_CLAIMS` lists §9.2's claims.
  - The JWS protected header stays closed: a header `crit` or any unknown header member is refused (`header`).
- **Changed: `content_hash` covers the record's `locale`** when it has one (OPUPS.md §6.2, still `opups-content/1`).
  - A record without a locale hashes as before.
  - The example record `opup/valid/answered-approve.json` drops its `locale`, so its hash and signed receipt stand.
  - `behaviour.json` pins the example in `en` and in `pt-BR`.
- **Changed: popboll.com checks `locale` by this SDK's schema rule** (`opup.schema.json#/$defs/locale`: a 2–3 letter
  language, then subtags). Its server used to take a 4–8 letter language as well; `schema-parts.json` gains a refused
  `abcd`.
- **Changed: `on_plan`'s rules bind the routine's edits, not the composer's plan.** `RoutineSet.plan` checks a
  part's `progression`, `energy`, `bars` and `label` only where the routine changed them. A field left as it was is
  kept as it is, even outside the limits (a 2-bar intro, a 16-chord progression, a chord the library does not name).
  Before, every part was checked, so a plan from a composer that goes past those limits failed every `on_plan`
  routine, even one that changed nothing, and the failure disabled the routine's other hooks for the song. An
  unchanged label longer than 40 characters is no longer cut.
- **Added: `Factory.plan_fixed`,** optional: `plan_fixed(plan)` names the `on_plan` edits the host does not allow on
  that plan, from `PLAN_FIXABLE` (`order`, `progression`, `bars`, `energy`, `label`), for a plan whose other data is
  derived from them. A routine that makes one fails with a named error ("the host holds it fixed"), as for any
  other violation. A name outside `PLAN_FIXABLE`, or one string where a list belongs, raises `RoutineSetupError`; `None` holds nothing fixed. With no `plan_fixed`, the edits open
  before are open now. The bollardeck spec says so in §12.1.
- **Added: `ctx.plan_fixed`,** the names `Factory.plan_fixed` gave for this song's plan, as a frozenset, in
  `on_plan` (empty in the other hooks). A routine can see before it edits that an edit would be refused.
- **Changed: the example `mixolydian_bridge` skips a plan whose progressions are held fixed.** It works on songs
  written the old way: where `ctx.plan_fixed` names `progression` it changes nothing, logs one line that says it
  skipped the song, and is not marked failed. Its description says so.
- **Added: `Factory.part_bar_ticks`,** optional: `part_bar_ticks(part)` is the part's bar in ticks, for a host whose
  parts have meters of their own. `on_part_candidate` and `on_overdub` read a part's end as `bars` times it, so a
  note in a 6/8 part (1,440-tick bars) is checked against that part's real end. Before, every part ended at
  `bars` x `ticks_per_bar`, a 4/4 bar's length: in a part with longer bars (12/8, 9/8, 5/4) real notes in its last
  bars were refused and the routine failed, and in one with shorter bars (6/8, 3/4) a note past the part's end was
  let through. A value that is not a whole number above 0 raises
  `RoutineSetupError`. With no `part_bar_ticks`, every bar is `ticks_per_bar`, as before.

## 0.7.2 (2026-12-05)

Shipped with Bollawax 0.4.8. **No breaks.** `MIN_BOLLAWAX` is 0.4.8, the only Bollawax it is tested against.
`SPEAKS` is unchanged.

- **Added: the overlay stack, `bollardeck.matrix.Overlays(clock)` in Python and `bollardeck.matrix.overlays(clock)`
  in JavaScript.** It decides what a device shows over every scene: scrolling text or the Series Premiere's box, one
  per priority, the highest of `PRIORITIES` first (the newest when two rank alike), each until it is cleared, its
  `ttl_s` runs out or, shown once, it has gone by. It runs on the caller's clock (seconds, monotonic), and `handle`
  takes the same `scroll_text`, `premiere` and `clear` messages in both languages. `OTHER_RANK` (10) is the rank of a
  priority `PRIORITIES` does not name. `conformance/matrix/overlays.json` pins it with 20 vectors, and both engines
  make every one.

## 0.7.1 (2026-12-03)

Shipped with Bollawax 0.4.6. **No breaks.** `MIN_BOLLAWAX` is 0.4.6, the only Bollawax it is tested against.
`SPEAKS` is unchanged.

- **Added: `opups-setting` accepts a device's own quiet hours,** `device/<id>/opups.quiet`, where `<id>` is a cart's
  `d_` id or a website Boll's `br_` id (16 lowercase hex digits) and the value is the same `"H-H"` or `"off"` as
  `opups.quiet`. On that device they override `opups.quiet`; deleting the setting goes back to the person's. Two
  valid vectors (`d_` and `br_`) and three invalid ones (another id kind, an upper-case id, hour 24).
- **Added: `bollardeck.matrix.PRIORITIES` in JavaScript** (`{pairing: 300, jam: 200, premiere: 150, notice: 100}`),
  the table Python's `bollardeck.matrix` already exports: which text wins when two are up. A test holds the two
  engines' tables equal.
- **Added: an `@` glyph in the matrix fonts** (3 x 5 and 5 x 7, Python and JavaScript), so text such as
  `ME@PROXY ON` shows the `@` instead of a gap. Text without `@` draws as before; four new matrix vectors pin it.

## 0.7.0 (2026-11-23)

Shipped with Bollawax 0.4.3. **One break, in the draft dock descriptor; opups are new.** The SDK has no outside users
yet, and no dock speaks the dock link yet. `MIN_BOLLAWAX` is 0.4.3: a Bollawax before it reads dock descriptor 1.
`SPEAKS` gains `dock_descriptor: 2`, `opup: 1` and `decision: "decision/1"`. Breaks first:

- **Changed: the `dock-descriptor` schema is version 2** (`"v": 2`). A version 1 descriptor fails
  `dock.problems()`, so a cart reads it as a plain hub. `NO_DOCK` and `PLAIN` are `{"v": 2, ...}`.
- **The dock link follows what the slot controllers can do:**
  - `swap.by` is `lamp`, `request` or `forced`, and the descriptor's `swap` lists the same.
  - A swap starts with `swap_soon` to the cart on screen, which answers `swap_ready`; after 1.5 s the dock swaps
    anyway.
  - When the cart on screen leaves, the other gets the screen with its `link` message.
  - `display` loses `mode` and `art`: the dock can't see the mode a cart sends. `on` means only that the dock is
    powering the screen.
  - `slot.other_colour` and the `other_colour` message carry the other cart's colour.
- **Removed: `slots[].role`** (`primary`, `guest`). The second cart in a dock is no longer a guest that shows
  nothing of its own: both carts run, sound and render, and one at a time has the screen (the Pop Snipler's
  two-cart rule, now bollardeck §20's). `slots` holds at most two positions, `index` 0 or 1.
- **Changed: `dock.WAITS_ON`** names Bollard v2 and a dock's firmware; the bollardeck text for the dock link is
  now written (§20). `dock.AVAILABLE` stays False: the `Dock` protocol as a transport is not here.

New:

- **The dock link.** `schema/dock-message.schema.json`: the JSON lines on a dock slot controller's `bollard-dock`
  CDC port.
  - From the dock:
    - `hello` (the descriptor);
    - `swap_soon` (about to lose the screen);
    - `swap` (the screen moved; `by` lamp, request or forced);
    - `link` (the other slot gained or lost a cart, or that cart opened or closed its port);
    - `display`;
    - `other_colour`;
    - `knob` (`{"t":"knob","knob":"volume","delta":±n}`, this cart's own knob, on screen or not).
  - From the cart:
    - `colour` (`#rrggbb`, for its lamp and the ring under its knob);
    - `swap_request` (from the cart on screen; from the other it only blinks a lamp);
    - `swap_ready`.
  - The three buttons stay key lines, sent to the cart on screen.
- **Descriptor 2 members:**
  - `slot {index, active, other, other_colour}`. `other` is `empty` or `unknown` and nothing else: a dock never
    says whose a cart is, and whether two carts are one person's is proved between the carts, never carried in a
    descriptor.
  - `display {w, h, touch, on, window}`.
  - `link {via: bridge|relay, up}`. `up` with the other slot `empty` is refused.
  - `knobs`.
  - `swap` (the triggers the dock honours: `lamp`, `request`, `forced`).
  - A number that is not finite, or whole beyond 2^53 - 1, is a problem anywhere in either.
- **`bollardeck.device.dock`:** `message_problems(msg, sender)`, `parse_line` (strict: a JSON line or a key
  line, at most 64 deep, numbers every reader holds; never raises), `line`, `apply(desc, msg)` (refuses a swap
  or link that names another slot), `peer_may_have_changed(msg)` (when a cart drops what it proved about the
  other cart), `is_active`, `other`, `hello`, `descriptor`, the builders
  `knob`, `colour`, `swap_request`, `suggest_art(w, h, scale)`, and **`SimDock`**, a dock with one or two slots
  and no transport (lamps, swap_soon and forced swaps on a simulated clock, knobs, colours, carts coming and going, `seated=` for power-up). `role_for`
  gives "primary" in any dock that described itself, whichever slot; "guest" only for a cart that is a USB
  device. `charge_budget_w` and `role_for` read anything that is not a mapping as nothing on the Bollport.
- **`bollardeck.dock` (JavaScript)**, a new part (`js/bollardeck.dock.js`), the twin of the above without
  `SimDock`. Both are held to `conformance/dock/behaviour.json`.
- **Constants:** `DOCK_PORT`, `DOCK_FROM_DOCK`, `DOCK_FROM_CART`, `DOCK_SLOT_OTHERS`, `DOCK_LINK_VIAS`,
  `DOCK_SWAP_BY`, `DOCK_SWAP_SOON_MS`, `DOCK_FORCE_HOLD_MS`, `DOCK_SWAP_WAIT_MS`, `DOCK_KNOB_DELTA_MAX`, `DOCK_ART`. `CART_ROLES`'s description of
  `guest` changes; its values do not.
- **`c/bollardeck.h`** gains the dock link's port name, descriptor version and limits.
- **Conformance:** `dock-descriptor/` rewritten for version 2, `dock-message/` (31 vectors), `dock/behaviour.json`,
  and a "dock link" section in `conformance/DECISIONS.md`.

New, **opups** (popbollard `docs/OPUPS.md`, the contract):

- **Six schemas**, copied unchanged from the contract: `opup` (the record; `#/$defs/send` the send body),
  `opup-answer`, `opup-event` (a webhook body), `decision` (a receipt's claims; `#/$defs/header`, `#/$defs/keyset`),
  `agent-key`, `opups-setting`. 57 index vectors and 31 schema-part vectors (`conformance/opups/schema-parts.json`).
- **Constants:** `OPUP_TYPES`, `OPUP_KINDS`, `OPUP_STATES`, `OPUP_REASONS`, `OPUP_EXITS`, `OPUP_EVENTS`, `SENDER_KINDS`,
  `ASSURANCE` (`tap` 10, `device` 20, `passkey` 30, `security_key` 40), `OPUP_LIMITS`, `OPUP_TTL`, `OPUP_LAYOUTS`,
  `OPUP_VERBS`, `OPUP_URL_TLDS`; **`KEYMAP["opup"]`** (tap1 back, tap3 on, tap2 select, hold2 dismiss, hold1 the exits)
  and `KEYMAP_CONTEXTS` gains `opup`.
- **`bollardeck.opups`** (Python) and **`bollardeck.opups`** (JavaScript, a new part `js/bollardeck.opups.js`):
  - `problems(doc, what, sender_kind)`: the schema's rules and the code's, never truncating. The URL-like run is the
    contract's one rule, the same in both languages and on popboll.com, and is held to the contract's
    vectors (`conformance/opups/url-like.json`). An own agent is exempt from its third part and from checks on details and
    fact values;
  - `answer_problems`, `loads` (strict JSON), `canonical` (RFC 8785), `subject_hash`, `content_hash`;
  - `layout(opup, w, h, touch, kind)`: the card on a Pairtree (1080p first, then a native 1024 × 600), a Pop Snipler, a TV,
    a phone and a page;
  - `focus_order`, `resolve` (the buttons), `step_scale` (the knob).
- **`bollardeck.opups.service`** and the JS twin: `verify_receipt` (`decision/1`, every check of §9.4, with `sub`,
  `answer` and `item`) and `verify_hook` (§11.3). Ed25519 is the SDK's own in both languages.
- **The sender side**, Python only:
  - `bollardeck.opups.client`: send, get, wait, cancel and grant, the device grant, and key storage;
  - the **`opups` command** (login, ask, get, wait, cancel, verify; exit codes 0 to 4; anything unforeseen is 4,
    never 1 or 0);
  - receipt keys always come from popboll.com unless the base is a local test server;
  - the key never follows a redirect, and only https or a local test server is a base;
  - the **`opups-mcp`** server (`opups_ask`, `opups_wait`, `opups_get`, `opups_cancel`).
- **`bollardeck.opups.local`**: an opup raised by a module on the device, through `<data>/opups/`.
- **`recipes/claude-code-opups-hook/`**: a Claude Code PreToolUse hook that asks for a passkey-level Go before
  `git push`, `gh pr merge` or a named command, and fails closed.
- **The draft deck** gains the `opups` capability (write, consent) with the `opup` and `opup_cancel` messages.
- **Routines may not import** `bollardeck.opups.service`, `.client`, `.cli` or `.mcp` (`BANNED_SDK_MODULES`).
- `conformance/opups/behaviour.json`, `receipts.json` and `hooks.json` hold both twins to the same answers, and
  `tools/opups_vectors.py` writes them.

## 0.6.0 (2026-11-19)

Shipped with Bollawax 0.4.2. **No breaks: everything is added.** Nothing that was in 0.5.0 changed its arguments,
its answers or its wire. `MIN_BOLLAWAX` stays 0.3.7 and `SPEAKS` is unchanged (`popsnip: "popsnip/1"`): the records,
the list and the conformance files read as before, with more cases.

- **New: `bollardeck.popsnip.checkAccept(...)` in JavaScript**, the twin of Python's `accept()` (the same arguments in
  the same order; files as `Uint8Array`s, the list and the held list as `[index, pages]`). A Promise of
  `{ok, code, detail}`; it never rejects on bad input (`malformed`). It passes every case in
  `conformance/popsnip/accept.json`.
- **New: `bollardeck.popsnip.verify(pub, message, signature)`**, Ed25519 in plain BigInt arithmetic with SHA-512 from
  `crypto.subtle`. The platform's verifier is not used: verifiers differ on the cofactor and on small and mixed order.
- **`verify` keeps the answers it has worked out** (bounded at 65,536), keyed by the key, the signature and the SHA-512
  of `R || A || M`. A device or a host that checks the same log again pays one SHA-512 per signature after the first
  check. Inputs are copied at the call. No answer changes.
- **More `accept.json` cases:** `version`, `list_signature`, a log entry earlier than the one before, a fork at the held
  seq, and a head refusal before a release refusal. The Ed25519 vectors gain a valid key whose sign bit is set.
- **New: `conformance/popsnip/ed25519.json`** pins the one equation both twins use: cofactorless, S below L,
  canonical points, an A or R of small order refused. It includes mixed-order keys and R values that a cofactored
  verifier accepts and these refuse.

## 0.5.0 (2026-11-17)

Shipped with Bollawax 0.3.7. **One break, in `bollardeck.popsnip`: the revocation list is paged (format B).** The SDK
has no outside users yet, so nothing else changes for anyone. Breaks first:

- **Changed: `popsnip.revocations` no longer carries `entries`.** It is now a signed index: `{seq, prev, at, count,
  page_size: 256, pages: [<id of page 0>, …], kid, signature}`. One signature over the whole list stopped working at
  about 285 entries (Cloud KMS signs at most 64 KiB), and a cart would have fetched every entry on every sync. Now a
  full page never changes again, so a sync fetches the index and, usually, one page. `rule:pages`: the index names
  exactly `ceil(count / page_size)` pages.
- **New kind: `popsnip.revocation-page` `{page, entries}`**, with no signature: the index names its id. A page holds
  1 to 256 entries numbered one after another, page *k* starting at entry `256k + 1` (`rule:page_numbers`). Its
  signer in `SIGNER` is `"index"`.
- **New: `paginate(entries)` and `check_list(index, pages)`** in both twins (JS: `paginate`, and `checkList`, a
  Promise). `check_list` gives every entry when the pages are exactly the ones a checked index names: the right ids,
  in order, every page but the last full, `count` entries in all; anything else is `rule:list`.
- **New: `bollardeck.popsnip.accept(app, release, files, log, head, certs, root_records, revocations, pinned)`**, the
  device check for a Pop Snip app, in Python: `Verdict(ok, code, detail)`, the first refusal
  naming the code (`cert`, `head`, `log`, `launch_key_revoked`, `no_binding`, `rekey_sig`, `repeated_challenge`,
  `not_published`, `version`, `wrong_key`, `release_signature`, `files`, `list_signature`, `list_key_revoked`,
  `list_pages`, `revoked_release`, `revoked_app`, `revoked_key`). It reads nothing but its arguments (no environment,
  disk or network), has no unsigned mode, and takes no pass. `conformance/popsnip/accept.json`: a signed history and
  its variants, and 43 cases. The JavaScript twin follows in a later version.
  - **`held_head` and `held_list`**: what the device already holds. A log or a
    list that does not extend them is refused (`rollback`, `list_rollback`), so a shorter log written from seq 1 by a
    compromised key, an older list or no list never wins. None means nothing held yet; images should bake both in.
  - **Any head signed by a root-revoked key is refused, at any seq, unless a reaffirmation names that head's seq and
    `head_hash`** (below `after_seq` too, or a device behind the cut could be forked by true
    entries plus forged ones under a head by the revoked key). Entries at or below `after_seq` still count under a
    good head. 43 cases
    (`launch_key_revoked`); every valid cancel counts, whatever other cancel names the same seq; a root record no
    pinned key signed refuses (`roots`); malformed arguments refuse (`malformed`), never raise.
- **New optional field on `popsnip.revocations`: `resigned_after`**, the revoked launch key whose list this index
  re-signs. After a root revocation the service's new key re-signs the pages as they are, and
  the owner corrects with new entries; the field says so to every reader. A key never re-signs its own list
  (`rule:resigned_after`).
- **New: `check_extends(old, old_entries, new, new_entries)`** (JS `checkExtends`): a newer list grows the one held,
  with a higher seq, no fewer entries, the held entries first and unchanged, and the same full pages; otherwise
  `rule:extends`. A reader never takes a list that drops or rewrites what it holds, even when every index in it is
  validly signed. `lists.extensions`: 7 cases.
- **New vectors, `states`: an app's account and key at a log position** (the key walk the device check
  and the service's registry share). A change counts for an entry only if its seq is lower and its `effective_at`
  is not after the entry's time; changes take effect in `effective_at` order, then seq. A real signed log of 7
  entries and 9 hand-written answers, including a release logged in the same second as a rotation, and a delayed
  change overtaken by an immediate one.
- `conformance/popsnip/records.json`: 143 records (the revocation cases now on pages, 11 new), `page_size`, and
  `lists`: 8 whole-list cases over pages and indexes written once by name (two pages of 257 entries, an empty list,
  pages swapped, missing or changed, a short page before the last, a count the pages don't hold).
- **`MIN_BOLLAWAX` is now 0.3.7**, the Bollawax this version was tested against: Bollawax 0.3.6 writes the revocation
  list unpaged. **`SPEAKS` is unchanged** (`popsnip: "popsnip/1"`): Bollawax 0.3.6 shipped its Pop Snip service
  switched off, so no unpaged list was ever published, and a 0.4.0 reader refuses a paged list rather than misreading
  it.

## 0.4.0 (2026-11-16)

Shipped with Bollawax 0.3.6. **Mostly additive, with two stricter checks.** Breaks first:

- **Changed meaning: `bollardeck.pxs` reads `HEAD` as strict JSON (the PXS specification, §5).** A new public
  `pxs.loads(text)` takes RFC 8259 and no more: no `NaN` or `Infinity`, every number one a 64-bit float
  holds (`1e400` is refused), every whole number one 64 signed bits hold, and at most 32 lists and objects
  one inside another, counted before parsing so it never raises `RecursionError` (a deep `HEAD` did on
  Python 3.11). `_check_head` uses it in place of `json.loads`, so `validate` now reports V7 for a `HEAD`
  it used to pass, as the Pop Snip engine's reader already did. `conformance/pxs/blocks.json`: 43 vectors
  (8 new: `v7-head-nan`, `v7-head-infinity`, `v7-head-number-too-large`, `v7-head-wide-integer`,
  `v7-head-nested-33`, `v7-head-nested-1500`, `head-nested-32`, `head-widest-integers`).
- **`bollardeck.corpus._ed25519.verify` refuses a public key or an `R` of small order** (the 8 torsion points), as
  libsodium does. Such a key has no secret behind it: the identity point "signs" every message. No real key or
  signature is affected.

New: `bollardeck.popsnip`, and `SPEAKS` gains `popsnip: "popsnip/1"`.

- **`bollardeck.popsnip`, a new part** (`python/bollardeck/popsnip/`, `js/bollardeck.popsnip.js`): the signed records
  of Pop Snip apps, the third-party apps that live at `<name>.popsnip.app`.
  - Twelve kinds:
    - the launch-key certificate, its revocation, and a reaffirmation (signed by the release key);
    - launch, publish, rekey, rekey-cancel, the log head and the revocation list (signed by a launch key);
    - the release manifest, the key proof and the rekey request (signed by the developer's key; a rekey
      request's signature travels as the rotation's `old_key_sig`).
  - **One canonical form:** the record minus `signature`, keys sorted, no spaces, printable ASCII strings and safe
    integers only. Every signature covers `popsnip/1\n` plus that form, so a Pop Snip signature can never pass as a
    signature on a Bollawax release record.
  - **Strict parsers in both languages:** no repeated keys, no fractions, no `NaN`, nesting at most 32 deep.
    Depth is counted over the text first, without recursion, so deep input is `bad_json` before anything else.
    An integer literal past 2⁵³−1 is refused as `bad_number`, however long.
  - **The same refusal codes in both languages.** `check(record, signed=False)` checks a record about to be
    signed. Every signer checks before signing and again after.
  - Vectors in `conformance/popsnip/records.json`, written by `tools/popsnip_vectors.py`, with real Ed25519
    signatures by test keys whose seeds are printed there.
  - Public keys in records must be able to sign: the canonical encoding of a point on the curve, not of small
    order. That's checked in both twins (`isPublicKey` in JS). A challenge stays 32 bytes of anything.
  - `data-parts` takes `popsnip`.

## 0.3.0 (2026-11-12)

Shipped with Bollawax 0.3.0. **Mostly additive, with breaks.** Nobody outside Bollawax used 0.2.0, so
these changes are noted here and not deprecated first. Each is marked "Changed meaning" below unless it
says otherwise:

- the gesture engine reads two kinds of late key event differently;
- a `HubClient` keeps a person's manifest in memory, not on disk;
- `attest.verify_attestation` binds a manifest's signed fields, so a rights change needs a new edition;
- the licence gains a ninth capability, `stream_render`, off for `full` and `morpus_only`;
- the keymap's pocket context gives button 2 a triple tap;
- `bollardeck.deck` is no longer a placeholder, and the schema validator refuses NaN and infinities.

New parts: `bollardeck.help`, `bollardeck.pxs`, `bollardeck.deck`, and the `nowplaying` and `transport` schemas.

- **`bollardeck.help`, a new part** (`js/bollardeck.help.js`, page helpers in `js/bollardeck.dom.js`,
  `python/bollardeck/help.py`): help content keyed by page and scenario (`help-pack/1`), eight struggle
  detectors and the rules for offering help without nagging (`help.engine`), and scripts that drive the
  help boxes for tours and recorded videos (`help-director/1`, `help.play`, WebVTT captions). The page
  helpers never set a `style` attribute. Constants `HELP_*`; schemas `help-pack`, `help-director` with
  vectors; `data-parts` takes `help`.
- **`bollardeck.pxs`: read, write and validate `.pxs`, the Pop Snip format** (Pompas' extended song format,
  PXS specification v1): an IT module followed by a PXS block (a 16-byte header, typed chunks, and a 12-byte
  footer with the block's offset and a CRC-32). `validate(data)` applies rules V1-V9 with the amendments agreed
  with Amorphus (detection by content, HEAD checked for meaning, only HEAD's flags checked) and never raises;
  `attach(module, chunks)` writes a block (chunks other than HEAD deflated) and the `PXS1` fingerprint;
  `read_chunks(data)` reads them back; `measure_it(data)` is the IT structure check and finds the module's end.
  `conformance/pxs/blocks.json`: 35 vectors (11 valid, one or more invalid per rule), written by
  `tools/pxs_vectors.py` from a made-up module.
- **`cues.at()` and `cues.compile()` no longer need `bollardeck.schema.js`.** A page that loads only
  `bollardeck.js` and the cue part could not draw a cue list: checking it threw "checking a cue list
  needs bollardeck.schema". Without the validator, `cues.problems()` now checks the `cue` schema's
  rules itself (the same verdict on every vector) and reports them with the same pointers, keywords
  and text; with it loaded, the schema is asked as before. `cues.run(..., {properties: false})` works
  on such a page. Nothing that worked changes.
- **The gesture engine's clock can be read, and a host time after the host's last is never refused.**
  When `key()` places an announced press by its beginning (rule 9), its release may land at
  `began + hold_ms`, later than any time the host gave; `tick`, `down`, `up` or `cancel` with a later
  host time then raised "time ran backwards". Such a time is now read as the engine's clock; a time
  behind the host's own last one still raises. New: `engine.now_ms` (JS `engine.nowMs()`).
- **Changed meaning: a release read more than `PRESS_LOST_MS` after its announcement is still that
  press.** `key()` matched the release only after giving up announcements older than
  `PRESS_LOST_MS`, so a late-read release was placed at its reading and chained with taps made after
  it. It is now matched first and placed at its announcement; only announcements nothing is read for
  are given up.
- **Changed meaning: a press judged by its own two times closes a chain's window that closed before
  it began.** A late key event whose press began after the pending chain's window had closed (an
  announcement held the window, and was lost) joined that chain. The chain is now reported as it
  stood when its window closed, and the press starts its own.
- Vectors: `key-engine-clock-ahead-reads-a-later-host-time-as-its-own`,
  `key-engine-clock-ahead-still-refuses-a-time-behind-the-host-s`,
  `key-release-read-after-press-lost-ms-is-matched-before-the-hint-is-given-up`,
  `key-press-judged-by-its-own-times-closes-a-window-that-closed-before-it-began`.
- **`ManifestRefused.manifest`**: the manifest that was refused, as plain dicts and lists that are the
  caller's own (None when there was nothing to read). A host no longer has to read the cache's copy
  after a refusal.
- **Changed meaning: a person's manifest is never written to disk.** What a `HubClient` fetches for a
  named person (`acting_for`: a manifest with the owner's address and the access list, a listing)
  is held in that client's memory, where ETag revalidation and the offline fallback still work for
  as long as the client lives; nothing is written under `<cache>/.for/`. `HubClient(...,
  keep_for_person=True)` keeps the 0.2.0 behaviour (a separate copy on disk per person). What a client holds
  for people is bounded (`HELD_MAX`, the least used first out) and `HubClient.forget(person)` lets
  it go.
- **`Corpus.open_art_ranged(name, verdict, byte_range=None, range_header=None)`**: one cover image,
  streamed for a relay, as `open_audio_ranged` streams a recording (the source's status, 200, 206 or
  416, and the headers a relay passes on). Needs "store_art". `name` is an art file's name or a row
  from `tracks()`, whose `art_url` must point into the corpus's art. Hub and local corpora. A row's
  `art_url` and `audio_url` are checked segment by segment after decoding (no empty, `.` or `..`
  segment, even percent-encoded twice), not by prefix alone.
- **`Corpus.attestation_record()`**: the signed edition record the manifest's `attestation` block names,
  as `attest.verify_attestation()`'s keyword arguments (None for a file that could not be had). A
  local corpus reads `<root>/locker/<edition>/`; a hub corpus asks the hub's new route
  `/api/corpi/<ID>/attestation/<edition>/<file>`, which a hub serves where it serves the whole
  manifest (never to the study-only engine for a corpus that is not public), and keeps a whole record
  beside the cached corpus, so a corpus mirrored from a hub can be checked like a local one
  (Bollawax 0.3.0). Metadata: no verdict needed.
- **Changed meaning: `attest.verify_attestation` binds the manifest's signed fields.** `record` fails unless the
  manifest says what the edition signed (`attest.signed_field_problems`): the corpus's id, number, slug, name,
  artist and edition label; the licence's scope and its eight permission flags (`SIGNED_FLAGS`, read as the SDK
  reads a block on paper); consent; the owner's address. Everything the edition does not sign may change after it
  without a new edition: packing fields, counts, descriptions, the licence block's bookkeeping; `access` and
  `visibility` are not signed. A record that states no licence does not vouch for the manifest's rights. Before,
  a manifest rewritten around a genuine attestation block (another licence or owner) verified.
- **Licence: a ninth capability, `stream_render`** (Bollawax 0.3.0): the corpus's MIDI may be
  played rendered through Pop Boll's own sounds, never a recording. On by default for `public_domain_midi`, off for
  `full` and `morpus_only` unless the block grants it; `stream_audio` still means recordings. The schema, both
  bindings' scope tables, `attest.SIGNED_FLAGS` (an edition signed before the ninth flag existed holds it at the signed
  scope's default: such an edition still verifies, and a manifest cannot grant `stream_render` around it) and gate vectors. New: `gate.listen(manifest, identity, render=False)` (JS
  `corpus.listen(manifest, identity, render)`): a recording needs `stream_audio`, a render `stream_render`.
- **Keymap: `tap2x3` in the pocket context is `pair`** (a new verb in `POCKET_VERBS`): it starts pairing the cart with
  a person's Pop Boll account (Bollawax 0.3.0). In the pocket context button 2 now has a triple
  tap, so `combos_from_keymap(KEYMAP, ("pocket",))` gives it (2, 3); with no context nothing changes.
- `parse_key_line` says what it always did: the word `down` is lower case only, and a line with
  `DOWN` is not a key line. No change in meaning.
- **Schemas `nowplaying` and `transport`**, with vectors: what a player is playing (the bollardeck
  `nowplaying` body; `song_id`, `title` and `position_ms` required, unknown members allowed, optional
  `lane` 0 to 3 and `player`), and the transport and volume writes that control one (`cmd` play, pause,
  stop, next, prev; volume `set` 0 to 1 or `step` ±1, never both; optional `lane`). Shared by docks,
  watches and players (Bollawax 0.3.0).
- **`bollardeck.deck`, a minimal deck service and its client** (a draft, as Part A is): the bollardeck/1
  handshake (`hello`, `welcome`), grants with the spec's defaults and the user's consent per dock
  (`Deck.approve`, `revoke`; `consent=` is told what waits), subscriptions, writes answered by a
  registered handler (`volume` and `transport` checked against the `transport` schema; `nowplaying`
  published only when it fits its schema), the spec's error codes. Transports: in one process
  (`pair`) and a Unix-domain socket (`serve_unix`, `connect_unix`); BLE and USB come with the cart's
  deck. `bollardeck.deck.sim` has a made-up player and dock; `examples/deck_client.py` is a sample
  third-party client (Bollawax 0.3.0).
  Hardened before release: consent is applied only to a session whose transport proved who the peer is (on
  a Unix socket, the kernel's peer uid, and on Linux its executable; `peer_identity`), never to vid
  and pid alone; NaN and Infinity are bad requests, and the schema validator refuses non-finite
  numbers; a handler that fails is answered `busy` or `bad_request` and the session lives on; each
  Unix-socket peer has a bounded outbox and its own writer, and one that stops reading is
  disconnected without holding up `publish`; requests past `rate` (20 a second) are `rate_limited`;
  `limits["max_line"]` is enforced and never above `MAX_LINE`; a server takes at most `max_sessions`
  connections and lets closed ones go; client callbacks that fail are logged, a callback may not call
  `request()`, and `inbox` keeps only what no callback took, the newest `INBOX`.
  Also: a callback may not call `request()` on any transport, in-process `pair()`
  included (it deadlocked there); the state topics (`COALESCED`: state, nowplaying, corpus, led,
  led_ring, matrix) keep only their latest message in a peer's outbox, so a burst never drops a peer
  that is reading; `serve_unix` replaces only a stale socket at its path (a regular file is
  FileExistsError, a live deck's socket EADDRINUSE) and `close()` removes only its own; a macOS
  `xucred` of an unknown version fails closed, and a Linux peer whose executable cannot be read is
  known by its uid alone, said once in the log. A session that ends still writes what it
  had queued (the peer refused with `no_common_api` reads why), and writes from all sessions
  together are limited too (`write_rate`, 40 a second).

## 0.2.0 (2026-11-11)

Additions for a cart: a handheld player that plays on its own and in a dock. Bollawax 0.2.5 is built
on it. **Additive only**: no existing vector or schema changes meaning, `PowerState` above all, and
with no context named every keymap answer and the default combos are what they were in 0.1.0. No cart
exists yet: the cart's additions are tested against the simulated board, not on hardware.

- **Detection finds a Uno Q by its board model and inside a container.** The built-in rule also takes the
  model `Arduino SA,Imola`, which the board's device tree says. With no device-tree model at all (a
  container: Docker hides `/sys/firmware`), a Unix socket at `$ARDUINO_ROUTER_SOCKET` (default
  `/var/run/arduino-router.sock`) means `unoq`; a `tcp://` address or a plain file does not. A model naming
  another board still decides, registered families' rules still come first, and `$BOLLAWAX_HAL` still
  wins. `detection.router_socket(env)`, constants `ROUTER_SOCKET_ENV`, `ROUTER_SOCKET`, `UNOQ_MODELS`.
- **Keymap: an optional `pocket` context.** A keymap may carry a `pocket` map (player verbs for a cart
  with no dock), looked at before `idle` when no prompt is showing and the caller names the context:
  `keymap.resolve(gesture, prompt=None, keymap=KEYMAP, context=None)`, JS `resolve(g, p, keymap,
  context)`. `combos_from_keymap(keymap, contexts=())` and JS `combosFromKeymap(keymap, contexts)`,
  `keymap.combos(keymap, contexts)`. Constants `KEYMAP_CONTEXTS`, `POCKET_VERBS`; the platform `KEYMAP`
  gains its `pocket` map. With no context every answer and the default combos are what they were.
- **`PowerState.source` and `PowerState.charging`**, with defaults ("unknown", None): the three-field
  form means what it did. Constant `POWER_SOURCES`.
- **Optional hal subsystems**: `FilePlayer` (`play_file(path, offset_ms) -> Handle`, `can_play`),
  `AudioRoutes` with `Route` (`available`, `current`, `select`, `volume`, `set_volume`), `Bluetooth`
  with `BtDevice` (`devices`, `pair`, `pairing_until`, `connect`, `disconnect`, `forget`);
  `Board.files()`, `Board.routes()`, `Board.bluetooth()`. A board module without them gets the
  simulator's (`sim.NullFiles`, `sim.SimRoutes` from `$BOLLAWAX_SIM_ROUTES`, `sim.SimBluetooth`).
  `HAL_API` stays 1. Constant `AUDIO_ROUTES`.
- **Descriptors**: schemas `dock-descriptor` (version 1, a draft for Bollard v2, with the cart-made
  classes `none` and `plain` and the charge budget `charge_w`) and `cart-descriptor` (version 1), with
  vectors. `device.dock` gains `NO_DOCK`, `PLAIN`, `problems`, `charge_budget_w`, `role_for`,
  `is_dock`; `AVAILABLE` stays False (the `Dock` protocol still waits for Bollard v2).
  New `device.cart` (`problems`, `ROLES`). Constant `CART_ROLES`.
- **Decoders for `play_file`**: `device.decode`, standard library only. A registry (`register`,
  `unregister`, `decoders`, `for_path`) asked newest first, so a program can add a container of its
  own; built-ins `webm-opus` (a small Matroska reader, `webm_packets`, with libopus through ctypes),
  `sndfile` (libsndfile through ctypes: MP3, FLAC, Ogg, WAV, AIFF) and `faad` (the program, for AAC in
  MP4/M4A or ADTS). Each reports `available()` False where its library or program is missing.
- **Decoders: one error type, and faad that cannot hang `open`**:
  `decode.DecodeError` (a `ValueError`) for every damaged or unreadable file, from any
  decoder, in `open` or in `read` (a short field, which raised `struct.error`, included); faad gets the
  file's absolute path, has `FAAD_HEADER_S` (10 s) to begin its WAV before it is stopped, and reaches a
  raw ADTS offset on the first `read` rather than inside `open`.

## 0.1.0 (2026-11-10)

The first version. Bollawax 0.2.4 is built on it. It contains:

- **Schemas and constants.** JSON Schemas for eleven formats with one validator in Python and
  JavaScript, and `constants/constants.json`, the one source of the timings, button names, cue
  values and the keymap, generated into both languages. The maker registry, `constants/makers.json`.
- **The corpus client and its gate** (`bollardeck.corpus`): a corpus reader that hands over
  content only against a verdict, the licence gate, the hub client with its cache, attestation
  checks and the discovery file of a self-hosted corpus. The browser has the gate and a `fetch`
  hub client.
- **The device layer** (`bollardeck.device`): the hardware abstraction with a simulated board,
  device identity and maker codes, the gesture engine, button cues and the keymap.
- **Routines** (`bollardeck.routines`): the loader, the guard, the limits, the manifest reader, a
  simulator and a command line.
- **The browser binding** (`js/`): plain scripts with no build step, for a page and for Node.
- **The matrix engine** (`bollardeck.matrix` and `js/bollardeck.matrix.js`): every frame of the
  13 × 8 LED matrix, the same in both languages.
- **Conformance vectors** (`conformance/`): what any implementation of the above must pass.

The dock protocol, the deck client and the Glass Snipler types are placeholders.

### Notes from Bollawax's adoption

Before this version was cut, Bollawax's own adoption of the SDK asked for the things below. Each
is an addition unless its line says **changed**; "changed" compares with the SDK as Bollawax first
pinned it, before 0.1.0.

#### Device

- **Key lines for a press beginning.** `hal.base.parse_key_line` reads `<button> down [t_ms]` as
  `{"t": "key", "i": button, "down": 1, "t_ms": ...}`; `hal.base.key_line(button, down=True, t_ms=...)`
  writes it; `hal.sim.StdinKeys` yields it. `hal.base.KEY_DOWN_WORD`.
- **Changed: a press beginning is only a hint**, in `GestureEngine.key` and the JS `engine.key`. A
  press is a tap or a hold by the `hold_ms` its release states, never by when the release is read.
  A beginning with no release is a lost press: it yields nothing and the next press on that button
  is its own. Before, `key({"down": 1})` fed an edge, so a late or lost release became a hold.
  What the hint does: it keeps a tick from reporting pending taps as singles while the next press
  of their chain is held (for at most `hold_ms`).
- `GestureEngine(press_lost_ms=)`, `engine.waiting(button=None)`, the constant `PRESS_LOST_MS`
  (5000). JS: `pressLostMs`, `engine.waiting(b)`.
- **`Gesture.hold_ms`** (JS `holdMs`): how long the press lasted. **Changed:** `Gesture` has a
  sixth field, so a `Gesture` built by hand with five no longer equals the engine's.
- `GestureEngine.set_combos(combos)` and JS `engine.setCombos(combos)`: change the combos of a
  running engine without losing a press in flight or a pending tap.
- The gesture vectors' events gained `{"edge": "key", "key": {...}}` and `{"edge": "combos", ...}`,
  and an emitted gesture may state `hold_ms`. 24 new timelines.
- A release is matched to its announcement before the hint is believed: one that states its own
  time belongs only when it began within `PRESS_MATCH_MS` (100, a new constant) of it. A release
  with no `hold_ms` is never a hold from a hint's age. `up()` and `cancel()` end a hint for their
  button. A key event from the past never moves a chain's window back.
- The engine's docstring says it raises on a time that runs backwards and that clamping is the
  host's job.
- **A routine manifest may be JSON.** `routines.yamlsubset.loads` reads a document that is one
  JSON object (and a one-line flow mapping at the top), as `spec/bollardeck.md` says. Nothing
  nested more than 64 deep, and no `\ud800` to `\udfff` escape. 23 vectors.
- `device.keymap.is_gesture(name)`.

#### Browser

- `gestures.listen`: `opts.onChange(button, isDown, {tMs, raw, kind})` for every press beginning
  and ending, and `listening.setCombos(combos)`.
- `cues.apply(elements, entries, {properties: false, undriven: "off"})`, and the same two options
  on `cues.run`.
- `data-parts` takes a list: `data-parts="cues matrix"`. An empty `data-parts` still loads
  every part.
- `gestures.listen`: the engine is fed even when `onChange` throws, and `stop()` cancels a press
  in flight, telling `onChange` (kind `"cancel"`). **Changed:** `stop()` used to leave a press
  in flight as it was.
- `keymap.isGesture(name)`.

#### Corpus

- **Who a client acts for.** `HubClient(acting_for=)`, `hub.corpus(id, acting_for=)`,
  `hub.listing(acting_for=)`, `hub.corpora(acting_for=)`, sent as `X-Pop-For`. JS: `actingFor`.
  **Changed:** `listing(for_email=)` sends the header too; the address is no longer in the URL
  (`?for=`). A corpus fetched for a person is cached under `<cache>/.for/<hash>/`.
- **Reasons on errors.** `CorpusUnavailable.reason` / `.status`, `NotAvailable.reason` / `.status`
  (`model.NOT_AVAILABLE_REASONS`), `HubError.status`. JS the same. **Changed (JS):** a track
  listing the hub cannot be reached for rejects with `NotAvailable` (`unreachable`), as Python does.
- `Corpus.open_audio_ranged(file, verdict, byte_range=, range_header=)` returns a `RangedAudio`
  (status 200, 206 or 416, the headers a relay passes on). `open_audio` takes a suffix range
  `(None, n)`. **Changed:** `open_audio` checks its `byte_range` before asking (a range it
  cannot read, such as `(5, 2)`, is `NotAvailable`, `bad_range`, where it was sent to the hub
  as written), and every audio open asks for the bytes uncompressed (`Accept-Encoding: identity`).
- `HubClient.listing()` returns a `Listing` (a list) whose `from_cache` says when the hub was not
  reached.
- The DNA is revalidated with its ETag instead of fetched again. `Corpus.manifest_view()` is a
  read-only manifest with no copy per call; `copy.deepcopy`, `copy.copy` and `pickle` of it give
  plain dicts and lists.
- A name for `acting_for` that is not a string raises. A hub answer that is not HTTP is
  `HubUnreachable`. JS sends `cache: "no-store"` on a request made in a person's name; a hub must
  answer corpus routes with `Vary: X-Pop-For, Authorization`.
- **Changed: the gate has a floor under its clock for a corpus held in a cache.** It reads no
  time earlier than the last revalidation (`Standing.revalidated_at`) or than the new
  `Standing.witnessed_at`, the latest reading of the device's own clock at a revalidation attempt
  since then. So a clock set back while the hub cannot be reached does not reopen a licence that
  was seen to close. It is not a seal: the reading is taken at attempts (at most `retry_after`
  apart while offline), and a hub answer starts the floor again from that moment, which is also
  how one wrong reading of the clock heals. Python and JS.
- **Changed:** `Corpus.may(now=...)` judges at `now` and does nothing else. Revalidation runs on
  the corpus's own clock; asking about another time writes nothing and asks nobody.
- `HubClient.corpus_gate()` (JS `hub.corpusGate()`): the hub's `corpus_gate` in `/api/version`.
- The corpus-manifest schema's description of `licence` says a missing block is refused.
- Vectors: redaction (18 gate cases, one schema vector), the clock set back (11 cases).

#### Matrix

- **`bollardeck.matrix`**, the Python LED matrix frame engine, the twin of `js/bollardeck.matrix.js`.
- `tools/pin_vectors.py` pins the matrix vectors from the SDK's own Python. 150 new matrix
  vectors (1,135).
- **Changed (JS):** a temperament whose `period`, `floor` or `span` is `null` is read as 0, as the
  device reads it, not as the default.
