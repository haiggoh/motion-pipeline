# motion-pipeline

A reusable, publishable **kinetic-typography render pipeline** with a no-code project menu:
feed in your CI (a few colours + a font), attach a **transcript and optional voiceover**, and
get back a finished **10-bit video timed to the voiceover** — no code editing, no AI required
for the core. An AI session can add extra creative graphics on the generated project folder
afterwards (recommended: [free-agents](https://github.com/haiggoh/free-agents)).

## The two things it does best

1. **CI inputs, no code.** The Textual menu takes a few main colours (background dark,
   background glow, accent, text) and a font family; every other colour is derived in OKLab
   with enforced contrast floors. One colour scheme per project by default; a checkbox adds
   a second variant (and more). Bundled fonts are OFL-only (Montserrat, Inter); a client font
   can live in the project's gitignored `fonts/` with a licence warning — never committed.
2. **Voiceover timing workflow.** Transcript in (plain text: `# Section` headings, `*key
   words*`), VO audio optional. A deterministic, offline aligner (German + English) produces
   word-level timings; the text animation — masked slide-up reveals on each word's onset,
   dimming as the next lands, emphasis in a heavier weight, section heading cards — is
   generated and timed to those word ids, so a new VO take re-times everything automatically.
   Without VO, timings are estimated from a configurable speaking rate (preview quality).

## Smooth gradient backgrounds in 10-bit

No 8-bit or lossy step sits between capture and the master: the browser captures lossless
RGB (`--format png-sequence`), packed into **FFV1 `bgr0`** intermediates, and the master
encode's `scale=out_color_matrix=bt709:…:format=yuv422p10le` is the **only** RGB→YUV
conversion — true BT.709 10-bit 4:2:2 masters. Measured on the source project this pipeline
was extracted from: the old 8-bit-intermediate masters showed chroma staircases of 5.3–6.2
(10-bit codes, threshold 2.0) on gradient strips; the 10-bit pipeline renders them at
1.0–1.9 and passes the automated gate (`tools/check_chroma_steps.py`, wired into the suite).

## Output options

- Formats: **16:9, 9:16, 1:1, 4:5**; fps **25/30/50/60**; size from a per-aspect list, 720p up to 4K (e.g. 16:9: 1280×720, 1920×1080, 2560×1440, 3840×2160).
  Resolution and fps are project settings, never constants. (hyperframes 0.10.41 renders at
  preset resolutions matching the composition aspect, 4:5 native included.)
- Colourway variants per project (one by default, checkbox adds more).
- Masters: H.264 High 4:2:2, 10-bit `yuv422p10le`, per scene `.mov` in
  `renders/<variant>/` with the **VO and SFX as separate audio tracks** (muxed, never
  re-encoded video), a `<variant>_preview.mp4`, `timeline.json` for downstream tools, and
  `<variant>_sequence.xml` (Final Cut Pro 7 XML) for Premiere/DaVinci import — relink only if
  the renders folder moves. An opt-in (default **off**) joined full-length master duplicates
  only the concatenation input; `--mode remux` re-muxes a new VO take with **bit-exact**
  video copies instead of re-rendering.
- Timed keep-out zones (rectangle per aspect, anchored to transcript sections) keep text
  out of graphic areas; post-render gates: chroma staircase, zone, font, asset audit.

## What works out of the box vs what needs an AI model

Out of the box, zero AI: CI scheme, fonts, background, VO alignment, text animation,
rendering, gates. Needs an AI model (your own session, or, when
[free-agents](https://github.com/haiggoh/free-agents) is installed, the menu can launch one
for you): additional creative graphics at key moments. Step **6 "Add motion graphics"**
(enabled once timings are saved) writes the menu-owned `MOTION_GRAPHICS_PLAYBOOK.md` into
your project — every live fact, the page API the AI scripts use (`window.MP`, `MP.at`,
`mp_lib.js`, vendored DrawSVG), the determinism rules and the exact commands
`motion-pipeline --check-graphics <project>` and
`motion-pipeline --render-test <project> --section <name>` it must run — and hands you the
playbook plus the project folder for the AI of your choice, or offers to open a free session
in a new Terminal window directly. AI graphics live in `ai_graphics/`, which the generator
never touches; they reference generated text only via the stable element ids in
`src/element_ids.json`, and everything time-based anchors to word ids / section names.

## Transcript structure: chapters and pages

A transcript's sections are **chapters** — a `# Chapter` line in `.txt`/`.md` markup, or a
heading detected in a `.docx` (Heading/Title styles, or a short line whose bold/size/all-caps
formatting differs from the dominant body text, e.g. `(CONSUMER INTELLIGENCE)` headlines in an
all-bold document). A chapter too large for one frame is split at generate time into **pages**
`<chapter> 1..N` (packed at the base font size, split at sentence ends) — pages drive the text
animations, chapters drive motion graphics: a graphic anchored to `#Chapter` renders on every
page of the chapter, and a chapter's keep-out zones apply to all its pages. The heading-less
default chapter of a long transcript may be grouped into topic chapters automatically.

## Install from Homebrew (recommended)

```bash
brew tap haiggoh/tap
brew trust --formula haiggoh/tap/motion-pipeline   # required once on Homebrew 7+, see below
brew install haiggoh/tap/motion-pipeline           # e.g. 0.8.6
motion-pipeline --version
motion-pipeline --setup-render       # pinned render toolchain into the user cache (dry-run first with --dry-run)
motion-pipeline                     # the interactive project menu (seven steps)
```

**Why `brew trust`:** Homebrew 7+ refuses to load formulae from non-official taps until you trust
them. Without that step `brew install` fails with
`Error: Refusing to load formula haiggoh/tap/motion-pipeline from untrusted tap haiggoh/tap.`
Trusting the single formula is enough, because its dependencies (`python@3.14`, `ffmpeg`) come from
homebrew-core. Use `brew trust --tap haiggoh/tap` instead only if you want every haiggoh formula to
load without asking. In a Brewfile, `brew "haiggoh/tap/motion-pipeline", trusted: true` records the
trust for you.

The tap formula is bumped automatically on every release (url + sha256 of the release asset).
To get a new version, update Homebrew first, then upgrade:

```bash
brew update && brew upgrade motion-pipeline
```

`brew upgrade` alone only refreshes the tap when Homebrew's last update is more than 24 hours
old (`HOMEBREW_AUTO_UPDATE_SECS`), so right after a release it can still report the old version
as current. The formula also appears in the
get-haiggoh catalog (`catalog/related-tools.json`), so the get-haiggoh interactive menu lists
motion-pipeline as a runnable entry once installed.

## Quickstart (from a checkout)

```bash
brew install fnm uv ffmpeg
fnm install 24.19.0
uv venv --python /opt/homebrew/bin/python3.11 .venv
uv pip install --python .venv/bin/python -e '.[dev]'
bash tools/test_portability.sh                 # == PORTABLE
.venv/bin/python -m pytest tests/ -q           # the suite passes, incl. a real e2e render
# new project from the sample:
cp -r samples/globe projects/my-globe
# then run the menu: .venv/bin/python -m motion_pipeline  (project, colours, font,
# transcript+VO, design decisions, add motion graphics, render) — the colours menu
# includes the frame-120 test frame; keep-out zones are set by the AI via
# `motion-pipeline --set-zone` — or drive it headless via tools/render_scene.sh
```

The render toolchain (pinned hyperframes 0.10.41 + chrome-headless-shell) installs into the
user cache — never into the package — with `motion-pipeline --setup-render` (or the menu's
"Install render toolchain" row; `--dry-run` prints the commands first).

macOS first (Apple Silicon); Linux assumed. See `docs/` for architecture, the scheme
derivation rules, the transcript markup reference, and the timing-JSON reference.

## Run from a checkout (dev)

`bin/motion-pipeline-dev` runs the menu from THIS checkout instead of the brew copy on PATH:

```bash
bin/motion-pipeline-dev          # stderr banner names the checkout + commit it runs
bin/motion-pipeline-dev --help   # options; MP_DEV_PYTHON overrides the interpreter
bin/motion-pipeline              # same door under the package's own command name
```

It resolves its own path through symlinks, sets `PYTHONPATH` to the repo, and runs
`<repo>/.venv/bin/python` (or `$MP_DEV_PYTHON` if set). The Quickstart venv must exist.

## Requirements and floor

| feature | needs | on the floor (no CLT, bare macOS) | root-free route |
|---|---|---|---|
| `bin/motion-pipeline-dev` / `bin/motion-pipeline` doors | POSIX sh (`/bin/sh`, bash 3.2) | WORKS once `.venv` exists; otherwise ONE reason (`needs venv:`) and, on a TTY, a one-per-session bootstrap offer | `uv venv --python 3.11 .venv` + `uv pip install -e '.[dev]'` (the door offers to run it; uv fetches CPython itself, no admin) |
| menu / CLI (`python -m motion_pipeline`) | Python ≥ 3.11 + runtime deps in a venv | REASON until the venv is bootstrapped (never a traceback, never silent) | the door bootstrap above; `MP_DEV_PYTHON` overrides |
| render toolchain (hyperframes, node, ffmpeg, chrome-headless-shell) | node ≥ 22 (fnm pin `~/.local/share/fnm` or PATH), pinned npm + browser installs | `--check-render` names exactly what is missing (exit 3) | `motion-pipeline --setup-render` installs the pinned node tarball, ffmpeg and chrome into `~/.cache/motion-pipeline`; `npm install` for the hyperframes pin — all user-level |
| test suite (`pytest`) | the `.venv` with `.[dev]` | REASON from the door until bootstrapped | the door bootstrap above |

Full compatibility at the floor: **partial** — every door works or prints ONE reason naming
its root-free route; the menu needs the one-time venv bootstrap and rendering additionally
the toolchain install, both user-level, no admin rights.

## Licences

Our code Apache-2.0 (`LICENSE`); details and third-party notices in `NOTICES.md`
(HyperFrames Apache-2.0; GSAP 3.14.2 Standard No-Charge — its "no tools competing with
Webflow" clause was reviewed and the risk accepted for a small tool, 2026-11-08; bundled
fonts OFL; map data Natural Earth PD / world-atlas ISC). `tools/audit_assets.py` fails the
build if any tracked file matches client-asset patterns.
