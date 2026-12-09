"""0.10.0 Task 5 (row E): the CI-colours test frame is frame 120 of the default variant,
captured through the NORMAL render path but only frame 120 (hyperframes --start/--end,
seconds) — no 0..120 render plus extract."""
import os
import subprocess
import sys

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
