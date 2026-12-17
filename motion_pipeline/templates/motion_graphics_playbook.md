# MOTION GRAPHICS PLAYBOOK — {project_name}

This file is menu-owned: it is regenerated on every visit to the "Add motion graphics" step and
on every Save inputs. Do not hand-edit it — your changes would be overwritten. Read it first and
follow it exactly.

Project facts (live): frame {width}x{height} at {fps} fps, aspect {aspect}. Palette:
{palette_table}
Fonts per role: {fonts_table}

## 0 Decisions already made

Answered in the app (step "Design decisions") — do not ask again; a quoted text is the user's own
brief. Sound effect loudness and colour use are NOT asked: their line names the DEFAULT you apply —
deviate only when the piece calls for it, and say so.
{decisions_made}

Ask only these (the user skipped them — ask with AskUserQuestion, multiple choice, recommended
option first, plus "something else"):
{ask_only}

Genre conversation (section 12 holds the look-up rules):
{genre_section}

## 1 Read the text first — then the storyboard

Per scene, before any shape: write the CLAIM in ≤ 8 words ("the team grows every year"), then pick
a CONCRETE visual for it. Metaphor bank (go beyond it): trust → a hand-off · growth →
a rising line · memory → an imprint · a future year → a horizon, a door · connection → nodes
linking · care → a cupped hand · change → a shape morphing · balance → a scale levelling ·
protection → a shield, an umbrella · clarity → fog lifting · speed → streaks · effort → a climb ·
choice → a fork in a path · origin → a seed, a root · quality → a seal landing · tradition → a
passed torch · health → a pulse line · nature → a leaf unfurling · together → shapes interlocking ·
result → a check mark landing.

Write the storyboard IN THE CHAT, not a file (anything else in `ai_graphics/` fails
`--check-graphics`), and build nothing until the user approves it. One line per beat; each scene gets at least the beats the scene table (section 5) names:

| the words (word ids) | the claim | the metaphor | appears at | sits at | how it moves | sfx |

- A graphic that only decorates is wrong; a moment with no visual answer gets no graphic.
- Anchor to word ids / `#Chapter`, never seconds. Name the position (clear of the text) and motion.
- One motif per chapter that recurs and develops beats a list of unrelated objects.
- Present it WITH the plan summary and ask for a go. Build only after the yes.

## 1b One bad row, one good row

Text: "Our team has grown every year since 2010."
- Bad: | w3–w8 | team grew | blue circles | w3 | right | float in | whoosh | — decorates, says nothing.
- Good: | w3–w8 | the team grows every year | a row of figures, one added per year | w5 | right
  third | each figure pops on with a year label | soft tick per figure |

## 1c Style frame — the gate before any code

Before ANY library or page code: render ONE still of the hero element at final scale, in final
colours (`motion-pipeline --render-test {project_dir} --section <name> --stills <word id>`), SHOW it to the user (the PNG path) and get an
explicit yes. Rejected → a new style frame, never building on it. This binds
every model, takeover successors included; on a weaker model, stop after the approved frame and say so.

## 1d Quality floor, people, assets

Per graphic: ≥ 3 depth layers · built from paths or compound shapes, never a
lone primitive · staggered entrances · one secondary motion (drift, breathe, shimmer) · eases
`power3.out` enter, `back.out(1.6)` pop, `sine.inOut` float, `power2.in` exit · exits designed like
entrances.

People: medium shot, head ≥ ~25 % of frame height, one subject per beat. Every limb move names its
intention (offer, point, greet, lift); otherwise breathe / blink / slow glance, `sine.inOut` ≥ 2 s.
No walk cycles at a medium shot.

Assets: illustration genres use a licensed library or generated-then-vectorised art rigged into
parts; hand-written SVG paths only for icons and geometry.
Never hand-draw a detailed human figure path by path.
{asset_section}

Images (optional). Most projects need none — never imply one is needed. Each image is altered to
sit in the scene: mask or cut-out to a shape, duotone / palette-map to `MP.palette`, grain + halftone,
feathered or torn edges, blend modes, parallax, a slow push-in — never a plain rectangle. Files go
in `ai_graphics/images/`, each with a line in `ai_graphics/images/LICENSES.md`
(`<file> — <source/author> — <licence>`). Sources:
{images_section}

## 2 The three zones

The project uses three zones (see AGENTS.md): the text zone (generated text lives here), the
keep-out zones (graphics live here — the text avoids them), and the AI layer. Keep-out zones are
OPTIONAL: offer them only when the user wants frame areas kept clear, and set them with
`motion-pipeline --set-zone {project_dir} --section <name> --rect x,y,w,h` (remove one with
`--clear-zones {project_dir} --section <name>`, all with `--clear-zones {project_dir}`) — never
by editing `project.json`. Stay inside the active keep-out zones listed below per scene.

## 3 Files and manifest

Add files ONLY inside `ai_graphics/`:
- `manifest.json` declares each graphic. Example entry (incl. SFX):
  ```json
  {"id": "intro-icon", "file": "intro.html", "anchor": {"section": "Intro"}, "layer": "above",
   "sfx": [{"file": "sfx/whoosh.wav", "offset": 0.0, "gain_db": -3.0}]}
  ```
- `file` must be a relative path inside `ai_graphics/` (.html fragment or .js script), and must
  exist. `anchor` is exactly one of `{"word": "<word id>"}` or `{"section": "<section name>"}` —
  never seconds. `layer` is `above` (default) or `below`. `sfx` is a list of cues (see section 8).

## 4 The page API + mp_lib

Every scene page defines `window.MP` BEFORE any ai_graphics script runs:
- `MP.tl` IS the scene's registered paused timeline — add your tweens to it, never create your own.
- `MP.at('w12')` = that word's scene-relative start (seconds); `MP.at('#Intro')` = chapter start
  (its FIRST page's start — chapters may span several pages); a page name like `'#default 2'`
  addresses that page directly; `MP.at(2.5)` = 2.5 s. `MP.at(ref, offset)` adds offset.
- `MP.timings`, `MP.anchors`, `MP.scene` ({name, slug, start, end, duration}), `MP.frame`
  ({W, H, fps, aspect}), `MP.palette` (hex per key), `MP.fonts` ({role: 'mp-<role>'}),
  `MP.zones` ([[x,y,w,h], ...] active zones of THIS scene), `MP.sfx` (read-only cue list).
- `MP.el(tag, style, parent, html)`, `MP.enter(el, ref, {d, y, ease})`, `MP.exit(el, ref, {d})`,
  `MP.drawOn(svgEl, ref, {d, ease})` (DrawSVG, vendored), `MP.float(el, fromRef, toRef, {amp, per})`,
  `MP.inZone(el, i)` (fills active zone i), `MP.random(seed)` (mulberry32).

Placement rules (0.8.0, pinned by `tests/test_mp_lib_rules.py`): every tween goes on `MP.tl` at
an explicit absolute position — the call's last argument, e.g. `MP.tl.to(el, vars, MP.at(ref))` —
never through a vars `delay`, which appends at the timeline end and buries later tweens. The
repeat count is always finite; the `-1` marker sets gsap's 10^10 duration and buries anything
appended afterwards. `MP.float` sizes its finite repeat to the from→to span itself.

Worked example — a line icon drawn on inside zone 0 at word `{example_word}`, exiting at the
section end, with an entrance whoosh and an exit tick:
```js
const icon = MP.el('svg', null, null, '<path d="M0 0 L 100 0" stroke="#fff"/>');
MP.inZone(icon, 0);
MP.drawOn(icon.querySelector('path'), '{example_word}', {d: 0.8});
MP.exit(icon, '#{example_section}', {d: 0.3});
```

## 5 Timing rules

Anchor to word ids or section names only (`MP.at`). A new voiceover take re-times everything
anchored this way automatically. A graphic lives inside the scene it is anchored to.

By default declare graphics as a declarative `shapes:` block in `ai_graphics/manifest.json`
(entry schema: `{"id", "anchor", "layer", "shapes": [{"type", "at", "props"}]}`, `type` one of
the L1 helpers `el/enter/exit/drawOn/float/inZone`) — the generic runner `MP.runShapes`
places every tween at the absolute position you name. Ship a `.js` script only for one-off
complex motion the block cannot express.

Scene table (scene, chapter/page, start, end, duration, first/last word id):
{scene_table}

## Chapters vs pages (0.8.3)

The transcript's sections are CHAPTERS (a `#` heading in the markup, or a formatting-detected
headline in a .docx). A chapter too big for one frame is split at GENERATE time into PAGES
`<chapter> 1..N` (packed at the base font size, split at sentence ends) — pages drive the text
animations; chapters drive motion graphics: a graphic anchored to a chapter (`#Chapter`) renders
on every page of that chapter and `MP.at('#Chapter')` is the chapter's first page. A chapter's
keep-out zones apply to all its pages. The single heading-less chapter may be grouped into topic
chapters (scenes.json `chapter`/`root`).

Word ids live in `timing.json` (`words[].id`) and `src/element_ids.json` (published element ids).

## 6 Layout rules

Stay inside the active keep-out zones (listed per scene in the table above). Never cover generated
text. Stay inside the frame. Use `MP.palette` / `MP.fonts` — never literal client colours.

Zones are optional — `(none)` means the whole frame is usable. If the user wants areas kept clear,
set them only with `motion-pipeline --set-zone {project_dir} --section <name> --rect x,y,w,h` /
`--clear-zones {project_dir} [--section <name>]`, never by editing `project.json`.

Active zones per scene: {zones_table}

Colour proportion — 60-30-10 by AREA (the `colour` default is full palette): 60% the dominant
field (`background_dark` / `background_light`), 30% structure (`secondary_text` / `label_tint`),
10% accent (`accent` / `text`) — the smallest share, the highest contrast, for the moment that
matters. At most 3–4 colours on screen at once; a takeover beat may run mostly accent, never by
accident.

## 7 Determinism rules

Never use `requestAnimationFrame`, `setTimeout`, `Date`, unseeded `Math.random` (use
`MP.random(seed)`), or the network — the renderer seeks frames, so anything time- or
random-dependent renders differently per frame. All tweens go on `MP.tl`.

## 8 Sound design

One cue list per graphic (`sfx` in the manifest entry), every cue on a visual peak (an entrance
landing, an emphasis, an exit) and anchored to its own word:
`{"file": "sfx/<f>.wav", "at": "<word id>", "gain_db": -9}` — never a seconds offset that merely
equals a word's time. Continuous pieces
use ≥ 4 distinct files; never one file repeated at a fixed interval; vary gain ±3 dB between
repeats. WAV 48 kHz preferred; peaks <= -6 dBFS AFTER the gain; the `sfx_loudness` decision
(default **balanced**) sets the range — quiet -18..-12 dB, balanced -14..-8 dB, prominent -8..-4
dB; when in doubt go one step quieter. Recorded sounds only: a whoosh is a recorded transition,
never synthesised noise (that reads as machinery) — listen to each file before the manifest
references it. Every file gets its `ai_graphics/sfx/LICENSES.md` line (`<file> — <source/author> —
<licence>`). No files from the user? Find them yourself in the sources below — never download audio
without the user's approval; keep SFX off VO-critical words
unless asked. The menu never writes SFX.
{sfx_section}

## 9 Check your work — self-critique

Run `motion-pipeline --check-graphics {project_dir}` — must exit 0. Then
`motion-pipeline --render-test {project_dir} --section <name> --stills <the storyboard's anchor
word ids>` renders only those frames and prints one `still: <path>` line each (without
`--stills` it renders the span to `{project_dir}/scratch/ai-test/`).

Self-critique after every `--stills` render: describe each still in one sentence; if a stranger
could not guess the spoken sentence from it, rework it. Record the pass in the conversation (claim,
beats ≥ the minimum, quality floor) and SHOW the stills to the user (print the paths). Never claim
done without a viewed still per storyboard row.

## 10 Done criteria + hand back

Tell the user to open the menu's Render step. Never edit menu-owned files (this playbook,
`AGENTS.md`, `project.json`), never render the masters yourself.

Before handing back, ask the user whether to delete the test renders in scratch/ai-test/ — delete them only on a yes.
For mix-and-match edits, tell the user about the Render step's text-only option ("Render now —
text animations only"): it re-renders the text without your graphics.

Current manifest entries: {manifest_entries}

## 11 Text modes and keep-out zones

{text_mode_section}

## 12 Skills

{skills_section}

Conversation: the questions are a floor, not a script — build on the answers already given in
section 0, ask in the user's terms, and invite the user's own ideas.
