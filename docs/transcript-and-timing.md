# Transcript markup and timing JSON

Transcript (plain text): `# Section name` starts a section; `*word*` marks emphasis;
blank lines separate paragraphs. A section named `Intro` is added automatically at the top
if the transcript doesn't start with one; duplicate section names are refused with a
message naming both lines. Word ids are `w<index>`, stable across re-parse and section
renames.

Timing JSON (aligner output): `{source, method, inputs, sections: {name: start_s},
words: [{id, word, start, end, confidence}]}` — the word-timing shape of the source
explainer project, extended with `id` and an `inputs` fingerprint (the freshness gate:
saving inputs recomputes it, and the "Add motion graphics" step stays disabled until it
matches). All generated animation and keep-out zones anchor to word ids / section names,
never seconds: re-attaching the VO re-aligns and only times change. No VO:
`method: "estimated (N wpm)"` from a configurable speaking rate.

## Scene-relative page timings and the AI stage

Generated scene pages expose `window.MP.timings` **scene-relative** (seconds into the
scene), `MP.anchors`, `MP.scene`/`MP.frame`/`MP.palette`/`MP.fonts`/`MP.zones`, and
`MP.at(ref)` which resolves a word id, a `#Section` name, or a number. AI scripts anchor to
those, so a re-take re-times everything automatically.

## SFX manifest fields (ai_graphics/manifest.json)

Each graphic entry may carry `"sfx": [{"file": "sfx/whoosh.wav", "at": "w13", "offset": 0.0,
"gain_db": -3.0}]` — `file` relative inside `ai_graphics/` (.wav .aif .aiff .flac .mp3
.m4a), `offset` seconds (-5..30) from the cue's own `"at"` word start when given, otherwise
from the graphic's anchor (word start or section start); an unknown `"at"` id makes the
manifest invalid, and an offset-only cue landing within 50 ms of another word's start warns
to anchor it with `"at"`,
`gain_db` -60..12. Every file needs a line in `ai_graphics/sfx/LICENSES.md`
(`<file> — <source/author> — <licence>`); the menu never writes SFX. Validated by
`motion-pipeline --check-graphics <project>` (exit 0 ok / 1 problems / 3 project error).

0.13 (D20/D19): picks the current text mode ignores are now an ERROR (exit 1) —
`text.takeover picks are ignored` under `full`/`keywords`, `text.keywords picks are ignored`
under `full`/`takeover` (`none` and a typed `{"other": …}` never error; a typed mode applies
its picks). A typed `{"other": …}` with no picks warns before a render and in
`--check-graphics` (never silently full). Every `ai_graphics/images/*.{png,jpg,jpeg,webp,svg}`
needs an `ai_graphics/images/LICENSES.md` line (`<file> — <source/author> — <licence>`);
an image no declared graphic loads is an unreferenced file like any other.
