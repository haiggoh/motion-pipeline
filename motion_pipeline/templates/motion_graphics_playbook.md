# MOTION GRAPHICS PLAYBOOK — {project_name}

This file is menu-owned: it is regenerated on every visit to the "Add motion graphics" step and
on every Save inputs. Do not hand-edit it — your changes would be overwritten. Read it first and
follow it exactly.

Project facts (live): frame {width}x{height} at {fps} fps, aspect {aspect}. Palette:
{palette_table}
Fonts per role: {fonts_table}

## 0 Decisions already made

The user answered these in the app (step "Design decisions"). Do not ask them again; a quoted
text is the user's own brief — follow it. Two decisions are NOT asked in the app (sound effect
loudness, colour use): their line below names the DEFAULT you apply — deviate from it when the
piece genuinely calls for something else, and say that you did.
{decisions_made}

Ask only these (the user skipped them — ask with AskUserQuestion, multiple choice, recommended
option first, plus "something else"):
{ask_only}

Style conversation — the `style` answer is a direction, not a spec. When the user skipped
`style`, recommend ONE option with a reason tied to THIS text, then ask one follow-up that
sharpens it before you build, e.g.:
- bold shapes — "shall the key numbers punch in as big blocks?"
- 3D wireframes / low-poly — "which objects carry the story — literal ones (a bottle, a heart)
  or abstract ones (solids, grids, arrows)?"
- data visuals — "which numbers matter, and where on screen do they live?"
- kinetic typography — "which words move, and which stay perfectly still?"
- line art / icons / illustrations — "one recurring motif per chapter, or a new mark per beat?"

## 1 Storyboard first — before any graphic is built

Do NOT start building until the user has approved a storyboard. It is the plan for the graphics,
presented in the conversation (not a file — anything else in `ai_graphics/` fails
`--check-graphics` as an unreferenced file).

Per scene/chapter, one line per beat:

| the words (word ids) | what the moment says | the motif | appears at | sits at | how it moves | sfx |

Rules for the storyboard:
- Every beat answers "what does this text SAY?" — a graphic that only decorates the frame is
  wrong. If a moment has no visual answer, it gets no graphic.
- Name the anchor (`w12` / `#Chapter`), the frame position (keep clear of the text block), the
  motion, and the sound — never seconds.
- One motif per chapter that recurs and develops beats the list of unrelated objects.
- Present the storyboard WITH the plan summary and ask for a go. Build only after the yes.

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

Colour proportion — the 60-30-10 rule (0.11.5; the `colour` default is full palette): distribute
the palette by AREA, not by how many colours you managed to use. 60% the dominant field (the
client's background gradient: `background_dark` / `background_light`), 30% secondary structure
(`secondary_text` / `label_tint` for large shapes, lines and fills), 10% accent (`accent` /
`text` — the smallest share and the highest contrast, reserved for the moment that matters). At
most three or four colours on screen at once; the small accent share is what makes a frame read
as designed rather than decorated. The proportions may shift when a beat calls for it — a
takeover moment can run mostly accent — but the accent must never become the loudest thing by
accident.

## 7 Determinism rules

Never use `requestAnimationFrame`, `setTimeout`, `Date`, unseeded `Math.random` (use
`MP.random(seed)`), or the network — the renderer seeks frames, so anything time- or
random-dependent renders differently per frame. All tweens go on `MP.tl`.

## 8 Sound effects

One cue list per graphic (`sfx` in the manifest entry), timed to its visual beats (entrance /
emphasis / exit). WAV 48 kHz preferred. Peaks <= -6 dBFS AFTER the gain; the `sfx_loudness`
decision (default **balanced**) sets the mix range — quiet -18..-12 dB, balanced -14..-8 dB,
prominent -8..-4 dB. When in doubt go one step quieter: an effect the viewer notices as an
effect is too loud under a voiceover. Only files the user supplied or with a licence that allows
use (CC0 / licensed library); every file gets its `ai_graphics/sfx/LICENSES.md` line
(`<file> — <source/author> — <licence>`). If the user has not supplied sound effects, find
suitable ones on free sources via web search (CC0 / public-domain libraries such as
freesound.org's CC0 collection, Pixabay, or Wikimedia Commons) rather than asking the user to
provide them. Never generate or download audio without the user's approval. Keep SFX off
VO-critical words unless asked. The menu never writes SFX.

## 9 Check your work

Run `motion-pipeline --check-graphics {project_dir}` — must exit 0. Then
`motion-pipeline --render-test {project_dir} --section <name> [--from S --to E]` renders that span
to `{project_dir}/scratch/ai-test/` — extract stills with
`ffmpeg -ss <t> -i <file> -frames:v 1 still.png` and LOOK at them. Never claim done without a
viewed still per graphic.

## 10 Done criteria + hand back

Tell the user to open the menu's Render step. Never edit menu-owned files (this playbook,
`AGENTS.md`, `project.json`), never render the masters yourself.

Before handing back, ask the user whether to delete the test renders in scratch/ai-test/ — delete them only on a yes.

Current manifest entries: {manifest_entries}

## 11 Text modes and keep-out zones

{text_mode_section}

## 12 Skills

{skills_section}

Conversation: the listed questions are a floor, not a script — build on the answers already given
in section 0 ("you chose bold shapes and key moments — shall the key numbers punch in as big
blocks?"), ask in the user's terms, and invite the user's own ideas.