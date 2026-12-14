"""Task 13 tests (plan 2026-11-16): zone gate before capture, chroma gate after each master,
disk guard scaling with total scene duration. A fake `hyperframes` on PATH records calls and
writes real PNG frames (clean or banded), so ffmpeg/ffprobe run for real."""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_BIN = os.path.join(ROOT, '.venv', 'bin')

FAKE_HYPERFRAMES = r'''#!/usr/bin/env bash
# fake hyperframes: records render calls, writes 3 PNG frames into --output (banded if __BANDED)
[ "$1" = "--version" ] && { echo "0.8.31"; exit 0; }  # version probes are not renders
echo "$@" >> "$HF_CALLS"
out=""; prev=""
for a in "$@"; do
  if [ "$prev" = "--output" ]; then out="$a"; fi
  prev="$a"
done
mkdir -p "$out"
# HF_FAKE_PROGRESS=1: behave like hyperframes 0.10 — '@hf-progress' capture lines over time
# (each repeated, as the real log repeats a value), PNGs written only at the very END
if [ "${HF_FAKE_PROGRESS:-0}" = "1" ]; then
  for i in 1 2 3; do
    echo "@hf-progress {\"code\":\"capture\",\"done\":$i,\"total\":3,\"pct\":$((25 + i * 15))}"
    echo "@hf-progress {\"code\":\"capture\",\"done\":$i,\"total\":3,\"pct\":$((25 + i * 15))}"
    sleep 1.3
  done
fi
python3 - "$out" <<'PY'
import os, sys
from PIL import Image
out = sys.argv[1]
banded = os.path.exists(os.path.join(os.getcwd(), 'index.html')) and '__BANDED' in open(os.path.join(os.getcwd(), 'index.html')).read()
strip = os.environ.get('HF_FAKE_STRIP')   # a REAL background strip (1920x80) on top of an
if strip:                                 # otherwise flat frame: easy content, as in the real one
    s = Image.open(strip).convert('RGB')
    img = Image.new('RGB', (1920, 1080), (0, 0, 84))
    img.paste(s, (0, 0))
    for i in range(1, 61):                # 60 frames at the project's 60 fps: x264's per-frame
        img.save(os.path.join(out, f'frame_{i:06d}.png'))   # bit budget as in the real render
    sys.exit(0)
for i in range(1, 4):
    img = Image.new('RGB', (1920, 1080))  # the project's real resolution
    px = img.load()
    for y in range(0, 1080, 4):
        for x in range(0, 1920, 4):
            if banded:
                c = (128, 128, 255 if (x // 8) % 2 == 0 else 0)  # full-swing BLUE alternation -> Cb staircase
            else:
                c = (x // 8, y // 8, 128)        # smooth gradient
            for dy in range(4):
                for dx in range(4):
                    if x + dx < 1920 and y + dy < 1080:
                        px[x + dx, y + dy] = c
    img.save(os.path.join(out, f'frame_{i:06d}.png'))
PY
exit 0
'''

FAKE_DF = '#!/usr/bin/env bash\necho "Filesystem 1K-blocks Used Available Capacity Mounted on"\necho "disk 1000000000 1000000 1048576 1% /"\n'  # 1 GB free


def make_project(tmp_path, duration=2.0, zones=None, banded=False, fps=25):
    p = tmp_path / 'proj'
    (p / 'src').mkdir(parents=True)
    proj = {'name': 'g', 'aspect': '16:9', 'resolution': [1920, 1080], 'fps': fps,
            'variants': ['default'], 'zones': zones or [], 'fonts': {'family': 'Montserrat'},
            'transcript': 'transcript.txt', 'vo': None}
    (p / 'project.json').write_text(json.dumps(proj))
    (p / 'transcript_model.json').write_text(json.dumps(
        {'sections': [{'name': 'S', 'char_start': 0}],
         'words': [{'id': 'w0', 'text': 'hello', 'section': 'S', 'emphasized': False}]}))
    (p / 'src' / 'scenes.json').write_text(json.dumps(
        [{'index': 0, 'name': 'S', 'slug': 's', 'start': 0.0, 'end': duration, 'file': 'scene_00_s.html'}]))
    # --banded seds in here; the root div carries data-duration like every generated page (the
    # 0.8.19 background-only check shortens it to one frame)
    (p / 'src' / 'scene_00_s.html').write_text(
        f'<html><head></head><body><div id="root" data-composition-id="s" data-duration="{duration:.3f}">'
        '</div></body></html>')
    # Task 15: the mux step after the gates needs timing.json
    import sys as _sys
    _sys.path.insert(0, ROOT)
    from motion_pipeline import align
    tr = json.loads((p / 'transcript_model.json').read_text())
    align.save_timing(str(p / 'timing.json'), align.estimate_timings(tr, wpm=140))
    return str(p)


def _gate_env(env):
    """0.8.16 frame gate: a FAKE hyperframes on PATH has no puppeteer-core next to it — point the
    gate at the repo's node_modules (the real toolchain dir in production)."""
    env.setdefault('MP_NODE_MODULES', os.path.join(ROOT, 'node_modules'))
    return env


def run_render(p, extra_env=None, bin_dir=None, banded=False, mode='test'):
    env = _gate_env(dict(os.environ))
    env['PATH'] = (bin_dir + ':' if bin_dir else '') + VENV_BIN + ':' + env['PATH']
    env.update(extra_env or {})
    cmd = ['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
           '--project', p, '--variant', 'default', '--mode', mode]
    if banded:
        cmd.append('--banded')  # injects window.__BANDED into the staged page
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def make_bin(tmp_path, with_df=False):
    b = tmp_path / 'bin'
    b.mkdir()
    hf = b / 'hyperframes'
    calls = tmp_path / 'hf-calls.log'
    hf.write_text(FAKE_HYPERFRAMES.replace('$HF_CALLS', str(calls)))
    hf.chmod(hf.stat().st_mode | stat.S_IEXEC)
    open(calls, 'w').close()  # the call log exists even when nothing was rendered
    if with_df:
        df = b / 'df'
        df.write_text(FAKE_DF)
        df.chmod(df.stat().st_mode | stat.S_IEXEC)
    return str(b), str(calls)


def test_clean_render_passes_chroma_gate(tmp_path):
    p = make_project(tmp_path / 'ok')
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, r.stderr[-600:]
    assert 'chroma gate skipped' not in r.stdout
    assert os.path.isfile(os.path.join(p, 'renders', 'default', 'scene_00_s.mov'))
    assert open(calls).read().strip() != '', 'hyperframes was called'


def test_banded_known_bad_fails_chroma_gate_exit6(tmp_path):
    p = make_project(tmp_path / 'bad')
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b, banded=True)
    assert r.returncode == 6, (r.returncode, r.stderr[-400:])
    assert 'chroma gate FAILED' in r.stderr
    # master kept, render_info NOT marked VERIFIED
    assert os.path.isfile(os.path.join(p, 'renders', 'default', 'scene_00_s.mov'))
    info = json.load(open(os.path.join(p, 'renders', 'default', 'render_info.json')))
    assert info.get('verify') != 'VERIFIED'


def test_zone_overlap_fails_before_hyperframes(tmp_path):
    # a zone covering every candidate text position (0.8.16: incl. the bottom-aligned safe
    # candidate, so 880 -> 1000 px) -> check_zone exit 1 -> gate exit 6, no render
    p = make_project(tmp_path / 'z', zones=[{'section': 'S', 'rect': [0, 0, 1920, 1000], 'aspect': '16:9'}])
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 6, (r.returncode, r.stderr[-400:])
    assert 'zone gate' in r.stderr
    assert open(calls).read().strip() == '', 'hyperframes must not be called after a zone-gate failure'


def test_zone_verdict_message_names_the_offenders_not_intersection(tmp_path):
    """0.9.6: the zone-verdict stderr names the real problem (text cannot be placed clear of
    the active keep-out zones — see the OFFENDER lines) and no longer says 'intersects'."""
    p = make_project(tmp_path / 'z2', zones=[{'section': 'S', 'rect': [0, 0, 1920, 1000], 'aspect': '16:9'}])
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 6, (r.returncode, r.stderr[-400:])
    assert 'OFFENDER' in r.stdout and 'does not fit' in r.stdout, r.stdout[-400:]
    assert 'zone gate: text cannot be placed clear of the active keep-out zones — see the OFFENDER lines above (exit 6)' in r.stderr, r.stderr[-400:]
    assert 'intersects' not in r.stderr, r.stderr[-400:]


def _crashing_zone_project(tmp_path):
    """A project check_zone.py cannot even load (invalid text_style -> ValueError)."""
    p = make_project(tmp_path / 'c')
    pj_path = os.path.join(p, 'project.json')
    pj = json.load(open(pj_path))
    pj['text_style'] = 'no-such-style'
    json.dump(pj, open(pj_path, 'w'))
    return p


def test_check_zone_crash_exits_3(tmp_path):
    """0.8.19: an uncaught exception used to exit 1 — the same code as 'offenders found'."""
    p = _crashing_zone_project(tmp_path)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_zone.py'), '--project', p],
                       capture_output=True, text=True)
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'check_zone: crashed: ValueError' in r.stderr


def test_zone_check_crash_is_not_reported_as_a_zone_hit(tmp_path):
    """0.8.19 (seen 2026-12-04: ModuleNotFoundError PIL -> 'intersects a keep-out zone'): a crashed
    check is a setup failure (exit 3), never a layout verdict (exit 6)."""
    p = _crashing_zone_project(tmp_path)
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'zone gate: check_zone.py crashed (rc 3)' in r.stderr
    assert 'keep-out zone' not in r.stderr
    assert open(calls).read().strip() == '', 'hyperframes must not be called after a crashed zone check'


def test_check_zone_crash_of_any_kind_exits_3(tmp_path):
    """QC (GLM 5.3): narrowing the handler to ValueError stayed green — an OSError must exit 3 too."""
    p = make_project(tmp_path / 'od')
    pj = os.path.join(p, 'project.json')
    os.chmod(pj, 0)                                     # exists, unreadable -> PermissionError (an OSError)
    try:
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_zone.py'), '--project', p],
                           capture_output=True, text=True)
    finally:
        os.chmod(pj, 0o644)                             # let pytest clean tmp_path
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'check_zone: crashed: PermissionError' in r.stderr


def test_an_import_time_crash_is_not_a_zone_hit(tmp_path):
    """QC (GLM 5.3): an import that fails BEFORE check_zone's handler exists exits 1 — the
    offenders code. The 2026-12-04 incident shape: ModuleNotFoundError, rc 1, no OFFENDER line.
    render_scene.sh must call that a crash (exit 3), never a keep-out-zone verdict."""
    p = make_project(tmp_path / 'it')
    b, _calls = make_bin(tmp_path)
    fake_py = tmp_path / 'fake-python'
    fake_py.write_text('#!/bin/sh\ncase "$1" in *check_zone.py)\n'
                       '  echo "ModuleNotFoundError: No module named \'PIL\'" >&2; exit 1;;\nesac\n'
                       f'exec {sys.executable} "$@"\n')
    fake_py.chmod(0o755)
    r = run_render(p, bin_dir=b, extra_env={'MP_PYTHON': str(fake_py)})
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'zone gate: check_zone.py crashed (rc 1)' in r.stderr
    assert 'keep-out zone' not in r.stderr


def test_rejected_arguments_are_named_not_called_a_crash(tmp_path):
    """0.8.21 deferred minor M-a: rc 2 from check_zone.py is argparse rejecting its arguments —
    report THAT (still exit 3, never a zone verdict), not 'crashed'."""
    p = make_project(tmp_path / 'ra')
    b, _calls = make_bin(tmp_path)
    fake_py = tmp_path / 'fake-python'
    fake_py.write_text('#!/bin/sh\ncase "$1" in *check_zone.py)\n'
                       '  echo "check_zone.py: error: unrecognized arguments: --bogus" >&2; exit 2;;\nesac\n'
                       f'exec {sys.executable} "$@"\n')
    fake_py.chmod(0o755)
    r = run_render(p, bin_dir=b, extra_env={'MP_PYTHON': str(fake_py)})
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'zone gate: check_zone.py rejected its arguments (rc 2)' in r.stderr, r.stderr[-400:]
    assert 'crashed' not in r.stderr and 'keep-out zone' not in r.stderr


def test_disk_guard_scales_with_duration(tmp_path):
    p = make_project(tmp_path / 'big', duration=600.0)  # 600 s at 25 fps, 1080p -> GBs
    b, calls = make_bin(tmp_path, with_df=True)         # fake df: ~1 GB free
    r = run_render(p, bin_dir=b)
    assert r.returncode == 3, (r.returncode, r.stderr[-400:])
    assert 'disk guard' in r.stderr
    assert open(calls).read().strip() == '', 'no render started'


def test_clean_render_lists_artifacts_at_the_end(tmp_path):
    """0.8.5 release UX: after DONE, the log lists the render's artifacts (masters etc.)."""
    p = make_project(tmp_path / 'art')
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'DONE' in r.stdout and 'artifacts in' in r.stdout, r.stdout[-400:]
    assert 'master: scene_00_s.mov' in r.stdout, r.stdout[-400:]


# ---- 0.8.6: render diagnostic report (waypoint motion-pipeline-0-8-4 remainder) ----

def test_clean_render_writes_diagnostic_report(tmp_path):
    """After a successful render, $OUT/diagnostic.txt lists tool versions, gates, artifacts."""
    p = make_project(tmp_path / 'diag')
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    diag = os.path.join(p, 'renders', 'default', 'diagnostic.txt')
    assert os.path.isfile(diag), 'no diagnostic.txt written'
    text = open(diag).read()
    assert 'status: OK' in text
    for tool in ('hyperframes', 'ffmpeg', 'node', 'python'):
        assert tool in text, f'{tool} version missing from diagnostic.txt'
    assert 'scene_00_s.mov' in text and 'zone gate: OK' in text, text[:400]


def test_diagnostic_ffmpeg_line_is_its_version_not_its_last_line(tmp_path):
    """ffmpeg -version prints its version FIRST and (9.x) 'Exiting with exit code 0' LAST; the
    report took the last line (waypoint motion-pipeline-cosmetic-nit). A wrapper answers -version
    with fixed text and hands every other call to the real ffmpeg, so the render still encodes."""
    import shutil

    import pytest
    real = shutil.which('ffmpeg')
    if not real:
        pytest.skip('ffmpeg not on PATH')
    p = make_project(tmp_path / 'diagv')
    b, _calls = make_bin(tmp_path)
    ff = os.path.join(b, 'ffmpeg')
    with open(ff, 'w') as f:
        f.write('#!/usr/bin/env bash\nif [ "$1" = "-version" ]; then\n'
                '  echo "ffmpeg version 9.9-fake Copyright (c) the FFmpeg developers"\n'
                '  echo "configuration: --enable-fake"\n  echo "Exiting with exit code 0"\n  exit 0\nfi\n'
                f'exec "{real}" "$@"\n')
    os.chmod(ff, 0o755)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    text = open(os.path.join(p, 'renders', 'default', 'diagnostic.txt')).read()
    tools = next(ln for ln in text.splitlines() if ln.startswith('tools: '))
    assert 'ffmpeg ffmpeg version 9.9-fake' in tools, tools
    assert 'Exiting with exit code' not in tools, tools


def test_failed_render_diagnostic_names_the_first_error(tmp_path):
    """A zone-gate failure (exit 6) still writes diagnostic.txt with status FAILED + the gate."""
    p = make_project(tmp_path / 'diagf',
                     zones=[{'section': 'S', 'rect': [0, 0, 1920, 1000], 'aspect': '16:9'}])
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 6, (r.returncode, r.stderr[-300:])
    diag = os.path.join(p, 'renders', 'default', 'diagnostic.txt')
    assert os.path.isfile(diag), 'no diagnostic.txt on failure'
    text = open(diag).read()
    assert 'status: FAILED' in text and 'zone gate' in text, text[:400]


def test_dry_run_writes_no_diagnostic(tmp_path):
    """Dry-run stays plan-only: no diagnostic.txt either."""
    p = make_project(tmp_path / 'diagd')
    out = tmp_path / 'dry-out'
    r = _run(p, ['--dry-run', '--out', str(out)])
    assert r.returncode == 0
    assert not os.path.exists(os.path.join(str(out), 'diagnostic.txt'))


# ---- 0.8.4 hardening (waypoint motion-pipeline-0-8-4, observer items 2, verified at a185497) ----

def _run(p, args, bin_dir=None, cwd=None):
    env = _gate_env(dict(os.environ))
    env['PATH'] = (bin_dir + ':' if bin_dir else '') + VENV_BIN + ':' + env['PATH']
    cmd = ['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
           '--project', p, '--variant', 'default', '--mode', 'test'] + args
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd)


def test_dry_run_writes_nothing(tmp_path):
    """--dry-run prints the plan only: the output dir (and work dirs) must NOT be created."""
    p = make_project(tmp_path / 'dry')
    out = tmp_path / 'fresh-out'          # does not exist yet
    r = _run(p, ['--dry-run', '--out', str(out)])
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'would:' in r.stdout
    assert not out.exists(), 'dry-run created the output dir/work dirs'


def test_relative_out_dir_renders(tmp_path):
    """2026-12-14: the TUI passes its Output field verbatim, so --out can be RELATIVE. The capture
    subshell cd's into $site and only then resolves $work/render.log and hyperframes --output, so
    a relative --out made every render exit 1 with 'render.log: No such file or directory'.
    OUT must be absolutized at parse time (tools/render_scene.sh)."""
    p = make_project(tmp_path / 'rel')
    b, calls = make_bin(tmp_path)
    r = _run(p, ['--out', 'relout'], bin_dir=b, cwd=str(tmp_path))
    assert r.returncode == 0, (r.returncode, r.stderr[-600:])
    assert os.path.isfile(os.path.join(str(tmp_path), 'relout', 'scene_00_s.mov'))
    assert open(calls).read().strip() != '', 'hyperframes was called'


def _project_with_ai_graphics(tmp_path):
    """A project whose src/ already contains AI graphics and whose scene references one."""
    p = make_project(tmp_path / 'gfx')
    gdir = os.path.join(p, 'src', 'ai_graphics')
    os.makedirs(gdir)
    with open(os.path.join(gdir, 'g-x.js'), 'w') as f:
        f.write('window.__AI = true;\n')
    scene = os.path.join(p, 'src', 'scene_00_s.html')
    html = open(scene).read().replace(
        '</body>', '<script src="ai_graphics/g-x.js" data-ai-id="x"></script></body>', 1)
    open(scene, 'w').write(html)
    return p


def _staged_site(r):
    m = re.search(r'site: (\S+)', r.stdout)
    assert m, r.stdout[-400:]
    return m.group(1)


def test_stage_only_with_text_only_strips_ai_graphics(tmp_path):
    """2026-12-14: --text-only must render text-only even when src/ai_graphics/ already exists:
    the STAGED site gets no ai_graphics/ and no ai_graphics script tag (the project is untouched)."""
    p = _project_with_ai_graphics(tmp_path)
    r = _run(p, ['--stage-only', '--text-only', '--out', os.path.join(str(tmp_path), 'o')])
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    site = _staged_site(r)
    assert not os.path.exists(os.path.join(site, 'ai_graphics')), 'ai_graphics/ was staged'
    assert 'ai_graphics/' not in open(os.path.join(site, 'index.html')).read(), \
        'script tag survived in the staged page'
    assert os.path.isdir(os.path.join(p, 'src', 'ai_graphics')), 'the PROJECT was modified'


def test_stage_only_without_flag_keeps_ai_graphics(tmp_path):
    """Discriminant: without --text-only the graphics are staged as before (0.11.2 behavior)."""
    p = _project_with_ai_graphics(tmp_path)
    r = _run(p, ['--stage-only', '--out', os.path.join(str(tmp_path), 'o')])
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    site = _staged_site(r)
    assert os.path.isfile(os.path.join(site, 'ai_graphics', 'g-x.js'))
    assert 'ai_graphics/g-x.js' in open(os.path.join(site, 'index.html')).read()


def test_render_scene_accepts_a_quote_in_the_project_path(tmp_path):
    """0.9.6 Task 7: a project path with a single quote renders (dry-run plan) without a shell
    SyntaxError — every $PROJECT expansion stays quoted, argv or heredoc based (the renderer must
    accept any path the user picked, waypoint motion-pipeline-tools-render)."""
    p = make_project(tmp_path / "it's here")
    r = _run(p, ['--dry-run'])
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'SyntaxError' not in r.stderr, r.stderr[-400:]
    assert 'would:' in r.stdout, r.stdout[:300]


def test_fresh_refuses_when_mov_masters_exist(tmp_path):
    """Masters are .mov since Task 15 — --fresh must guard on *.mov, never delete them."""
    p = make_project(tmp_path / 'fr')
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'scene_00_s.mov').write_bytes(b'fake master')
    r = _run(p, ['--fresh', '--out', str(out)])
    assert r.returncode == 4 and 'masters exist' in r.stderr, (r.returncode, r.stderr[-300:])
    assert (out / 'scene_00_s.mov').exists(), '--fresh deleted a master'


def test_stale_render_info_no_longer_refuses(tmp_path):
    """0.8.13: the resume refusal (exit 4) is deleted — a foreign render_info.json no longer
    blocks the render; the run proceeds and rewrites the info for 'default'."""
    p = make_project(tmp_path / 'res')
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'render_info.json').write_text('{"rev": "other-variant"}')   # incompatible
    b, _calls = make_bin(tmp_path)
    r = _run(p, ['--out', str(out)], bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-300:])
    info = json.loads((out / 'render_info.json').read_text())
    assert info.get('rev') == 'default', info


def test_steep_real_background_survives_the_master_encode(tmp_path):
    """0.8.14: the lossless intermediate of the user's background measures ~1.0 on the chroma
    gate, but the libx264 master encode undershot its bitrate on easy content and flattened the
    chroma inside 8x8 blocks (2.37 > 2.0). The gate never saw it: frame 0 used to be empty.
    A real background strip (fixture) must pass the gate through the REAL encode."""
    p = make_project(tmp_path / 'steep', duration=1.0, fps=60)
    b, _calls = make_bin(tmp_path)
    fixture = os.path.join(ROOT, 'tests', 'fixtures', 'bg_strip_steep_gradient.png')
    r = run_render(p, bin_dir=b, extra_env={'HF_FAKE_STRIP': fixture})
    assert r.returncode == 0, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    assert 'chroma gate skipped' not in r.stdout


def test_gate_refuses_an_empty_frame_instead_of_passing(tmp_path):
    """0.8.14: frame 0 used to be transparent (black), the strip was perfectly flat, and the
    gate reported 'no staircase' for every render — it measured nothing. A perfectly flat strip
    (a painted, dithered background never is) must FAIL, naming why."""
    v = str(tmp_path / 'black.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=black:s=1920x1080:d=0.2',
                    '-pix_fmt', 'yuv422p10le', '-c:v', 'libx264', '-profile:v', 'high422', v], check=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_chroma_steps.py'), '--video', v,
                        '--frame', '0', '--strip', '96,1824,21,64'], capture_output=True, text=True)
    assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
    assert 'nothing to measure' in (r.stdout + r.stderr), r.stdout + r.stderr


def _gray_ramp_strip(path, w=1920, h=80):
    """A painted, dithered #000000 -> #ffffff ramp: R=G=B everywhere, so Cb is exactly neutral."""
    import numpy as np
    from PIL import Image
    x = np.linspace(0, 255, w)[None, :].repeat(h, 0)
    g = np.clip(np.round(x + np.random.default_rng(1).uniform(-0.5, 0.5, (h, w))), 0, 255).astype(np.uint8)
    Image.fromarray(np.dstack([g, g, g])).save(path)
    return str(path)


def test_gate_passes_a_painted_gray_background(tmp_path):
    """mp-chroma-gate-bw (2026-12-09): a #000->#fff scheme failed with exit 6. A grey background
    has no chroma, so Cb is perfectly flat — the same reading as an empty frame. Luma tells them
    apart: painted (Y varies) passes as achromatic, empty (Y flat too) still fails (test above)."""
    from PIL import Image
    png = tmp_path / 'gray.png'
    img = Image.new('RGB', (1920, 1080), (40, 40, 40))
    img.paste(Image.open(_gray_ramp_strip(tmp_path / 'strip.png')), (0, 0))
    img.save(png)
    v = str(tmp_path / 'gray.mov')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(png), '-vf',
                    'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv422p10le',
                    '-pix_fmt', 'yuv422p10le', '-c:v', 'libx264', '-profile:v', 'high422', v], check=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_chroma_steps.py'), '--video', v,
                        '--frame', '0', '--strip', '96,1824,21,64'], capture_output=True, text=True)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    assert 'achromatic' in r.stdout, r.stdout


def test_flat_cb_with_a_cr_staircase_is_not_achromatic(tmp_path):
    """Cross-family review: flat Cb alone is not 'achromatic' — a Cr-only staircase (neutral Cb,
    luma ramp) must not pass through the grey-background branch. Lossless ffv1 keeps the planes exact."""
    import numpy as np
    w, h = 1920, 1080
    yp = np.tile(np.linspace(64, 940, w).astype('<u2'), (h, 1))
    cb = np.full((h, w // 2), 512, '<u2')
    cr = np.tile((512 + 64 * ((np.arange(w // 2) // 40) % 2)).astype('<u2'), (h, 1))
    raw = tmp_path / 'f.yuv'
    raw.write_bytes(yp.tobytes() + cb.tobytes() + cr.tobytes())
    v = str(tmp_path / 'cr.mkv')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'yuv422p10le', '-s', f'{w}x{h}',
                    '-i', str(raw), '-c:v', 'ffv1', '-pix_fmt', 'yuv422p10le', v], check=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_chroma_steps.py'), '--video', v,
                        '--frame', '0', '--strip', '96,1824,21,64'], capture_output=True, text=True)
    assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
    assert 'achromatic' not in r.stdout, r.stdout


def test_gray_scheme_renders_through_the_chroma_gate(tmp_path):
    """Delivery level: the same grey strip through render_scene.sh's real master encode + gate."""
    p = make_project(tmp_path / 'gray', duration=1.0, fps=60)
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b, extra_env={'HF_FAKE_STRIP': _gray_ramp_strip(tmp_path / 'strip.png')})
    assert r.returncode == 0, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    assert 'chroma gate FAILED' not in r.stderr


def test_rerender_into_a_finished_render_dir_succeeds(tmp_path):
    """0.8.14: the legacy-.mp4-master refusal globbed *.mp4, which matches the render's own
    <variant>_preview.mp4 — every second render into the same folder rendered everything and
    then failed with exit 3. Only old scene_*.mp4 masters may be refused."""
    p = make_project(tmp_path / 'again')
    b, _calls = make_bin(tmp_path)
    r1 = run_render(p, bin_dir=b)
    assert r1.returncode == 0, r1.stderr[-400:]
    assert os.path.isfile(os.path.join(p, 'renders', 'default', 'default_preview.mp4'))
    r2 = run_render(p, bin_dir=b)
    assert r2.returncode == 0, (r2.returncode, r2.stderr[-400:])
    open(os.path.join(p, 'renders', 'default', 'scene_00_s.mp4'), 'w').close()   # a real legacy master
    r3 = run_render(p, bin_dir=b)
    assert r3.returncode == 3 and 'old .mp4 masters' in r3.stderr, (r3.returncode, r3.stderr[-300:])



# ---- 0.8.16: measured frame gate in the render (user: guard = plan + MEASURE) ----

def test_frame_gate_blocks_an_overflowing_page_before_hyperframes(tmp_path):
    p = make_project(tmp_path / 'f')
    (Path(p) / 'src' / 'scene_00_s.html').write_text(
        '<html><head></head><body style="margin:0;width:1920px;height:1080px">'
        '<div class="line" style="position:absolute;left:1700px;top:300px;font-size:90px;'
        'white-space:nowrap"><span>overflowing</span></div></body></html>')
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 7, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    assert 'frame: scene_00_s word "overflowing"' in r.stdout
    assert 'frame gate' in r.stderr
    assert open(calls).read().strip() == '', 'hyperframes must not be called after a frame-gate failure'
    text = open(os.path.join(p, 'renders', 'default', 'diagnostic.txt')).read()
    assert 'status: FAILED' in text and 'frame gate' in text, text[:400]


def test_clean_render_records_the_frame_gate(tmp_path):
    p = make_project(tmp_path / 'g')
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, r.stderr[-600:]
    text = open(os.path.join(p, 'renders', 'default', 'diagnostic.txt')).read()
    assert 'frame gate: OK' in text, text[:600]


def test_frame_gate_runs_for_every_scene_before_any_capture(tmp_path):
    """0.9.6: pass 1 frame-gates EVERY scene before pass 2 captures — a gate failure on the
    SECOND scene exits 7 with NO capture for the first (no .mov, hyperframes never called)."""
    p = make_project(tmp_path / 'two')
    scenes = json.load(open(os.path.join(p, 'src', 'scenes.json')))
    scenes.append({'index': 1, 'name': 'S2', 'slug': 's2', 'start': 2.0, 'end': 4.0,
                   'file': 'scene_01_s2.html'})
    open(os.path.join(p, 'src', 'scenes.json'), 'w').write(json.dumps(scenes))
    (Path(p) / 'src' / 'scene_01_s2.html').write_text(
        '<html><head></head><body style="margin:0;width:1920px;height:1080px">'
        '<div class="line" style="position:absolute;left:1700px;top:300px;font-size:90px;'
        'white-space:nowrap"><span>overflowing</span></div></body></html>')
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b, mode='full')   # mode test renders only the FIRST scene
    assert r.returncode == 7, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    assert 'scene_01_s2' in r.stdout and 'frame' in r.stdout
    assert open(calls).read().strip() == '', 'a capture started before the later scene was gated'
    assert not os.path.exists(os.path.join(p, 'renders', 'default', 'scene_00_s.mov')), \
        'scene 1 was captured although scene 2 failed the gate'


def test_gate_ignores_a_background_particle_in_the_strip(tmp_path):
    """0.8.15: the full render failed scene 10 (2.77) on a pink particle (drawn by the project's
    AI layer) crossing the top strip at frame 0 — a 10 px object, not a staircase (the lossless
    intermediate measured the same 2.77). The per-column profile is an interquartile mean, so a
    small object in a few rows is ignored while a staircase through every row is not."""
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (1920, 1080))
    px = img.load()
    for x in range(1920):
        c = (int(60 + 40 * x / 1920), int(50 + 40 * x / 1920), 30)
        for y in range(80):
            px[x, y] = c
    ImageDraw.Draw(img).ellipse((800, 24, 810, 32), fill=(170, 60, 120))   # a particle, 8 rows
    png = tmp_path / 'f.png'
    img.save(png)
    v = str(tmp_path / 'p.mkv')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(png), '-vf',
                    'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv422p10le',
                    '-c:v', 'ffv1', v], check=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'check_chroma_steps.py'), '--video', v,
                        '--frame', '0', '--strip', '96,1824,21,64'], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def _ai_project(tmp_path):
    """0.8.15: the user's AI-owned ambient layer (bg-motion.js: full-frame drifting particles +
    rings) draws over the gate's strip, so the composited master cannot be judged as the app's
    background. 0.8.19 (user: 'Add background-only check'): judge the page WITHOUT it instead."""
    p = make_project(tmp_path / 'ai')
    page = os.path.join(p, 'src', 'scene_00_s.html')
    html = open(page).read().replace('<body>', '<body><div class="ai-graphic ai-below" data-ai-id="bg-ambience"></div>', 1)
    assert 'data-ai-id="bg-ambience"' in html
    open(page, 'w').write(html)
    return p


def test_an_ai_scene_gets_the_background_only_check(tmp_path):
    p = _ai_project(tmp_path)
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'chroma gate: scene_00_s OK (background-only; AI graphic: bg-ambience)' in r.stdout, r.stdout[-400:]
    assert 'chroma gate skipped' not in r.stdout
    renders = [ln for ln in open(calls).read().splitlines() if ln.startswith('render')]
    assert len(renders) == 2 and any('bgframes' in ln for ln in renders), renders   # master + 1-frame bg


def test_a_banded_background_under_an_ai_graphic_fails_the_gate(tmp_path):
    p = _ai_project(tmp_path)
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b, banded=True)
    assert r.returncode == 6, (r.returncode, r.stderr[-400:])
    assert 'chroma gate FAILED for scene_00_s (background-only' in r.stderr


def test_the_background_check_measures_the_background_not_the_master(tmp_path):
    """QC (GLM 5.3): 'check the MASTER instead of bg.mp4' stayed green, because both were banded or
    both clean. Here an AI graphic ITSELF bands the strip (its script sets __BANDED): the master is
    banded by the AI's own drawing, the page without it is clean — only the right file passes."""
    p = make_project(tmp_path / 'ab')
    page = os.path.join(p, 'src', 'scene_00_s.html')
    html = open(page).read().replace(
        '</body>', '<script src="ai_graphics/x.js" data-ai-id="band">window.__BANDED=true</script></body>', 1)
    open(page, 'w').write(html)
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'chroma gate: scene_00_s OK (background-only; AI graphic: band)' in r.stdout, r.stdout[-400:]


def test_a_zone_over_the_strip_still_skips_the_chroma_gate(tmp_path):
    """A keep-out zone over the strip is the USER's content: no background-only render for it."""
    p = make_project(tmp_path / 'zs', zones=[{'section': 'S', 'rect': [0, 0, 1920, 60], 'aspect': '16:9'}])
    b, calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b, banded=True)          # banded would FAIL the gate if measured
    assert r.returncode == 0, (r.returncode, r.stderr[-400:])
    assert 'chroma gate skipped: strip overlaps zone' in r.stdout, r.stdout[-400:]
    assert 'bgframes' not in open(calls).read()
