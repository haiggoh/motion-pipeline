USAGE = """render_cli — the ONE render entry the menu (background test + full render) and users call.

usage: python -m motion_pipeline.render_cli --project DIR --mode test|full [--variant NAME|all]
                                            [--out DIR] [--dry-run]
       python -m motion_pipeline.render_cli --check            report the render toolchain, exit 0/3
       python -m motion_pipeline.render_cli --setup [--dry-run] install it (user cache, never the package)

Steps for a render: preflight the toolchain -> build the transcript model + timing from the
project's transcript (aligned to the voiceover when one is attached, else estimated) ->
generate the scene pages for each variant -> tools/render_scene.sh (same code path for test
and full). --variant default: test -> 'default', full -> every variant in project.json.

Toolchain (hyperframes + node), resolved in order:
  MP_HYPERFRAMES      path to the hyperframes binary (set but missing -> exit 2, named)
  <package>/node_modules/.bin/hyperframes   (a dev checkout after `npm install`)
  $MP_TOOLCHAIN_DIR or ~/.cache/motion-pipeline/toolchain  (what --setup installs; outside the
                      package, so `brew upgrade` never wipes it)
  MP_CHROME_DIR       chrome-headless-shell root (default ~/.cache/motion-pipeline/chrome);
                      used when present, else hyperframes' own browser resolution.
Exit: 0 ok · 2 bad args / invalid override · 3 missing dependency or project input · else the
renderer's own exit code.
"""
__doc__ = USAGE
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

from .align_whisper import Missing as _ModelMissing
from .util import load_json, read_text

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_PIN = '24.19.0'
CHROME_PIN = '156.0.8078.4'
CHROME_SUBPATH = (f'chrome-headless-shell/mac_arm-{CHROME_PIN}/chrome-headless-shell-mac-arm64/'
                  'chrome-headless-shell')


class Missing(Exception):
    pass


def hf_pin():
    with open(os.path.join(PKG_ROOT, 'tools', 'versions.lock.json')) as f:
        return json.load(f)['hyperframes']


def toolchain_dir():
    d = os.environ.get('MP_TOOLCHAIN_DIR')
    return d or os.path.join(os.path.expanduser('~'), '.cache', 'motion-pipeline', 'toolchain')


def cache_root():
    """The app-wide user cache (~/.cache/motion-pipeline); node/ffmpeg fallback binaries live
    under it. Env MP_CACHE_DIR overrides (set-but-missing fails loudly)."""
    d = os.environ.get('MP_CACHE_DIR')
    if d:
        if not os.path.isdir(d):
            raise ValueError(f'MP_CACHE_DIR is set but is not a directory: {d}')
        return d
    return os.path.join(os.path.expanduser('~'), '.cache', 'motion-pipeline')


def chrome_root():
    return os.environ.get('MP_CHROME_DIR') or os.path.join(os.path.expanduser('~'), '.cache',
                                                           'motion-pipeline', 'chrome')


def chrome_path():
    return os.path.join(chrome_root(), CHROME_SUBPATH)


def _hf_version(base):
    """The version of the hyperframes install under <base>/node_modules, or None."""
    pj = os.path.join(base, 'node_modules', 'hyperframes', 'package.json')
    try:
        with open(pj) as f:
            return json.load(f).get('version')
    except (OSError, json.JSONDecodeError):
        return None


def find_hyperframes():
    env = os.environ.get('MP_HYPERFRAMES')
    if env:
        if not os.access(env, os.X_OK):
            raise ValueError(f'MP_HYPERFRAMES is set but is not an executable: {env}')
        return env
    pin = hf_pin()
    stale = None
    for base in (PKG_ROOT, toolchain_dir()):
        # 0.8.13: a candidate counts only at the pin — a stale cache must reinstall, not render
        p = os.path.join(base, 'node_modules', '.bin', 'hyperframes')
        if os.access(p, os.X_OK):
            found = _hf_version(base)
            if found == pin:
                return p
            if stale is None:
                stale = (found, base)
    if stale:
        raise Missing(f'hyperframes {stale[0]} in {stale[1]} ≠ pin {pin} — reinstalling '
                      f'(motion-pipeline --setup-render)')
    raise Missing('hyperframes — run: motion-pipeline --setup-render  '
                  f'(installs hyperframes@{pin} into {toolchain_dir()})')


def node_bin_dir():
    """fnm pin first; else a PATH node with major >= 22 (Task 14); else Missing naming it."""
    fnm = os.path.join(os.path.expanduser('~'), '.local', 'share', 'fnm', 'node-versions',
                       f'v{NODE_PIN}', 'installation', 'bin')
    if os.access(os.path.join(fnm, 'node'), os.X_OK):
        return fnm
    node = shutil.which('node')
    if node:
        v = None
        try:
            v = subprocess.run([node, '--version'], capture_output=True, text=True,
                               timeout=10, check=False).stdout.strip()
            major = int(v.lstrip('v').split('.')[0])
        except Exception:
            major = 0
        if major >= 22:
            return os.path.dirname(node)
        if v is None:
            # the probe itself failed (timeout/crash) — never an UnboundLocalError here
            # (0.6.3 dogfood: intermittent >10s node startups crashed the render)
            raise Missing(f'node at {node} did not report a version — run: brew install node')
        raise Missing(f'node ≥22 — run: brew install node (found {v} at {node})')
    # 2026-11-22 fallback for non-Homebrew installs: the pinned node tarball in the app cache
    cached = os.path.join(cache_root(), 'node', f'v{NODE_PIN}', 'bin')
    if os.access(os.path.join(cached, 'node'), os.X_OK):
        return cached
    raise Missing('node ≥22 — run: brew install node, or `motion-pipeline --setup-render` '
                  '(installs the pinned node tarball into the app cache)')


NODE_TARBALL_URL = 'https://nodejs.org/dist/v{NODE_PIN}/node-v{NODE_PIN}-darwin-arm64.tar.gz'
# 0.8.14: evermeet.cx dropped the pinned 7.1 arm64 zip (404) — native Apple-Silicon static builds
# from ffmpeg.martin-riedl.de, pinned by build id AND sha256 (an executable download), each zip one
# binary at the top level; verified 2026-12-02: arm64, libx264 High 4:2:2 10-bit, ffv1, pcm_s24le.
# The ship gate (tools/check_hf_latest.py) fails while this pin is behind FFMPEG_LATEST_URL.
FFMPEG_PIN = '9.1'
FFMPEG_BUILD = '1795207104_9.1'
FFMPEG_STATIC_URL = 'https://ffmpeg.martin-riedl.de/download/macos/arm64/{build}/{tool}.zip'
FFMPEG_LATEST_URL = 'https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffmpeg.zip'
FFMPEG_SHA256 = {'ffmpeg': '1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1',
                 'ffprobe': '6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd'}


def ffmpeg_bin():
    """ffmpeg from PATH (brew or otherwise) or the static cache build (non-Homebrew fallback)."""
    found = shutil.which('ffmpeg')
    if found:
        return found
    cached = os.path.join(cache_root(), f'ffmpeg-{FFMPEG_PIN}-macos-arm64', 'ffmpeg')
    if os.access(cached, os.X_OK):
        return cached
    return None


def _ensure_toolchain_bins():
    """Download the pinned node tarball and the static ffmpeg build into the app cache
    (non-Homebrew fallbacks). Returns the dirs to put on PATH, or raises Missing."""
    import tarfile
    root = cache_root()
    node_dir = os.path.join(root, 'node', f'v{NODE_PIN}')
    node_ok = os.access(os.path.join(node_dir, 'bin', 'node'), os.X_OK)
    ff_dir = os.path.join(root, f'ffmpeg-{FFMPEG_PIN}-macos-arm64')
    ff_ok = all(os.access(os.path.join(ff_dir, t), os.X_OK) for t in FFMPEG_SHA256)
    if node_ok and ff_ok:
        return [os.path.join(node_dir, 'bin'), ff_dir]
    os.makedirs(root, exist_ok=True)
    if not node_ok:
        url = NODE_TARBALL_URL.format(NODE_PIN=NODE_PIN)
        r = subprocess.run(['curl', '-fsSL', url, '-o', os.path.join(root, 'node.tgz')],
                           capture_output=True, timeout=600, check=False)
        if r.returncode != 0:
            raise Missing(f'node tarball download failed — run: brew install node ({r.stderr.decode()[-150:]})')
        with tarfile.open(os.path.join(root, 'node.tgz')) as tf:
            tf.extractall(os.path.join(root, 'node'), filter='data')
    import hashlib
    for tool, want in FFMPEG_SHA256.items():   # ffmpeg AND ffprobe (preflight needs both)
        if os.access(os.path.join(ff_dir, tool), os.X_OK):
            continue
        os.makedirs(ff_dir, exist_ok=True)
        z = os.path.join(ff_dir, f'{tool}.zip')
        url = FFMPEG_STATIC_URL.format(build=FFMPEG_BUILD, tool=tool)
        r = subprocess.run(['curl', '-fsSL', url, '-o', z], capture_output=True, timeout=600, check=False)
        if r.returncode != 0:
            raise Missing(f'{tool} static build download failed — run: brew install ffmpeg ({r.stderr.decode()[-150:]})')
        with open(z, 'rb') as f:
            got = hashlib.sha256(f.read()).hexdigest()
        if got != want:
            os.remove(z)
            raise Missing(f'{tool} static build checksum mismatch ({got[:12]}… ≠ pinned {want[:12]}…) — '
                          'refusing it; run: brew install ffmpeg')
        r = subprocess.run(['ditto', '-x', '-k', z, ff_dir], capture_output=True, timeout=300, check=False)
        os.remove(z)
        if r.returncode != 0:
            raise Missing(f'cannot unzip the {tool} static build: {r.stderr.decode()[-150:]}')
        os.chmod(os.path.join(ff_dir, tool), 0o755)   # zips don't carry the exec bit
    return [os.path.join(node_dir, 'bin'), ff_dir]


def preflight():
    """-> (env for the renderer, report lines). Raises Missing / ValueError."""
    ff = ffmpeg_bin()
    if not ff:
        raise Missing('ffmpeg — run: brew install ffmpeg, or `motion-pipeline --setup-render` '
                      '(installs a static build into the app cache)')
    for tool in ('ffprobe',):
        if not shutil.which(tool):
            # ffprobe ships with the same package as ffmpeg; PATH one wins, else cache copy
            cached_ffprobe = os.path.join(os.path.dirname(ff), 'ffprobe')
            if not os.access(cached_ffprobe, os.X_OK):
                raise Missing(f'{tool} — run: brew install ffmpeg, or `motion-pipeline --setup-render`')
    hf = find_hyperframes()
    node = node_bin_dir()
    env = dict(os.environ)
    # the PINNED hyperframes first: node's bin dir can hold a global one (hyperframes'
    # auto-updater runs `npm install -g` there) that would shadow the pin (2026-11-30)
    env['PATH'] = os.pathsep.join([os.path.dirname(hf), node, os.path.dirname(ff),
                                   env.get('PATH', '')])
    env['HYPERFRAMES_NO_UPDATE_CHECK'] = '1'   # no self-update / npm -g during our renders
    chrome = chrome_path()
    if not os.path.isfile(chrome):
        # 0.8.16: the measured frame gate opens every scene in THIS browser — required, like
        # hyperframes/node/ffmpeg (preflight_or_setup installs it), never a silent fallback
        raise Missing(f'chrome-headless-shell {CHROME_PIN} (pinned; the frame gate needs it) '
                      '— run: motion-pipeline --setup-render')
    env['HYPERFRAMES_BROWSER_PATH'] = chrome
    lines = [f'hyperframes: {hf}', f'node: {node}', f'ffmpeg: {ff}', f'chrome: {chrome}']
    return env, lines


def preflight_or_setup():
    """preflight(); when the render toolchain is missing, install it (the --setup-render
    installer) and check again — a first render installs instead of failing (user 2026-11-30:
    brew does not ship hyperframes/node/chrome). A failed install raises Missing, no retry loop."""
    try:
        return preflight()
    except Missing as e:
        print(f'[render_cli] render toolchain missing ({e}) — installing it now '
              '(first render only, a few hundred MB)…', flush=True)
        rc = setup()
        if rc:
            raise Missing(f'render toolchain install failed (exit {rc}) — {e}') from e
        return preflight()


# 0.8.14 master encode quality (project.json 'master_qpmax'): x264 quantiser ceiling. Labels =
# measured bitrate on a 1080p60 scene rounded UP to the next 0/5 (122 / 157 / 200 Mbit/s); 20 and
# above are not offered — 20 measured 1.93 against the 2.0 chroma gate, 0.8.13's uncapped 2.37
MASTER_QUALITY = [(18, 'Balanced · ~125 Mbit/s'), (16, 'High · ~160 Mbit/s'),
                  (14, 'Highest · ~200 Mbit/s')]
MASTER_QUALITY_DEFAULT = 18

PROGRESS_STAGES = ('transcript', 'decode', 'align', 'snap', 'generate')
_PROGRESS_RE = re.compile(r'^progress: (\d+)/(\d+) (\w+)$')


def parse_progress(line):
    """'progress: <done>/<total> <stage>' -> (done, total, stage); None for any other line."""
    m = _PROGRESS_RE.match(line.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3)


_FRAME_RE = re.compile(r'^progress: frame (\d+)/(\d+) scene (\d+)/(\d+)$')


def parse_frame_progress(line):
    """'progress: frame <done>/<total> scene <i>/<n>' (render_scene.sh, cumulative over the
    run's scenes) -> (done, total, i, n); None for any other line."""
    m = _FRAME_RE.match(line.strip())
    return tuple(int(g) for g in m.groups()) if m else None


class RenderEta:
    """Seconds left from the frame rate since the first rendered frame (startup excluded).
    shortcut: counts frame-render time only, not each scene's encode step — slightly
    optimistic on multi-scene renders; upgrade by timing the encode if that matters."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._t0 = None
        self._d0 = 0

    def update(self, done, total):
        now = self._clock()
        if self._t0 is None:
            if done > 0:
                self._t0, self._d0 = now, done
            return None
        rate = (done - self._d0) / (now - self._t0) if now > self._t0 else 0
        return (total - done) / rate if rate > 0 else None


def render_status(done, total, scene, scenes, secs_left):
    if secs_left is None:
        left = 'estimating…'
    elif secs_left < 60:
        left = '<1 min left'
    else:
        left = f'~{round(secs_left / 60)} min left'
    return f'rendering — scene {scene}/{scenes} · frame {done}/{total} · {left}'


class Progress:
    """Emits 'progress: <i>/<total> <stage>' lines (flush=True) for the stages that will run
    this run (total fixed per run: snap only for the whisper engine)."""

    def __init__(self, stages):
        self.stages = list(stages)
        self.i = 0

    def __call__(self, stage):
        self.i += 1
        print(f'progress: {self.i}/{len(self.stages)} {stage}', flush=True)


def prepare_inputs(project_dir, progress=None):
    """Build transcript_model.json + timing.json from the project's transcript (+ voiceover).
    Task 21: when timing.json is fresh (inputs fingerprint matches), re-aligning is skipped.
    Task 17 (B4): emits progress stage lines via the optional progress callback."""
    from . import align, project, transcript
    p = project.load(project_dir)
    tpath = os.path.join(project_dir, p.get('transcript') or 'transcript.txt')
    if not os.path.isfile(tpath):
        raise Missing(f'transcript {tpath} — set it in step 3 (Transcript + voiceover)')
    if progress:
        progress('transcript')
    model = transcript.load(tpath)
    with open(os.path.join(project_dir, 'transcript_model.json'), 'w') as f:
        json.dump(model, f)
    if align.timing_is_fresh(project_dir, p):
        timing = load_json(os.path.join(project_dir, 'timing.json'))
        print('timing.json is current', flush=True)
    else:
        tp = os.path.join(project_dir, 'timing.json')
        old = load_json(tp).get('align_version') if os.path.isfile(tp) else None
        if os.path.isfile(tp) and old != align.ALIGN_VERSION:
            # 0.8.15: say WHY an existing project re-aligns — the code improved, not its inputs
            print(f'timing.json was made by an older aligner (version {old or 1} < '
                  f'{align.ALIGN_VERSION}) — re-aligning once to pick up the improvements', flush=True)
        vo = p.get('vo')
        if progress:
            progress('decode')
        if vo:
            vpath = vo if os.path.isabs(vo) else os.path.join(project_dir, vo)
            if not os.path.isfile(vpath):
                raise Missing(f'voiceover {vpath} — fix it in step 3 or clear the field')
            timing = align.align_auto(vpath, model, p, progress=progress)  # whisper when installed
        else:
            if progress:
                progress('align')     # estimated timing: no real decode, but the stage exists
            timing = align.estimate_timings(model, wpm=p.get('wpm', 140))
        timing['inputs'] = align.inputs_fingerprint(project_dir, p)  # Task 21
        timing['align_version'] = align.ALIGN_VERSION                # 0.8.15, for the message above
        align.save_timing(os.path.join(project_dir, 'timing.json'), timing)
    return p


_MODE_WHY = {
    'full': 'full text shows every word',
    'keywords': 'only the picked key words show; takeovers never run',
    'takeover': 'takeovers replace whole lines; key words never show',
}


def _mode_name(p, mode):
    """0.13.2 F3: the user's own answers, never the internal effective mode they did not choose."""
    d = p.get('decisions') or {}
    tm = d.get('text_mode')
    return f"'{tm}' with density '{d.get('density')}'" if isinstance(tm, str) and tm != mode else f"'{mode}'"


def _other_no_picks_msg(dec):
    return (f'text mode "other: {dec.get("other", "")}" has no text picks — every spoken word '
            'will show (pick a preset, or add text.takeover/keywords picks)')


def _text_mode_warnings(project_dir, p, model, picks):
    """part 2 Task 6 + 0.13 Task 5 (D20/D19): prints the CURRENT text_mode's pick warnings on
    stdout (exit code unchanged) and RETURNS the ignored-picks ERRORS for --check-graphics to
    turn into exit 1. A typed {"other": …} with no picks warns (never silently full); 'none'
    never errors nor needs picks (D19). Stale other-kind picks are ignored."""
    from .generate import KEYWORD_MODES, TAKEOVER_MODES, text_mode
    mode = text_mode(p)
    errors = []
    if mode in ('full', 'keywords') and picks['takeover']:
        errors.append(f"text.takeover picks are ignored: text mode is {_mode_name(p, mode)} ({_MODE_WHY[mode]})")
    if mode in ('full', 'takeover') and picks['keywords']:
        errors.append(f"text.keywords picks are ignored: text mode is {_mode_name(p, mode)} ({_MODE_WHY[mode]})")
    dec = p.get('decisions') or {}
    typed = isinstance(dec.get('text_mode'), dict)
    if typed and not picks['keywords'] and not picks['takeover']:
        print(f'check-graphics: warning: {_other_no_picks_msg(dec["text_mode"])}')
    # 0.13 F1: a typed {"other": …} mode never gets the legacy warnings — its effective mode is
    # an internal name the user never chose, and its picks ACT (the no-picks case is the D19 line)
    for kind, modes in (('keywords', KEYWORD_MODES), ('takeover', TAKEOVER_MODES)):
        if not typed and mode in modes and mode != 'none' and not picks[kind]:   # 'none' needs no picks (D19)
            print(f"check-graphics: warning: text_mode {_mode_name(p, mode)} is set but manifest.json has no "
                  f'"{kind}" picks — full text renders')
    if mode not in KEYWORD_MODES or not picks['keywords']:
        return errors
    # pages from the last generate (src/scenes.json), else one page per chapter
    sp = os.path.join(project_dir, 'src', 'scenes.json')
    idx = {w['id']: i for i, w in enumerate(model['words'])}
    pages = []
    for e in (load_json(sp) if os.path.isfile(sp) else model.get('sections', [])):
        if e.get('words'):
            lo, hi = idx.get(e['words'][0], 0), idx.get(e['words'][-1], -1)
            ids = {w['id'] for w in model['words'][lo:hi + 1]}
        else:
            ids = {w['id'] for w in model['words'] if w['section'] == e['name']}
        pages.append((e['name'], ids))
    bare = [name for name, ids in pages if not ids & picks['keywords']]
    if bare:
        print(f'check-graphics: warning: no key word on page(s) {", ".join(bare)} — '
              'their text block stays empty')
    return errors


def _sfx_offset_clash_warnings(project_dir, entries, timing, model):
    """0.13 Task 6 (D30): an offset-only cue whose absolute time is within 50 ms of a DIFFERENT
    word's start lands on that word by luck — name it and suggest "at" (warning, exit code
    unchanged). A word the cue's base already coincides with (its own anchor, offset 0) never
    warns; an "at"-anchored cue never warns."""
    from . import ai_layer
    times = {w['id']: w for w in (timing or {}).get('words') or []}
    texts = {w['id']: w.get('text', '') for w in (model or {}).get('words') or []}
    scenes = None
    sp = os.path.join(project_dir, 'src', 'scenes.json')
    if os.path.isfile(sp):
        scenes = {}
        for s in load_json(sp):
            scenes[s['name']] = s
            for key in ('chapter', 'root'):
                ch = s.get(key)
                if ch is not None and ch not in scenes:
                    scenes[ch] = s
    out = []
    for g in entries:
        anchor = g.get('anchor', {})
        anchor_word = anchor.get('word')
        # 0.13 F3: a section anchor's base lives in src/scenes.json — without it there is no
        # base to judge a clash against (generation has not run yet)
        if anchor_word is None and scenes is None:
            continue
        for i, cue in enumerate(g.get('sfx') or []):
            if not isinstance(cue, dict) or 'at' in cue or 'offset' not in cue:
                continue
            t = ai_layer.cue_absolute_time(cue, anchor, times, scenes, g.get('section'))
            t0 = t - float(cue['offset'])
            for wid, w in sorted(times.items()):
                # F2: exclude the anchor WORD by id (a word starting within 50 ms of the anchor
                # is still a different word); a section anchor excludes the words at its base
                excl = wid == anchor_word or (anchor_word is None and abs(w['start'] - t0) <= 0.05)
                if abs(w['start'] - t) <= 0.05 and not excl:
                    word = texts.get(wid) or wid
                    out.append(f'warning: {g["id"]} cue {i} lands on {wid} "{word}" — '
                               f'anchor it with "at": "{wid}"')
    return out


def check_graphics(project_dir):
    """Task 22: validate the AI manifest (+ SFX + licences) and that every referenced file is used.
    exit 0 ok / 1 problems listed / 3 project error."""
    from . import ai_layer, skills_registry
    from . import project as pm
    try:
        p = pm.load(project_dir)
        timing = load_json(os.path.join(project_dir, 'timing.json')) \
            if os.path.isfile(os.path.join(project_dir, 'timing.json')) else {'words': []}
        model = load_json(os.path.join(project_dir, 'transcript_model.json')) \
            if os.path.isfile(os.path.join(project_dir, 'transcript_model.json')) \
            else {'sections': [], 'words': timing.get('words', [])}
        entries = ai_layer.load_manifest(project_dir, model['words'])
        picks = ai_layer.load_text_picks(project_dir, model['words'])
        skills_registry.load_project_skills(project_dir)   # part 2 Task 8: skills.json validated
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'check-graphics: project error: {e}', file=sys.stderr)
        return 3
    _ignored_picks = _text_mode_warnings(project_dir, p, model, picks)
    for _w in _sfx_offset_clash_warnings(project_dir, entries, timing, model):
        print(f'check-graphics: {_w}')
    # every ai_graphics file must be referenced by a manifest entry
    gdir = os.path.join(project_dir, ai_layer.DIR)
    referenced = {g['file'] for g in entries if g.get('file')}  # shapes: entries reference no file
    problems = list(_ignored_picks)
    # determinism lint (waypoint optional-check-graphics, user-approved 2026-11-19): the
    # renderer seeks frames, so AI scripts must not use rAF/timers/Date/unseeded random or
    # the network. MP.random(seed) is the seeded path and must NOT trip the Math.random rule.
    import re as _re
    det_rules = [
        (_re.compile(r'\brequestAnimationFrame\s*\('), 'requestAnimationFrame'),
        (_re.compile(r'\bsetTimeout\s*\('), 'setTimeout'),
        (_re.compile(r'\bsetInterval\s*\('), 'setInterval'),
        (_re.compile(r'\bnew\s+Date\b|\bDate\.(now|parse)\s*\('), 'Date'),
        (_re.compile(r'\bMath\.random\s*\('), 'unseeded Math.random (use MP.random(seed))'),
        (_re.compile(r'\b(fetch|XMLHttpRequest|WebSocket|sendBeacon)\b|\bimport\s*\('), 'network'),
    ]
    # 0.13 Task 5 (D12): an image loaded by a DECLARED graphic counts as referenced — the
    # manifest's file field is .html/.js only, so images are referenced from the graphic's source.
    _img_re = _re.compile(r'\bimages/[A-Za-z0-9._-]+\b')
    for _rel in sorted(referenced):
        _src = os.path.join(gdir, _rel)
        if _src.endswith(('.html', '.js')) and os.path.isfile(_src):
            with open(_src, encoding='utf-8') as _fh:
                referenced.update(m.group(0) for m in _img_re.finditer(_fh.read()))
    problems.extend(ai_layer.image_licence_problems(project_dir))
    if os.path.isdir(gdir):
        for root, _, files in os.walk(gdir):
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), gdir)
                if rel.startswith('sfx/') or rel in ('manifest.json', 'images/LICENSES.md',
                                                     os.path.basename(skills_registry.SKILLS_FILE)):
                    continue
                if rel not in referenced:
                    problems.append(f'unreferenced file: {rel}')
                if rel.endswith(('.js', '.html')):
                    with open(os.path.join(root, f), encoding='utf-8') as fh:
                        for ln, line in enumerate(fh, 1):
                            for pat, label in det_rules:
                                if pat.search(line):
                                    problems.append(f'{rel}:{ln}: nondeterministic — {label}')
                                    break
    # sfx field/licence checks already run inside load_manifest
    if problems:
        for pr in problems:
            print(f'check-graphics: {pr}', file=sys.stderr)
        return 1
    print(f'check-graphics: OK — {len(entries)} graphic(s) declared, all files referenced')
    return 0


def _stills_resolve(spec, words):
    """0.13 Task 7: the --stills list → (items, error). A word id is its start + 0.25 s (clamped
    to the word's end); anything else is seconds (label '<seconds>.00s'). An unknown word id and
    a time outside the VO both return an error naming the entry (the caller prints it, exit 2)."""
    times = {w['id']: w for w in words or []}
    last_end = max((w['end'] for w in times.values()), default=0.0)
    items = []
    for raw in (spec or '').split(','):
        s = raw.strip()
        if not s:
            continue
        if s in times:
            w = times[s]
            items.append((s, min(w['start'] + 0.25, w['end'])))
        else:
            try:
                t = float(s)
            except ValueError:
                return [], f'--stills: unknown word id {s!r}'
            if not 0 <= t <= last_end:
                return [], f'--stills: {t:.2f}s is outside the VO (0..{last_end:.2f}s)'
            items.append((f'{t:.2f}s', t))
    return items, None


def _still_frame(t, scene, fps):
    """0.13 Task 7: the render_scene.sh --frames index for absolute time t inside scene: the
    SCENE-RELATIVE frame (t - scene.start) * fps, clamped to the scene's last frame."""
    rel = round((t - scene['start']) * fps)
    return max(0, min(rel, round((scene['end'] - scene['start']) * fps) - 1))


def render_test(project_dir, section=None, from_s=None, to_s=None, draft=False, dry_run=False,
                stills=None):
    """Task 22: render one scene span of the AI-test path into <project>/scratch/ai-test/.
    Patches the page's data-duration to E-S and, after the page's own scripts, registers a
    timeline that drives MP.tl from S to E in scene time (the page's clock starts at the scene
    start); no gates,
    no masters touched. Prints the plan (always) and runs render_scene.sh unless --dry-run.
    0.13 Task 7: `stills` (a --stills list) renders ONE still per entry instead of the span
    (_render_test_stills)."""
    from . import generate, project
    project.load(project_dir)  # validates the project, refuses foreign keys
    tp = os.path.join(project_dir, 'timing.json')
    if not os.path.isfile(tp):
        # 0.13.4: generate() loads timing.json unconditionally, so BOTH --render-test and
        # --stills tracebacked with FileNotFoundError here before this guard; the 0.13.3 guard
        # in _render_test_stills sat one frame too deep to fire through the CLI
        print('render-test: needs timing.json — save the timings (step 3) first', file=sys.stderr)
        return 2
    generate.generate(project_dir, 'default')
    scenes = load_json(os.path.join(project_dir, 'src', 'scenes.json'))
    if stills:
        return _render_test_stills(project_dir, stills, scenes, draft=draft, dry_run=dry_run)
    scene = next((s for s in scenes if s['name'] == section), scenes[0] if scenes else None)
    if scene is None:
        print('render-test: no scenes in src/scenes.json', file=sys.stderr)
        return 3
    S = from_s if from_s is not None else scene['start']
    E = to_s if to_s is not None else scene['end']
    if E <= S:
        print(f'render-test: empty span {S}-{E}', file=sys.stderr)
        return 2
    html, inject = _inject_span(read_text(os.path.join(project_dir, 'src', scene['file'])),
                                scene, S, E)
    dur = f'{E - S:.3f}'
    out_dir = os.path.join(project_dir, 'scratch', 'ai-test')
    print(f'render-test: {scene["slug"]} {S:.3f}-{E:.3f} data-duration={dur} -> {out_dir}')
    if dry_run:
        print('render-test: inject ' + inject)  # exact bytes that would be injected
        return 0  # plan only — stage and render nothing
    tmp_proj, out_dir = _stage_span(project_dir, scene, S, E, html)
    out_mov = os.path.join(out_dir, f'{scene["slug"]}_{S:.1f}-{E:.1f}.mov')
    # 0.13 A9: a FAILED rerun must not leave the previous output looking current. render_scene.sh
    # makes --out a DIRECTORY, so move whatever is there aside (one generation)
    stale = out_mov[:-len('.mov')] + '.stale.mov'
    if os.path.lexists(out_mov):
        import shutil as _sh
        if os.path.isdir(stale) and not os.path.islink(stale):
            _sh.rmtree(stale)
        elif os.path.lexists(stale):
            os.remove(stale)
        os.replace(out_mov, stale)
    cmd = ['bash', os.path.join(PKG_ROOT, 'tools', 'render_scene.sh'), '--project', tmp_proj,
           '--variant', 'default', '--mode', 'test', '--out', out_mov,
           # 0.9.3: the span IS the test — without this, test mode keeps only frames 0-59 (1 s at 60 fps)
           '--frames', 'all']
    if draft:
        cmd.append('--draft')  # NOT --banded: that is the chroma gate's known-bad mode (issue #8)
    # helper scripts need this interpreter's deps (numpy/PIL) — same MP_PYTHON contract as
    # render(); AND the toolchain PATH from preflight, or render_scene.sh exits 3 with
    # "hyperframes not on PATH" when run standalone via --render-test (dogfood 2026-11-21)
    try:
        pf_env, _ = preflight_or_setup()
    except Missing:
        pf_env = dict(os.environ)
    rc = _run_render(cmd, {**pf_env, 'MP_PYTHON': sys.executable})
    if rc:
        msg = f'render-test: FAILED (exit {rc}) — no current output'
        if os.path.lexists(stale):
            msg += f'; the previous one is {stale}, do not judge from it'
        print(msg, file=sys.stderr)
    return rc


def _inject_span(html, scene, S, E):
    """Patch the page's data-duration to E-S and inject the span proxy (0.9.3); returns
    (html, inject)."""
    dur = f'{E - S:.3f}'
    html = re.sub(r'data-duration="[\d.]+"', f'data-duration="{dur}"', html, count=1)
    # page time is scene-relative (word T starts at 0 per scene); --from/--to are project time
    s_rel, e_rel = S - scene['start'], E - scene['start']
    # The span drives the page's timeline through a proxy: tl.tweenFromTo(S, E) read its start back
    # from tl.time(S) while the page was still building tl (fonts load first) — clamped to 0, so the
    # render played 0..E squeezed into E-S. The proxy's getter answers S itself; its setter pushes
    # each value into tl at render time. progress(1) parks the wrapper at its end so the renderer's
    # first seek(0) is a real change (GSAP skips a render whose time did not move).
    inject = (f'<script>window.__test_span=[{S:.3f},{E:.3f}];(function(){{'
              f'var tl=window.MP.tl,cur={s_rel:.3f},o={{t:function(v){{if(arguments.length){{cur=v;tl.time(v);}}return cur;}}}};'
              f'var w=gsap.timeline({{paused:true}}).to(o,{{t:{e_rel:.3f},duration:{dur},ease:"none"}});w.progress(1);'
              f'window.__timelines[Object.keys(window.__timelines)[0]]=w;}})();</script>')
    # 0.9.3: LAST in <body> — in <head> it ran before gsap and before the page registered its own
    # timeline, threw, and the render played from the scene's t=0 whatever --from said
    if '</body>' in html:
        html = html.replace('</body>', inject + '</body>', 1)
    return html, inject


def _stage_span(project_dir, scene, S, E, html):
    """Stage a span: copy the project into scratch/ai-test/_proj with the patched page and a
    scenes.json holding the span alone. Returns (tmp_proj, out_dir)."""
    import shutil as _sh
    out_dir = os.path.join(project_dir, 'scratch', 'ai-test')
    os.makedirs(out_dir, exist_ok=True)
    tmp_proj = os.path.join(out_dir, '_proj')
    if os.path.isdir(tmp_proj):
        _sh.rmtree(tmp_proj)
    os.makedirs(os.path.join(tmp_proj, 'src'), exist_ok=True)
    _sh.copy(os.path.join(project_dir, 'project.json'), os.path.join(tmp_proj, 'project.json'))
    _sh.copytree(os.path.join(project_dir, 'src'), os.path.join(tmp_proj, 'src'), dirs_exist_ok=True,
                 ignore_dangling_symlinks=True)
    with open(os.path.join(tmp_proj, 'src', scene['file']), 'w') as _f:
        _f.write(html)
    with open(os.path.join(tmp_proj, 'src', 'scenes.json'), 'w') as _f:
        _f.write(json.dumps([dict(scene, start=S, end=E)]))
    for f in ('transcript_model.json', 'timing.json', 'scheme.json'):
        src = os.path.join(project_dir, f)
        if os.path.isfile(src):
            _sh.copy(src, os.path.join(tmp_proj, f))
    # 0.9.2: the zone gate's font check reads fonts/ (like the bg test); 0.9.6 (issue #8): the
    # audio mux reads the SFX manifest from the STAGED project — without ai_graphics/ it was silent
    for d in ('fonts', 'variants', 'ai_graphics'):
        src = os.path.join(project_dir, d)
        if os.path.isdir(src):
            _sh.copytree(src, os.path.join(tmp_proj, d), ignore_dangling_symlinks=True)   # a font manager's broken link
    # 0.13 A13: keep the inputs recoverable (newest 10, unchanged trees skipped)
    from . import ai_layer
    snap = ai_layer.snapshot_ai_graphics(project_dir)
    root = os.path.join(project_dir, ai_layer.SNAPSHOT_DIR)
    if snap:
        print(f'render-test: ai_graphics snapshot -> {snap}')
    elif os.path.isdir(root) and os.listdir(root):   # generate (run first) may have taken it
        print(f'render-test: ai_graphics unchanged since {os.path.join(root, max(os.listdir(root)))}')
    return tmp_proj, out_dir


def _render_test_stills(project_dir, spec, scenes, draft=False, dry_run=False):
    """0.13 Task 7: --stills — one still per entry (a word id: its start + 0.25 s clamped to the
    word's end; or seconds) rendered with render_scene.sh --frames N-N (the still_frame
    mechanism) into <project>/scratch/ai-test/stills/<label>.png, one 'still: <absolute path>'
    line per frame. An unknown word id or a time outside the VO prints and returns 2."""
    from . import project
    tp = os.path.join(project_dir, 'timing.json')
    if not os.path.isfile(tp):
        print('render-test: --stills needs timing.json — save the timings (step 3) first',
              file=sys.stderr)
        return 2
    items, err = _stills_resolve(spec, load_json(tp).get('words') or [])
    if err:
        print(f'render-test: {err}', file=sys.stderr)
        return 2
    if not items:
        print('render-test: --stills is empty', file=sys.stderr)
        return 2
    fps = project.load(project_dir)['fps']
    try:
        pf_env, _ = preflight_or_setup()
    except Missing:
        pf_env = dict(os.environ)
    rc = 0
    sdir = os.path.join(project_dir, 'scratch', 'ai-test', 'stills')
    if not dry_run and os.path.isdir(sdir):   # A9: a failed rerun leaves no old still behind
        import shutil as _sh
        _sh.rmtree(sdir)
    for label, t in items:
        scene = next((s for s in scenes if s['start'] <= t < s['end']), None)
        if scene is None:   # t is the VO's very end (or scenes are empty) → the last scene
            scene = scenes[-1] if scenes and t >= scenes[-1]['end'] else (scenes[0] if scenes else None)
        if scene is None:
            print('render-test: no scenes in src/scenes.json', file=sys.stderr)
            return 3
        f = _still_frame(t, scene, fps)
        S = scene['start']
        # F5: the span must COVER the captured frame — clipping to the scene's end left the page
        # a frame short when the duration is not a whole number of frames; the +1 ms survives
        # the 3-decimal data-duration rounding in _inject_span
        E = S + (f + 1) / fps + 0.001
        png = os.path.join(sdir, f'{label}.png')
        print(f'render-test: still {label} at {t:.2f}s frame {f} of {scene["slug"]} -> {png}')
        if dry_run:
            continue
        os.makedirs(sdir, exist_ok=True)
        html, _inject = _inject_span(
            read_text(os.path.join(project_dir, 'src', scene['file'])), scene, S, E)
        tmp_proj, out_dir = _stage_span(project_dir, scene, S, E, html)
        cmd = ['bash', os.path.join(PKG_ROOT, 'tools', 'render_scene.sh'), '--project', tmp_proj,
               '--variant', 'default', '--mode', 'test',
               '--out', os.path.join(out_dir, f'{scene["slug"]}_{S:.1f}-{E:.1f}.mov'),
               '--frames', f'{f}-{f}']
        if draft:
            cmd.append('--draft')
        rc = _run_render(cmd, {**pf_env, 'MP_PYTHON': sys.executable, 'MP_TEST_FRAME_OUT': png})
        if rc:
            return rc
        print(f'still: {os.path.abspath(png)}')
    return rc


def remux(project_dir, variant=None, out=None):
    """--mode remux (Task 15): re-mux every scene .mov with the CURRENT VO/SFX, reading the video
    stream from the existing .mov (bit-exact copy). Refuses when spans changed or a .mov is
    missing (exit 3); a video-hash mismatch leaves the original untouched (exit 7)."""
    from . import audio_mux, exports
    from . import project as pm
    p = pm.load(project_dir)
    variant = variant or 'default'
    if out is None:
        out, version = exports.latest(project_dir, variant)
        suf = exports.suffix(version)
    else:
        suf = ''
    scenes = load_json(os.path.join(project_dir, 'src', 'scenes.json'))
    info_path = os.path.join(out, 'render_info.json')
    if os.path.isfile(info_path):
        old = load_json(info_path).get('scenes')
        now = [{'file': s['file'], 'start': s['start'], 'end': s['end']} for s in scenes]
        if old != now:
            print('remux refused: scene spans changed since the render — re-render needed (exit 3)',
                  file=sys.stderr)
            return 3
    vo = p.get('vo')
    if vo and not os.path.isabs(vo):
        vo = os.path.join(project_dir, vo)
    timing = load_json(os.path.join(project_dir, 'timing.json'))
    model = load_json(os.path.join(project_dir, 'transcript_model.json'))
    cues = audio_mux.sfx_cues(project_dir, timing, model)
    for s in scenes:
        mov = os.path.join(out, s['file'][:-5] + suf + '.mov')
        if not os.path.isfile(mov):
            print(f'remux refused: {mov} missing — re-render needed (exit 3)', file=sys.stderr)
            return 3
        tmp = mov + '.tmp'
        if not audio_mux.remux_scene(mov, tmp, s['start'], s['end'], vo, cues):
            os.remove(tmp)
            print(f'remux: video-stream hash mismatch for {mov} — original kept untouched (exit 7)',
                  file=sys.stderr)
            return 7
        os.replace(tmp, mov)
    movs = [os.path.join(out, s['file'][:-5] + suf + '.mov') for s in scenes]
    audio_mux.preview(movs, os.path.join(out, f'{variant}{suf}_preview.mp4'))
    audio_mux.write_timeline(os.path.join(out, 'timeline.json'), scenes, p['fps'], suffix=suf)
    _write_sequence(p, out, variant, suffix=suf)  # remux rewrites the sequence too
    if p.get('full_master'):
        ok, frames = audio_mux.join([dict(s, file=m) for s, m in zip(scenes, movs, strict=True)],
                                    os.path.join(out, f'{variant}{suf}_full.mov'), vo, cues)
        want = sum(round((s['end'] - s['start']) * p['fps']) for s in scenes)
        if not ok or frames != want:
            print(f'[render_cli] joined master SKIPPED: concat frames {frames} != {want} '
                  '(re-encode is forbidden, D2)', file=sys.stderr)
    if os.path.isfile(info_path):   # remux re-muxes from the CURRENT inputs — refresh the fingerprint
        info = load_json(info_path)
        info['fingerprint'] = exports.fingerprint(project_dir)
        tmp = info_path + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(info, f, indent=2)
            f.write('\n')
        os.replace(tmp, info_path)
    return 0


def prepare_test_project(project_dir):
    """Task 8 (spec A4): build the scratch project for a background TEST render at
    <project>/scratch/bg-test/_proj, rebuilt on every call. Copies project.json (with
    vo: null — a voiceover never applies to the sample), scheme.json, variants/, fonts/
    (whatever exists) and writes transcript_model.json + timing.json: the real transcript's
    FIRST section when readable, else the built-in sample; timings are estimated at the
    project's wpm either way (a test render is about the look). The real project's own
    transcript_model.json / timing.json / src/ are never touched."""
    import shutil

    from . import align, project, sample_text, transcript
    p = project.load(project_dir)
    scratch = os.path.join(project_dir, 'scratch', 'bg-test', '_proj')
    if os.path.isdir(scratch):
        shutil.rmtree(scratch)
    os.makedirs(scratch)
    p2 = dict(p)
    p2['vo'] = None
    p2['transcript'] = None   # review finding: nothing in the test path may re-read the real transcript
    with open(os.path.join(scratch, 'project.json'), 'w') as f:
        json.dump(p2, f, indent=2)
        f.write('\n')
    src = os.path.join(project_dir, 'scheme.json')
    if os.path.isfile(src):
        shutil.copy(src, os.path.join(scratch, 'scheme.json'))
    for d in ('variants', 'fonts'):
        src = os.path.join(project_dir, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(scratch, d), ignore_dangling_symlinks=True)   # a font manager's broken link
    # transcript: the real first section when readable, else the built-in sample
    tpath = os.path.join(project_dir, p.get('transcript') or 'transcript.txt')
    model = None
    if os.path.isfile(tpath):
        try:
            model = transcript.load(tpath)
        except (ValueError, OSError, json.JSONDecodeError):
            model = None
    if model and model.get('sections'):
        first = model['sections'][0]['name']
        model = {'sections': [s for s in model['sections'] if s['name'] == first][:1],
                 'words': [w for w in model['words'] if w.get('section') == first],
                 'tag_words': model.get('tag_words') or {}}   # 0.8.15: tag-word anchors resolve
    else:
        zones = [z for z in (p.get('zones') or []) if z.get('aspect', p['aspect']) == p['aspect']]
        model = transcript.parse(sample_text.sample_markup(zones[0].get('section') if zones else None))
    with open(os.path.join(scratch, 'transcript_model.json'), 'w') as f:
        json.dump(model, f)
    timing = align.estimate_timings(model, wpm=p.get('wpm', 140))
    align.save_timing(os.path.join(scratch, 'timing.json'), timing)
    return scratch


def _other_mode_warning(project_dir, p):
    """0.13 Task 5 (D19): the typed-{"other"}-without-picks warning also prints before a render,
    not only in --check-graphics. An unreadable manifest stays silent (check-graphics reports it)."""
    from . import ai_layer
    dec = (p.get('decisions') or {}).get('text_mode')
    if not isinstance(dec, dict):
        return
    path = os.path.join(project_dir, ai_layer.MANIFEST)
    t = None
    if os.path.isfile(path):
        try:
            with open(path) as f:
                t = (json.load(f) or {}).get('text')
        except (OSError, ValueError, AttributeError):
            return
    if isinstance(t, dict) and (t.get('keywords') or t.get('takeover')):
        return
    print(f'check-graphics: warning: {_other_no_picks_msg(dec)}', flush=True)


def _eta_line(done, total, elapsed_s):
    """0.13 A12: a live ETA from the OBSERVED throughput — no assumed rate. None until enough
    is measured, and at completion."""
    if done <= 0 or elapsed_s <= 0 or total <= 0 or done >= total:
        return None
    rate = done / elapsed_s
    left = (total - done) / rate
    return (f'ETA: ~{int(left // 60)}:{int(left % 60):02d} left '
            f'({done}/{total} frames, {rate:.1f} fps)')


def _run_render(cmd, env):
    """0.13 A12: run render_scene.sh, forwarding its lines, and print a live ETA from the
    shell's 'progress: frame <done>/<total> scene <i>/<n>' lines. Returns the exit code."""
    prog = re.compile(r'^progress: frame (\d+)/(\d+) scene')
    t0 = time.time()
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True)
    for line in (p.stdout or []):
        print(line, end='', flush=True)
        m = prog.match(line)
        if m:
            eta = _eta_line(int(m.group(1)), int(m.group(2)), time.time() - t0)
            if eta:
                print(f'[render_cli] {eta}', flush=True)
    return p.wait()


def render(project_dir, mode, variant=None, out=None, dry_run=False, full_master=None,
           on_existing=None, still_frame=None, text_only=False):
    from . import audio_mux, exports, generate, project
    env = dict(os.environ)
    if full_master is not None:
        env['FULL_MASTER'] = '1' if full_master else '0'
    if not dry_run:
        env, lines = preflight_or_setup()
        for line in lines:
            print(f'[render_cli] {line}', flush=True)
    # render_scene.sh's helper scripts (chroma gate, zone gate, audio mux) need THIS
    # interpreter's deps (numpy, PIL) — bare `python3` is the system one and has neither.
    # Set AFTER preflight(): it rebinds env, and a setdefault before that rebind is lost
    # (found 2026-11-19: the menu path still died on ModuleNotFoundError numpy).
    env.setdefault('MP_PYTHON', sys.executable)
    if mode == 'test':
        # Task 8 (A4): a test render runs on the SCRATCH project and needs no transcript;
        # the real project's inputs/model/src stay byte-identical
        p = project.load(project_dir)
        work = prepare_test_project(project_dir)
    else:
        p = prepare_inputs(project_dir)
        work = project_dir
    _other_mode_warning(project_dir, p)   # 0.13 Task 5 (D19): before any render
    variants = p['variants'] if (variant == 'all' or (variant is None and mode == 'full')) \
        else [variant or 'default']
    rc = 0
    for v in variants:
        print(f'[render_cli] generate variant {v}', flush=True)
        # Task 12 test_frames mode: a test render caps every scene at 60 frames (E7).
        # 0.10.0 Task 5: --still-frame N needs frame N to EXIST — no 60-frame cap then;
        # a first scene shorter than N clamps to its LAST frame (named in the output)
        if mode == 'test' and still_frame is not None:
            generate.generate(work, v, max_seconds=(still_frame + 1) / p['fps'])
            sc0 = load_json(os.path.join(work, 'src', 'scenes.json'))[0]
            n = max(1, round((sc0['end'] - sc0['start']) * p['fps']))
            if still_frame >= n:
                still_frame = n - 1
                print(f'[render_cli] first scene has {n} frames — test frame clamped to last frame {still_frame}', flush=True)
        else:
            generate.generate(work, v, max_seconds=(60 / p['fps']) if mode == 'test' else None)
        if out:
            vout = out if len(variants) == 1 else os.path.join(out, v)
            suf = ''                       # explicit --out bypasses versioning
        elif mode == 'test':
            # 0.8.13 Task 2b: test renders go to scratch/test-render/, never into renders/
            vout = os.path.join(project_dir, 'scratch', 'test-render', v)
            suf = ''
        else:
            st = exports.state(project_dir, v)
            vout, suf = st.dir, exports.suffix(st.version)
            if st.has_masters and st.changed:
                choice = on_existing or 'keep-both'
                print(f'[render_cli] export made differently ({", ".join(st.changed)}) -> {choice}',
                      flush=True)
                if choice == 'keep-both':
                    vout, suf = exports.keep_both(project_dir, v)
        cmd = ['bash', os.path.join(PKG_ROOT, 'tools', 'render_scene.sh'), '--project', work,
               '--variant', v, '--mode', mode, '--out', vout, '--suffix', suf]
        if text_only:
            cmd.append('--text-only')   # 2026-12-14: stage without ai_graphics (render_scene.sh)
        if still_frame is not None:
            # 0.10.0 Task 5: the test frame is frame N ONLY — captured via --start/--end
            # (hyperframes 0.10.23), through the normal encoder; the shell copies the PNG out
            cmd += ['--frames', f'{still_frame}-{still_frame}']
            env['MP_TEST_FRAME_OUT'] = os.path.join(vout, '_test_frame.png')
        if dry_run:
            cmd.append('--dry-run')
        print('[render_cli] ' + ' '.join(cmd), flush=True)
        rc = _run_render(cmd, env)
        if rc:
            return rc
        if dry_run:
            continue   # 0.8.4: a dry run writes NO artifacts (render_scene printed the plan only)
        scenes = load_json(os.path.join(work, 'src', 'scenes.json'))
        audio_mux.write_timeline(os.path.join(vout, 'timeline.json'), scenes, p['fps'], suffix=suf)
        _write_sequence(p, vout, v, suffix=suf)  # Task 15c: Premiere-importable FCP 7 XML
        info_path = os.path.join(vout, 'render_info.json')
        if os.path.isfile(info_path):   # 0.8.13: record the inputs this render was made from
            info = load_json(info_path)
            info['fingerprint'] = exports.fingerprint(project_dir)
            tmp = info_path + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(info, f, indent=2)
                f.write('\n')
            os.replace(tmp, info_path)
    return rc


def _write_sequence(p, vout, variant, suffix=''):
    """Write <variant><suffix>_sequence.xml (FCP 7 XML) next to timeline.json (Task 15c)."""
    from . import premiere_xml
    tl_path = os.path.join(vout, 'timeline.json')
    if not os.path.isfile(tl_path):
        return
    scenes = load_json(tl_path)
    for s in scenes:
        s['file'] = os.path.join(vout, s['file'])  # absolute paths (Premiere relinks if moved)
    full = os.path.join(vout, f'{variant}{suffix}_full.mov')
    premiere_xml.write_sequence(os.path.join(vout, f'{variant}{suffix}_sequence.xml'),
                                f"{p['name']} – {variant}", scenes, p['fps'],
                                p['resolution'][0], p['resolution'][1],
                                full_master=full if (p.get('full_master') and os.path.isfile(full))
                                else None)


def setup(dry_run=False):
    tc = toolchain_dir()
    if not dry_run:
        try:
            bins = _ensure_toolchain_bins()   # 2026-11-22: node + ffmpeg fallbacks for non-brew
            print(f'[render_cli] fallback bins in app cache: {bins}', flush=True)
        except Missing as e:
            print(f'[render_cli] fallback binaries unavailable ({e}) — continuing with PATH tools',
                  flush=True)
    cmds = [['npm', 'install', '--prefix', tc, f'hyperframes@{hf_pin()}'],
            ['npx', '--yes', '@puppeteer/browsers', 'install', f'chrome-headless-shell@{CHROME_PIN}',
             '--path', chrome_root()]]
    for c in cmds:
        print('[render_cli] ' + ' '.join(c), flush=True)
        if not dry_run:
            node = node_bin_dir()
            env = dict(os.environ, PATH=os.pathsep.join([node, os.environ.get('PATH', '')]))
            os.makedirs(tc, exist_ok=True)
            rc = subprocess.call(c, env=env)
            if rc:
                return rc
    return 0


def _nonnegative_int(s):
    v = int(s)   # ValueError -> argparse usage error (exit 2), not a deep traceback (M4 review)
    if v < 0:
        raise argparse.ArgumentTypeError(f'--still-frame needs N >= 0, got {s}')
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(prog='motion_pipeline.render_cli', description=USAGE.split('\n')[0],
                                 epilog=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--project')
    ap.add_argument('--mode', choices=('test', 'full', 'remux'))
    ap.add_argument('--variant')
    ap.add_argument('--out')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--still-frame', type=_nonnegative_int, metavar='N',
                    help='with --mode test: render ONLY frame N into scratch/test-render (0.10.0 Task 5 test frame)')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--setup', action='store_true')
    ap.add_argument('--prepare-only', action='store_true',
                   help='transcript model + timing + generate the default variant, no render')
    ap.add_argument('--check-graphics', metavar='DIR',
                   help='validate ai_graphics manifest + SFX + licences; exit 0 ok / 1 problems / 3 project error')
    ap.add_argument('--render-test', metavar='DIR')
    ap.add_argument('--section', help='with --render-test: render only this section')
    ap.add_argument('--from', dest='from_s', type=float, help='with --render-test: span start (s)')
    ap.add_argument('--to', dest='to_s', type=float, help='with --render-test: span end (s)')
    ap.add_argument('--draft', action='store_true', help='with --render-test: draft quality')
    ap.add_argument('--stills', metavar='LIST',
                    help='with --render-test: comma-separated word ids and/or seconds — one still '
                         'each at the word start + 0.25 s (clamped to the word end)')
    ap.add_argument('--full-master', dest='full_master', action='store_true', default=None,
                   help='override the joined-master opt-in for this run')
    ap.add_argument('--no-full-master', dest='full_master', action='store_false')
    ap.add_argument('--text-only', action='store_true',
                    help='render text animations only: stage without ai_graphics (2026-12-14)')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--overwrite', dest='on_existing', action='store_const', const='overwrite',
                   help='a changed export dir is overwritten in place')
    g.add_argument('--keep-both', dest='on_existing', action='store_const', const='keep-both',
                   help='a changed export dir is versioned aside (_vN), the render goes to a fresh '
                        '_v<N+1> dir (default when no flag is given)')
    ap.add_argument('--clean-test-renders', action='store_true',
                    help='list test renders under <project>/scratch/; deletes only with --yes')
    ap.add_argument('--yes', action='store_true', help='with --clean-test-renders: actually delete')
    a = ap.parse_args(argv)
    if a.stills and not a.render_test:
        ap.error('--stills needs --render-test')   # 0.13 F4: never silently ignore the list
    try:
        if a.check:
            _, lines = preflight()
            print('\n'.join(lines))
            return 0
        if a.setup:
            return setup(a.dry_run)
        # part 2: every mode that takes a project upgrades an older one first (never in a
        # plan-only --dry-run, which writes nothing); ProjectTooNew is a ValueError → exit 2
        pd_arg = a.check_graphics or a.render_test or a.project
        if pd_arg and not a.dry_run and os.path.isfile(os.path.join(pd_arg, 'project.json')):
            from . import upgrades
            pd_abs = os.path.abspath(pd_arg)
            r = upgrades.run(pd_abs)
            if r is not None and (r.applied or r.error):
                for line in upgrades.notice_lines(pd_abs, r):
                    print(f'upgrade: {line}', flush=True)
        if a.check_graphics:
            return check_graphics(os.path.abspath(a.check_graphics))
        if a.render_test:
            return render_test(os.path.abspath(a.render_test), a.section, a.from_s, a.to_s, a.draft,
                               a.dry_run, stills=a.stills)
        if a.prepare_only:
            from . import align_whisper, generate
            from . import project as _pm
            pd = os.path.abspath(a.project)
            _p = _pm.load(pd)
            _al = _p.get('aligner', 'auto')
            whisper = bool(_p.get('vo')) and _al in ('whisper', 'whisper-medium', 'auto') and bool(
                align_whisper.find_engine('medium') if _al == 'whisper-medium' else align_whisper.find_engine())
            stages = PROGRESS_STAGES if whisper else [s for s in PROGRESS_STAGES if s != 'snap']
            prog = Progress(stages)
            prepare_inputs(pd, progress=prog)  # transcript model + timing (writes them)
            prog('generate')
            generate.generate(pd, 'default')
            timing = load_json(os.path.join(os.path.abspath(a.project), 'timing.json'))
            model = load_json(os.path.join(os.path.abspath(a.project), 'transcript_model.json'))
            n_ch = len(model["sections"])
            print(f'timings saved — {len(model["words"])} words, {n_ch} chapter'
                  + ('s' if n_ch != 1 else '') + f', engine {timing["method"]}', flush=True)
            return 0
        if a.clean_test_renders:
            if not a.project:
                ap.error('--clean-test-renders needs --project')
            from . import exports
            pd = os.path.abspath(a.project)
            dirs = exports.test_render_dirs(pd)
            if not dirs:
                print('no test renders under scratch/')
                return 0
            for d, s in dirs:
                print(f'  {d}  ({s} bytes)')
            print(f'test renders: {len(dirs)} dir(s), {sum(s for _, s in dirs)} bytes total')
            if not a.yes:
                print('nothing deleted — pass --yes to delete these')
                return 0
            removed = exports.delete_test_renders(pd)
            print(f'deleted {len(removed)} test-render dir(s)')
            return 0
        if not a.project or not a.mode:
            ap.error('--project and --mode are required (or use --check / --check-graphics / --render-test / --prepare-only / --setup / --clean-test-renders)')
        if a.still_frame is not None and a.mode != 'test':
            # M4 review: full-mode still-frame deleted every master yet marked the export VERIFIED
            ap.error('--still-frame needs --mode test')
        if a.mode == 'remux':
            return remux(os.path.abspath(a.project), a.variant, a.out)
        return render(os.path.abspath(a.project), a.mode, a.variant, a.out, a.dry_run,
                      full_master=a.full_master, on_existing=a.on_existing,
                      still_frame=a.still_frame, text_only=a.text_only)
    except (Missing, _ModelMissing) as e:   # 0.9.0: a required speech model is a missing dependency
        print(f'missing dependency: {e}', file=sys.stderr)
        return 3
    except ValueError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
