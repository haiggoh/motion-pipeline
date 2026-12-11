"""0.10.0 Task 5 (row E): the CI-colours test frame is frame 120 of the default variant,
captured through the NORMAL render path but only frame 120 (hyperframes --start/--end,
seconds) — no 0..120 render plus extract."""
import os
import subprocess
import sys

import pytest

from test_render_gates import make_bin, make_project

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_BIN = os.path.join(ROOT, '.venv', 'bin')
PY = sys.executable

FAKE_FFMPEG = '''#!/usr/bin/env bash
echo "$@" >> "$FFMPEG_CALLS"
out="${@: -1}"
case "$out" in *.mkv|*.mp4|*.mov) : > "$out";; esac
exit 0
'''
FAKE_FFPROBE = '#!/usr/bin/env bash\necho 3\nexit 0\n'   # the fake hyperframes always writes 3 PNGs


def _with_scheme(p):
    import json as _json
    with open(os.path.join(p, 'scheme.json'), 'w') as f:
        _json.dump({'name': 't', 'background_dark': '#000000', 'background_light': '#ffffff',
                    'accent': '#ff0000', 'text': '#ffffff',
                    'gradient_stops': ['#000000', '#ffffff']}, f)
    return p


def test_still_frame_flag_maps_to_single_frame_range(tmp_path):
    """render_cli --mode test --still-frame 120 plans --frames 120-120 for the shell."""
    import subprocess as sp
    p = _with_scheme(make_project(tmp_path / 'proj', duration=3.0, fps=60))
    r = sp.run([PY, '-m', 'motion_pipeline.render_cli', '--project', p,
                '--mode', 'test', '--still-frame', '120', '--dry-run'],
               capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-500:]
    assert '--frames 120-120' in r.stdout, r.stdout[-800:]


def test_test_frame_is_frame_120(tmp_path):
    """Shell level: --frames 120-120 at 60 fps -> hyperframes argv carries
    --start 2.0 --end 2.016667 (120/60, 121/60); the single captured PNG lands at
    MP_TEST_FRAME_OUT; no .mov master is left behind."""
    p = _with_scheme(make_project(tmp_path / 'proj', duration=3.0, fps=60))
    b, calls = make_bin(tmp_path)
    ff_log = tmp_path / 'ffmpeg-calls.log'
    for name, body in (('ffmpeg', FAKE_FFMPEG), ('ffprobe', FAKE_FFPROBE)):
        f = os.path.join(b, name)
        open(f, 'w').write(body.replace('$FFMPEG_CALLS', str(ff_log)))
        os.chmod(f, 0o755)
    out_png = tmp_path / '_test_frame.png'
    env = dict(os.environ)
    env['PATH'] = b + ':' + VENV_BIN + ':' + env['PATH']
    env['MP_NODE_MODULES'] = os.path.join(ROOT, 'node_modules')
    env['MP_SKIP_CHROMA_GATE'] = '1'
    env['FFMPEG_CALLS'] = str(ff_log)
    env['MP_TEST_FRAME_OUT'] = str(out_png)
    cmd = ['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
           '--project', p, '--variant', 'default', '--mode', 'full', '--frames', '120-120']
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr[-800:]
    hf = open(calls).read()
    assert f'--start {120/60}' in hf and f'--end {121/60}' in hf, hf   # 120/60, 121/60 as python prints them
    assert out_png.exists(), 'test-frame PNG not written'
    movs = [f for f in os.listdir(os.path.join(p, 'renders', 'default')) if f.endswith('.mov')]
    assert not movs, movs


def test_still_frame_render_never_calls_preview(tmp_path):
    """M2 integration bug: in --still-frame mode the master .mov is already removed, so the
    preview step must be skipped entirely — never call audio_mux.preview, exit 0."""
    p = _with_scheme(make_project(tmp_path / 'proj', duration=3.0, fps=60))
    b, calls = make_bin(tmp_path)
    ff_log = tmp_path / 'ffmpeg-calls.log'
    for name, body in (('ffmpeg', FAKE_FFMPEG), ('ffprobe', FAKE_FFPROBE)):
        f = os.path.join(b, name)
        open(f, 'w').write(body.replace('$FFMPEG_CALLS', str(ff_log)))
        os.chmod(f, 0o755)
    out_png = tmp_path / '_test_frame.png'
    env = dict(os.environ)
    env['PATH'] = b + ':' + VENV_BIN + ':' + env['PATH']
    env['MP_NODE_MODULES'] = os.path.join(ROOT, 'node_modules')
    env['MP_SKIP_CHROMA_GATE'] = '1'
    env['FFMPEG_CALLS'] = str(ff_log)
    env['MP_TEST_FRAME_OUT'] = str(out_png)
    cmd = ['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
           '--project', p, '--variant', 'default', '--mode', 'full', '--frames', '120-120']
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr[-800:]
    assert out_png.exists()
    ff = open(ff_log).read() if ff_log.exists() else ''
    assert '_preview' not in ff, 'preview must be skipped in still-frame mode:\n' + ff[-600:]


def test_still_frame_clamps_to_last_frame_of_short_scene(tmp_path):
    """Review-Focus edge: a first scene shorter than still_frame+1 frames uses its LAST
    frame, named in the output — no hyperframes 'range holds no frame' error."""
    import subprocess as sp
    p = _with_scheme(make_project(tmp_path / 'proj', duration=1.0, fps=60))
    r = sp.run([PY, '-m', 'motion_pipeline.render_cli', '--project', p,
                '--mode', 'test', '--still-frame', '100000', '--dry-run'],
               capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-500:]
    line = [l for l in r.stdout.splitlines() if 'clamped to last frame' in l]
    assert line, r.stdout[-800:]
    n = int(line[0].rsplit(' ', 1)[-1])
    # M4 review: pin the clamped value — the sample's first scene is 250 frames at 60 fps, last = 249
    assert n == 249, f'clamp must be the first scene\'s last frame 249, got {n}'
    assert f'--frames {n}-{n}' in r.stdout, r.stdout[-800:]


@pytest.mark.slow
@pytest.mark.real_render
def test_test_frame_real_render(tmp_path):
    """M2 blocker, real toolchain (coordinator-run, NOT in the executor's gate): the real
    render_cli --mode test --still-frame 120 produces scratch/test-render/default/_test_frame.png
    at 1920x1080 and leaves no scene_*.mov. RED until the max_seconds cap is fixed."""
    from render_env import render_env_or_skip, require_disk_or_skip
    env = render_env_or_skip()
    require_disk_or_skip()
    from projfix import make_project as pf_make_project   # writes the default DARK scheme.json
    p = pf_make_project(tmp_path / 'proj')
    r = subprocess.run([PY, '-m', 'motion_pipeline.render_cli', '--project', p,
                        '--mode', 'test', '--still-frame', '120'],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    png = os.path.join(p, 'scratch', 'test-render', 'default', '_test_frame.png')
    assert r.returncode == 0, r.stderr[-800:]
    assert os.path.isfile(png), 'test-frame PNG missing'
    from PIL import Image
    assert Image.open(png).size == (1920, 1080), Image.open(png).size
    renders = os.path.join(p, 'renders', 'default')
    movs = ([f for f in os.listdir(renders) if f.endswith('.mov')]
            if os.path.isdir(renders) else [])   # still-frame mode may never create the dir
    assert not movs, movs


def test_test_frame_real_render_gray_scheme(tmp_path):
    """mp-chroma-gate-bw, real toolchain: a pure #000000->#ffffff scheme (accent #ff0000) used to
    fail the chroma gate with exit 6 — a grey background has no chroma to staircase."""
    from render_env import render_env_or_skip, require_disk_or_skip
    env = render_env_or_skip()
    require_disk_or_skip()
    from projfix import make_project as pf_make_project
    p = _with_scheme(pf_make_project(tmp_path / 'proj'))
    r = subprocess.run([PY, '-m', 'motion_pipeline.render_cli', '--project', p,
                        '--mode', 'test', '--still-frame', '120'],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 0, r.stderr[-800:]
    assert os.path.isfile(os.path.join(p, 'scratch', 'test-render', 'default', '_test_frame.png'))


def test_still_frame_requires_test_mode(tmp_path):
    """M4 review (Important): --still-frame with --mode full must be refused — otherwise the
    export is VERIFIED with exit 0 but no masters."""
    from motion_pipeline import render_cli
    p = _with_scheme(make_project(tmp_path / 'proj', duration=1.0, fps=60))
    with pytest.raises(SystemExit) as ei:
        render_cli.main(['--project', p, '--mode', 'full', '--still-frame', '120'])
    assert ei.value.code != 0, 'full-mode still-frame must not exit 0'


def test_still_frame_rejects_negative(tmp_path):
    """M4 review: a negative --still-frame must be a usage error, not a traceback deep in the shell."""
    from motion_pipeline import render_cli
    p = _with_scheme(make_project(tmp_path / 'proj', duration=1.0, fps=60))
    with pytest.raises(SystemExit) as ei:
        render_cli.main(['--project', p, '--mode', 'test', '--still-frame', '-1'])
    assert ei.value.code == 2, ei.value.code   # argparse usage error
