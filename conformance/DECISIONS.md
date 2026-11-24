# Decisions

Where a schema or a specification page left room, this is what the SDK does and why. It is for
someone writing another implementation: the vectors in this folder pin most of these, and the
file that does is named. A schema says what a document may look like; these say what a reader
does with it.

## The corpus gate

Vectors: `corpus-gate/`.

**The licence block**

- **No block, or `"licence": null`, allows nothing** (`licence_missing`). A corpus with no stated
  licence is not assumed to be open. `see` is still answered, so a client can list the corpus and
  say why it cannot be used. (`licence-state.json`)
- **The `license` spelling is honoured only when `licence` is null or absent.** Both present with
  equal content is fine; with different content the manifest is refused (`licence_ambiguous`),
  even for a capability both would allow, because the gate cannot know which was meant.
- **Times are UTC only**, in exactly the schema's form. An offset is refused, not dropped. A date
  alone is midnight UTC. A time that fits the pattern and is not a real moment (30 February)
  closes the block (`licence_invalid`); the schema cannot catch that.
- **A licence closes at the instant itself** (`revoked_at <= now`). When both `revoked_at` and
  `expires_at` have passed, the reason is `revoked`.
- **`unknown_scope` and `newer_version` are named only when they are the manifest's only fault.**
  Otherwise the reason is `manifest_invalid`. All three refuse: what the code does not understand
  is not allowed.

**The manifest**

- **A manifest passes its schema or nothing is read from it.**
- **`id` must equal `number` (four digits) and `slug`, joined by a hyphen.** The schema cannot say
  this.

**Visibility**

- **A missing `visibility` is public.**
- **A corpus that is not public refuses every capability**, not only listing, to an identity that
  is neither its `owner_email` nor in its `access` list (compared trimmed and lower-cased).
  Visibility is checked before the licence, so a stranger does not learn a private corpus's
  licence state. (`visibility.json`)
- **`Identity(service=True)` passes the visibility check.** It stands for the platform's own
  engine, which may study a private corpus if its licence allows study. It is the caller's claim;
  the gate cannot verify it, and a hub decides for itself what it serves to whom. **Keeping the
  engine to study only on a corpus that is not public is the hub's job, not the gate's:** a hub
  answers "not found" to the engine for such a corpus's tracks, audio, art and bundles. The gate
  does not refuse them itself, so a device can still play a private corpus it holds in its own
  folder.

**Offline, revalidation and the clock**

Vectors: `corpus-gate/offline.json`.

- **A date the device holds applies; news it has not heard waits.** When the hub cannot be
  reached, a cached corpus keeps working on the licence block it holds, and every verdict says
  since when it is unverified. An `expires_at` in that block is honoured by the device's own
  clock, online or not. A revocation made on the hub is news: it applies at the next successful
  revalidation, at once. A `revoked_at` already in the cached block that passes while the hub is
  unreachable is treated as news too (allowed, with `pending: "revoked"`).
- **A corpus read from a local folder has no grace.** Its manifest is the truth and the clock
  applies as given.
- **The clock has a floor, for a cached corpus only.** The gate reads no time earlier than the
  last successful revalidation, or than the latest reading of the device's own clock taken at a
  revalidation attempt since then. So a clock set back while the hub is unreachable does not
  reopen a licence that was seen to close. **It is not a seal.** The reading is taken at attempts,
  so a clock set back between two attempts, to a time after the last one, is believed. A hub
  answer starts the floor again from that moment, which is also how one wrong reading of the
  clock heals. A time the caller supplies to `may(now=...)` is judged and never recorded.
- **Unreachable** is no connection, a timeout, a broken body, HTTP 5xx, and also 401, 403 and
  429. A 404 or 410 for a manifest that was served before marks the corpus `withdrawn`: the gate
  refuses everything, `see` included, until it is served again.
- **Nothing is deleted.** A revoked or withdrawn corpus's cached files stay on disk; the gate
  stops handing them out.
- **A manifest that starts arriving broken closes the corpus** (`manifest_invalid`), and that is
  remembered, so a restart does not reopen it.

**The hub client**

- **The token never leaves the hub.** A redirect to another scheme, host or port is refused, and
  so is any URL in a track listing that points off the hub. A token is not sent over plain http
  except to a loopback address, unless the caller says so. The browser client refuses every
  redirect, because `fetch` follows first and tells afterwards.
- **Who a request is for travels in the `X-Pop-For` header, never in a URL**, and that person's
  copy is cached apart from everyone else's. The name is the caller's claim until sign-in exists.
- **One corpus is never silently substituted for another.** Selecting ids that are missing raises
  unless the caller asks for a fallback, and the result says what was missing.

**Attestation**

- **Five checks, each reported for itself**: the listing's hash, the attestation document against
  the manifest and the listing, the key id, Ed25519, ML-DSA-65. The whole is `verified` only when
  all five verified. Where the platform's OpenSSL does not know ML-DSA-65, that check is
  `not_checked` and the whole is `partial`, never `verified`.
- **The caller supplies the public keys.** The module fetches nothing.
- **A self-hosted origin is discovered and checked, never read as a corpus.** HTTPS only, and a
  discovery file that carries a secret is refused by its schema.

## The device layer

Vectors: `gestures/`, `keymap/`, `cues/`, `cue-render/`, `yaml/`.

- **A button is its number**, 1, 2 or 3. `inner`, `middle` and `outer` are the `bollardeck/1`
  wire's words; `cues.to_wire` and `from_wire` translate at that boundary and nowhere else, and a
  wire-form cue is refused by the SDK's own readers so the two cannot be mixed by accident.
- **Two cues for one button make the list invalid**; the order of a list means nothing. A strict
  reader refuses. A light loop must not stop for one bad cue, so `normalise` repairs instead
  (it keeps the last) and reports every repair. Nothing is dropped silently.
- **All three buttons are always answered when a list is rendered**, with `driven: false` for a
  button the list does not mention: "not driven" is not `off`. Reduced motion draws pulse and
  chase as on. A level becomes a pixel by rounding half to even.
- **The gesture engine is driven by edges and by times it is given.** It keeps no clock, and a
  time that runs backwards is an error: clamping is the host's job. Debouncing belongs to the
  board. A hold fed as edges is reported the moment the press has lasted `HOLD_MS`, while the
  button is down. A complete press from a board is a tap or a hold by the `hold_ms` it states,
  never by when its line was read.
- **A press beginning is a hint, not a gesture.** It can keep pending taps from being reported
  early; it cannot turn a tap into a hold when the release is late or lost. A release is matched
  to a beginning only when their times agree within `PRESS_MATCH_MS`, and a beginning with no
  release is forgotten after `PRESS_LOST_MS`.
- **A gesture carries the time it became certain.** A lone tap on a button that waits for a
  multiple tap is reported when the wait ends, with that time.
- **In the keymap a prompt meaning says what it is**: `{"choice": x}`, `{"do": name}` or null.
  Null takes the gesture and does nothing, which is different from a gesture the keymap does not
  claim. `always` is consulted first, then `prompt` while a prompt shows, else `idle`. A keymap
  whose version is not 2 is refused, so an older file cannot be misread.
- **Identity is read and never assigned.** A device identity file that exists and cannot be used
  is an error, not an absence, so a caller cannot overwrite a damaged identity by mistake.
- **The routine manifest reader coerces nothing.** It takes a strict subset of YAML and refuses
  every plain value that YAML 1.1 and 1.2 read differently (`yes`, `010`, `1e3`, a date), with the
  line number. A document that is one JSON object is read as JSON, refusing what the two would
  read differently: a repeated key, an exponent, a surrogate escape, nesting deeper than 64.
- **A limit looser than its hard cap is read as the cap.** An unknown limit is refused.

## The dock link

Vectors: `dock-descriptor/`, `dock-message/`, `dock/behaviour.json`.

- **`slot.active` is the only truth for "is this cart seen".** A two-slot dock keeps the unseen
  cart's video link up behind a copy of the screen's EDID, so nothing a cart can measure says
  otherwise. Both carts run everything; the screen, its touch and the three buttons follow
  `active`, and each cart's knob is its own.
- **A dock never names a person, and a descriptor never carries the carts' proof.** For the
  other slot a dock says `empty` or `unknown`, and nothing else is valid there, in a descriptor or
  a message: a dock is in the threat model (anything can be plugged into a slot), and a value a
  dock could send must never grant what only the carts' own proof may. Whether two carts are one
  person's is proved between them over the link and kept by them. `peer_may_have_changed` says
  when a cart drops that proof: at every `link` and every `hello`, valid or not.
- **A message that fails its schema changes nothing.** `apply` takes the message whole or not at
  all; a dock's state is never half-updated. Before a `hello` there is nothing to apply to, and a
  `swap` or `link` that names another slot index than the descriptor's is refused: a cart changes
  slots only by leaving, which closes its port. A `link` that is `up` with the other slot `empty`
  is refused by the schema.
- **Numbers every reader holds.** A number that is not finite, or is whole and beyond 2^53 - 1
  either way, anywhere in a descriptor or a message (members the schema does not name included),
  is a problem, and `parse_line` refuses a line that holds one. Python and JavaScript would
  otherwise read the same line as different values.
- **Not cross-checked:** that `slot.index` is one of `slots[]`, that `display.window` fits the
  panel, and repeated `knobs` or `swap` entries. A dock that gets these wrong is wrong; a
  reader does not guess.
- **No answer means no.** A dock does not answer a refused `swap_request`; a cart waits
  `DOCK_SWAP_WAIT_MS` and takes silence as a refusal. There are no error lines on this link.
- **A closed port hears nothing.** What a dock sends while a cart's port is closed is lost, and
  the `hello` on opening says everything, so no message has to be queued.
- **A line is read strictly**, so every reader agrees: JSON without NaN or Infinity, nested at
  most 64 deep (counted before parsing, so no parser recurses on a hostile line), with no number
  outside what every reader holds; a byte order mark is a character, not dropped; a key line of
  ASCII digits (at most fifteen) and nothing after its times; only spaces, tabs, CR and LF trimmed.
  The hal's own key-line reader is looser and stays as it is for the GPIO bridge. `line` writes a
  message another reader may spell differently (`2.0` and `2`), never one `parse_line` reads
  differently.
- **The simulated dock** follows the same rules: the first cart with a picture to arrive is active
  (slot 0 when the dock powers up with both in), a one-slot dock's cart is always active, closing a
  port drops what was waiting for it, and a closed port cannot send.
- **A dock says only what it can know.** `display` is the panel's own size (from its EDID), whether
  it has touch, and whether the dock powers it. The mode a cart sends, and where its picture goes,
  are the cart's own (`bollardeck.opups.layout`). The other cart's colour comes in its own
  `other_colour` message, not in `link`, so a colour never makes the carts drop their proof.
- **The swap is the slot controllers'.**
  - A lamp press, or a request from the cart on screen, sends that cart `swap_soon`.
    `swap_ready`, or 1.5 s, swaps.
  - A lamp held 2 s swaps at once.
  - A request from the cart not on screen only blinks its lamp.
  - When the cart on screen leaves, the other gets the screen with its `link` message: no swap
    reason is invented for it.

## Opups

Vectors: `opup/`, `opup-answer/`, `opup-event/`, `decision/`, `agent-key/`, `opups-setting/`,
`opups/schema-parts.json`, `opups/behaviour.json`, `opups/receipts.json`, `opups/hooks.json`, `opups/url-like.json`. The contract is
popbollard's `docs/OPUPS.md`; these are the places it left to the SDK.

- **Nothing is ever shortened or rewritten.** `problems` names the member and the sender fixes it; the CLI exits 4.
- **A URL-like run (§5) is the contract's one rule**, run by popboll.com through this same code:
  - a scheme and `://`;
  - `www.` at a word start;
  - a dotted name ending in `OPUP_URL_TLDS` or `xn--`, with no label character before it or after it.

  A person's own agent is held to the first two parts, and may put URLs in details and fact values. The label
  character's whitespace is spelt out (U+0085, U+1680, U+180E and U+FEFF besides the ranges), because `\s` differs
  between Python and JavaScript. popboll.com's word screens may refuse more from people, apps and popboll.
- **A JSON text is read strictly** (`loads`): no repeated key, only whole numbers written as such within
  ±(2^53 - 1) (`1.0`, `1e2` and `-0` are refused, never converted), no lone surrogate, at most 64 deep. A document
  already parsed cannot show `1.0` apart from `1` in JavaScript, so read a sender's text with `loads` first.
- **Hashes are of what is stored.** An empty body, details or facts list is left out, and defaults are not filled
  in. A subject is hashed exactly as sent.
- **A receipt is checked with the SDK's own Ed25519** in both languages: the RFC 8032 equation `bollardeck.popsnip`
  pins, never a platform verifier. `answer` may be the value the caller needs (`{"approved": true}`) or the whole
  answer. Given a `seen` store, a receipt is acted on once.
- **Receipt keys come from popboll.com**, whatever base the client talks to, unless that base is a local test
  server. A receipt's trust never follows a URL someone else chose. The set is refetched after an hour, or at most
  once a minute for an unknown kid, a failed fetch included.
- **The sender never follows a redirect** (the Authorization header would go along). A base is https, or a test
  server on this machine, matched by host name exactly.
- **A receipt is read strictly** (no repeated key, no fraction, at most 64 KiB), so two readers can't see
  different claims under one signature.
- **The routine guard is static**, as `BANNED_IMPORTS` is: it refuses importing the sender side by name, and
  `__import__` or `importlib` get past it, as they get past the network bans.
- **The card:**
  - On a Pairtree, `dock-hd` comes first: §15's 1920 × 1080 card, which the 1024 × 600 panel scales down. A mode
    that is neither 1920 × 1080 nor a native 1024 × 600 takes `dock-hd` scaled to it on each axis, with the art at
    the largest whole scale that fits between the bands.
  - Halves round up in both languages.
  - While a card is up, a gesture only the idle map claims does nothing: nothing acts behind a card.
- **Local opups** write `<data>/opups/inbox/<id>.json` (a record without `to`, at level `tap`).
  `<data>/opups/answer.<id>.json` is `{"id", "state", "answer"?}`, written by whatever ended it. That shape is the
  SDK's proposal for the device side.

## The browser binding

- **The two validators report the same places.** For every schema vector they agree on the set of
  (pointer, keyword) pairs, not only on valid or invalid. Message wording is not compared.
  Patterns are ASCII for `\d` and `\w` in both languages, and a length is counted in code points.
- **A verdict is real only if the gate made it.** A copied or hand-built object is refused, and a
  verdict from before a revalidation or a changed manifest is not accepted.
- **The token is asked for, not kept**: it may be a function called at each request, and the
  client names no storage API. A request made in a person's name is never served from the
  browser's cache.
- **A keymap is looked up by own members only**, so `toString` and `constructor` are not gestures.
- **The browser client has no disk cache**, no attestation check and no origin discovery. When
  the hub cannot be reached, a corpus the page already holds keeps working and says since when it
  is unverified; one it does not hold is unavailable.

## The matrix engine

Vectors: `matrix/`.

- **A frame is a pure function of its inputs.** Randomness is a hash of the song id, so the same
  inputs give the same 113 bytes in Python and in JavaScript.
- **Malformed input draws something and never throws**: a song with no shots, a segment with the
  wrong types, a name such as `__proto__`. The vectors include these on purpose.
- **Where the two languages would naturally differ, the vectors decide**: a temperament member
  that is null is read as 0, not as the default.

## Where Python and JavaScript may still differ

On input the vectors do not cover: the wording of a verdict's detail text; a track number written
as a string (JavaScript reads plain decimals only); the order of track titles outside the Basic
Multilingual Plane; redirects, which Python follows when they stay on the hub and the browser
never does.
