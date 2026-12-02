# motion-pipeline part 2 — project upgrades, in-app design decisions, playbook rework

Status: design, awaiting user approval (brainstormed 2026-12-02). Source request:
`~/.claude/plans/motion-pipeline-update9.txt` part 2; waypoint `motion-pipeline-part-2-in-app`.
Baseline: main at 0.8.13 (`c362cbf`). 0.8.14 (render fixes) is in flight in a separate worktree;
part 2 ships after it, version numbers taken at ship time.

## Intent and the why

The motion-graphics playbook's section 0 asks the AI to put a fixed series of multiple-choice
questions to the user. Those questions are deterministic — they do not need an LLM, and asking
them through one is slow, costly and inconsistent. They belong in the app, next to the text
animation preset. The AI's job starts after those choices: it reads them from the project and
only asks what the user skipped. Separately, colleagues' projects made with older versions do
not pick up fixes that change how projects are built; the app must bring them forward itself.

## Goals

1. **A — upgrade-on-launch.** An older project is brought up to date automatically when a newer
   version opens it: backup first, then the applicable upgrade steps, then a notice.
2. **B — in-app design decisions.** One wizard step replaces "Text animation" and records every
   deterministic choice in `project.json`; each question also takes "something else: …" free
   text with a live word counter.
3. **C — playbook rework.** The playbook reads the decisions instead of re-asking, offers
   on-demand motion-design skills with cross-project memory, supports the new text/keep-out
   modes (rendered by the generator), and asks to delete test renders at the end.

## Non-goals

- Users editing the playbook. It stays fully app-owned and regenerated on every visit; anyone
  who wants to deviate tells their assistant (user, 2026-12-02). Therefore NO per-project copy,
  NO edit detection, NO "open playbook" and NO "reveal playbook in Finder" action.
- New hand-off files. Decisions live in `project.json`, AI text picks in the existing
  `ai_graphics/manifest.json` (user: the hand-off must not become a bundle of many files).
- An upgrade opt-out. No "Not now", no "Skip" (user: dragging out an upgrade only causes
  problems). Not offered: an Undo button — the backup folder is the restore path.

## Anti-goals (would be a failure even if it works)

- An upgrade that touches `ai_graphics/` — it belongs to the AI (three-zone contract).
- An upgrade that applies anything before a verified backup exists.
- The AI re-asking a question the user already answered in the app.
- A hard word-limit barrier on the free-text boxes (user: the limit is guidance, not a wall).

## Constraints found in the code

- `project.validate()` refuses any key outside `OWNED_KEYS` (`project.py`) — new keys
  (`mp_version`, `decisions`) must join that tuple, with validation.
- Projects carry no version stamp today.
- Every render already regenerates `src/` (`render_cli.py:596`), so pure generator/render fixes
  reach old projects without any upgrade step — only state written ONCE into a project needs one.
- `playbook.write_playbook()` regenerates the project's playbook from the package template on
  every visit to the graphics step and on every Save inputs; the template is never written to.
- `free_agents.FIRST_PROMPT` says "Begin with section 0: ask me your design questions" — it
  changes with the playbook.
- `ai_graphics/manifest.json` is already `{"graphics": [...]}` (`ai_layer.load_manifest`), so
  AI text picks fit as a sibling `"text"` key.
- Precedent: the 0.8.4 plan's Task D retrofitted projects by hand (backup, real font weights,
  `--prepare-only` for chapters/pages) — A automates exactly that.

## Approaches considered (storage of the decisions)

1. **`decisions` key in `project.json`** — chosen (user, 2026-12-02). Menu-owned, validated,
   durable across sessions, no new file.
2. Separate `decisions.json` — rejected: one more hand-off file (the bundle the user ruled out).
3. Decisions only inside the copied hand-off prompt — rejected: not durable; the free-session
   launch, a second session and upgrades would all lose them.

## A — project upgrade-on-launch (decided)

- **Stamp.** `project.json` gains menu-owned `mp_version` (the package `VERSION` string, e.g.
  `"0.8.15"`; compared as an int tuple). Missing = older than this feature. New projects get
  the current version from `default_project()`. `save()` preserves it; ONLY the upgrade runner
  raises it — otherwise an ordinary save in a new version would hide pending steps. *(Builder
  call: package VERSION, not a separate schema integer — one number to reason about.)*
- **Steps.** New `motion_pipeline/upgrades.py`: an ordered table, one row per step —
  `version` (introduced in), `id`, `notice` (one plain-language line for the user),
  `applies(project_dir, p) -> bool`, `apply(project_dir, p)`. A step is pending when
  `mp_version < version` AND `applies()` is true — relevance is per step and per project, so a
  release with no row offers nothing and a project already in the right state is left alone.
  Adding a step = one row (pinned by a monkeypatched-row test, like `text_styles.STYLES`).
- **Initial rows** (the 0.8.4 Task D procedure): (1) font roles get each face's REAL weight
  from the font scan (old saves hold 400/index 0 where the face is Bold 700); (2) re-prepare
  transcript model / timing / `src/scenes.json` (chapters → pages). Render re-runs
  `prepare_inputs` anyway (`render_cli.py:588`), but the graphics step and the playbook's scene
  table read `scenes.json` from the LAST generate — without row 2 an AI working before the first
  new render anchors to a stale page structure. B and C add rows only if a real once-written
  state change needs one (an absent `decisions` key is valid, so B needs none).
- **When.** Whenever a project becomes the active project (launch restoring the last project,
  or picking one in step 0), before anything else reads or saves it.
- **Backup first, verified.** Copy the menu-owned files — `project.json`, `scheme*.json`,
  `transcript_model.json`, `timing.json`, `src/`, `AGENTS.md`, `MOTION_GRAPHICS_PLAYBOOK.md` —
  to `<project>/backups/pre-upgrade-<from>-<YYYYMMDD-HHMMSS>/` and compare every copied file
  byte-for-byte before applying anything. Renders, audio, fonts and `ai_graphics/` are not
  copied (large or never touched). Backup failure ⇒ no step runs, the error is shown.
- **No gate.** Not a question: because the backup exists the upgrade is not destructive, so it
  runs automatically (user, 2026-12-02). The dialog only informs, one **OK** button:
  `Backed up to backups/pre-upgrade-0.8.3-20261202-1530/ — "<project>" upgraded to 0.8.15:`
  followed by one bullet per applied step's `notice`.
- **Failure mid-step.** Restore the backed-up files, leave `mp_version` unchanged, show the
  error in the same dialog; the next open retries.
- **Newer project.** A project stamped above the app's version: no upgrade, and a notice
  "made with motion-pipeline X — update this app (brew upgrade motion-pipeline)", checked
  BEFORE `validate()` — otherwise a newer key such as `decisions` hits the foreign-key error,
  which wrongly says AI additions belong in `ai_graphics/` and invites deleting real
  decisions. Known limit: releases before A cannot be patched and will show that error.
- **Never** touches `ai_graphics/`. If an old graphic breaks a newer rule, the notice says so
  (from `--check-graphics`) — it does not edit it.

## B — the in-app design decisions step (decided)

- **Step.** "Design decisions" replaces "Text animation" in `STEPS` (same position, before
  "Add motion graphics"). `TextStyleScreen` is retired; its STYLES list becomes the wizard's
  first page.
- **Wizard, one question per page** (user pick): `Back` / `Skip — let the AI ask` / `Next`,
  header `Design decisions — N of 9: <topic>`, a summary page at the end listing every answer
  (or "skipped — the AI will ask") with `Save`.
- **The nine pages** (options are builder-adjustable wording; the set is decided):
  1. Text animation — every `text_styles.STYLES` row (data-driven, as today).
  2. Text mode — full text / key words only / graphics take over the text at key moments /
     key words + takeovers.
  3. Style — clean line-art / bold shapes / data-viz / iconographic.
  4. Density — key moments only / every chapter / continuous.
  5. Chapters that get graphics — multi-select of the project's chapters; disabled with
     "needs saved timings (step 5)" until timings are fresh (counts as skipped).
  6. Colour use — palette accent only / full palette.
  7. SFX character — subtle UI clicks and whooshes / cinematic hits / none.
  8. SFX loudness — quiet / balanced / prominent; auto-skipped when page 7 is "none".
  9. Motion-design skills — "look up popular skills and suggest some" / "built-ins only".
- **Something else.** Every page has a `Something else:` option with a multi-line text box;
  below it a live counter `N words · M left` (words = whitespace-separated tokens). Limit 200;
  past it the counter turns red and shows `N words · M over` — **Save still works** (soft
  limit, user 2026-12-02).
- **Storage.** `project.json` → `"decisions": {<question id>: <preset id> | [chapter names] |
  {"other": "<text>"}}`; a skipped question is ABSENT (never null), so every 0.8.13 project is
  valid unchanged. Page 1 also writes `text_style` (the render contract stays as it is);
  `{"other": …}` on page 1 keeps `text_style` at its current value. `validate()` checks
  question ids and preset ids against ONE table in `motion_pipeline/decisions.py` (the wizard
  reads the same table), and that `other` is a non-empty string — length is never refused.

## C — playbook rework + generator text modes (decided)

- **Section 0 rewritten.** The playbook renders a generated `Decisions already made` list
  (each answer; `other` texts quoted verbatim as the user's brief) and `Ask only these`
  (the skipped question ids, with the same option sets as the app). With nothing skipped, the
  AI summarises the plan and asks for a go. `FIRST_PROMPT` changes to match: "Read … first and
  follow it exactly. Section 0 lists what I already decided in the app — ask me only the
  questions it marks as skipped, then summarise and ask for a go."
- **Graphics step actions.** `Open the playbook` is removed (no reveal-playbook either);
  `Show the project folder in Finder`, `Copy the hand-off prompt`, `Check AI graphics` stay.
  Manual-route instruction text loses "give it the playbook" in favour of the folder + prompt.
- **Generator text modes.** The AI picks, the app renders (user pick). Manifest gains an
  optional sibling key: `"text": {"keywords": ["w12", ...], "takeover": [{"from": "w88",
  "to": "w101"}]}` — word ids only, validated by `ai_layer` (ids exist, `from` ≤ `to`;
  overlapping spans simply union). The generator reads it according to `decisions.text_mode`:
  *key words* → a page shows only its keyword spans; *takeover* → L0 text is hidden for the
  span's duration while the graphics run; *both* → both; *full* or absent → the `text` key is
  ignored. Mode set but no picks yet (the normal state before the AI session) → full text, and
  `--check-graphics` prints one warning line so it is not silent. The zone gate
  (`tools/check_zone.py`) must see the reduced layout.
- **Skills on demand** (only when page 9 says look up, or page 9 skipped and the user agrees):
  the AI searches the web for popular 2D/3D motion-design skills/plugins, prefers high GitHub
  star counts, suggests 3–5 with stars and a one-line why, installs only what the user picks.
  For every installed skill it (a) writes `ai_graphics/skills.json` — `[{"name", "source",
  "stars", "installed_via", "used_for"}]` — the per-project trace, and (b) saves a memory in
  its own memory system if it has one.
- **Global skills list.** The app rebuilds `<projects home>/skills-used.json` from every
  project's `ai_graphics/skills.json` on each playbook write — `{name: {source, projects:
  [{project, used_for}]}}` — and the playbook renders it as "Skills used in earlier projects".
  When the user asks for the look of a named earlier project, the AI reads that project's
  `skills.json` and `manifest.json` (read-only). *(Builder call: the app owns the global file,
  so the AI still writes only inside `ai_graphics/`.)*
- **Wrap-up.** The playbook's done section ends with: ask the user whether to delete the test
  renders in `scratch/ai-test/`, and delete them only on a yes.

## Releases

A, B, C ship in that order (user pick), each its own release after 0.8.14 (part 2 builds on
0.8.14 — user, 2026-12-02). C ships whole: its text-mode generator task goes first with its own
QC milestone, so the playbook never documents a mode the generator lacks. Each release adds
upgrade rows only when it changes once-written project state.

## Builder-check answers (2026-12-02, reviewer GLM 5.3 Flash; calls marked *builder call*)

- **Row predicates.** `fonts-real-weight` applies when the fonts block is legacy-shaped or a
  role's stored weight differs from its face's OS/2 weight; `rebuild-pages` applies when
  `src/scenes.json` and the transcript exist. Both are additionally gated by
  `mp_version < row.version`, so each runs at most once per pre-A project.
- **CLI.** `render_cli` upgrades too (every mode taking a project dir) and prints each notice as
  `upgrade: <line>` — the CLI's form of the notice. *builder call*
- **Wizard revisit.** Re-entry prefills; Skip on an answered page removes the key. A changed
  `text_mode` is not reconciled against picks the AI already wrote: the generator always follows
  the CURRENT mode, and `--check-graphics` warns per kind (keyword mode without keyword picks,
  takeover mode without takeover picks). *builder call*
- **Fresh timings** = the existing `align.timing_is_fresh(project_dir, p)`; page 5 lists chapters
  from `transcript_model.json` sections.
- **Cross-page spans.** A takeover span may cross pages: every page it touches hides its text for
  the overlap. A key word belongs to the page containing it. *builder call*
- **TextStyleScreen** only lists `STYLES` and saves `text_style` (read 2026-12-02) — nothing else
  is lost by retiring it.
- **Minor.** Skipping page 1 keeps `text_style`; page 8 auto-skipped (SFX none) is not in "Ask
  only these"; stored chapter names are not re-validated against the transcript — an anchor to a
  vanished chapter is already caught by `--check-graphics`. *builder calls*

## Left to the builder

Option wording on each page; widget choice for the word counter (Textual `TextArea` +
`Changed` event); the exact Textual dialog (reuse the existing overlay pattern); how the
generator hides takeover spans (opacity tween vs. omission); tests (TDD, red first), including
a mutation discriminant for: backup-before-apply, absent-not-null skip, soft word limit, and
FIRST_PROMPT/section-0 agreement.
