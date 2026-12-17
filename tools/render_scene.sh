#!/usr/bin/env bash
# render_scene.sh — generic 10-bit render backend (Task 9): one config-driven backend for
# every project. Renders the generated scene pages (src/scene_*.html) of a project+variant.
#
#   usage: tools/render_scene.sh --project DIR --variant NAME --mode test|full [--frames S-E] [--out DIR] [--suffix S] [--draft] [--dry-run] [--stage-only] [--fresh]
#   --out DIR: custom render output directory (default <project>/renders/<variant>/)
#   --suffix S: '' or _v<N> (validated ^(_v[0-9]+)?$), appended to master/preview/full/XML names
#
#   --project DIR    project folder (holds project.json, src/, renders/)
#   --variant NAME   scheme variant name (must be in project.json variants[])
#   --mode test      short render of the first scene (background+sample text path == full path)
#   --mode full      all scenes, one master per scene
#   --frames S-E     limit frames (scene-local, 0-based; test mode default 0-59)
#   --draft          capture with hyperframes --quality draft (quick previews; never for masters)
#   --dry-run        print the plan, render nothing
#   --stage-only     stage each scene's site dir (page, gsap, src/*.js, src/ai_graphics/), print 'site: DIR', render nothing
#   --text-only      2026-12-14: stage WITHOUT ai_graphics/ and strip its <script> tags from the staged page (project untouched)
#   --fresh          clear intermediates + render_info.json first (refuses while masters exist)
#
# Pipeline (10-bit, measured on the source explainer project 2026-11-08): hyperframes --format png-sequence
# (lossless RGB capture, 1-based frame_%06d.png — naming pinned by a file-exists check) ->
# FFV1 -pix_fmt bgr0 .mkv (lossless packed RGB) -> master encode libx264 High 4:2:2
# yuv422p10le with scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv422p10le
# as the ONLY RGB->YUV conversion. render_info.json records intermediate=ffv1-bgr0.
#
# Exit: 0 ok, 2 bad args, 3 setup, 4 --fresh while masters exist, 6 zone/chroma gate, 7 frame gate
# (0.8.16: a word leaves the 5% safe area in the real browser). Every flag: --help prints usage exit 0,
# unknown flag -> usage on stderr exit 2.
set -euo pipefail

TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$TOOLS")"
INTERMEDIATE="ffv1-bgr0"
# helper scripts run under the caller's python (has numpy/PIL), not the system one
PY="${MP_PYTHON:-python3}"

PROJECT=""; VARIANT=""; MODE=""; FRAMES=""; DRY=0; FRESH=0; BANDED=0; DRAFT=0; OUT=""; STAGE=0; SUFFIX=""; TEXT_ONLY=0
export TEXT_ONLY
while [ $# -gt 0 ]; do case "$1" in
  --project) PROJECT="${2:?}"; shift 2;; --project=*) PROJECT="${1#*=}"; shift;;
  --variant) VARIANT="${2:?}"; shift 2;; --variant=*) VARIANT="${1#*=}"; shift;;
  --mode) MODE="${2:?}"; shift 2;; --mode=*) MODE="${1#*=}"; shift;;
  --frames) FRAMES="${2:?}"; shift 2;; --frames=*) FRAMES="${1#*=}"; shift;;
  --out) OUT="${2:?}"; shift 2;; --out=*) OUT="${1#*=}"; shift;;
  --suffix) SUFFIX="${2-}"; if [ $# -ge 2 ]; then shift 2; else shift; fi;; --suffix=*) SUFFIX="${1#*=}"; shift;;
  --dry-run) DRY=1; shift;; --fresh) FRESH=1; shift;;
  --draft) DRAFT=1; shift;;  # hyperframes --quality draft (--render-test --draft previews)
  --banded) BANDED=1; shift;;  # known-bad mode for the chroma gate's discriminant (tests only)
  --stage-only) STAGE=1; shift;;  # stage each scene's site dir, print 'site: DIR', render nothing
  --text-only) TEXT_ONLY=1; shift;;  # 2026-12-14: stage without ai_graphics (staged page only)
  -h|--help) sed -n '2,25p' "$0"; exit 0;;
  *) echo "usage: $0 --project DIR --variant NAME --mode test|full [--frames S-E] [--out DIR] [--suffix S] [--dry-run] [--stage-only] [--fresh] [--draft] [--banded]  (unknown: $1)" >&2; exit 2;;
esac; done
[ -n "$PROJECT" ] && [ -n "$VARIANT" ] && [ -n "$MODE" ] || { echo "usage: $0 --project DIR --variant NAME --mode test|full [--frames S-E] [--out DIR] [--suffix S] [--dry-run] [--fresh]  (missing --project/--variant/--mode)" >&2; exit 2; }
case "$MODE" in test|full) ;; *) echo "bad --mode $MODE (want test|full)" >&2; exit 2;; esac
HF_QUALITY=high; [ "$DRAFT" = 1 ] && HF_QUALITY=draft
re='^(_v[0-9]+)?$'; [[ "$SUFFIX" =~ $re ]] || { echo "bad --suffix '$SUFFIX' (want '' or _v<N>)" >&2; exit 2; }
[ -f "$PROJECT/project.json" ] || { echo "no project.json in $PROJECT" >&2; exit 3; }
[ -d "$PROJECT/src" ] || { echo "no src/ in $PROJECT — run the generator first (motion_pipeline generate)" >&2; exit 3; }
"$PY" - "$PROJECT/project.json" "$VARIANT" <<'PY' || exit 3
import json, sys
p = json.load(open(sys.argv[1]))
if sys.argv[2] not in p.get('variants', []):
    print(f"variant {sys.argv[2]!r} not in project variants {p.get('variants')}", file=sys.stderr)
    sys.exit(1)
PY

# 0.8.14 master quality (project.json master_qpmax, render_cli.MASTER_QUALITY): one source for the
# allowed set; a value outside it (e.g. a hand-edited 20, which brings banding back) refuses
QPMAX=$("$PY" - "$PROJECT/project.json" "$ROOT" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[2])
from motion_pipeline.render_cli import MASTER_QUALITY, MASTER_QUALITY_DEFAULT
q = json.load(open(sys.argv[1])).get('master_qpmax', MASTER_QUALITY_DEFAULT)
ok = [v for v, _ in MASTER_QUALITY]
if q not in ok:
    sys.exit(f"master_qpmax {q} not allowed (allowed: {', '.join(map(str, ok))}) — lower quality brings chroma banding back")
print(q)
PY
) || exit 2

OUT="${OUT:-$PROJECT/renders/$VARIANT}"   # --out DIR: custom render output directory
# 2026-12-14: absolutize NOW — the capture subshell cd's into $site (line 331) and only then
# resolves $work/render.log and hyperframes --output $work/frames; a RELATIVE --out (the TUI
# passes its Output field verbatim) resolved those against the site dir, so every render
# died with 'render.log: No such file or directory' (exit 1)
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT";; esac
[ $DRY = 1 ] || mkdir -p "$OUT"   # 0.8.4: --dry-run prints the plan only — no filesystem changes

# 0.8.4: --fresh runs FIRST (before the toolchain probe) — its cleanup removes a stale
# render_info.json. Masters are .mov since Task 15, so the guard checks *.mov (old .mp4
# masters are still refused further below).
if [ $FRESH = 1 ]; then
  if ls "$OUT"/*.mov >/dev/null 2>&1; then echo "--fresh: masters exist in $OUT — move them away first (never deleted here)" >&2; exit 4; fi
  [ $DRY = 1 ] || rm -rf "$OUT"/work_* "$OUT"/.work_* "$OUT"/.stage_* "$OUT"/chunks_* "$OUT"/.chunks_* "$OUT"/.raw_* "$OUT"/.pl_* "$OUT"/.concat_* "$OUT"/.render_*.log "$OUT/render_info.json"
fi

HFV=''
if [ $DRY = 0 ] && [ $STAGE = 0 ] && command -v hyperframes >/dev/null 2>&1; then
  HFV="$(hyperframes --version 2>/dev/null | tail -1)"
fi

# 0.8.13: the resume refusal (exit 4) is deleted — every scene is re-rendered from scratch
# on every run (rm -rf "$work" below), so nothing is ever resumed and nothing can be mixed.
# Changed exports are versioned aside by the caller (motion_pipeline/exports.py keep_both).
if [ $DRY = 0 ] && [ $STAGE = 0 ] && ! command -v hyperframes >/dev/null 2>&1; then
  echo "hyperframes not on PATH (source tools/env.sh)" >&2; exit 3
fi

# Task 12: scene order comes from src/scenes.json (written by the generator), not the glob
[ -f "$PROJECT/src/scenes.json" ] || { echo "no src/scenes.json in $PROJECT — run the generator first" >&2; exit 3; }
# newline-joined + line-wise read: project paths may contain SPACES (dogfood 2026-11-19,
# a project name with spaces — word-splitting the space-joined output broke the cp)
SCENES=()
# 0.9.6: argv/heredoc form like the SCENE_FRAMES read below — a $PROJECT spliced into a
# double-quoted python -c breaks on a quote in the path (SyntaxError, exit 3)
while IFS= read -r f; do SCENES+=("$f"); done < <("$PY" - "$PROJECT" <<'PY'
import json, sys
for s in json.load(open(sys.argv[1] + '/src/scenes.json')):
    print(sys.argv[1] + '/src/' + s['file'])
PY
)
[ ${#SCENES[@]} -gt 0 ] || { echo "no scenes in src/scenes.json" >&2; exit 3; }
[ "$MODE" = test ] && SCENES=( "${SCENES[0]}" )
[ -n "$FRAMES" ] || { [ "$MODE" = test ] && FRAMES="0-59" || FRAMES="all"; }

# 0.10.0 Task 5b (issue #8 item 6): a --frames S-E range is CAPTURED, not trimmed —
# hyperframes gets --start S/fps --end (E+1)/fps (seconds, --end exclusive); empty = all.
RANGE_FLAGS=()   # 0.10.0 Task 5b: --start/--end (seconds, --end exclusive) when --frames S-E
RANGE_OFF_START=""; RANGE_OFF_END=""
if [ "$FRAMES" != all ]; then
  RANGE_S="${FRAMES%-*}"; RANGE_E="${FRAMES#*-}"
  RANGE_OFF_START=$("$PY" -c 'import json,sys; f=json.load(open(sys.argv[1]))["fps"]; print(int(sys.argv[2])/f)' "$PROJECT/project.json" "$RANGE_S")
  RANGE_OFF_END=$("$PY" -c 'import json,sys; f=json.load(open(sys.argv[1]))["fps"]; print((int(sys.argv[2])+1)/f)' "$PROJECT/project.json" "$RANGE_E")
  RANGE_FLAGS=(--start "$RANGE_OFF_START" --end "$RANGE_OFF_END")
  export RENDER_FRAMES="$FRAMES"
fi

# render ETA (user 2026-11-30): frames per rendered scene (scenes.json span x fps, same order
# as SCENES) -> 'progress: frame <done>/<total> scene <i>/<n>' lines, cumulative over the run
SCENE_FRAMES=()
while IFS= read -r c; do SCENE_FRAMES+=("$c"); done < <("$PY" - "$PROJECT" "${#SCENES[@]}" <<'PY'
import json, sys
fps = json.load(open(sys.argv[1] + '/project.json'))['fps']
for s in json.load(open(sys.argv[1] + '/src/scenes.json'))[:int(sys.argv[2])]:
    print(max(1, round((float(s['end']) - float(s['start'])) * fps)))
PY
)
TOTAL_FRAMES=0
for c in "${SCENE_FRAMES[@]}"; do TOTAL_FRAMES=$((TOTAL_FRAMES + c)); done
# 0.10.0 Task 5b: in a range render each scene captures only its share of S-E, so the
# progress totals are the range, not the whole scene
if [ ${#RANGE_FLAGS[@]} -gt 0 ]; then
  i=0
  for c in "${SCENE_FRAMES[@]}"; do
    cap=$((RANGE_E + 1)); [ "$cap" -gt "$c" ] && cap=$c
    got=$((cap - RANGE_S)); [ "$got" -lt 0 ] && got=0
    SCENE_FRAMES[$i]=$got; i=$((i + 1))
  done
  TOTAL_FRAMES=0
  for c in "${SCENE_FRAMES[@]}"; do TOTAL_FRAMES=$((TOTAL_FRAMES + c)); done
fi
DONE_FRAMES=0; SCENE_I=0

# disk guard (finding 17, Task 13): need = SUM over the scenes of ceil(duration*fps) frames,
# ~1.4 MB/frame at 1080p (measured), x2 for the png + ffv1 transient; durations from scenes.json
need_mb=$("$PY" - "$PROJECT" <<'PY'
import json, math, sys
p = json.load(open(sys.argv[1] + '/project.json'))
w, h = p['resolution']
frames = sum(max(1, math.ceil((s['end'] - s['start']) * p['fps']))
             for s in json.load(open(sys.argv[1] + '/src/scenes.json')))
print(max(1, int(frames * w * h * 1.4 / (1920 * 1080) * 2)))
PY
)
if [ $DRY = 0 ]; then   # 0.8.4: the disk guard sizes a real render — skip in dry-run ($OUT may not exist)
  free_kb=$(df -k "$OUT" | tail -1 | awk '{print $4}')
  need_kb=$(( need_mb * 1024 ))
  if [ "$free_kb" -lt "$need_kb" ]; then
    echo "disk guard: free $(( free_kb / 1024 )) MB < needed $(( need_kb / 1024 )) MB for the intermediates — free space and retry" >&2
    exit 3
  fi
fi

# 0.8.6: diagnostic report — $OUT/diagnostic.txt on success AND failure (EXIT trap), skipped on
# dry-run (plan-only). DIAG_ERR carries the first error; DIAG_GATES accumulates gate results.
DIAG_ERR=""
DIAG_GATES=""
diag() {  # $1 = "OK" | "FAILED rc=N <err>"
  [ $DRY = 1 ] && return 0
  "$PY" - "$OUT" "$PROJECT" "$VARIANT" "$MODE" "$FRAMES" "$1" "$DIAG_GATES" <<'PY' || true
import datetime, json, os, subprocess, sys
out, proj, variant, mode, frames, status, gates = sys.argv[1:8]
def ver(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
        t = (r.stdout or r.stderr).strip()
        # ffmpeg prints its version FIRST (9.x ends with 'Exiting with exit code 0'); the rest LAST
        return (t.splitlines()[0] if args[0] == 'ffmpeg' else t.splitlines()[-1]) if t else 'missing'
    except Exception:
        return 'missing'
tools = ', '.join(f'{k} {ver(v)}' for k, v in [('hyperframes', ['hyperframes', '--version']),
                                                ('node', ['node', '--version']),
                                                ('ffmpeg', ['ffmpeg', '-version']),
                                                ('python', [sys.executable, '--version'])])
lines = [f'diagnostic report — {datetime.datetime.now().isoformat(timespec="seconds")}',
         f'project: {proj}', f'variant: {variant}  mode: {mode}  frames: {frames}',
         f'status: {status}', f'tools: {tools}', f'gates: {gates or "none run"}']
if os.path.isdir(out):
    lines.append('artifacts: ' + (', '.join(sorted(f for f in os.listdir(out)
                                                      if f.endswith(('.mov', '.mp4')))) or '(none)'))
ri = os.path.join(out, 'render_info.json')
if os.path.isfile(ri):
    lines.append('render_info verify: ' + str(json.load(open(ri)).get('verify')))
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, 'diagnostic.txt'), 'w') as f:
    f.write('\n'.join(lines) + '\n')
PY
}
# shellcheck disable=SC2154  # rc is assigned inside the trap string, evaluated at fire time
trap 'rc=$?; [ $rc -ne 0 ] && diag "FAILED rc=$rc $DIAG_ERR"' EXIT

# encode_master <input> <output.mp4> [<vf prefix>] — THE master x264 encode, the single
# RGB->YUV conversion. One definition (0.8.19): the background-only chroma check must measure
# exactly what a master gets. Uses $QPMAX and the loop's $name at call time.
encode_master() {
  ffmpeg -v error -y -i "$1" \
    -vf "${3:-}scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv422p10le" \
    -an -c:v libx264 -preset veryfast -tune grain -profile:v high422 -pix_fmt yuv422p10le \
    -b:v 49M -maxrate 60M -bufsize 60M -x264-params "qpmax=$QPMAX" \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
    -metadata title="$name" "$2"
}

# zone gate BEFORE any capture (Task 13): recomputes the layout; a failure stops before minutes
# are spent. exit 6.
if [ $DRY = 0 ] && [ $STAGE = 0 ]; then
  zone_rc=0
  zone_out=$("$PY" "$TOOLS/check_zone.py" --project "$PROJECT" --variant "$VARIANT" 2>&1) || zone_rc=$?
  printf '%s\n' "$zone_out"
  # a zone VERDICT is rc 1 AND an OFFENDER line: Python exits 1 for ANY uncaught error too —
  # including an import that fails before check_zone's own handler exists (QC 2026-12-05)
  if [ "$zone_rc" = 1 ] && grep -q '^OFFENDER ' <<<"$zone_out"; then
    echo "zone gate: text cannot be placed clear of the active keep-out zones — see the OFFENDER lines above (exit 6)" >&2
    DIAG_ERR='zone gate: text cannot be placed clear of the active keep-out zones'
    exit 6
  elif [ "$zone_rc" = 2 ]; then
    # 0.9.0 (deferred minor M-a): rc 2 is argparse rejecting the arguments — name that, never
    # "crashed"; still a setup failure (exit 3), never a zone verdict
    echo "zone gate: check_zone.py rejected its arguments (rc 2) — see above (exit 3)" >&2
    DIAG_ERR='zone gate: check_zone rejected its arguments'
    exit 3
  elif [ "$zone_rc" != 0 ]; then
    # 0.8.20: a crash (import error, bad project.json) is a setup failure, never a layout verdict
    echo "zone gate: check_zone.py crashed (rc $zone_rc) — see above (exit 3)" >&2
    DIAG_ERR='zone gate: check crashed'
    exit 3
  fi
  DIAG_GATES='zone gate: OK'
  # 0.8.16 frame gate inputs: frame size, the ONE margin constant (generate.SAFE_MARGIN), the
  # style's deliberate-bleed opt-out, the pinned chrome (render_cli exports it; standalone runs
  # resolve it the same way) and puppeteer-core (MP_NODE_MODULES, else next to hyperframes)
  FRAME_ARGS="$("$PY" - "$PROJECT" "$ROOT" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[2])
from motion_pipeline import generate, text_styles
p = json.load(open(sys.argv[1] + '/project.json'))
st = text_styles.STYLES[p.get('text_style', text_styles.DEFAULT)]
print(p['resolution'][0], p['resolution'][1], generate.SAFE_MARGIN, int(st.bleed))
PY
)" || { echo "frame gate: cannot read the project's frame settings" >&2; exit 3; }
  read -r FW FH FM FBLEED <<< "$FRAME_ARGS"
  FBLEED_ARG=""; [ "$FBLEED" = 1 ] && FBLEED_ARG="--bleed"
  FCHROME="${HYPERFRAMES_BROWSER_PATH:-$("$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); from motion_pipeline import render_cli; print(render_cli.chrome_path())' "$ROOT")}"
  FMOD="${MP_NODE_MODULES:-}"
fi

# 0.9.6: pass 1 stages and frame-gates EVERY scene before any capture starts, so a frame-gate
# failure on a later scene exits 7 with nothing captured (Review Focus 4)
declare -a GATE_SCENES=()
for scene in "${SCENES[@]}"; do
  name="$(basename "$scene" .html)"
  work="$OUT/work_$name"
  [ $DRY = 1 ] || { rm -rf "$work"; mkdir -p "$work/frames"; }   # 0.8.4: dry-run touches nothing
  echo "[render_scene] $name mode=$MODE frames=$FRAMES"
  if [ $DRY = 1 ]; then
    echo "  would: hyperframes render $scene --quality $HF_QUALITY --format png-sequence -> $work/frames -> FFV1 bgr0 $work/raw.mkv -> master $OUT/$name$SUFFIX.mov (yuv422p10le bt709)"
    continue
  fi
  # stage the scene as a site directory (hyperframes renders a directory, not a file)
  site="$work/site"; mkdir -p "$site"
  cp "$scene" "$site/index.html"
  [ $BANDED = 1 ] && sed -i '' 's|<head>|<head><script>window.__BANDED=true</script>|' "$site/index.html"
  [ -f "$ROOT/vendor/gsap.min.js" ] && cp "$ROOT/vendor/gsap.min.js" "$site/gsap.min.js"
  cp "$PROJECT"/src/*.js "$site/" 2>/dev/null || true
  # Task 1 (0.8.0): stage package graphics + vendor plugins AFTER project src — the package
  # copy wins, loudly, on a name collision (a project file named like a package file must
  # neither 404 nor silently win)
  for f in "$ROOT"/vendor/*.js "$ROOT"/motion_pipeline/graphics/*.js; do
    [ -f "$f" ] || continue
    b="$(basename "$f")"
    [ -f "$PROJECT/src/$b" ] && echo "staging: package $b overrides project src/$b" >&2
    cp "$f" "$site/$b"
  done
  [ -d "$PROJECT/src/fonts" ] && cp -R "$PROJECT/src/fonts" "$site/fonts"  # Task 11: embedded faces
  # AI-owned graphics (ai_layer.py) the generator linked as ai_graphics/<file>
  if [ $TEXT_ONLY = 1 ]; then
    # 2026-12-14: text-only render — strip the AI-graphic script tags from the STAGED copy only;
    # the project's src/ai_graphics/ is never touched (generate.py treats it as read-only)
    sed -i '' '/<script src="ai_graphics\//d' "$site/index.html"
  else
    [ -d "$PROJECT/src/ai_graphics" ] && cp -R "$PROJECT/src/ai_graphics" "$site/ai_graphics"
  fi
  if [ $STAGE = 1 ]; then echo "  site: $site"; continue; fi
  # 0.8.16 measured frame gate (user: guard = plan + measure) BEFORE capture: every word, at rest
  # in the real browser, inside the safe area. Offenders -> exit 7; cannot measure -> exit 3.
  fg_rc=0
  node "$TOOLS/check_frame.mjs" --site "$site" --width "$FW" --height "$FH" --margin "$FM" \
    --chrome "$FCHROME" --name "$name" ${FMOD:+--modules "$FMOD"} ${FBLEED_ARG:+"$FBLEED_ARG"} || fg_rc=$?
  if [ "$fg_rc" = 1 ]; then
    echo "frame gate: text leaves the 5% safe area in $name — see above (exit 7)" >&2
    DIAG_ERR='frame gate: text leaves the 5% safe area'
    exit 7
  elif [ "$fg_rc" != 0 ]; then
    echo "frame gate: could not measure $name (exit $fg_rc) — run: motion-pipeline --setup-render" >&2
    DIAG_ERR='frame gate: could not measure the page (render toolchain)'
    exit 3
  fi
  DIAG_GATES="$DIAG_GATES; frame gate: OK ($name)"
  GATE_SCENES+=("$scene")
done

# 0.9.6 pass 2: capture the gated scenes in the original order (render_info start moved here)
SCENE_I=0
for scene in "${GATE_SCENES[@]}"; do
  name="$(basename "$scene" .html)"
  work="$OUT/work_$name"
  site="$work/site"
  [ $STAGE = 1 ] || "$PY" "$TOOLS/render_info.py" start --dir "$OUT" --rev "$VARIANT" --colour blue --parts "$name$SUFFIX" --arm pinned --hf "$HFV" --intermediate "$INTERMEDIATE" --content "$PROJECT" >/dev/null
  # P4: never pass --resolution — compositions are authored at the project's real resolution
  # (hyperframes renders 1080x1350 natively when omitted, E5)
  sf="${SCENE_FRAMES[$SCENE_I]:-0}"; SCENE_I=$((SCENE_I + 1))
  # 0.13 A11: a bounded retry of the capture for the spawn ETIMEDOUT class (node/chrome spawn
  # races failed whole runs); the capture is restart-safe — $work/frames is cleared first
  capture_ok=0
  for attempt in 1 2 3; do
    rm -rf "$work/frames"
    # in the background so the frame count can be polled for the ETA; cancel signals the whole
    # process group (tui/jobs.py), so this child stops with the script
    (cd "$site" && NODE_OPTIONS="--max-old-space-size=4096" hyperframes render . --fps "$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["fps"])' "$PROJECT/project.json")" --quality "$HF_QUALITY" --format png-sequence "${RANGE_FLAGS[@]}" --output "$work/frames" > "$work/render.log" 2>&1 < /dev/null) &
    hfpid=$!
    # 0.8.14: hyperframes writes the PNGs only at the END (a file count said 0/N for the whole
    # capture); read its own '@hf-progress {"code":"capture","done":N,...}' lines instead, and
    # print a progress line only when the value CHANGES (no 0/60, 0/60, ... runs)
    last=-1
    while kill -0 "$hfpid" 2>/dev/null; do
      # stderr kept (check-code SILENT-STDERR): a no-match is the normal case (rc 1, no stderr,
      # guarded by || for set -e+pipefail); a genuinely unreadable render.log now shows its reason
      d=$(grep -o '"code":"capture","done":[0-9]*' "$work/render.log" | tail -1 | sed 's/.*://') || d=''
      d=${d:-0}
      [ "$d" -gt "$sf" ] && d=$sf
      if [ "$d" != "$last" ]; then
        echo "progress: frame $((DONE_FRAMES + d))/$TOTAL_FRAMES scene $SCENE_I/${#SCENES[@]}"
        last=$d
      fi
      sleep 0.5
    done
    if wait "$hfpid"; then
      capture_ok=1
      break
    fi
    if [ "$attempt" = 3 ]; then
      echo "render FAILED $name (see $work/render.log)" >&2
      # 0.13 A10: hyperframes prints only counts unless verbose — show the lint detail
      if grep -q '^Lint:' "$work/render.log" 2>/dev/null; then
        grep '^Lint:' "$work/render.log" | tail -3 >&2
        if command -v hyperframes >/dev/null 2>&1; then
          (cd "$site" && hyperframes lint --verbose 2>&1 | sed -n '1,60p') >&2 || true
        fi
      fi
      exit 1
    fi
    echo "capture failed $name (attempt $attempt/3) - retrying (spawn ETIMEDOUT class)" >&2
  done
  DONE_FRAMES=$((DONE_FRAMES + sf))
  [ "$last" = "$sf" ] || echo "progress: frame $DONE_FRAMES/$TOTAL_FRAMES scene $SCENE_I/${#SCENES[@]}"
  [ -f "$work/frames/frame_000001.png" ] || { echo "$name: unexpected png naming (no frame_000001.png)" >&2; exit 1; }
  # Task 11 font gate: a role face that did not load is logged by the page as MP_FONT_MISSING
  if grep -q 'MP_FONT_MISSING' "$work/render.log" 2>/dev/null; then
    missing="$(grep -o 'MP_FONT_MISSING .*' "$work/render.log" | head -1)"
    DIAG_ERR="font gate: $missing"
    echo "font gate: $missing — the embedded face did not load (see $work/render.log)" >&2
    exit 5
  fi
  n=$(find "$work/frames" -name '*.png' | wc -l | tr -d ' ')
  ffmpeg -v error -y -f image2 -framerate "$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["fps"])' "$PROJECT/project.json")" -start_number 1 -i "$work/frames/frame_%06d.png" -c:v ffv1 -level 3 -pix_fmt bgr0 -g 1 "$work/raw.mkv" || exit 1
  got=$(ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 "$work/raw.mkv")
  [ "$got" = "$n" ] || { echo "$name: packed $got != $n pngs" >&2; exit 1; }
  # 0.10.0 Task 5: a single-frame render IS the test frame — copy the captured PNG out
  if [ -n "${MP_TEST_FRAME_OUT:-}" ]; then
    mkdir -p "$(dirname "$MP_TEST_FRAME_OUT")"
    cp "$work/frames/frame_000001.png" "$MP_TEST_FRAME_OUT"
  fi
  rm -rf "$work/frames"
  # master: the single RGB->YUV conversion is here and only here (honour --frames S-E)
  trimvf=""
  case "$FRAMES" in
    all) ;;
    # 0.10.0 Task 5b: a range render is already captured limited (--start/--end above) —
    # no trim filter, or the frame count would be wrong
    *) [ ${#RANGE_FLAGS[@]} -eq 0 ] && { s="${FRAMES%-*}"; e="${FRAMES#*-}"; trimvf="trim=start_frame=$s:end_frame=$((e + 1)),setpts=PTS-STARTPTS,"; } ;;
  esac
  # Task 15: the video-only encode is TEMPORARY ($work) — it is muxed into the .mov and deleted
  # 0.8.14 qpmax (default 18): on easy content the 49M ABR undershot (1.3 MB/s) and flattened steep chroma
  # gradients inside 8x8 blocks (gate 2.37 vs 1.0 lossless); the cap keeps the lossless value
  encode_master "$work/raw.mkv" "$work/video.mp4" "$trimvf" || exit 1
  # Task 15: mux VO+SFX into the scene master .mov (video stream copied bit-exact, E9)
  "$PY" - "$PROJECT" "$work/video.mp4" "$OUT/$name$SUFFIX.mov" "$ROOT" "$SUFFIX" "$RANGE_OFF_START" "$RANGE_OFF_END" <<'PY' || { echo "audio mux failed for $name" >&2; exit 1; }
import json, os, sys
proj_dir, video, out_mov, root, suffix = sys.argv[1:6]
off_s = float(sys.argv[6]) if len(sys.argv) > 6 and sys.argv[6] else 0.0
off_e = float(sys.argv[7]) if len(sys.argv) > 7 and sys.argv[7] else None
sys.path.insert(0, root)
from motion_pipeline import audio_mux, project as pm
p = pm.load(proj_dir)
timing = json.load(open(os.path.join(proj_dir, 'timing.json')))
model = json.load(open(os.path.join(proj_dir, 'transcript_model.json')))
scenes = json.load(open(os.path.join(proj_dir, 'src', 'scenes.json')))
base = os.path.basename(out_mov)[:-4]
if suffix and base.endswith(suffix):
    base = base[:-len(suffix)]
scene = next(s for s in scenes if s['file'] == base + '.html')
vo = p.get('vo')
if vo and not os.path.isabs(vo):
    vo = os.path.join(proj_dir, vo)
# 0.11.4: a text-only render has no graphics, so it gets none of their SFX either
cues = [] if os.environ.get("TEXT_ONLY") else audio_mux.sfx_cues(proj_dir, timing, model)
# 0.10.0 Task 5b: a range render muxes only the range's audio span, not the whole scene
mux_start = scene['start'] + off_s
mux_end = scene['end'] if off_e is None else scene['start'] + off_e
audio_mux.mux_scene(video, out_mov, mux_start, mux_end, vo, cues)
PY
  # chroma gate (Task 13) after each MASTER (.mov): no chroma staircase on the top strip; exit 6
  # on failure, master kept in $OUT, render_info.json NOT marked VERIFIED
  if [ "${MP_SKIP_CHROMA_GATE:-0}" = "1" ]; then
    echo "chroma gate skipped: MP_SKIP_CHROMA_GATE=1 (loud)"
  else
    read -r W H < <("$PY" -c 'import json,sys;print(*json.load(open(sys.argv[1]))["resolution"])' "$PROJECT/project.json")
    strip="$(( W / 20 )),$(( W * 19 / 20 )),$(( H / 50 )),$(( H * 3 / 50 ))"  # 0.05W..0.95W x 0.02H..0.06H
    overlap=$("$PY" - "$PROJECT" "$W" "$H" <<'PY'
import json, sys
root = sys.argv[1]
sys.path.insert(0, root)
from motion_pipeline import project as pm
p = json.load(open(root + '/project.json'))
w, h = p['resolution']
s = (int(w * 0.05), int(w * 0.95), int(h * 0.02), int(h * 0.06))
srect = (s[0], s[2], s[1] - s[0], s[3] - s[2])
def inter(a, b):
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])
hits = [z['section'] for z in pm.active_zones(p) if inter(srect, z['rect'])]
print(' '.join(hits))
PY
)
    # 0.8.15: the AI graphics actually placed in THIS scene's page (generate.py writes data-ai-id
    # on each) — they draw anywhere (the user's bg-motion.js: full-frame particles + rings), so
    # the composited strip is no longer the app's background and cannot be judged as one
    ai_ids=$( { grep -o 'data-ai-id="[^"]*"' "$scene" 2>/dev/null || true; } | sed 's/^data-ai-id="//; s/"$//' | sort -u | tr '\n' ' ' | sed 's/ $//')
    if [ -n "$overlap" ]; then
      # a keep-out zone over the strip is the user's own content: nothing to judge there
      echo "chroma gate skipped: strip overlaps zone (${overlap}${ai_ids:+; AI graphic: $ai_ids})"
      DIAG_GATES="$DIAG_GATES; chroma $name: skipped (strip overlap)"
    elif [ -n "$ai_ids" ]; then
      # 0.8.19 (user: "Add background-only check"): the AI graphics draw over the strip, so judge
      # the app's OWN background — the same page without them, ONE frame, the master's encode.
      # A 1-frame encode reads slightly LOWER than frame 0 of a full encode (no lookahead): measured
      # 2026-12-05 on projects/test's real background, 1.39 vs 1.43 (qpmax 16 and 18). So this check
      # holds the proxy to 1.9 instead of 2.0 (2.5x the measured gap): it may fail a background a
      # hair under the master limit, never pass one over it.
      if ! bg_fps=$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["fps"])' "$PROJECT/project.json"); then
        echo "chroma gate: cannot read the fps for the background-only check of $name (exit 3)" >&2
        DIAG_ERR="chroma gate: background-only fps unreadable for $name"
        exit 3
      fi
      if ! "$PY" "$TOOLS/bg_only_site.py" --site "$site" --out "$work/bgsite" --fps "$bg_fps"; then
        echo "chroma gate: could not stage the background-only page for $name (exit 3)" >&2
        DIAG_ERR="chroma gate: background-only staging failed for $name"
        exit 3
      fi
      if ! (cd "$work/bgsite" && NODE_OPTIONS="--max-old-space-size=4096" hyperframes render . --fps "$bg_fps" --quality high --format png-sequence "${RANGE_FLAGS[@]}" --output "$work/bgframes" > "$work/bg-render.log" 2>&1 < /dev/null) \
         || [ ! -f "$work/bgframes/frame_000001.png" ]; then
        echo "chroma gate: background-only render FAILED for $name (see $work/bg-render.log, exit 3)" >&2
        DIAG_ERR="chroma gate: background-only render failed for $name"
        exit 3
      fi
      if ! encode_master "$work/bgframes/frame_000001.png" "$work/bg.mp4"; then
        echo "chroma gate: background-only encode FAILED for $name (exit 3)" >&2
        DIAG_ERR="chroma gate: background-only encode failed for $name"
        exit 3
      fi
      if "$PY" "$TOOLS/check_chroma_steps.py" --video "$work/bg.mp4" --frame 0 --strip "$strip" --max-step 1.9; then
        echo "chroma gate: $name OK (background-only; AI graphic: $ai_ids)"
        DIAG_GATES="$DIAG_GATES; chroma $name: OK (background-only)"
      else
        echo "chroma gate FAILED for $name (background-only, strip $strip; AI graphic: $ai_ids) — master kept in $OUT, render_info not VERIFIED (exit 6)" >&2
        DIAG_ERR="chroma gate FAILED for $name (background-only)"
        exit 6
      fi
    elif ! "$PY" "$TOOLS/check_chroma_steps.py" --video "$OUT/$name$SUFFIX.mov" --frame 0 --strip "$strip" --max-step 2.0; then
      echo "chroma gate FAILED for $name (strip $strip) — master kept in $OUT, render_info not VERIFIED (exit 6)" >&2
      DIAG_ERR="chroma gate FAILED for $name"
      exit 6
    else
      DIAG_GATES="$DIAG_GATES; chroma $name: OK"
    fi
  fi
  rm -rf "$work"  # no video-only copy is ever kept (user 2026-11-16)
  # 0.10.0 Task 5: a single-frame test render leaves NO master behind — only the PNG
  if [ -n "${MP_TEST_FRAME_OUT:-}" ]; then
    rm -f "$OUT/$name$SUFFIX.mov"
  fi
  echo "[render_scene] $name ok: $got fr -> $OUT/$name$SUFFIX.mov"
done
# old .mp4 masters are refused (masters are .mov now)
# 0.8.14: scene_*.mp4 only — *.mp4 also matched this render's own <variant>_preview.mp4, so every
# second render into the same folder rendered everything and then failed here
if [ $DRY = 0 ] && [ $STAGE = 0 ] && ls "$OUT"/scene_*.mp4 >/dev/null 2>&1; then
  echo "old .mp4 masters present in $OUT — masters are .mov now; move them away and re-render (exit 3)" >&2
  exit 3
fi
# Task 15 outputs after all scenes: timeline.json, preview, optional joined master, info fields
[ $DRY = 1 ] && { echo "[render_scene] dry run complete"; exit 0; }
[ $STAGE = 1 ] && { echo "[render_scene] staged sites only"; exit 0; }
"$PY" - "$PROJECT" "$VARIANT" "$OUT" "$ROOT" "$SUFFIX" <<'PY'
import json, os, sys
proj_dir, variant, out, root, suffix = sys.argv[1:6]
sys.path.insert(0, root)
from motion_pipeline import audio_mux, project as pm
p = pm.load(proj_dir)
fps = p['fps']
scenes = json.load(open(os.path.join(proj_dir, 'src', 'scenes.json')))
movs = [os.path.join(out, s['file'][:-5] + suffix + '.mov') for s in scenes]
audio_mux.write_timeline(os.path.join(out, 'timeline.json'), scenes, fps, suffix)
# 0.10.0 Task 5: a single-frame test render has no master and nothing to preview — skip it
# (its .mov is already removed above; previewing would raise on the missing file)
if not os.environ.get('MP_TEST_FRAME_OUT'):
    audio_mux.preview(movs, os.path.join(out, f'{variant}{suffix}_preview.mp4'))
timing = json.load(open(os.path.join(proj_dir, 'timing.json')))
model = json.load(open(os.path.join(proj_dir, 'transcript_model.json')))
vo = p.get('vo')
if vo and not os.path.isabs(vo):
    vo = os.path.join(proj_dir, vo)
# 0.11.4: a text-only render has no graphics, so it gets none of their SFX either
cues = [] if os.environ.get("TEXT_ONLY") else audio_mux.sfx_cues(proj_dir, timing, model)
full = os.environ.get('FULL_MASTER') or ('1' if p.get('full_master') else '0')
if full == '1':
    ok, frames = audio_mux.join([dict(s, file=m) for s, m in zip(scenes, movs)],
                                os.path.join(out, f'{variant}{suffix}_full.mov'), vo, cues)
    want = sum(round((s['end'] - s['start']) * fps) for s in scenes)
    if not ok or frames != want:
        print(f'[render_scene] joined master SKIPPED: concat frames {frames} != {want} (re-encode is forbidden, D2)')
    else:
        print(f'[render_scene] joined master: {frames} fr')
# record container/audio/scene spans in render_info.json for remux checks
ip = os.path.join(out, 'render_info.json')
if os.path.isfile(ip):
    info = json.load(open(ip))
    info['container'] = 'mov'
    info['audio'] = 'vo+sfx'
    info['scenes'] = [{'file': s['file'], 'start': s['start'], 'end': s['end']} for s in scenes]
    # 0.10.0 Task 5b: record the mux span actually used (the range, not the whole scene)
    frames = os.environ.get('RENDER_FRAMES', 'all')
    if frames != 'all':
        fs, fe = (int(x) for x in frames.split('-'))
        for sc in info['scenes']:
            sc['mux'] = [round(sc['start'] + fs / fps, 6), round(sc['start'] + (fe + 1) / fps, 6)]
    with open(ip, 'w') as f:
        json.dump(info, f, indent=2)
PY
[ $DRY = 1 ] && { echo "[render_scene] dry run complete"; exit 0; }
"$PY" "$TOOLS/render_info.py" finish --dir "$OUT" --verify VERIFIED >/dev/null
echo "[render_scene] DONE $OUT"
diag "OK"   # 0.8.6: write $OUT/diagnostic.txt on success too
# 0.8.5 release UX: list the render's artifacts so the user can find master/preview/XML
echo "[render_scene] artifacts in $OUT:"
for f in "$OUT"/*.mov; do [ -e "$f" ] && echo "  master: $(basename "$f")"; done
for f in "$OUT"/*_preview.mp4 "$OUT"/*_sequence.xml "$OUT"/timeline.json; do [ -e "$f" ] && echo "  $(basename "$f")"; done
