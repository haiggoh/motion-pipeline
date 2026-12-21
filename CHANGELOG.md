# Changelog

## [0.13.4] — 2026-12-21 — render-test without timings: clean exit 2 at the entry, not a traceback

### Fixed
- **`--render-test` — plain and `--stills` — on a project whose `timing.json` is absent now exits 2 at the entry with `render-test: needs timing.json — save the timings (step 3) first`, instead of the FileNotFoundError traceback (exit 1) v0.13.3 shipped.** The guard moved to the shared step every render-test route passes through, before `generate()`; the new entry-level test drives `python -m motion_pipeline` for both shapes and asserts the outcome (exit 2, the message, no traceback) — RED against 0.13.3, mutant-proven. Found by dogfooding the released 0.13.3 through the installed binary.

### Kit
- **Spawn kit re-vendored from run-to-completion 1.20.0** (upstream clean at `0d2b268`): `spawn.sh open` gains `--space NAME`; the door-kit spawn and tls checks exit 0 against the new upstream, and the kit consumers (surface_toggle, claude_session, free_agents_launcher, render_robustness, the timing guard) pass against it.
- **hyperframes pin → 0.10.59**, equal to npm latest (0.10.56 had drifted three behind).

## [0.13.3] — 2026-12-20 — deferred final-review minors: licence wording, --stills without timings, malformed keyword picks

### Fixed — the minors the 0.13 final review deferred
- **Catalogue lines whose licence names a non-commercial part now lead with the permission.**
  The playbook printed Lemo-Opuscar's licence starting with "CC BY-NC", although its terms allow
  commercial films; a model reading literally could stop there. Any listed entry with an NC part
  and a quoted `commercial_use` clause now reads "commercial films allowed; …".
- **`--render-test --stills` before the timings are saved exits 2 with a message** ("needs
  timing.json — save the timings (step 3) first") instead of a raw `FileNotFoundError`.
- **A malformed `text.keywords` pick is a clean manifest error.** A `{"from", "to"}` span or a
  list in `keywords` (which takes word id strings) crashed with `TypeError`; it now raises the
  same `ValueError` as every other manifest check, naming the bad value.

### Checked, no change
- The review doubted that long option labels fit at 80x24 on every design page (its test only
  looked at page 1). A new test walks all four pages, the genre page with its 55-character labels
  included: every label is fully visible and the actions stay on screen.

## [0.13.2] — 2026-12-18 — final-review fixes: stale render outputs, saved-answer wording, ai_graphics snapshots

### Fixed — five findings from the final whole-branch review
- **A failed `--stills` rerun no longer leaves the previous still looking current.** The stills
  folder is removed before the new frame is rendered, so a rerun that fails cannot be judged from
  the old still beside it.
- **A failed `--render-test` now genuinely hides its stale output.** `render_scene.sh` makes
  `--out` a DIRECTORY named `<slug>_<S>-<E>.mov`, and 0.13.1's guard tested `os.path.isfile`, so on
  the real thing it never fired and the previous render stayed put looking current. Whatever is
  there is now moved to `.stale.mov`, and the failure line names it:
  `render-test: FAILED (exit N) — no current output; the previous one is …, do not judge from it`.
- **`--check-graphics` names YOUR answers, not the app's internal mode.** A project saved as
  "Full text" with density "key moments" (effective mode: takeover) reported
  `text mode is 'takeover'` — a label nobody picked. It now reports
  `text mode is 'full' with density 'key-moments'`, and the no-picks warning before a render says
  the same.
- **The playbook's manifest example now shows the SFX cue form the playbook teaches.** Section 3
  carried `"offset": 0.0` while section 8 requires a word-anchored `"at"`, so a weak model copying
  the example broke the rule printed directly beneath it. The example now reads `"at": "<word id>"`.
- **`ai_graphics` snapshots survive tidying up.** They were written into `scratch/ai-test/` — the
  one folder `--clean-test-renders` deletes, so the recovery copy was destroyed exactly when
  someone cleaned up. They now go to `scratch/ai_graphics-snapshots/`, the newest 10 are kept,
  only timestamp-named folders inside it are ever deleted, an unchanged tree is skipped, and
  `generate` takes a snapshot too (before, only the render path did).

## [0.13.1] — 2026-12-17 — --stills reaches the shipped CLI entry

### Fixed — `--render-test --stills` was unreachable through the installed app
- The app's launcher runs `python -m motion_pipeline`, whose entry parser forwards a fixed flag
  set to the render CLI — and it never learned `--stills`, so every `--render-test … --stills …`
  invocation failed with "unrecognized arguments" through the installed binary while the render
  CLI's own tests were green. The entry now defines and forwards `--stills`, and rejects
  `--stills` without `--render-test` (exit 2) instead of opening the menu.
- Added: a delivery-level test that reaches the flag through the shipped entry (the dogfood run
  against the installed 0.13.0 copy is what caught it).

## [0.13.0] — 2026-12-17 — The playbook weaker models can follow — verified catalogues, text-mode decisions, SFX word anchors, render-test stills

### Changed — the design wizard asks in a learnable order and says what it inferred (D8/D9/D19)
- The text-mode question comes first (full text / key words only / no text — graphics carry every
  moment / something else), then density, genre and SFX; the summary states the takeover inference
  the app made. A typed answer is never silently full — it applies the manifest's picks. Projects
  saved by 0.12 render unchanged.

### Changed — the motion-graphics playbook is written for weaker models (D10–D13, D26–D31)
- Verified catalogues: skills (design / build / assets / reference phases), illustration libraries,
  image collections and an SFX kit with roles plus CC0 search terms — no entry prints without its
  licence and verification date, and a licence check drops non-commercial or unverified ones.
  Genre → specifics lists ALL matching entries, never a four-option cut.
- The style frame is a gate: ONE still of the hero element at final scale and colours, shown to the
  user and approved before any library or page code (a rejected frame means a new frame, never
  building on). The playbook also states the quality floor, a metaphor bank for concrete visuals,
  the people-and-motion rules (never hand-draw a detailed human figure path by path; limb moves
  name their intention), and a self-critique pass after each test render.
- The rendered playbook is length-bounded to 1.4x the 0.12.0 size (a test holds the line).

### Added — text mode is validated, not ignored (D20/D19)
- `--check-graphics` now fails (exit 1) when the manifest's picks cannot act: takeover picks under
  full text or key-words-only, keywords picks under full text or legacy takeover. A typed answer
  and No text never fail on picks. A typed answer with no picks warns before renders and in
  `--check-graphics` — never silently full.
- Every `ai_graphics/images/*.{png,jpg,jpeg,webp,svg}` needs an `ai_graphics/images/LICENSES.md`
  line (`<file> — <source/author> — <licence>`); an image no declared graphic loads is an
  unreferenced file like any other.

### Added — SFX cues anchor to their own word
- A cue may name `"at": "<word id>"`: its time is that word's start + offset, so a retimed word
  carries its cue (an unknown id makes the manifest invalid). An offset-only cue that lands within
  50 ms of a DIFFERENT word's start warns, naming the word to anchor to.

### Added — `--render-test --stills` for style frames and self-critique stills
- `motion-pipeline --render-test <project> --stills w13,2.50` renders one still per anchor word id
  (word start + 0.25 s, clamped to the word's end) or per seconds value into
  `scratch/ai-test/stills/`, printing one `still: <absolute path>` line per frame. An unknown word
  id or a time outside the VO exits 2, and `--stills` without `--render-test` exits 2.

### Added — the colours screen warns when an accent is invisible (D25)
- An accent or highlight bar whose contrast against a background is under 1.5:1 is named with the
  background it disappears on (`accent #ffffff is nearly invisible on background 1 (#ffffff) — pick
  a colour that stands out`). A warning, never a Save blocker.

### Fixed — render robustness (A9–A13)
- A failed test render no longer leaves its previous output looking current (the fixed-name output
  is removed before the rerun); the count-only lint line is followed by `hyperframes lint
  --verbose` detail; the capture retries up to 3 times for the spawn ETIMEDOUT class; the render
  prints a live ETA measured from its own observed throughput; staging snapshots ai_graphics
  beside the staged copy.

## [0.12.1] — 2026-12-17 — free-agents found-but-failing is no longer 'not installed'; Whisper base named

### Fixed — "free-agents is not installed" when it is installed (user 2026-12-16)
- When free-agents was found but listing its models failed, the graphics step said it was not
  installed. It now says where it found free-agents, shows why the listing failed, and suggests a
  restart. "Not installed" appears only when free-agents really is missing.

### Changed — the Whisper choices name their model
- The aligner choices now read "Whisper base (falls back to estimate when not installed)" and
  "Whisper base — required, no estimate fallback". The old "Whisper (required)" did not say which
  model it used. Saved projects are unchanged. Whisper large-v3-turbo is planned for 0.14.0.

### Chore
- Carried from main since 0.12.0: the 0.11.5 CHANGELOG heading has its subtitle back, and an unused
  loop variable in the hyperframes-latest check is gone.

## [0.12.0] — 2026-12-16 — TUI polish: cycle row, 80x40 fit, background 1/2, solid, live preview

### Changed — the launch surface is a cycle row (user 2026-12-16)
- The graphics step's "Opens in" row now reads `Opens in  ❮ Claude Code (this terminal) ❯`. Left/Right
  step it, Enter steps forward, a click on ❮ or ❯ steps that way, and hovering turns it blue. The label
  names no shortcut, and the `t` key is gone.

### Changed — screens are laid out for 80x40, and nothing is unreachable at 80x24
- Every control fits on-screen at 80 columns × 40 rows. In Terminal.app's factory 80x24 window, a
  screen taller than the window now scrolls, so Back and every action row stay reachable. Before, the
  graphics step with an open project cut off its own action rows there.

### Fixed — the design wizard's gap under Previous / Next
- Exactly one empty line now separates the Previous / Next row from the question. At 80x62 the row
  used to stretch to 35 lines and push the question halfway down the window.

### Changed — background 1 / background 2, and contrast checked on both
- The colour rows read **background 1** and **background 2** (scheme.json keeps `background_dark` /
  `background_light`, so nothing is migrated). Either may be the lighter one.
- Text and accent contrast is checked against **both** backgrounds, because text can land anywhere on
  the gradient. Saving refuses a failing pair unless you choose "Save anyway". An existing project
  whose text fails only on background 2 still renders, and prints a warning naming background 2.
- "Fix contrast" can now repair a failure on either background.

### Added — Solid — background 1 / Solid — background 2
- Two new gradient choices fill the whole background with one colour, each showing its swatch.
  Contrast is checked only against that colour.

### Changed — the off-centre picker is a live preview that never hides the colours
- The gradient picker sits below the colour rows for every shape and shows a rough preview: the
  composed background, a "VO text" sample in the text colour, and a ◆ in the accent colour. The
  off-centre points appear only for "Circular, off-centre".
- The gradient choice has its own row: next to the variant fields it was cut off, and at 80 columns
  it sat off-screen.

### Fixed — a saved off-centre point was forgotten on reopen
- Reopening the colours screen showed the off-centre point at the top-left, and saving reset it
  there. The saved point now loads back.

## [0.11.8] — 2026-12-16 — fix: the Desktop surface toggle reaches paid launches

### Fixed — a paid launch with **desktop** selected opened Terminal (K10 dogfood 2026-12-15)
- When run-to-completion is installed, `claude_session.launch()` starts the session through its
  `launch-claude-session` (route A), but `rtc_argv` never passed the TUI's surface toggle, so every paid
  launch used `--surface auto` and landed in Terminal. A non-`auto` surface (`terminal`, `herdr`,
  `desktop`) is now passed as `--surface`; `auto` builds the same argv as before.
- Tests: the surface reaches the rtc argv and the launch call, and a seam test feeds the built argv to
  the real `launch-claude-session` (fenced sink, temp HOME) and checks it parses into a Desktop open.

## [0.11.7] — 2026-12-16

### Fixed — whisper word timings: half a voiceover could be guessed instead of heard (user 2026-12-16)

On the klosterfrau project (German, whisper medium) the first 118 of 230 words had NO measured
timing: they were spread evenly between the first and the 119th word, so text and graphics
anchored to them drifted from the voice. Cause: whisper.cpp was prompted with the transcript's
first 120 words, and on this speech it hallucinated the opening window instead of transcribing it
(it treats a prompt as text it has *already heard*). Measured, same model and audio: prompted
112/230 words matched, unprompted 230/230.

The prompt is not simply dropped: on lyrics it helps (the song test project, medium: 290/342
prompted vs 255 unprompted). Now a prompted run that leaves more than 5% of the words unmatched
is re-run once without the prompt, and the better-matched result is kept — klosterfrau 230/230,
the song unchanged at 290/342. `timing.json`'s `method` says when the unprompted run won.

`ALIGN_VERSION` is now 5, so every existing project re-aligns once on its next render — no
manual step. `tests/test_whisper_prompt_fallback.py` pins the
fallback (both planted mutations of it turn the suite red).

## [0.11.6] — 2026-12-15

### Fixed — the release gate no longer fails a ship because npm published a patch mid-gate (user 2026-12-15)

The 0.11.5 ship needed FOUR attempts. Two were killed by `tools/check_hf_latest.py`: npm
published hyperframes 0.10.46 while the ~13-minute gate ran, so a pin that had been current
when the gate started read as "behind". The gate now separates a *proved* staleness from an
*unverifiable* one:

- **A pin 1–2 patch versions behind npm latest passes**, inside the same `major.minor`, with a
  loud line naming both versions and saying to bump next release — so the "bump the pin per
  release" habit is still nudged. `MAX_PATCH_BEHIND = 2` is one constant, no env knob.
- **npm unreachable is a loud `NOT VERIFIED` pass**, not a killed release. It was previously
  exit 1 on the principle "cannot verify is NOT a pass", which lost a whole gate to a network
  hiccup under load.
- **Still exit 1, deliberately:** 3+ patches behind, ANY minor or major gap, a pin *ahead* of
  npm latest (a typo or a local build), an unparseable version such as a prerelease tag, and a
  stale `MP_HF_PIN_HOLD`. `tests/test_check_hf_latest.py` pins every one of these, and both new
  rules are mutation-checked (widening the tolerance to 3, or restoring fail-closed, each turn
  the suite red).

"Patch versions behind" is a NUMERIC gap, not a release count — npm's `latest` returns one
version, so 0.10.44 → 0.10.46 is two numbers whether or not a release was skipped between them.

### Fixed — a launch window that opened and then died now says why (user 2026-12-15)

Neither the Terminal nor the Claude Desktop launch worked in 0.11.5, and nothing anywhere said
what the window had printed. `claude_session.parse_rtc` read only `launch-claude-session`'s
verdict lines and dropped its stderr — which is exactly where the kit reports `EXITED_EARLY`
plus the window's last lines. It now passes that report through, so a failed window's own
output reaches the screen's status row instead of a generic "did not start".

The pass-through is a WHITELIST **plus a mask**. Only the kit's two known-prefix lines
(`EXITED_EARLY` and the `  | ` tail lines) pass through — every other stderr line is dropped
(M3 finding 1: stderr can carry the wrapper's name). Each kept line is then masked HERE before
display, because a window *tail* line can still name the launch route
(`zsh: permission denied: /opt/bin/<wrapper>`) or echo a token short enough to slip past the
kit's own mask, which is a heuristic. An independent free-lane review flagged the unmasked
variant as UNSURE; the mask is what settles it. `tests/test_claude_session.py` pins both halves,
and dropping the mask turns it red.

`motion_pipeline/claude_session.py` · `tools/check_hf_latest.py`

## [0.11.5] — 2026-12-15 — fix: TUI rows that read as inert + the wizard's layout, and a playbook that asks for a storyboard first
### Chore

- hyperframes pin 0.10.44 → **0.10.46** (npm latest; `check_hf_latest` release gate):
  `tools/versions.lock.json`, `package.json`, `package-lock.json`.

### Fixed — labels that clipped instead of wrapping (user 2026-12-14)

- A `CheckRow` is a full-width block row, but Textual's `Button` declares `width: auto` and sizes
  to its longest line — so the render screen's two long rows ("Also write one joined full-length
  master", "Text only — skip AI graphics") overflowed an 80-column terminal and their tails were
  cut off. `CheckRow` now constrains itself and the label wraps (`DEFAULT_CSS`). The same audit
  caught a second instance: the Inputs screen's transcript-path help `Label` was 139 columns
  wide — also clipped. Both are pinned by `tests/test_checkrow_wrap.py` (which asserts NO `Label`
  on any submenu screen is wider than the screen).
- `motion_pipeline/tui/fonts_screen.py`, `motion_pipeline/tui/app.py`

### Fixed — the wizard's controls jumped, and the surface switch was invisible (user 2026-12-14/15)

- **Design decisions layout**: `‹ Previous question` / `Next question ›` moved ABOVE the
  questions as a one-line nav row (`SubmenuScreen.ACTIONS_ABOVE` + `NavRow`), so they no longer
  travel up and down as the answer block grows; the other action rows keep a one-row buffer below
  the questions and a blank line after them. `motion_pipeline/tui/base.py`, `design_screen.py`
- **The launch-surface switch is now a real row** (`ACTIONS_ABOVE_LIST` → `#actions-above-list`):
  arrow keys + Enter, click, hover, never dim — it was a muted keyboard-only hint line, which
  read as inert text and hid the Claude Desktop option entirely. The row sits at the very top of
  the graphics step and the paid route now comes before the free-agents route. `t` remains as the
  shortcut over the same row.
- **`Text only` row logic** (`motion_pipeline/tui/app.py`): arriving via the design/inputs
  "Render now — text animations only" route ticks it; with NO motion graphics in the project it is
  forced ON, and unticking it is no longer a silent no-op — the tick comes back and a dialogue
  offers the motion-graphics step. A text-only render now also drops the graphics' SFX cues
  (`tools/render_scene.sh`), not just the graphics.
- Tests: `tests/test_design_nav_layout.py`, `tests/test_graphics_surface_line.py`,
  `tests/test_text_only_row.py`, plus `tui_probe.choose` learned the nav-button path.

### Changed — the wizard asks four questions, not six (user 2026-12-14)

- **Sound effect loudness** and **Colour use** are no longer asked: `balanced` and `full-palette`
  are almost always right, and asking cost attention for an obvious answer. Section 0 of the
  playbook now states both as DEFAULTS the AI may deviate from (projects that answered them keep
  their answers — validation still accepts the ids). `motion_pipeline/decisions.py`,
  `motion_pipeline/playbook.py`
- **Balanced is quieter**: the playbook's SFX section now carries the actual mix ranges —
  quiet -18..-12 dB, balanced -14..-8 dB, prominent -8..-4 dB — because "balanced" was still too
  loud against the voiceover.

### Changed — the playbook now demands a storyboard BEFORE any graphic is built (user 2026-12-14)

- New **section 1 "Storyboard first"**: per scene/chapter, one line per beat (the words and their
  word ids · what the moment says · the motif · appears-at anchor · frame position · motion ·
  sfx), presented for approval before building. Every beat must answer "what does this text SAY?"
  — a graphic that only decorates is wrong. The storyboard lives in the conversation (a file in
  `ai_graphics/` would fail `--check-graphics` as unreferenced).
- **Style conversation**: the `style` answer is a direction, not a spec — section 0 now carries
  per-style suggestions and the follow-up questions to ask (e.g. "which objects carry the story —
  literal ones or abstract ones?").
- **Colour proportion — the 60-30-10 rule**: distribute the palette by AREA — 60% the client's
  background gradient, 30% secondary structure (`secondary_text`/`label_tint`), 10% accent
  (`accent`/`text`, the smallest share and the highest contrast); three or four colours on screen
  at most, and the proportions may shift for a takeover but never by accident.
- Sections renumbered to make room (skills now §12); internal cross-references updated.

### Fixed — a heading-less project showed "default" as its on-screen title (user 2026-12-14/15)

- The chapter heading card rendered the raw section name — "default 2" for a transcript with no
  chapter markers. The card now shows a title only when the TRANSCRIPT carries real chapter
  markers (the P&G-cube-style projects keep theirs exactly as before); a heading-less transcript
  renders an empty card. The topic chapters remain what they are — a grouping device for the
  graphics zones, not on-screen titles. `motion_pipeline/generate.py`

## [0.11.4] — 2026-12-14 — chore: re-vendor spawn kit 1.17.7 (own-terminal spawning, binary-toggle wording)

### Changed — launches now open in the terminal you are actually in

- Vendored `lib/spawn/` from run-to-completion **1.17.7**: `open_terminal` maps `TERM_PROGRAM`
  — `Apple_Terminal` → Terminal.app (unchanged), `iTerm.app` → iTerm2, `WezTerm`/`wezterm` →
  `wezterm cli spawn`; any other terminal → `FELL_BACK` line + notice, then Terminal.app. The
  launch screen's toggle wording reads "switch Claude Code (this terminal) ⇄ Claude Desktop".
  `door-kit check --kit spawn` exits 0; surface-toggle + door tests green.

## [0.11.3] — 2026-12-14 — feat: text-only render option + binary Code⇄Desktop launch toggle

### Added — text-only renders stay possible after a project already has AI graphics

- `tools/render_scene.sh --text-only`: the staged site gets no `ai_graphics/` and its
  `ai_graphics/…` script tags are stripped — the project's `src/ai_graphics/` is never touched.
  `render_cli --text-only` and a per-render "Text only — skip AI graphics" row on the render
  screen (default off) drive it, so a project with graphics can still be rendered text-only.
- The launch screen's `t` toggle is now binary: `auto` opens Claude Code in the current
  terminal (exactly the 0.11.0 behavior — Terminal, Herdr or any tty), `desktop` forces the
  3p Claude Desktop app. Wording still comes from the vendored `lib/spawn/labels.json`.

## [0.11.2] — 2026-12-14 — fix(render): absolutize a relative --out so the capture subshell finds its work dir

### Fixed — a relative `--out` (the TUI's Output field is passed verbatim) no longer fails every render

- `tools/render_scene.sh` absolutized `OUT` at parse time. The capture subshell `cd`s into the
  staged site and only then resolves `$work/render.log` and hyperframes' `--output $work/frames`;
  with a relative `--out` those resolved against the site dir, so every render died with
  `render.log: No such file or directory` (exit 1) after the frame gate had already passed.
  Reproduced against the real `klosterfrau` project, fixed at the single choke point (covers the
  background-only chroma render too), and covered by `test_relative_out_dir_renders`
  (mutation-checked red/green; 157 render tests pass; dogfooded with the real toolchain).

## [0.11.1] — 2026-12-14 — final-review fix: scrubbed env for the spawn-kit process

### Fixed — the paid route's spawn-kit process no longer inherits the parent session's env (final cross-repo review, 2026-12-14)

- `claude_session.launch` route B called the vendored spawn kit with `env=None`, so the kit
  process and its `hc`/pretrust children inherited the full parent env (identity markers +
  `ANTHROPIC_*` credentials); only the inner claude command was scrubbed via `env -u`.
  The kit call now receives `os.environ` minus `leaked_vars(os.environ)`. Red-first test
  (runner captures the env): 43/43 green.

## [0.11.0] — 2026-12-14 — native-surface spawning via the vendored kits (K8)

### Added — both launchers open the new session on the parent's own surface

- `motion_pipeline/claude_session.launch` and `free_agents.launch` gain
  `surface="auto"` and open through the vendored spawn kit
  (`lib/spawn/spawn.sh open --surface auto`, vendored from run-to-completion via
  door-kit, never hand-edited): Terminal window / Herdr tab / Desktop draft per
  the parent surface. Route A (rtc's `launch-claude-session` when installed)
  stays first and unchanged. `align_whisper` routes TLS trust through the
  vendored tls kit (`tls_trust.inject()` once, fail-open). The launch screen
  gains a `t` surface toggle with wording read from the vendored
  `lib/spawn/labels.json`. Free + Desktop without the broker raises the shared
  `needs_broker` wording from that same labels.json.
- The release gate (`.rtc/pre-flight.sh`) now runs the door-kit check
  (`--kit spawn|tls --against "$RTC_ROOT"`) FIRST — before the network checks
  and the load-fragile flaky shard — with a hard FAIL when a kit manifest is
  missing (never a skip); exit 1 hand-edited/missing, 3 stale, 4 rtc source
  unavailable all fail the release. The release tarball carries `lib/`.

### Fixed — six defects found by the independent review (2026-12-14)

- **free_agents.launch leaked the parent session's env** (identity markers +
  `ANTHROPIC_*` credentials) into the free-agent wrapper through the kit; the
  old osascript route let Terminal.app own the child env. `leaked_vars` moved to
  `motion_pipeline.util` (the acyclic home both openers share) and the launch
  env is scrubbed (`FA_PRE_TRUST=1` kept).
- Import-time TLS load/inject in `align_whisper` now fails open: a corrupt kit
  file or a raising `inject()` no longer crashes the importer;
  `_ssl_context()` falls back to the default context.
- The spawn-timeout status said "Terminal timed out" on a route that can open
  Herdr/Desktop — now route-neutral "(launch timed out)".
- The free-launch failure error maps the kit's `FAILED <reason>` verdict like
  `parse_spawn` instead of interpolating the raw line.
- `rtc-ship.json` shipped the `_comment_kits` key twice (undefined by RFC 8259)
  — deduplicated.
- The kit gate no longer skips when both manifests are absent.

### Verification

- New tests red-first then green: `tests/test_pre_flight_gate.py` (gate order,
  rc propagation, missing-manifest FAIL, duplicate-key, --help/--bogus),
  env-scrub test in `test_free_agents_launcher.py`, two import-fail-open tests
  in `test_align_whisper.py`, timeout wording in `test_claude_session.py`.
  Full gate: 1122+ passed, failure set ⊆ the step-0 baseline (zero new);
  `door-kit check` spawn/tls exit 0 vs rtc; `.rtc/pre-flight.sh` exits 0.

## [0.10.4] — 2026-12-13 — every door meets the dependency floor (kit-routed doors, floor tests, floors declared)

- **Both doors now work or give one honest reason on an untouched Mac** (no Command Line Tools, no Python on PATH): `bin/motion-pipeline-dev` and the new `bin/motion-pipeline` (the `pyproject.toml` console-script's from-checkout door) are routed through the vendored lib/door kit. At the base floor they print ONE reason naming the root-free route (`needs venv: … uv venv --python 3.11 …`, no admin rights) instead of crashing; a symlinked install no longer crashes on the missing-`readlink` PATH (the chase falls back to an `ls -l` parse, hop-capped); a broken install prints `needs door-kit:` / `needs install:` instead of a raw crash.
- **On a terminal, the dev door offers to bootstrap the checkout venv itself** — once per session, sizes named (uv ~20 MB if missing + ~50 MB of wheels), remembered, decline = the same reason as before. A uv already on PATH runs the bootstrap without any download; otherwise a pinned, checksum-verified private uv is fetched (TTY-confirmed only). Non-interactive callers (hooks, agents) never download or install anything.
- **Floors declared in `rtc-ship.json`** — `python_floor: 3.11` (pyproject requires-python; 3.9 would be a false claim) and `shell_floor: 3.2`, each gated by the door tests (`tests/test_doors.sh` probes every door at the base floor — WORKS/REASON, never CRASH/SILENT/skip; `tests/test_doors.py` pins the spawn-seam contracts: worst-PATH reason, TTY offer declined/accepted, broken install, never-a-download). Suite receipt on the declared tree: 1098 passed / 2 skipped / EXIT 0; gate: tests, door-kit check, python floor (3.11), shell floor (bash 3.2) all pass.
- **Render progress no longer swallows errors** (check-code SILENT-STDERR): the frame-progress poll in `tools/render_scene.sh` keeps stderr, so an unreadable render log shows its reason instead of silently pinning progress at 0.
- The render toolchain moves to HyperFrames 0.10.41 (the newest; the release gate requires it). README gains the `## Requirements and floor` table (feature | needs | on the floor | root-free route).

## [0.10.3] — 2026-12-11 — grey colour schemes render past the chroma gate

- **A black-to-white (or any pure grey) gradient no longer fails the render with exit 6.** The chroma gate read a grey background — where colour is exactly neutral — as an empty frame ("nothing to measure") and refused every master, including *Test frame (frame 120)*. It now recognises an achromatic background (neutral Cb and Cr, varying brightness): there is no colour in it to band, so it passes. An empty frame still fails as before, and a colour background is measured exactly as before.
- The render toolchain moves to HyperFrames 0.10.35 (the newest; the release gate requires it).

## [0.10.2] — 2026-12-11 — jobs that outlive their screen no longer break it

- **Leaving a screen while its job still runs no longer crashes the app.** Starting *Test frame (frame 120)* on CI colours and pressing Back (or *Continue to Font*) while the still rendered ended in a `NoMatches` traceback when the render finished — the job's completion callback updated widgets of a screen that was already gone. Every job-completion callback now checks for its screen before touching it (the same guard the render, timing and fonts callbacks have had since 0.7.1).
- **AI graphics — *Check ai_graphics* got the same guard.** Its completion lambda crashed identically if you left the screen mid-check.
- **Speech inputs — a whisper-medium download now survives leaving the screen.** Until now the completion silently died the moment you navigated away: the download kept running, the engine line stayed at "downloading", the in-flight flag never cleared and the timings never computed. The download job now belongs to the app (like every render job) and holds a live app reference; when it finishes on a screen you have left, the engine state still updates and only the screen-only UI (starting the timing job) is skipped.
- **Design wizard — long answers are fully visible.** The first page's answer rows (up to 165 characters) were clipped mid-sentence; they now wrap onto continuation lines aligned under the radio glyph, with the action rows still on screen at 80×24.
- Development only: on Python 3.14 and newer the test extra installs OpenTimelineIO from upstream main (pinned by commit), because 0.18.1 has no wheels there and its source build fails on macOS; Python 3.11 keeps the 0.18.1 wheel. The installed app is unchanged.

## [0.10.1] — 2026-12-10 — VO track mono

- **The VO track in the masters is mono, as documented.** It was written stereo: ffmpeg applied the SFX track's channel count to both tracks. Scene masters, re-muxed masters and the joined full master now carry VO mono + SFX stereo (both pcm_s24le 48 kHz). Your editor shows the VO as one mono channel instead of a duplicated pair; masters rendered before 0.10.1 are unchanged until re-rendered or re-muxed.
- The render toolchain moves to HyperFrames 0.10.30 (the newest; the release gate requires it).

## [0.10.0] — 2026-12-10 — lighter menus, gradient shapes, text-only renders

- **Submenus no longer number their action rows** — the numbers implied a mandatory order; a row is just a row now.
- **Rows that cannot be used yet are visibly dim** until their condition is met (e.g. Render now while timings are stale).
- **Shortcut rows sit directly below Back** ("Continue to …") so every step stays reachable from its predecessor.
- **Keep-out zones left the menu** — offer them to the AI, which sets them with `motion-pipeline --set-zone`; saved zones still apply everywhere they did.
- **The background test is now the CI colours "Test frame (frame 120)" row** — one real frame at the 2-second mark instead of a separate menu entry and a 2-second video.
- **CI colours offer five gradient shapes** (horizontal, vertical, diagonal, centred radial, off-centre radial) from a dropdown; the off-centre shape opens a 4×4 grid picker for the glow centre.
- **Picking Whisper medium asks before installing** the first time, Save uses the picked model immediately, and the retry row only appears after a download actually failed.
- **Text animation moved to the Transcript + voiceover menu** as a dropdown, with a "Render now — text animations only" row that saves and jumps straight to Render.
- **Design decisions are six clear questions, one per page**: picking an answer — or Skip, now the first option — locks it in cyan + bold and advances; colour is asked last; Save works from any page; "Something else" grows a one-line field that collapses to its first line plus " […]" on blur; the action rows sit right under the page with Back last, alongside the Render now and Add motion graphics jumps. Projects from 0.9.x load unchanged; their old answers are ignored.
- **The AI playbook carries your chosen style's skill hint** (3D low-poly → Three.js and its dependency), asks before looking up skills and again before each install, and builds on your answers conversationally instead of as a form.
- **A text-only render works with no decisions and no AI session**, proven end to end through the real render command.
- **Range renders**: `render_scene.sh --frames S-E` captures only that span instead of capturing everything and trimming.
- **Test previews now carry sound effects**: voiceover and SFX are mixed in the preview, so it sounds like the finished video; the masters keep VO and SFX on separate tracks for the edit.

## [0.9.7] — 2026-12-08 — project folders with an apostrophe render all the way to the preview

- **Project folders with an apostrophe in the name now render all the way through.** 0.9.6 said
  they render, but that was only half true: every scene rendered and passed its checks, then the
  preview failed (and the optional full-length joined master with it), because the list of scene
  files handed to ffmpeg did not escape the apostrophe in a folder like `Tom's video`. Both now
  escape it, and a test runs the real ffmpeg on such a folder. Found by trying the installed
  0.9.6 on exactly that folder.

## [0.9.6] — 2026-12-08 — test renders keep their sound effects, the font list fills while it scans

- **AI-graphics test renders play their sound effects.** `--render-test` builds a temporary copy
  of the project but left out `ai_graphics/`, where the sound-effect list lives, so the test
  render's SFX track was silent while `render_info.json` still said `vo+sfx`. The copy now
  includes it.
- **`--render-test --draft` is a real draft.** It passed `--banded`, the colour-banding check's
  deliberately broken test mode, so a draft test render checked a sabotaged page. `--draft` now
  captures at HyperFrames' draft quality; masters stay at high quality.
- **Project folders with an apostrophe in the name render.** The render script pasted the
  project path into Python source in four places, so a folder like `Tom's video` stopped every
  render with a SyntaxError. The path is now passed as an argument.
- **The font list fills in while it scans.** On a first launch, or after adding fonts, a scan of
  ~1,500 files showed "scanning fonts… 154/1519" over an empty list until it finished. Faces now
  appear as they are found, the bundled ones first, and the final order is unchanged.
- **Opening a second old project while one is upgrading is refused, not raced.** Two quick opens
  could run two upgrades on the same folder, or let a late upgrade take over the project you had
  just opened. A second open now says "another project is being upgraded right now — try again
  in a moment", and a cancelled upgrade no longer opens its project.
- **A text-layout problem in any scene stops the render before anything is captured.** The frame
  check ran scene by scene between captures, so a problem in scene 8 surfaced only after seven
  scenes had rendered. Every scene is now checked first, and the keep-out-zone message names the
  real cause ("text cannot be placed clear of the active keep-out zones") instead of always
  saying the text overlaps a zone.
- Tests: on a disk with less than 15 GB free, the real-render tests skip with that reason
  instead of failing the disk guard, and the gate still fails while the render toolchain is
  installed, so a release can never pass with no real render run. The 0.8.18 guard behind that
  now has a test of its own. Also: one load-sensitive launcher test runs in the serial shard,
  three methods no longer clash with Textual's own (`run_action`, `action_back`, `_on_leave`),
  and the unused `place_text_block` is gone.
- The render toolchain moves to HyperFrames 0.10.23 (the newest; the release gate requires it).

Thanks to **UltraBabo**, whose detailed report in #8 and fixes in #11 led to the first two items
here and shaped 0.9.3's test-render fixes, and to **juliannaklug22**, whose #10 shaped 0.8.16's
safe-area layout.

## [0.9.5] — 2026-12-07 — typewriter keeps the spaces between words

- **Typewriter text no longer runs words together.** The letter-by-letter style joined every
  letter span of a line with no separator, so whole lines read as one long word. Letters of one
  word stay adjacent; words are joined by a single space again, and a word split across two
  lines keeps its letters together on both.
- **The release tool now bumps every version line.** `rtc-ship.sh --bump-versions` also rewrites
  `pyproject.toml` and `motion_pipeline/__init__.py` (declared as regex surfaces in
  `rtc-ship.json`), so all five version surfaces move together; a pinned test fails the suite if
  a declared pattern ever drifts from the real version line.
- **Wizard navigation no longer flakes under load.** Back/Next/Skip each re-rendered the page as
  an untracked task and the title flips before the old page's buttons go, so a fast test — or two
  quick presses — could see the new title over the old buttons, or run two renders at once.
  Every page render now goes through one tracked `_start_render`, which also cancels the render
  still in flight.
- The render toolchain moves to HyperFrames 0.10.21 (the newest; the release gate requires it).

## [0.9.4] — 2026-12-07 — the graphics screen tells you when timings are out of date

- **Stale timings are no longer called "saved".** The "Add motion graphics" screen only checked
  that a transcript existed, so a project aligned before an aligner update read "Your timings are
  saved" while the Design decisions screen (same project) said they need a re-align. It now uses
  the same freshness check and says "Your timings are out of date — re-run step 5".
- Code tidy-up: an unused parameter and an unused loop variable removed from the render code,
  and the menu screens' layout hooks are now typed, which clears four type-checker errors.

## [0.9.3] — 2026-12-07 — test renders show the span you asked for

- **A test render plays the whole span.** `--render-test` (the AI-graphics test render) kept only
  the first second: it asked for a test render without saying how many frames, and a test render
  keeps 60 frames by default — a 3.85 s span came out as 1 s of picture under 3.85 s of sound.
  It now renders every frame of the span.
- **`--from` / `--to` move the picture.** The span setting never reached the page: it ran before
  the page had loaded its animation library and registered its own timeline, so every test render
  started at the chapter's first frame whatever `--from` said. It now runs after the page, in the
  chapter's own clock, and starts exactly at `--from` (a 2.0–3.5 s test render now shows 2.0 s at
  its first frame, 2.75 s in its middle and 3.45 s at its end).
- **Tests no longer open Finder windows.** One test reached the "reveal in Finder" added in 0.9.1
  and opened a real Finder window on its temporary folder on every full test run. A fake `open`
  now stands first on the test suite's PATH and fails any test that reaches it unasked, so this
  cannot come back.

## [0.9.2] — 2026-12-07 — one central look for every screen, design decisions finished

- **One central theme for the whole app.** Every screen's look now comes from one place
  (`tui/theme.py`): a Textual theme whose colours are the terminal's own, so even a widget no
  screen has styled yet draws on your terminal background instead of Textual's grey. A new test
  opens every screen at both window sizes and fails if any of them shows Textual's stock look, so
  a stock leftover can no longer slip through one widget at a time.
- **Design decisions looks the way it was designed.** Choices are plain `○ / ●` and `☐ / ☑`
  (no grey blocks, and an unchecked box no longer shows a faint X), the chapter list is one row
  per chapter, and the word counter and "free text replaces the chapter picks" note appear only
  once you pick "Something else".
- **Design decisions opens with the keyboard on the choices.** Before, the arrow keys moved
  nowhere visible and Enter left the wizard without saving.
- **Long model names no longer break the free-AI bar.** A dropdown cuts a long option with `…`
  instead of wrapping it onto a second line.
- **Add motion graphics:** "Recommended — runs on free inference." now sits in the description
  under the free-agents route instead of in its headline.
- **The AI's test renders work on projects with their own fonts.** `--render-test` now copies the
  project's `fonts/`, `variants/` and `scheme.json`; before, its layout check stopped with "font
  gate: … face file missing on disk". Both test renders also skip a broken font link (font
  managers leave them) instead of stopping with an error.
- The render toolchain moves to HyperFrames 0.10.18 (the newest; the release gate requires it).

## [0.9.1] — 2026-12-06 — dropdowns reachable again, downloads no longer stall, menus and cards fixed

- **Step 5's language and aligner dropdowns stay on screen when a voiceover is set.** The
  "measured N wpm" line that replaces the wpm field filled its whole row and pushed both
  dropdowns past the right edge at every window size (since 0.7.0), so a voiceover project could
  not pick the aligner — including 0.9.0's Whisper medium. It now takes only the leftover space.
- **Speech-model downloads no longer sit at "downloading 0%" on networks where IPv6 is broken.**
  Each unreachable IPv6 address used to wait out the system's connect timeout before IPv4 was
  tried (measured: about 10 minutes before the first byte). Downloads now alternate IPv6 and
  IPv4 with a 10 s limit per attempt, and a transfer that stops sending fails after 60 s — shown
  as "failed:" with "Retry speech model download" enabled — instead of hanging for ever. This
  covers the base model's first-launch download too.
- `skills-used.json` is no longer rewritten when nothing in it changed.
- **The "Add motion graphics" screen fits again.** The free-model bar stretched to fill the
  screen and pushed the paid Opus/Sonnet route and the copy-the-prompt instructions off the
  bottom; both route bars now take only their content height.
- **The "Design decisions" wizard matches the app theme.** The radio buttons and checkboxes no
  longer use Textual's default grey frames, the navigation buttons sit directly under the last
  choice, and the optional "Something else" text field takes no space until its choice is
  picked (the `hidden` class finally means `display: none`).
- **The background test reveals its output in Finder** (`open -R` on the rendered master)
  instead of the too-blurry inline terminal image. The extracted test frame still lands on disk
  for the zones-screen overlay.
- **Chapter cards are see-through and the video opens on the lyrics.** The section-heading card
  no longer paints an opaque fill over the background gradient, the lyric lines stay hidden
  exactly while the card is up, and the first scene renders no heading card at all — the test
  render no longer spells out "Intro" over the lyrics.

## [0.9.0] — 2026-12-05 — the in-app "Design decisions" wizard replaces "Text animation"

- **Nine design questions in the app**, replacing the single Text-animation step: text animation
  (the style list, data-driven), text mode, graphics style, density, chapters, colour, SFX,
  SFX loudness, skills memory. Answers save to a menu-owned `decisions` key in `project.json`
  (answered questions only — skipping removes the key); the first page's preset also sets
  `text_style`. Over-limit "something else" text shows a red counter but still saves.
- **Validation at the boundary:** unknown question/choice, `null` (null is not a skip), empty
  "other" text, and malformed chapter picks are refused with `decisions.<id>` errors; a project
  from before this feature loads unchanged.
- The chapters page needs fresh saved timings and offers per-section checkboxes plus a
  free-text alternative (the two are mutually exclusive, and the page says so).
- Pre-ship review fixes: chapter picks save the section name (a real checkbox click), Back and
  page jumps keep the current selection, and re-opening the wizard prefills from the project.

- **Text modes from the AI's picks** (Part C Task 6): `keywords` shows only the picked words on
  a page, `takeover` hides a page's text over a word span; both come from a `"text"` key in
  `ai_graphics/manifest.json`, validated by `--check-graphics` (per-kind warning when the mode's
  picks are missing — full text then renders), and the zone gate measures the reduced layout.
- **The playbook's section 0 is generated from the in-app decisions** (Part C Task 7): answered
  questions are listed (a quoted "something else" is the user's own brief), only skipped ones are
  asked; the hand-off prompt agrees with section 0; a new section 10 explains the text-mode
  picks; the wrap-up asks before deleting the test renders in `scratch/ai-test/`; the graphics
  step no longer offers "Open the playbook".
- Deferred 0.8.21 minors folded in: a zone-gate rc 2 now reads "check_zone.py rejected its
  arguments", not "crashed" (still exit 3), and the background-only chroma check rewrites the
  composition root's `data-duration` only, never an earlier one in the file.

- **Skills per project and a projects-wide list** (Part C Task 8): the AI records every installed
  skill in `ai_graphics/skills.json`; on each playbook write the app rebuilds
  `<projects home>/skills-used.json` from every project's file (entries of deleted projects are
  kept, malformed files are skipped with a warning), and the playbook's new section 11 lists the
  known skills plus the look-up decision ("built-ins only" disables web look-ups).
  `--check-graphics` validates `skills.json` and no longer flags it as an unreferenced file.

- **Whisper medium as a speech-model choice** (Task W): step 5's aligner list adds "Whisper
  medium — best for songs". It downloads (1.5 GB, sha256-pinned) only when a project picks it,
  then computes timings; a project on it never falls back to base silently (without the model,
  timings stop with a "missing dependency" line naming it). A failed download can be retried
  with "Retry speech model download", and the speech-model line names the model the project
  uses. Measured on a pop
  song (342 lyric words): base heard 274 at their sung time, medium 290, at 6.8 s vs 3.7 s;
  a voice-over stays level (24 vs 25 of 36 key words). Vocal isolation and automatic music
  detection were measured too and left out: isolation helped base by 4 words and hurt the
  bigger models. A base project now ignores a downloaded medium model instead of taking the
  newest model file, and every project re-aligns once on its next render (aligner version 4).

## [0.8.21] — 2026-12-05 — defect fixes: crashed zone checks, a leaked inventory thread, a faster and honest render gate, banding checked under AI graphics

- **Banding is checked again in projects with AI graphics.** A scene whose AI graphics draw over
  the top strip used to skip the banding (chroma) check entirely. The render now also captures one
  frame of the same page WITHOUT the AI graphics (a few seconds per scene), encodes it exactly like
  the master and checks that: `chroma gate: <scene> OK (background-only; AI graphic: …)`. A
  keep-out zone over the strip still skips, as before (that strip is your own content).
- **A crashed zone check no longer says your text hits a keep-out zone.** Any error inside the
  zone check (a missing module, an invalid project file) was reported as "a text block intersects
  an active keep-out zone (exit 6)". It now reads `zone gate: check_zone.py crashed (rc 3)` with
  the real error above it, and exits 3 (a setup problem, not a layout verdict).
- **The Graphics screen's model list survives leaving the screen early.** Leaving it while the
  free-agents inventory was still loading cancelled the shared result, so every later visit got
  the cancelled one; the loader thread also crashed (seen as a warning in every test run). The
  screen now waits without cancelling the shared load, and a cancelled one is never reused.
- Release gate: the five text-style test renders now run in parallel (the stills file ~8 → ~4
  min), and they compare frames by how many pixels actually MOVED, not by an XOR average that
  turned invisible ±1 encoder noise into a false "this style rendered differently" — a style
  rendered as slide-up now fails as it should. Gate reports name every failing test (`-rfEs`).
  Two tests that depended on the machine (a cached ffmpeg, start-up time under heavy load) are
  hermetic now.
- hyperframes 0.10.15 and ffmpeg 9.1 are still the newest (checked at release).

## [0.8.20] — 2026-12-05 — the paid session uses your own Claude setup

- **"Start Claude session" no longer borrows another Claude session's credentials.** When the
  terminal the menu runs in was itself started from a running Claude session, every new window
  inherited that session's environment, including its API key. The paid session then opened on
  that key instead of yours, and failed once that key's budget was used up. The menu now
  recognises such an inherited environment, ignores its credentials, and starts the session the
  way your own Claude setup does.

## [0.8.19] — 2026-12-05 — a paid Claude session next to the free models

- **Add motion graphics: start a paid Claude session** (newest Opus or Sonnet) next to the free
  models. Pick the model and effort, choose "Start Claude session", and it opens in a new
  Terminal window like the free session: it reads the playbook, asks about the style, and only
  adds files in ai_graphics/. It is offered even when free-agents is not installed; without
  Claude Code the row says how to get it. The model is always Claude Code's newest Opus or
  Sonnet, never a fixed version.
- When run-to-completion is installed, the launch is checked: the screen says whether the
  session started and answered, instead of only that a window opened.
- Leaving the app while the free model list was still loading no longer raises an error in
  the background.
- One test checked a missing ffmpeg by hiding it from PATH, but the app's own ffmpeg copy in
  its cache still answered, so the test failed on machines that had one. It now hides both.

## [0.8.18] — 2026-12-04 — the real-render tests run for real

No change to the app itself: this release makes its test suite check what it claims to check.

- **Ten real-render tests had never run in a release check.** They looked for the render
  toolchain on the system PATH, but the app keeps its own copy in its cache, so they skipped every
  time and read as passed — at least since 0.8.6. They now find the toolchain the way the app
  does and get exactly the environment a real render gets. They run in every release check now.
- **A skipped real-render test now fails the check.** When the toolchain is present, any of these
  tests skipping stops the release instead of passing silently.
- **The text-style check measured the wrong moment.** Once unhidden, one style ("words appear")
  looked identical to "slide up". It isn't: styles differ only while a word is animating, and the
  check looked at one frame that fell between two words. It now compares every 5th frame and takes
  the largest difference. A style that really renders like "slide up" still fails, and two quick
  tests pin that behaviour.
- The release check takes about 12 minutes instead of 3–4, because it now renders for real.
- **hyperframes 0.10.15** (was 0.10.10), the newest release — and for the first time a pin bump
  is checked by these real renders instead of passing on skipped tests.

## [0.8.17] — 2026-12-03 — older projects upgrade themselves when opened

- **Older projects bring themselves up to date.** When a project made with an earlier version
  becomes the active project (the last project at launch, a project picked or loaded in step 0,
  or Continue), the app first copies its own files (`project.json`, schemes, transcript model,
  timing, `src/`, `AGENTS.md`, the playbook) to `backups/pre-upgrade-<from>-<date-time>/` and
  checks every copy byte for byte. Only then does it apply what changed since. A short notice
  with one **OK** says what was done and where the backup is. `ai_graphics/`, renders and audio
  are never copied or touched.
- **The first upgrades:** font roles get each face's real weight (older saves could hold 400 on a
  Bold face, or the legacy single-family shape), and chapters and pages are rebuilt with the
  current splitter, so an AI that works on the project before its next render sees today's page
  structure.
- **A failed upgrade undoes itself.** If a step fails, the backed-up files are put back exactly,
  the error is shown, and the next open tries again.
- **Projects now record the version that made them** (`mp_version` in `project.json`). A project
  made with a NEWER motion-pipeline is refused with "update this app: brew update && brew upgrade
  motion-pipeline" instead of an error that told you to move its settings into `ai_graphics/`.
- **The command line upgrades too.** Every `render_cli` mode that takes a project prints the same
  notice as `upgrade:` lines (not with `--dry-run`, which writes nothing).
- Fixed: the diagnostic report's ffmpeg line showed `Exiting with exit code 0` instead of the
  ffmpeg version. The env-script tests skip with a reason (instead of failing) in a checkout
  where `npm ci` has not run yet.

## [0.8.16] — 2026-12-03 — text stays inside the frame: safe area, measured frame check, one word at a time

- **Text never leaves the picture.** Every text block must now fit wholly inside a 5% safe
  area on all four edges. Before, only the block's height was checked, so a tall block could
  run off the bottom and the right edge was never checked at all. Long words are hyphenated
  until each piece fits; before, a word was split only once.
- **Layout uses your project's real fonts.** Line widths are measured with the project's own
  body and emphasis faces instead of an average letter width. On a real project the old
  estimate let the default slide-up style overflow in 5 of 7 scenes, by up to 230 px; with
  real widths: 0 of 9 slide-up and 0 of 1 one-word-center scenes outside the safe area.
- **A measured frame check before every render.** Each scene is opened in the pinned headless
  Chrome and every word is measured where it rests. A word outside the safe area stops the
  render (exit 7), named in `diagnostic.txt` and in the menu's status line. The pinned Chrome
  is now a required part of the render toolchain; the first render installs it.
- **`one-word-center` shows one word at a time, centred.** It rendered as a growing,
  left-aligned column. Each word now replaces the previous one in the same centred spot, and
  each word gets its own size, so one long word no longer shrinks all the others. Section
  cards fit the safe width too (a long title such as "Zusammenfassung" was 2416 px wide in a
  1080 px vertical frame) and are covered by the frame check.
- **Dialogs work from the keyboard.** ←/→ move between the buttons of the overwrite / keep-both
  overlay, and **Keep both** is focused by default, so Enter keeps your previous export.
- **Reveal Premiere XML in Finder:** a new Render menu row, enabled once a render has finished,
  shows the export's sequence XML in Finder.
- **The motion-graphics menu opens without waiting.** The free-agents model list loads in the
  background behind a loader, and only the models the dropdown shows are requested.
- Fixed: hyphenating into a very narrow line no longer loops forever; several load-sensitive
  test flakes (dialog mount, job waits, terminal start) are fixed instead of retried.

## [0.8.15] — 2026-12-03 — existing projects upgrade themselves: lyric timing, [tags] as sections, anchors kept

Everything found in a real project is fixed in the app, so existing and future projects get it
without manual edits.

- **Existing projects pick up timing improvements on their own.** `timing.json` is the one
  generated file a project keeps between renders, and it was only redone when the transcript,
  voice-over or settings changed — not when the aligner improved. So 0.8.14's better lyric
  timing never reached a project aligned before it. Timing now records which aligner version
  made it; an older one re-aligns once on the next render and the log says why. A built-in
  check makes this permanent: changing the alignment code without bumping its version fails
  the test suite.
- **`[Chorus]`-style lyric tags are structure, not words.** A whole-line tag (`[Intro]`,
  `[Verse 1]`, `[Chorus]` …) starts a section like a `# Heading`: it is no longer shown as
  lyric text, no longer timed, no longer sent to whisper. Repeats are numbered (Chorus,
  Chorus 2, …); the transcript file is never rewritten.
- **AI graphics keep working across that change.** Word ids stay exactly as before (a tag
  line still uses the ids its tokens had), graphics anchored to the old single `default`
  section still cover every scene, and an anchor on a former tag means the start of that
  tag's section. The project's `ai_graphics/` files are never edited.
- **No more zero-length words** — also not when whisper itself reports a word with no duration.
- **Banding check:** a particle or other small object crossing the measured strip is ignored
  (real banding still fails), and a scene that contains an AI graphic is skipped with the
  graphic named — the check said it skipped AI graphics but only ever skipped keep-out zones.
  Scenes without AI graphics are fully checked.
- **The motion-graphics menu can no longer freeze.** Opening it asks free-agents for its model
  list, and that ran with no time limit on the menu's own thread (about 9 s normally; a busy
  free-agents install hung it for hours). It now gives up after 30 s and shows the reason in
  place of the free-agents row. The test suite no longer touches the free-agents install on
  the machine running it.
- **Old scene pages are cleaned up.** Every layout change left its scene pages behind in
  `src/` (a real project: 130 pages for 58 scenes); a render now removes pages it didn't write.
- A test project exactly as 0.8.14 left it must open, re-align and render with no manual
  edits — this is part of the test suite now.

## [0.8.14] — 2026-12-02 — full renders finish, real progress, no banding, better lyric timing

- **Full renders no longer fail on scenes with sound effects.** The SFX inputs were numbered
  over all cues of the project, so a scene whose cue was not the first one referenced a missing
  ffmpeg input (`Invalid file index`) and left a 0-byte master.
- **Real render progress.** hyperframes writes its frames only at the very end, so counting
  files showed `0/60, 0/60, …` and then `60/60`. Progress now follows hyperframes' own capture
  counter, is shown as a progress bar, and repeated lines are no longer written to the log.
- **No empty first frame.** The background painted only on wall-clock ticks, so frame 0 of
  every scene was transparent (black, and the test-render preview showed only that). It now
  paints at once and follows the timeline. Renders also got faster (1 s test: 77 s → 26 s),
  because hyperframes no longer falls back to its slow capture mode.
- **No colour banding in masters, and a quality setting.** The master encode starved smooth
  gradients on easy content (the chroma gate measured 2.37 against its 2.0 limit, while the
  lossless intermediate measured ~1.0). The render screen has a new **Master quality** setting:
  Balanced · ~125 Mbit/s (default), High · ~160 Mbit/s, Highest · ~200 Mbit/s. Nothing lower is
  offered, because lower settings bring the banding back. Masters are about 2.3× larger than
  in 0.8.13 at the default.
- **The banding check can no longer pass on nothing.** It looked at frame 0, which was empty,
  so it passed every render without measuring anything. A perfectly flat strip now fails as
  "nothing to measure".
- **Much better lyric timing for songs.** The matcher paired a song's first chorus with its
  last repeat and dropped everything recognised in between (a test song: 114 of 355 words
  matched → 239 now). Unmatched words are no longer piled onto one instant (232 zero-length
  words → 0, so no more zero-length scenes): they go where whisper heard sound, are spread
  over the gap, and skip instrumental breaks.
- **Re-rendering into a folder with a finished render works.** A check for old `.mp4` masters
  also matched the render's own preview, so every second render into the same folder failed
  with exit 3 after rendering everything.
- The test-render preview shows the clip's last frame instead of frame 0.
- Overwrite / Keep both box: everything behind it is now fully dimmed and the box has a heavy
  bright border; the Keep both button names the real new folder (`_v2`, it said `_v1`).
- **The ffmpeg download for Macs without Homebrew ffmpeg works again.** Its source removed the
  pinned 7.1 file (404), and it never downloaded `ffprobe`. It now installs native Apple Silicon
  **ffmpeg 9.1 + ffprobe** (the newest release), pinned by checksum, so a changed file is
  refused. A release check now fails when this pin falls behind the newest ffmpeg or its download
  goes dead.
- hyperframes 0.10.10 (npm latest).

## [0.8.13] — 2026-12-02 — renders never refuse on stale state; versioned exports; hyperframes 0.10.7

- The exit-4 "made differently" refusal is gone (nothing is ever resumed — every scene is
  re-rendered from scratch per run, so a splice cannot happen). A full render whose target
  export holds masters made from different inputs now asks: **Overwrite** or **Keep both** —
  a dimmed overlay over the render screen lists what changed (resolution, text animation,
  keep-out zones, motion graphics, voice-over, render toolchain, app version, …). Keep both
  versions the old export to `_v1` retroactively (masters, preview, full master, sequence XML,
  timeline.json, render_info parts — Premiere links need re-linking) and renders into a fresh
  `_v2`. CLI: keep-both is the default, `--overwrite` / `--keep-both` choose explicitly, an
  explicit `--out` bypasses versioning. The TUI "Start fresh" action is retired.
- Test renders now write to `scratch/test-render/<variant>` and never into `renders/`; after a
  test render (and when leaving the screen) the app offers **Delete test renders (<size>)?**
  (deletion is realpath-verified under `scratch/`); CLI: `--clean-test-renders [--yes]`.
- hyperframes pinned to **0.10.7** (npm latest at gate time; the gate itself moved 0.10.6→0.10.7 overnight): a stale toolchain cache reinstalls instead of
  rendering on the old version, and the ship pre-flight fails while the pin is behind npm
  latest (`tools/check_hf_latest.py`; `MP_HF_PIN_HOLD` names the one skipped version and
  expires when a newer one is published).

## [0.8.12] — 2026-12-01 — update notice checks hourly and re-checks on menu resume

- The update-notice cache TTL is now **1 hour** (was 24 h), and the menu **re-checks when
  resumed**, so a release published overnight is noticed on the next menu view even if the
  app was left open. The check is still off the UI thread, cached (a fresh cache = a file
  read, no network), and silent when offline. `MP_UPDATE_CHECK_TTL=<seconds>` overrides the
  TTL per machine; an invalid value raises an error naming the variable.

## [0.8.11] — 2026-12-01 — in-app update notice

- The menu checks GitHub's latest release **at most once a day** (cached in the config dir,
  answered from cache without network; silent when offline) and shows
  **`motion-pipeline X is available — run: brew update && brew upgrade motion-pipeline`**
  when a newer version exists — so colleagues learn about upgrades without having to know
  the tap-refresh rule.

## [0.8.10] — 2026-12-01 — pinned render progress on every screen; quit asks mid-render; [ ] checkboxes

- **A running render stays visible**: the pinned bottom bar shows scene/frame/ETA and the
  current pipeline stage even while frames aren't flowing yet (generate phase). Leaving the
  render menu no longer hides a still-running render — the bar follows you to every screen.
- **Quitting mid-render asks first**: q / Quit with a render running offers Keep working /
  Cancel the render and quit (signals the render's whole process group) / Quit anyway — the
  render really keeps running in the background (it lives in its own process session).
- The last two default-checkbox widgets (joined-master opt-in, multiple colour variants) now
  use the `[ ]`/`[x]` square-bracket design like the rest of the menu.

## [0.8.9] — 2026-11-30 — community PRs folded: pointer UX, Select.BLANK crash fix, no-Homebrew install fixes

- **Finger pointer over clickables + role-row hover** (PR #5, jpetzold2): clickable TUI widgets show
  a hand cursor and hover styling; requires Textual >= 7.4 (CSS `pointer` + OSC 22 pointer shapes).
- **Step 6 crash fixed** (PR #7, jpetzold2): `Select.BLANK` is `False` in Textual 8, so setting
  `value=False` on an empty Select raised `InvalidSelectValueError`; the graphics screen now uses
  the widget's own BLANK sentinel.
- **Install without Homebrew — runtime fixes salvaged from PR #3** (juliannaklug22): the speech-model
  download now uses the OS trust store (`truststore`), so it works behind TLS-inspecting networks;
  the whisper-cli source build configures `-DWHISPER_BUILD_EXAMPLES=ON` (whisper-cli is an example
  target — `OFF` failed the build) and `-DBUILD_SHARED_LIBS=OFF` so the copied binary is standalone.
  The PR's textual pin and test hunks were already covered on main and were not taken.

## [0.8.8] — 2026-11-30 — render ETA, toolchain installs itself, hyperframes pin + whisper.cpp 1.9.6 fixes

- Render screens show a **live ETA**: `rendering — scene 2/5 · frame 340/1500 · ~3 min left`
  (frame rate since the first rendered frame; encode time per scene not counted yet).
- A render **installs a missing render toolchain** (hyperframes, node, pinned chrome) on first use
  instead of failing with "missing hyperframes"; a failed install still stops with a clear message.
- **Pinned hyperframes is no longer shadowed** by a global one in node's bin folder (hyperframes'
  own auto-updater had installed 0.9.16 there); renders also turn its update check off.
- The **resume check compares against the hyperframes that will render**: it ran before the
  version was read, so every second render on another version refused ("existing 0.9.16 vs now
  0.8.31"), while a real version change could slip through.
- **whisper.cpp 1.9.6**: "Save inputs + compute timings" failed with exit 1 — 1.9.6 writes its
  word timings as `<out>.json` with a new `transcription` layout. Both layouts are read (fixture
  recorded from real 1.9.6 output); whisper failures are readable errors, not tracebacks.
- free-agents: a partial install counts as not installed, and a failing inventory shows its
  reason instead of crashing the motion-graphics screen.
- The asset audit runs again (dead since 0.8.2); client names were removed from the tree and the
  audit now matches more spellings.

## [0.8.7] — 2026-11-30 — test-user feedback: keyboard confirm, resolution dropdown, Continue, sharp preview

- First-run "where should your projects live?": **Enter in the path field confirms** (keyboard-only
  users had to tab to the action list).
- Project screen: a **Size dropdown** replaces the "UHD (16:9 only)" checkbox — per-aspect sizes from
  720p up to 4K (`project.RESOLUTIONS`); the list follows Aspect, so an invalid combination cannot be
  picked. A loaded project's own size is kept even when it is not in the list.
- Launch screen: **"Continue to main menu" is never a greyed-out dead end** — its label says what it
  does ("creates 'demo' first" / "type a project name first"), it creates (or loads, if the folder
  already holds one) the project the fields describe, and with no name it explains and focuses Name.
- Fonts: **sharp preview reopens Quick Look** after it was closed (the second preview in a row was a
  no-op — a never-reset "already open" flag; the qlmanage process is tracked instead).
- Fonts: leaving the screen while the font scan is still running no longer crashes (the scan
  finished on a half-torn-down screen — `NoMatches('#fonts')`, caught by the 0.8.7 gate).
- README: the `brew trust --formula` step Homebrew 7+ requires for the tap install.
- Tests no longer assume the maintainer's machine: the pipeline's own pinned chrome, the inherited
  environment (no hardcoded HOME / `/opt/homebrew` PATH), and the venv python / `MP_PYTHON` instead of a
  bare `python3`.

## [0.8.6] — 2026-11-26 — render diagnostic report

- Every render now writes `renders/<variant>/diagnostic.txt` — timestamp, project/variant/mode/
  frames, tool versions (hyperframes, node, ffmpeg, python), gate results (zone, per-scene
  chroma, font), artifact list, render_info verify state, and on failure the FIRST error with
  the exit code (written via an EXIT trap, so failed renders produce it too). Dry-run stays
  plan-only and writes nothing, diagnostic included.

## [0.8.5] — 2026-11-25 — L0 page tweens to absolute gsap positions + render artifact listing

- The page's own tweens (card in/out, the per-word style loop in all five text styles, the
  dimming tweens) now go on the registered scene timeline at EXPLICIT ABSOLUTE positions
  (gsap's positional argument) instead of vars `delay`, which gsap appended at the timeline
  end — so append order no longer decides where words land, and a 60-frame test render
  (--frames 0-59) now actually shows the words (verified by a new rendered-frame test:
  frame 45 differs from frame 0 in the text region). Golden fixture regenerated deliberately
  in its own commit — the diff is only `delay: X` -> positional `X` on the same tweens at the
  same absolute times. The `document.fonts.ready` arming wrapper for declarative `shapes:`
  entries is dropped (page tweens are positional now); a node probe pins order-independence.
- `render_scene.sh` lists the render's artifacts (masters, preview, sequence XML, timeline)
  after DONE.

## [0.8.4] — 2026-11-25 — render-script hardening + shapes-runner anchor fixes

- `tools/render_scene.sh --dry-run` is plan-only now: it no longer creates the output or work
  directories (and the disk guard is skipped); `render_cli` no longer writes timeline/sequence
  artifacts on a dry run.
- `--fresh` guards on the real masters (`*.mov`) instead of the pre-Task-15 `.mp4`, and its
  cleanup now runs BEFORE the resume-refusal check, so a stale `render_info.json` can no longer
  block the fresh run that would fix it. Masters are still never deleted.
- `mp_lib.js` `MP.runShapes`: `inZone` resolves named `anchor` targets like every other step;
  an unknown `anchor` now fails with `MP_SHAPES_NO_ANCHOR <name>` and skips the step instead of
  silently falling back to the current element; stale `props.at_off` comment corrected to
  `props.at`.

## [0.8.3] — 2026-11-25 — the four 0.8.2 defects fixed + chapters/pages transcript structure

Fixes (user-reported on 0.8.2 testing):
- Status line keeps the WHOLE error line — a failed render's hint no longer loses the text
  after a `#` (RichLog wrapped strips were the cause).
- Font weight selection sticks: TTC faces report their real OS/2 weight (two parser bugs:
  offset array at 12+4i, face directory at off+12), the picker is keyed by face identity
  (`path#index`) and stages the chosen face standalone for @font-face, and the role row shows
  the picked face's weight. NOTE: existing projects re-pick their fonts once — old saves hold
  `weight 400, index 0`, which on a .ttc may have been the wrong face.
- The font cache is rescanned once (parser version 2), so corrected weights replace stale
  cached entries.
- An oversized section no longer fails with `does not fit one frame`: chapters auto-split
  into pages at generate time (see below).
- Language field: a saved `de`/`en` that the loaded transcript clearly contradicts shows
  Auto-detect with a visible note (project.json untouched until Save); the detector skips
  cue labels like `(9er-TEILUNG)` and answers only with clear evidence.

Chapters + pages (user spec): transcript sections are CHAPTERS. A `#` heading starts one;
.docx files get chapter headings by FORMATTING CONTRAST (short lines whose bold/size/caps
differ from the dominant body formatting — both the stated bold-headline pattern and the
inverse all-bold-body + (CAPS)-headline pattern; pStyles still win). Emphasis is now relative
to the dominant body (D6): an all-bold body is no longer rendered all-emphasised — this
changes existing renders of all-bold docx files. A chapter too big for one frame is split into
pages `<chapter> 1..N` at the base font size (sentence-boundary splits, clause punctuation for
monster sentences), planned by the shared `motion_pipeline/paginate.py` used by both the
generator and the zone gate; a chapter's zones apply to all its pages, `#Chapter` anchors
resolve to the chapter's first page, and the single heading-less chapter with ≥ 3 pages is
grouped into topic chapters. Anything that rendered before renders byte-identically.

## [0.8.2] — 2026-11-24 — lint-clean sweep + fixture hardening (user: /check-code on the whole codebase)

- Whole-repo lint sweep: ruff 533 -> 0, shellcheck 7 -> 0, biome clean (vendor/ excluded from
  biome.json). Package code: new motion_pipeline/util.py IO helpers (read_text/read_bytes/
  load_json/dump_json) replace every leaking open(); subprocess probes carry explicit
  check=False; isinstance guards raise TypeError; class-level mutable defaults are
  ClassVar-annotated; blind excepts at the UI/probe boundaries are scoped per-file-ignores
  with the reason documented; tests get per-file-ignores for the test-idiomatic rules only
- Fixture hardening: deleted tests/fixtures/font-index-mini.json (fake paths that never
  validated, so the pinned cache always missed); the menu test now builds a validating
  cache at runtime from real bundled fonts in a tmp dir; the no-rewrite guard stays in
  test_font_cache.py
- Full gate: 434 passed / 11 skipped / EXIT:0

## [0.8.1] — 2026-11-23 — font menu fixes + inputs/graphics UX (user feedback)

- Font menu: the inline font preview is removed (the freed space goes to the font list,
  which now fills the body at 80x24); the "Apply to all roles" row renders a literal
  `[x]`/`[ ]` like the get-haiggoh pickers; a fonts-less project shows a muted
  bundled-Montserrat note instead of a font-gate error
- Bugfix: a fonts-less project crashed background-test/full renders from any working
  directory but the repo root (bundled face refs were package-relative) — the fallback
  role map is now resolved to absolute paths
- Font scan recursion into subfolders pinned by test (subfolders were already scanned)
- Transcript + voiceover: the voiceover field names the accepted file types; language
  defaults to auto-detect; the aligner entry reads "Whisper (falls back to estimate when
  not installed)" and the non-whisper option is renamed "Estimate only (no speech model)"
  (legacy "classical" still loads)
- "Start free AI session" wears the same rounded frame as the dropdowns beside it; max
  effort is the default
- Premiere/DaVinci timeline export (`<variant>_sequence.xml`, FCP 7 XML) was already
  written into every render output since 0.6.x — now documented here (user asked where)

## [0.8.0] — 2026-11-23 — shared graphics library, text styles, declarative shapes:

- Render sites now stage the package graphics (`mp_lib.js`, DrawSVG) — the 404s are gone; a
  project file named like a package file loses loudly (`staging: package <n> overrides project src/<n>`)
- L1 library (`motion_pipeline/graphics/mp_lib.js`) audited (docs/l1-audit.md): existing helpers
  kept, placement rules enforced — tweens at explicit absolute positions, finite repeats only
- New "Text animation" step: five base styles (`slide-up` default — byte-identical pages,
  golden-tested; `sentence-per-screen`, `words-appear`, `one-word-center`, `typewriter` with
  seeded letter delays); the zone gate reads the style's real geometry
- Declarative `shapes:` manifest block + `MP.runShapes` runner; `file` entries unchanged, unknown
  shape types refused naming the valid set
- Migrations: the dogfood project runs on `shapes:` now (still-compared against a byte-identical
  backup, late-scene spans included); the client-project rewrite is DEFERRED to 0.8.x — the audit admitted no
  shared helper (all brand constants); a tracked follow-up
- Known limitation: the base text layer's word tweens still use gsap `delay` (not absolute
  positions); custom graphics arm after `fonts.ready` to stay correct
- Bugfixes: RichLog NameError after toolchain setup (exit-0 path); job-done callbacks on removed
  screens no longer crash; the font-cache test no longer overwrites its tracked fixture

## [0.7.1] — 2026-11-22 — non-Homebrew fallbacks, crash fix, in-place loader, graphics route

- No Homebrew needed for the render toolchain: node and ffmpeg fall back to sha256-verified
  binaries in the app cache, and the launcher finds a python without Homebrew (tap PR #31)
- The speech engine self-installs on first launch without Homebrew (CLT source build with a
  Rosetta prebuilt fallback, sha256-pinned, atomic, resumable); `whisper-cpp` is no longer a
  hard formula dependency (tap PR #30)
- Crash fix: a late timing callback on a removed screen no longer crashes; the voiceover line
  also accepts `.aac`/`.ogg`
- Operations over ~100 ms show a loading animation where the content lands (first-run screen
  included); launch is faster (lazy screen imports, 24 h-cached toolchain probe)
- "Add motion graphics" leads with the Free-Agents route (dropdowns + launch button), Manual
  route as fallback; fonts-less projects render with the bundled Montserrat fallback (Save
  still gates strictly); pytest-xdist in the dev extras; the 3 real-render toolchain tests
  assert post-cleanup evidence

## [0.7.0] — 2026-11-22 — friendlier inputs, contrast fixer, font roles, zone map, transcript formats, automatic speech model

- CI colours: hex fields take only `0-9a-fA-F` (max 6, the `#` is a fixed dimmed label outside
  the field); `#fff` short form works; pasting `#FF6A00` is accepted whole, never truncated;
  H/S/L take digits only and refuse out-of-range values at input (H>360, S/L>100)
- Contrast failures show a red `!` on exactly the rows involved, name the pair
  (`text on background dark: 1.07:1 — needs at least 4.5:1`) and offer **Fix contrast**
  (smallest OKLab-lightness change that keeps BOTH pairs passing) plus
  **Save anyway (ignore contrast)**; the override is honoured by the renderer too
- Font menu: an "Apply to all roles" checkbox (default on) replaces the role dropdown; role
  rows are clickable and the picked row is highlighted; the inline preview is much larger
  (full width × remaining height, recomputed on resize) and the sharp preview window
  (Quick Look) updates live on every change
- Keep-out zones: a short explanation on top, a live box-drawn frame map that updates as you
  type the rect, and an overlay on the latest background-test frame
- Transcript line loads `.txt/.md/.rtf/.doc/.docx/.pdf` (docx maps real headings and bold
  runs; rtf/doc via textutil; pdf via pypdf — new dep); the voiceover line takes audio files
  (`.wav/.mp3/.m4a/.aac/.aif/.aiff/.flac/.ogg`, plus `.mov/.mp4`); after Save the status
  shows `N sections, M words`; language defaults to Auto-detect for new projects;
  with a voiceover attached, wpm becomes a read-only `measured N wpm` indicator
- Computing timings shows a spinner and a progress bar fed by stage lines from the
  prepare-only job (whisper's own progress included)
- The speech model installs itself on first launch (sha256-pinned, atomic, resumable with a
  Retry row on failure); `whisper-cpp` is a Homebrew dependency of the formula
- The brew launcher resyncs the per-user venv when the shipped dependency list changes
  (so upgrading to 0.7.0 installs pypdf into an existing venv)

## [0.6.4] — 2026-11-21 — standalone --render-test and PTY-test fixes (found by resuming the dogfood session)

- `--render-test` spawns `render_scene.sh` directly, so it never got `preflight()`'s
  toolchain PATH — standalone CLI render-tests exited 3 with "hyperframes not on PATH"
  while the menu path worked. It now reuses the preflight env (+ `MP_PYTHON`), guarded
  when the toolchain is absent. Guard test captures the subprocess env and asserts the
  hyperframes dir is on PATH (RED before, GREEN after).
- The PTY terminal-driver tests spawned their child with `cwd=tmp_path` and `-P` (no cwd
  on sys.path) and no `PYTHONPATH` — the child died on "No module named motion_pipeline",
  so BOTH discriminants (query suppressed on Apple Terminal / present elsewhere) read
  vacuously. The child env now carries the repo root; 7/7 PTY tests pass for real.
- Both surfaced while resuming the killed dogfood session
  (93a52b75): its work (design gate, 2 graphics + CC0 SFX, final verification green) was
  re-verified against this build on the real spaced project path — `--check-graphics` OK,
  both render-tests exit 0, chroma gates pass, stills show the designed shapes.
- Gate: 316 passed, 7 printed env-skips, exit 0.

## [0.6.3] — 2026-11-21 — bug fixes from the 0.6.2 hands-on test

- No stray `p` on startup in Apple Terminal (the 2048 in-band-resize query is skipped there; PTY-tested, other terminals unchanged)
- Finder drops land in the field that accepts the file type — a `.wav` goes to the voiceover field even when the transcript field has focus; a multi-item drop uses the first item and says so in the field's frame
- No grey block behind the job logs anymore (terminal-native csl look on the background-test and render screens)
- Background test render no longer needs a transcript: it uses a built-in sample (or the transcript's first section) in a scratch copy, so your project's files stay untouched; step 4 no longer depends on step 5
- "Add motion graphics" says why it is greyed out ("needs saved timings (step 5)") and re-checks when you come back to the menu; computing timings reports success (`timings saved — N words, M sections, engine …`) or the named error
- Hidden Apple-private `.`-prefixed font families (e.g. `.SF NS`) in the font list
- A corrupt `project.json` is named in the UI (`error: project.json: …`) and Save refuses to overwrite it — never silently replaced by defaults
- The voiceover is decoded once when computing timings (was twice)
- Fixed a never-green test (`TimeRange.start` → `start_time`) that only skipped in CI

## [0.6.2] — 2026-11-19 — determinism lint in --check-graphics for AI scripts

- `motion-pipeline --check-graphics <project>` now also scans every `ai_graphics/`
  .js/.html file for nondeterministic calls — `requestAnimationFrame`, `setTimeout`,
  `setInterval`, `new Date`/`Date.now`, unseeded `Math.random`, and network calls
  (`fetch`/`XMLHttpRequest`/`WebSocket`/`sendBeacon`/dynamic `import(`) — listing each as
  `file:line` with exit 1 (problems listed). The renderer seeks frames, so these would
  render differently per frame; `MP.random(seed)` stays the allowed seeded path (covered by
  a no-false-positive test). Found by the Task 22 QC review; tests watched RED, the
  Math.random-rule-drop mutation went RED and was restored. Gate: 280 passed, 6 printed
  env-skips, exit 0.

## [0.6.1] — 2026-11-19 — M6: the shipped sample renders end to end; README/docs truthful

- **Sample as shipped (Task 18):** `samples/globe` now carries its own `project.json`
  (16:9, 25 fps, globe graphics, Montserrat role weights, Welcome keep-out zone) and
  `scheme.json`; the e2e test loads the sample AS COMMITTED and computes timings/pages via
  the real `--prepare-only` path; new `test_sample_loads_unmodified` validates the shipped
  files. The slow e2e's frame window and chroma-gate frame are derived from the sample's
  fps (the hardcoded 120-149/15 assumed the old 60 fps fixture — at 25 fps the trim was
  empty and the gate read past the master's end); the hyperframes skip now also checks the
  toolchain cache, so the real render gates on any machine with `--setup-render`.
- **README/docs truthful (Task 19):** steps 0-7 including step 6 "Add motion graphics"
  (menu-owned playbook, `--check-graphics`/`--render-test`, free-agents launcher); `.mov`
  masters with VO/SFX tracks, preview, FCP 7 XML for Premiere/DaVinci, opt-in joined
  master, bit-exact remux; toolchain via `--setup-render`; no hardcoded suite count; no
  "4:5 falls back to square". `docs/transcript-and-timing.md` documents the Intro
  auto-section, duplicate-name refusal, scene-relative `MP.timings` and the SFX manifest
  fields. New `tests/test_readme_claims.py` guards retired claims (absent) and every
  README flag (listed by the shipped `--help`) — both mutations watched RED, then reverted.
- Gate: 277 passed, 6 skipped (all printed env reasons), exit 0.

## [0.6.0] — 2026-11-18 — M1–M5: menu UX, fonts, render correctness, audio/Premiere/aligners, motion graphics

- **M1 — menu UX (Tasks 1–6):** zones screen crash fix + delete + select-to-edit + per-aspect
  zones + loud validation; inputs screen prefills every field, adds wpm/language/aligner, save
  keeps the VO; project screen step-0 picker (create refuses an existing dir, apply format,
  create from sample); menu chrome (nav gap, new nav labels, dimmed/red feedback lines); render
  screens (one job at a time, honest done/failed log line, wrapped log, right open target);
  dev/brew launcher hardened with `python -P` so a cwd package can no longer shadow the checkout.
- **M2 — fonts (Tasks 7–10):** font_index — recursive scan, real OS/2 weights, mtime/size cache;
  per-role font model with legacy migration and content-resolved client faces; role-by-role
  fonts screen with background scan; inline half-block preview + sharp Quick Look PNG.
- **M3 — render correctness (Tasks 11–14):** role faces embedded per page + font gate (exit 5);
  section-relative scene model (slug ids, registered paused timelines, next-line dimming, fit
  guard); zone + chroma + disk gates on every render; toolchain install-from-menu
  (`--setup-render`, `--dry-run`) with the node ≥ 22 rule.
- **M4 — audio/Premiere/aligners (Tasks 15–17):** .mov masters with VO+SFX tracks, opt-in joined
  full-length master, preview, bit-exact re-mux (video stream copied, never re-encoded); SFX cue
  declarations validated in the AI manifest; Premiere import via FCP 7 XML
  `<variant>_sequence.xml`; classical aligner (pause runs, syllable nuclei, DP assignment) plus
  an optional whisper.cpp engine snapped to the transcript.
- **M5 — Add motion graphics (Tasks 21–23):** inputs fingerprint + timings freshness gate, and
  step 5's Save now computes and saves the timings via `--prepare-only` (the step stays
  disabled until they are fresh); every scene page defines `window.MP` (timeline,
  timings, anchors, scene, frame, palette, fonts, zones, sfx, `at()`) BEFORE any ai_graphics
  script loads, with `mp_lib.js` helpers (enter/exit/drawOn/float/inZone/el/random — seeded
  mulberry32, no rAF/setTimeout/Date/unseeded random/network) and vendored DrawSVGPlugin 3.14.2
  (sha equals the reference project copy); the menu-owned `MOTION_GRAPHICS_PLAYBOOK.md` renders live
  facts and regenerates on every visit/save; `motion-pipeline --check-graphics DIR` (exit 0/1/3)
  and `--render-test DIR --section NAME [--from S --to E] [--draft] [--dry-run]` render one
  scene span into `<project>/scratch/ai-test/`; the new step 6 offers open/reveal/copy(pbcopy)/
  check actions and — only when free-agents is detected — model + effort Selects (ladder
  resolved live: session prefs → dispatch preferences → inventory; trial/retired/no-key rows
  filtered) and "Start a free AI session" opening a NEW Terminal window via osascript with a
  shlex-quoted argv, link-form `--prompt`, explicit `--effort`, `FA_PRE_TRUST=1`.
- **Fixes:** `audio_mux.sfx_cues` resolves manifest anchors from the transcript model (aligner
  timing words drop `section` — generated pages crashed with KeyError on any manifest project);
  `--prepare-only` no longer requires `--mode` (the menu's real argv, caught during dogfood prep).
- **Quality:** outcome-shaped tests throughout (generated page bytes, node-executed page API
  incl. mulberry32 known vectors, real subprocess exit codes, frame luma in the slow render
  test), plus two test-hardening commits: render-log polling switched to real time (810c630,
  flaky under xdist CPU contention) and a CSS at-rule selector guard (fdde8e2); mutation
  discriminants (ordering, `MP.at`, dry-run, `--prompt`, version sort) watched RED then
  reverted; milestone QC via out-of-family dispatches (Playbook-milestone-qc-offload-test-
  proof), including one on THIS release's changelog and ship wiring. Full suite 270 passed,
  2 environmental skips.

## v0.5.3 — 2026-11-11

- test(ui): QC hardening of the 0.5.2 launch-UX tests after an independent out-of-family
  review (GLM 5.3 Flash dispatch, 2026-11-10, per the milestone-QC playbook): the nav row
  enabling after LOAD is now asserted (was create-only), the from-Home path is driven
  through the home menu's real wiring (was direct `push_screen`), and 'esc' on the launch
  screen is asserted alongside 'b' plus a screen-stack identity check (nothing sits behind
  the launch screen). Each reviewer-proposed mutation was applied in isolation and turned
  the suite RED, then restored. Fast suite 129 passed. No behaviour change. Commit 257020a.

## v0.5.2 — 2026-11-10

- feat(ui): the app now always launches in New / load project (step 0), not Home —
  every setting depends on a saved project (user 2026-11-10 12:44). On that launch
  screen the trailing nav row is disabled until a project is created/loaded and is
  labelled 'Home', not 'Back' (entered from Home later it is 'Back' again). Video
  format (aspect/fps/UHD) is set in the SAME create/load step, so the separate
  'Save format' action is gone. 'b'/esc on the launch screen no longer pops it.
  Tests: `tests/test_launch_project.py` (launch screen, gated+Home row,
  Back-from-home, b-inert at launch) + updated menu_ux/projects_root/format tests;
  fast suite 128 passed; mutation (gate removed) RED on the disabled assertion,
  restored GREEN. Commit b607861.

## v0.5.1 — 2026-11-10

- fix(ui): typing a bare hex colour (`ffffff`, no `#`) into a CI colour field crashed the
  whole menu with an unhandled `StyleValueError` (user report 2026-11-10 09:23 via
  `bin/motion-pipeline-dev`). Hex input is now canonicalised to `#rrggbb` (bare 6-hex
  accepted) for the swatch/H/S/L, and Save stores the canonical form in `scheme.json`;
  invalid input shows the visible empty swatch instead of crashing; `_set_swatch` only ever
  assigns a canonical colour, so no field value can crash the app. Tests:
  `tests/test_colours_hex_input.py` (RED with the exact 0.5.0 crash under mutation, GREEN
  after; fast suite 125 passed).

## v0.5.0 — 2026-11-10

Menu rebuilt around one shared csl-style action list after user testing of v0.4.1
(plan: `~/.claude/plans/2026-11-10-motion-pipeline-0.5.0-ui-fixes-plan.md`):

- hover/keyboard highlight recolours text like csl — the v0.4.x selectors
  (`.list-item:hover`) matched nothing in Textual 8.2.8; now `ListItem.-hovered`/`.-highlight`
- every submenu: numbered action rows `N) label`, `Back` last and never saving; main menu:
  blank-separated rows, plain `Quit` last, no Back
- ONE round frame on the visible field only (inputs + dropdowns' `SelectCurrent`), round
  blue when focused, rounded overlay when expanded
- colour editor: labelled rows, always-visible framed swatches, live hex + H/S/L sync,
  saved scheme prefilled on load
- colour variants as overlays (`variants/<name>.json` override only); generate renders the
  chosen variant
- projects live in a projects folder you choose once (`~/.config/motion-pipeline`), never
  inside the brew libexec (wiped on upgrade); fixes schemes nesting at `<project>/<name>/scheme.json`
- modular project layout: menu-owned files stay pristine, foreign keys refused by name;
  AI graphics declared in `ai_graphics/manifest.json`; generated per-project `AGENTS.md`
- Finder drag-and-drop into path fields (paste routing, `My\ Folder` / `file://` decoding,
  exists/not-found marker)
- Background test and full render run the REAL pipeline via `render_cli`; Cancel stops the
  process; failures name the exit code + reason; in-terminal frame preview
- video format on the project screen (step 0): aspect 16:9/9:16/1:1/4:5, fps 25/30/50/60,
  UHD (16:9 only) — for new projects and via "Save format" on the current project
- `bin/motion-pipeline-dev` runs the menu from a repo checkout (see README)
- tests are delivery-level (computed styles, on-screen regions, disk bytes, executed
  commands) with mutation checks; the e2e chroma gate now samples after the section card

Manual check (not automatable, left to a human): a real Finder drag-and-drop into a path
field in Terminal.app.

## v0.4.1 — 2026-11-09

Regression fixes for v0.4.0 (caught by user testing, reproduced with screenshot/region
tests, not just widget-existence checks):
- colour editor laid out vertically and compact, so swatch + hex + H/S/L fields all
  fit in a 100-column terminal (they were rendered off-screen before)
- hover highlight uses the class selector Textual actually applies — text recolours,
  no more filled block
- Homebrew launcher installs ALL pyproject dependencies (was a hardcoded subset;
  the font menu crashed with ModuleNotFoundError: PIL)

## v0.4.0 — 2026-11-09

Menu UX iteration (user-tested):
- hover highlights like csl (soft-blue text on hover + keyboard highlight, never a filled block)
- rounded `ansi_bright_black` frames on the text fields (inputs + dropdowns) only, not the window
- visible "0 - Back to main menu (no save)" button at the top of every submenu (b/esc/q keys too)
- home menu items separated by an empty line
- new step 0: create or load the project directory; everything entered afterwards is stored there
- CI colours: live swatch per colour + separate H/S/L fields, two-way synced with the hex field
- font menu: live search over all system-installed fonts (133 families); choosing a system font
  copies it into the project's gitignored fonts/ with a licence warning; bundled OFL first

## v0.3.0 — 2026-11-09

Custom paths + output affordances (user requests): every submenu that asks for
files or writes output has a path field (drag a file/folder from Finder into the
terminal input to paste its path); render and background-test screens take a
custom output directory (`render_scene.sh --out DIR`) and on completion show the
output directory as a clickable OSC-8 `file://` link (cmd+click opens Finder) plus
an "Open output in Finder" button. The background test render now shows the
rendered test frame inline in the terminal below the buttons (ANSI half-block image).

## v0.2.0 — 2026-11-09

Menu UX (user-tested feedback): csl-style terminal-native theme (ansi_default surfaces,
rounded `ansi_bright_black` panels, text-only highlights) and a visible
"Back to main menu (no save)" action on every submenu plus b/esc/q keys.
Also: `python -m motion_pipeline` launches the menu from the CLI.

## v0.1.3 — 2026-11-09

`__version__` drifted from pyproject (brew run printed 0.1.0 on a 0.1.2 install) —
bumped and pinned with a test asserting the two agree.

## v0.1.2 — 2026-11-09

Homebrew launcher fix (caught by `brew install` + first run): python@3.14 is keg-only,
so the wrapper must call `python3.14`, and it now runs the shipped package via PYTHONPATH
instead of pip-installing it (avoids requiring the uv_build backend at install time).
Also wires `python -m motion_pipeline` to launch the interactive menu.

## v0.1.1 — 2026-11-09

Fix-forward from dogfooding the v0.1.0 tarball: de-brand the changelog (the asset
audit gate flagged the source-project name) and add pytest-asyncio to the dev extra
(fresh venvs errored on the TUI tests without it).

## v0.1.0 — 2026-11-09

First public release of the reusable, publishable kinetic-typography render pipeline
with a no-code project menu (extracted from a client explainer project's pipeline).

- Textual menu (steps 1–6): CI colours (OKLab-derived palette, contrast floors, light/dark
  schemes, variants), font family + role mapping (bundled OFL; client fonts gitignored with
  licence warning), timed keep-out zones, background test, transcript+VO inputs, render —
  long jobs run as workers with progress and cancellation.
- Deterministic offline VO aligner (DE/EN) producing word-level timing JSON with stable word
  ids; speaking-rate fallback when no VO. Transcript markup: `# Section`, `*emphasis*`.
- Kinetic-typography generator: masked slide-up reveals on word onsets, emphasis weights,
  section cards, per-aspect layout (16:9/9:16/1:1/4:5, 25–60 fps, optional UHD), zone
  routing; AI graphics layer isolated in `ai_graphics/` with stable element ids.
- 10-bit render backend: lossless RGB capture -> FFV1 `bgr0` intermediates -> a single BT.709
  `yuv422p10le` conversion (no chroma staircase; gate measured 1.0–1.9 vs the old 8-bit
  pipeline's 5.3–6.2 on gradient strips).
- Gates: portability (incl. `--help`/exit-2 contracts, intermediate resume refusal),
  chroma staircase, keep-out zones, font gate, publication asset audit; pytest suite with a
  real end-to-end render test.
- Sample project (globe opening, neutral copy) and docs.
