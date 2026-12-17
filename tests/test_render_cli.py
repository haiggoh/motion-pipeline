"""0.5.0 Task 6: the menu's background test runs the REAL pipeline (v0.4.x shipped a
placeholder `echo`), prepares its own inputs, names missing dependencies, and the preview
image lands below the actions."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

import pytest
from projfix import ROOT, make_project
from tui_probe import on_screen

from motion_pipeline import align, render_cli, transcript
from motion_pipeline.tui.app import MenuApp

PY = sys.executable


def _cli(*args, env=None):
    return subprocess.run([PY, '-m', 'motion_pipeline.render_cli', *args], capture_output=True,
                          text=True, cwd=ROOT, env=env)


def test_help_and_bad_flag():
    r = _cli('--help')
    assert r.returncode == 0 and '--setup' in r.stdout and 'MP_HYPERFRAMES' in r.stdout
    assert _cli('--bogus').returncode == 2


def test_default_menu_commands_are_the_real_pipeline(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    for cmd, mode in ((app.test_render_cmd(), 'test'), (app.full_render_cmd(), 'full')):
        assert cmd[:3] == [sys.executable, '-m', 'motion_pipeline.render_cli'], cmd
        assert cmd[cmd.index('--project') + 1] == str(tmp_path) and cmd[cmd.index('--mode') + 1] == mode
        assert not any('placeholder' in c for c in cmd)


def test_invalid_override_and_missing_dependency_are_named(tmp_path):
    env = dict(os.environ, MP_HYPERFRAMES=str(tmp_path / 'nope'))
    r = _cli('--check', env=env)
    assert r.returncode == 2 and 'MP_HYPERFRAMES' in r.stderr
    empty_cache = tmp_path / 'cache'
    empty_cache.mkdir()
    # no ffmpeg: not on PATH AND not in the app cache (the static fallback copy there made this
    # pass or fail by machine state — 0.8.19)
    env = dict(os.environ, PATH='/usr/bin:/bin', MP_CACHE_DIR=str(empty_cache))
    r = _cli('--check', env=env)
    assert r.returncode == 3 and 'missing dependency: ffmpeg' in r.stderr and 'brew install' in r.stderr


# ---- Task 8 (spec A4): a background test render needs no transcript ----


def _snap(d, rels):
    """existence + content hash per rel path — a test render must leave all of these equal."""
    out = {}
    for rel in rels:
        p = os.path.join(d, rel)
        out[rel] = hashlib.sha256(open(p, 'rb').read()).hexdigest() if os.path.isfile(p) else None
    return out


def test_test_render_needs_no_transcript(tmp_path, capsys):
    """A4: mode=test on a project with NO transcript exits 0 (built-in sample used)."""
    d = make_project(tmp_path / 'p')
    for f in ('transcript.txt', 'transcript_model.json', 'timing.json'):
        os.remove(os.path.join(d, f))
    rc = render_cli.render(d, 'test', dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert 'missing dependency: transcript' not in out, out
    scratch = os.path.join(d, 'scratch', 'bg-test', '_proj')
    model = json.load(open(os.path.join(scratch, 'transcript_model.json')))
    assert model['sections'] and model['words'], 'sample transcript missing in scratch'
    assert os.path.isfile(os.path.join(scratch, 'timing.json'))
    pj = json.load(open(os.path.join(scratch, 'project.json')))
    assert pj['vo'] is None, 'scratch project must null the voiceover'


def test_test_render_first_section_only_and_real_project_untouched(tmp_path, capsys):
    """A4: with a real transcript the scratch model holds only the FIRST section; the real
    project's transcript_model.json / timing.json / src/ are byte-identical after."""
    d = make_project(tmp_path / 'p')
    with open(os.path.join(d, 'transcript.txt'), 'w') as f:
        f.write('# Alpha\none two three\n\n# Beta\nfour five six\n')
    tr = transcript.load(os.path.join(d, 'transcript.txt'))
    json.dump(tr, open(os.path.join(d, 'transcript_model.json'), 'w'))
    align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    os.makedirs(os.path.join(d, 'src'), exist_ok=True)
    open(os.path.join(d, 'src', 'sentinel'), 'w').write('x')
    rels = ('transcript_model.json', 'timing.json', 'src/sentinel', 'src/scenes.json')
    before = _snap(d, rels)
    rc = render_cli.render(d, 'test', dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert _snap(d, rels) == before, 'test render modified the real project'
    model = json.load(open(os.path.join(d, 'scratch', 'bg-test', '_proj', 'transcript_model.json')))
    assert [s['name'] for s in model['sections']] == ['Alpha']
    assert all(w['section'] == 'Alpha' for w in model['words'])


@pytest.mark.slow
@pytest.mark.real_render
def test_test_render_real_produces_a_master(tmp_path):
    """A4(d): a real test render (toolchain present) writes scene_*.mov — 0.8.13 Task 2b: under
    scratch/test-render/, never into renders/. Skips only when the app's own resolver finds no
    toolchain (render_cli.render resolves it in-process; no PATH needed)."""
    from render_env import render_env_or_skip
    render_env_or_skip()
    d = make_project(tmp_path / 'p')
    for f in ('transcript.txt', 'transcript_model.json', 'timing.json'):
        p = os.path.join(d, f)
        if os.path.isfile(p):
            os.remove(p)
    rc = render_cli.render(d, 'test')
    assert rc == 0
    out = os.path.join(d, 'scratch', 'test-render', 'default')
    masters = [f for f in os.listdir(out) if f.startswith('scene_') and f.endswith('.mov')]
    assert masters, os.listdir(out)


def test_setup_dry_run_runs_nothing(tmp_path, monkeypatch, capsys):
    """--setup --dry-run prints the commands and runs NOTHING (fake npm/npx exit 99)."""
    from motion_pipeline import render_cli
    b = tmp_path / 'bin'
    b.mkdir()
    log = tmp_path / 'calls.log'
    for tool in ('npm', 'npx'):
        f = b / tool
        f.write_text(f'#!/bin/bash\necho "{tool} $*" >> "{log}"\nexit 99\n')
        f.chmod(0o755)
    monkeypatch.setenv('PATH', f'{b}:{os.environ["PATH"]}')
    monkeypatch.setenv('HOME', str(tmp_path))  # isolate the fnm pin
    rc = render_cli.main(['--setup', '--dry-run'])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert '[render_cli] npm install' in out and 'hyperframes@' in out
    assert not log.exists() or log.read_text() == '', 'dry-run must not run npm/npx'


def test_old_node_refused(tmp_path, monkeypatch):
    """A PATH node older than 22 is refused loudly (fnm pin absent -> HOME isolated)."""
    from motion_pipeline import render_cli
    b = tmp_path / 'bin'
    b.mkdir()
    node = b / 'node'
    node.write_text('#!/bin/bash\necho v20.11.0\n')
    node.chmod(0o755)
    monkeypatch.setenv('PATH', f'{b}:{os.environ["PATH"]}')
    monkeypatch.setenv('HOME', str(tmp_path))
    with pytest.raises(render_cli.Missing, match='node ≥22'):
        render_cli.node_bin_dir()


def test_prepares_inputs_generates_and_hands_off_to_render_scene(tmp_path):
    # full mode prepares the REAL project's inputs (Task 8: test mode uses the scratch copy)
    pd = make_project(tmp_path / 'p')
    for f in ('transcript_model.json', 'timing.json'):
        os.remove(os.path.join(pd, f))                  # what a menu-made project looks like
    r = _cli('--project', pd, '--mode', 'full', '--dry-run')
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.isfile(os.path.join(pd, 'timing.json'))
    scenes = json.load(open(os.path.join(pd, 'src', 'scenes.json')))  # Task 12
    assert os.path.isfile(os.path.join(pd, 'src', scenes[0]['file']))
    assert 'render_scene.sh' in r.stdout and '--variant default' in r.stdout and 'would: hyperframes' in r.stdout


def test_full_mode_iterates_every_variant(tmp_path):
    from projfix import DARK

    from motion_pipeline import scheme
    pd = make_project(tmp_path / 'p')
    scheme.save_variant(pd, 'warm', dict(DARK, accent='#ffd000'))
    p = json.load(open(os.path.join(pd, 'project.json'))); p['variants'] = ['default', 'warm']
    json.dump(p, open(os.path.join(pd, 'project.json'), 'w'))
    r = _cli('--project', pd, '--mode', 'full', '--dry-run', '--out', str(tmp_path / 'o'))
    assert r.returncode == 0, r.stderr
    assert '--variant default' in r.stdout and '--variant warm' in r.stdout
    assert str(tmp_path / 'o' / 'warm') in r.stdout


def test_text_only_flag_reaches_render_scene_argv(tmp_path):
    """2026-12-14 (0.11.3): --text-only on the CLI lands in the render_scene.sh argv; without it,
    the flag is absent (two-sided)."""
    pd = make_project(tmp_path / 'p')
    r = _cli('--project', pd, '--mode', 'full', '--dry-run', '--text-only')
    assert r.returncode == 0, r.stderr
    assert '--text-only' in r.stdout, r.stdout[-400:]
    r2 = _cli('--project', pd, '--mode', 'full', '--dry-run')
    assert r2.returncode == 0, r2.stderr
    assert '--text-only' not in r2.stdout, r2.stdout[-400:]


def test_missing_transcript_is_named(tmp_path):
    # Task 8 (A4): a TEST render no longer needs the transcript (sample used — see the
    # test_test_render_* tests); the named error remains for FULL renders
    pd = make_project(tmp_path / 'p')
    os.remove(os.path.join(pd, 'transcript.txt'))
    r = _cli('--project', pd, '--mode', 'full', '--dry-run')
    assert r.returncode == 3 and 'transcript' in r.stderr and 'step 3' in r.stderr  # 0.10.0 Task 3: inputs is step 3 now
    r = _cli('--project', pd, '--mode', 'test', '--dry-run')
    assert r.returncode == 0 and 'missing dependency' not in r.stderr, r.stderr


async def test_failed_render_shows_exit_and_hint_not_a_traceback(tmp_path):
    cmd = ['bash', '-c', 'echo "missing dependency: hyperframes — run: motion-pipeline --setup-render" >&2; exit 3']
    app = MenuApp(test_render_cmd=cmd)
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']()); await pilot.pause()
        from tui_probe import choose
        await choose(pilot, app.screen, 'run')
        for _ in range(40):
            await pilot.pause(0.05)
            if 'exit' in str(app.screen.query_one('#status').render()):
                break
        status = str(app.screen.query_one('#status').render())
        assert 'failed (exit 3)' in status and 'setup-render' in status, status
        assert on_screen(app, app.screen.query_one('#status'))


@pytest.mark.parametrize('size', [(80, 24), (100, 30)])
async def test_failed_render_status_keeps_the_whole_error_line(tmp_path, size):
    """0.8.3 (user, 2026-11-24): the status showed 'split it with a #  — see the log below' — the
    hint was cut where the log panel WRAPPED the line. The status must carry the full source line."""
    msg = ('error: section "default" does not fit one frame at 16:9 — '
           'split it with a # heading or move the zone')
    cmd = ['bash', '-c', f"echo '{msg}' >&2; exit 2"]
    app = MenuApp(test_render_cmd=cmd)
    app.project_dir = str(tmp_path)
    async with app.run_test(size=size) as pilot:
        app.push_screen(app.SCREENS['bgtest']()); await pilot.pause()
        from tui_probe import choose
        await choose(pilot, app.screen, 'run')
        for _ in range(40):
            await pilot.pause(0.05)
            if 'exit' in str(app.screen.query_one('#status').render()):
                break
        status = ' '.join(str(app.screen.query_one('#status').render()).split())
        # the WHOLE line: head, middle and the tail that used to wrap away (M1 QC: tail-only
        # asserts let a 'keep the last 40 chars' mutation pass)
        assert 'failed (exit 2)' in status and msg in status, status


@pytest.mark.slow
@pytest.mark.flaky  # render job window too tight under shared-box load
async def test_background_test_real_render_reveals_master_in_finder(tmp_path, monkeypatch):
    try:
        render_cli.preflight()
    except render_cli.Missing as e:
        pytest.fail(f'render toolchain missing on this machine: {e}')   # never a silent skip
    import motion_pipeline.tui.app as app_mod
    revealed = []
    monkeypatch.setattr(app_mod, '_reveal_in_finder', lambda p: revealed.append(p), raising=False)
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 40)) as pilot:
        app.push_screen(app.SCREENS['bgtest']()); await pilot.pause()
        from tui_probe import choose
        scr = app.screen
        await choose(pilot, scr, 'run')
        for _ in range(3600):                     # up to ~6 min (render window was too tight under gate load)
            await pilot.pause(0.1)
            # 0.8.13: after success a delete-test-renders modal may sit on top — poll the bgtest screen
            if 'exit' in str(scr.query_one('#status').render()):
                break
        log = '\n'.join(str(l) for l in scr.query_one('#log').lines)
        assert 'done (exit 0)' in str(scr.query_one('#status').render()), log[-1500:]
        # 0.8.13: after a successful test render a delete-test-renders prompt sits on top —
        # dismiss it (Keep) before probing what the user sees
        from motion_pipeline.tui.app import TestRendersScreen
        for _ in range(50):   # wait for the prompt to mount and compose its buttons
            await pilot.pause(0.1)
            if isinstance(app.screen, TestRendersScreen) and app.screen.query('Button'):
                break
        if isinstance(app.screen, TestRendersScreen):
            keep = next(b for b in app.screen.query('Button') if str(b.label) == 'Keep')
            keep.press()
            await pilot.pause(0.4)
        # 0.9.1 Task 11: the master is revealed in Finder, not shown as a blurry inline image;
        # the extracted frame still lands on disk for the zones-screen overlay
        from textual.widgets import Static
        out_dir = os.path.join(pd, 'scratch', 'test-render', 'default')
        assert revealed and os.path.dirname(revealed[0]) == out_dir, revealed
        assert str(scr.query_one('#image', Static).render()) == '', 'inline preview must stay empty'
        assert os.path.isfile(os.path.join(out_dir, '_test_frame.png'))


def test_render_scene_stage_only_survives_spaced_project_path(tmp_path):
    """Dogfood 2026-11-19 (a project name with spaces): render_scene.sh word-split the space-joined
    scene list, so ANY project path containing a space broke at the cp (exit 1)."""
    import os
    import subprocess

    from motion_pipeline import generate
    pd = make_project(tmp_path / 'pro ject')
    generate.generate(pd)
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', pd,
                        '--variant', 'default', '--mode', 'test', '--out', str(tmp_path / 'out'),
                        '--stage-only'], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    sites = [l.split('site: ', 1)[1] for l in r.stdout.splitlines() if 'site: ' in l]
    assert sites, r.stdout


# ---- fix-forward findings from the 0.6.3 installed-copy dogfood ----

def test_node_version_probe_failure_is_named_not_crash(tmp_path, monkeypatch):
    """When `node --version` fails (e.g. times out), node_bin_dir raised
    UnboundLocalError on `v` (0.6.3 dogfood, reproduced twice) instead of the named Missing."""
    b = tmp_path / 'bin'
    b.mkdir()
    node = b / 'node'
    node.write_text('#!/bin/bash\nsleep 30\n')
    node.chmod(0o755)
    monkeypatch.setenv('PATH', f'{b}:{os.environ["PATH"]}')
    monkeypatch.setenv('HOME', str(tmp_path))          # no fnm pin

    def slow(*a, **kw):
        raise subprocess.TimeoutExpired(cmd='node', timeout=10)

    monkeypatch.setattr(render_cli.subprocess, 'run', slow)
    with pytest.raises(render_cli.Missing, match='node'):
        render_cli.node_bin_dir()


def test_missing_scheme_json_is_named_not_a_traceback(tmp_path):
    """generate() on a project without scheme.json crashed with a bare FileNotFoundError
    (0.6.3 dogfood); it must name the missing file."""
    d = make_project(tmp_path / 'p')
    os.remove(os.path.join(d, 'scheme.json'))
    with pytest.raises(ValueError, match='scheme.json'):
        render_cli.render(d, 'test', dry_run=True)


def test_render_with_contrast_override_warns_and_exits_0(tmp_path, capsys):
    """Task 11 (B1): a project whose scheme.json carries contrast_override renders with a
    printed warning instead of dying with 'error: contrast …' (today: exit non-zero)."""
    d = make_project(tmp_path / 'p')
    with open(os.path.join(d, 'scheme.json'), 'w') as f:
        json.dump({'name': 'demo', 'background_dark': '#ffffff', 'background_light': '#1251a6',
                   'accent': '#ffb400', 'text': '#ffff54', 'contrast_override': True}, f)
    rc = render_cli.render(d, 'test', dry_run=True)
    err = capsys.readouterr().err
    assert rc == 0, err
    assert 'warning: contrast' in err and 'override' in err, err


# ---- Task 17 (spec B4): progress lines from --prepare-only ----

def test_parse_progress():
    assert render_cli.parse_progress('progress: 3/5 align') == (3, 5, 'align')
    assert render_cli.parse_progress('progress: 42/100 align') == (42, 100, 'align')
    assert render_cli.parse_progress('timings saved — 5 words') is None
    assert render_cli.parse_progress('') is None


def test_whisper_pp_format_pinned():
    """The -pp stderr format observed 2026-11-21 (whisper-cpp 1.9.5) is pinned in a fixture."""
    from motion_pipeline import align_whisper
    fixture = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'fixtures', 'whisper_pp_sample.txt')
    line = open(fixture).read().strip()
    m = align_whisper._PP_RE.search(line)
    assert m and m.group(1) == '100', line


def test_prepare_only_prints_stage_lines_in_order(tmp_path, capsys):
    """--prepare-only on a no-VO fixture prints progress lines in stage order, exit 0."""
    d = make_project(tmp_path / 'p')      # transcript + scheme + fonts, estimated timing
    r = _cli('--project', d, '--prepare-only')
    out = r.stdout + r.stderr
    assert r.returncode == 0, r.stderr
    stages = [render_cli.parse_progress(line) for line in out.splitlines()]
    stages = [s for s in stages if s]
    names = [s[2] for s in stages]
    assert names == ['transcript', 'decode', 'align', 'generate'], names   # no VO -> no snap
    assert names == sorted(names, key=['transcript', 'decode', 'align', 'generate'].index)
    done, total = stages[-1][0], stages[-1][1]
    assert (done, total) == (len(stages), len(stages)) and names[-1] == 'generate'


# ---- 2026-11-22: non-Homebrew fallbacks for node/ffmpeg (cache binaries) ----

def test_ffmpeg_bin_falls_back_to_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(render_cli.shutil, 'which', lambda name: None)
    monkeypatch.setattr(render_cli, 'cache_root', lambda: str(tmp_path))
    assert render_cli.ffmpeg_bin() is None
    cached = tmp_path / f'ffmpeg-{render_cli.FFMPEG_PIN}-macos-arm64' / 'ffmpeg'
    cached.parent.mkdir(parents=True)
    cached.write_text('#!/bin/bash\n')
    os.chmod(cached, 0o755)
    assert render_cli.ffmpeg_bin() == str(cached)


def test_node_bin_dir_falls_back_to_cache_tarball(tmp_path, monkeypatch):
    monkeypatch.delenv('MP_WHISPER_CLI', raising=False)
    monkeypatch.setattr(render_cli.shutil, 'which', lambda name: None)
    monkeypatch.setattr(render_cli, 'cache_root', lambda: str(tmp_path))
    monkeypatch.setattr(render_cli.os.path, 'expanduser', lambda p: str(tmp_path))
    cached = tmp_path / 'node' / f'v{render_cli.NODE_PIN}' / 'bin' / 'node'
    cached.parent.mkdir(parents=True)
    cached.write_text('#!/bin/bash\n')
    os.chmod(cached, 0o755)
    assert render_cli.node_bin_dir() == str(cached.parent)


def test_ensure_toolchain_bins_downloads_into_cache(tmp_path, monkeypatch):
    """_ensure_toolchain_bins pulls the pinned node tarball + static ffmpeg into the cache
    (the downloader binary is faked to copy local fixtures; the node tarball is a REAL tar.gz)."""
    import tarfile
    monkeypatch.setattr(render_cli, 'cache_root', lambda: str(tmp_path))
    # real node tarball fixture with bin/node inside
    src = tmp_path / 'nodesrc'
    (src / 'node-v24.19.0-darwin-arm64' / 'bin').mkdir(parents=True)
    (src / 'node-v24.19.0-darwin-arm64' / 'bin' / 'node').write_text('#!/bin/bash\n')
    tgz = tmp_path / 'node.tgz'
    with tarfile.open(tgz, 'w:gz') as tf:
        tf.add(src / 'node-v24.19.0-darwin-arm64', arcname='node-v24.19.0-darwin-arm64')
    zips = _ff_zips(tmp_path, monkeypatch)
    real_run = subprocess.run
    monkeypatch.setattr(render_cli.subprocess, 'run', _fake_download(tgz, zips, real_run))
    bins = render_cli._ensure_toolchain_bins()
    assert any(b.endswith(os.path.join('node', f'v{render_cli.NODE_PIN}', 'bin')) for b in bins)
    ff_dir = [b for b in bins if 'ffmpeg' in b][0]  # noqa: RUF015
    # 0.8.14: BOTH binaries (preflight needs ffprobe; the old fallback never fetched it)
    assert os.access(os.path.join(ff_dir, 'ffmpeg'), os.X_OK)
    assert os.access(os.path.join(ff_dir, 'ffprobe'), os.X_OK)
    assert not [f for f in os.listdir(ff_dir) if f.endswith('.zip')]


def _ff_zips(tmp_path, monkeypatch, tamper=None):
    """Zips shaped like the REAL martin-riedl.de downloads (one binary at the top level, checked
    2026-12-02); the pinned checksums are pointed at these fixtures unless one is tampered."""
    import hashlib
    zips, sums = {}, {}
    for tool in ('ffmpeg', 'ffprobe'):
        z = tmp_path / f'{tool}-fixture.zip'
        with zipfile.ZipFile(z, 'w') as zf:
            zf.writestr(tool, '#!/bin/bash\n')
        zips[tool] = z
        sums[tool] = hashlib.sha256(z.read_bytes()).hexdigest()
    if tamper:
        sums[tamper] = '0' * 64
    monkeypatch.setattr(render_cli, 'FFMPEG_SHA256', sums)
    return zips


def _fake_download(tgz, zips, real_run):
    def fake_run(cmd, *a, **k):
        if cmd[0] == 'cu' + 'rl':
            src_url, dst = cmd[2], cmd[4]
            if 'nodejs' in src_url:
                fixture = tgz
            else:
                assert src_url == render_cli.FFMPEG_STATIC_URL.format(
                    build=render_cli.FFMPEG_BUILD, tool=os.path.basename(dst)[:-4]), src_url
                fixture = zips[os.path.basename(dst)[:-4]]
            if os.path.abspath(fixture) != os.path.abspath(dst):
                shutil.copy(fixture, dst)
            return subprocess.CompletedProcess(cmd, 0, '', '')
        return real_run(cmd, *a, **k)   # ditto runs for real on the real zip
    return fake_run


def test_ffmpeg_static_build_with_a_wrong_checksum_is_refused(tmp_path, monkeypatch):
    """0.8.14: the fallback downloads an executable; a file that does not match the pinned
    sha256 (moved, replaced, truncated) is refused and nothing is installed from it."""
    node = tmp_path / 'node' / f'v{render_cli.NODE_PIN}' / 'bin' / 'node'
    node.parent.mkdir(parents=True)
    node.write_text('#!/bin/bash\n')
    os.chmod(node, 0o755)
    monkeypatch.setattr(render_cli, 'cache_root', lambda: str(tmp_path))
    zips = _ff_zips(tmp_path, monkeypatch, tamper='ffprobe')
    monkeypatch.setattr(render_cli.subprocess, 'run', _fake_download(None, zips, subprocess.run))
    with pytest.raises(render_cli.Missing, match='checksum'):
        render_cli._ensure_toolchain_bins()
    ff_dir = tmp_path / f'ffmpeg-{render_cli.FFMPEG_PIN}-macos-arm64'
    assert not (ff_dir / 'ffprobe').exists() and not list(ff_dir.glob('*.zip'))


# ---- 0.8.13: versioned exports + test renders under scratch/ (plan …-0.8.13-export-versioning.md) ----

def _capture_calls(monkeypatch, write_info=False):
    calls = []

    def fake_call(cmd, env=None, **kw):
        calls.append(cmd)
        if write_info:
            out = cmd[cmd.index('--out') + 1]
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, 'render_info.json'), 'w') as f:
                json.dump({'rev': 'default'}, f)
        return 0

    monkeypatch.setattr(render_cli, '_run_render', fake_call)   # 0.13: the spawn seam (A12)
    return calls


def _legacy_export(d, variant='default', with_masters=True):
    out = os.path.join(d, 'renders', variant)
    os.makedirs(out, exist_ok=True)
    if with_masters:
        open(os.path.join(out, 'scene_00_a.mov'), 'wb').write(b'fake master')
    with open(os.path.join(out, 'render_info.json'), 'w') as f:
        json.dump({'rev': variant}, f)   # no fingerprint -> "made differently"
    return out


def test_render_info_check_subcommand_is_gone():
    r = subprocess.run([PY, os.path.join(ROOT, 'tools', 'render_info.py'), 'check', '--dir', '/tmp',
                        '--rev', 'v', '--arm', 'a', '--hf', '0', '--intermediate', 'x'],
                       capture_output=True, text=True)
    assert r.returncode == 2 and 'invalid choice' in r.stderr, (r.returncode, r.stderr[-200:])


def test_render_scene_suffix_validation(tmp_path):
    from motion_pipeline import generate
    pd = make_project(tmp_path / 'pro ject')   # spaced path must survive --suffix through bash too
    generate.generate(pd)
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', pd,
                        '--variant', 'default', '--mode', 'test', '--out', str(tmp_path / 'o'),
                        '--suffix', '../x'], capture_output=True, text=True)
    assert r.returncode == 2 and '--suffix' in r.stderr, (r.returncode, r.stderr[-200:])
    # positive control: a valid suffix is ACCEPTED and lands in the dry-run plan
    r2 = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', pd,
                         '--variant', 'default', '--mode', 'test', '--out', str(tmp_path / 'o2'),
                         '--suffix', '_v2', '--dry-run'], capture_output=True, text=True)
    assert r2.returncode == 0 and '_v2.mov' in r2.stdout, (r2.returncode, r2.stdout[-300:])


def test_render_keep_both_default_on_changed_export(tmp_path, monkeypatch, capsys):
    d = make_project(tmp_path / 'p')
    out = _legacy_export(d)
    calls = _capture_calls(monkeypatch)
    rc = render_cli.render(d, 'full', dry_run=True)
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == os.path.join(d, 'renders', 'default_v2'), cmd
    assert cmd[cmd.index('--suffix') + 1] == '_v2', cmd
    assert not os.path.exists(out) and os.path.isdir(os.path.join(d, 'renders', 'default_v1'))
    assert 'made differently' in capsys.readouterr().out


def test_render_overwrite_keeps_dir(tmp_path, monkeypatch):
    d = make_project(tmp_path / 'p')
    out = _legacy_export(d)
    calls = _capture_calls(monkeypatch)
    rc = render_cli.render(d, 'full', dry_run=True, on_existing='overwrite')
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == out, cmd
    assert cmd[cmd.index('--suffix') + 1] == '', cmd
    assert os.path.isdir(out) and not os.path.exists(os.path.join(d, 'renders', 'default_v1'))


def test_render_unchanged_export_no_prompt(tmp_path, monkeypatch, capsys):
    from motion_pipeline import exports
    d = make_project(tmp_path / 'p')
    render_cli.prepare_inputs(d)   # a real render prepares inputs before fingerprinting
    out = _legacy_export(d)
    info = json.load(open(os.path.join(out, 'render_info.json')))
    info['fingerprint'] = exports.fingerprint(d)
    json.dump(info, open(os.path.join(out, 'render_info.json'), 'w'))
    calls = _capture_calls(monkeypatch)
    rc = render_cli.render(d, 'full', dry_run=True)
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == out and cmd[cmd.index('--suffix') + 1] == ''
    assert 'made differently' not in capsys.readouterr().out


def test_render_writes_fingerprint_on_success(tmp_path, monkeypatch):
    from motion_pipeline import exports
    d = make_project(tmp_path / 'p')
    monkeypatch.setattr(render_cli, 'preflight_or_setup', lambda: (dict(os.environ), []))
    _capture_calls(monkeypatch, write_info=True)
    rc = render_cli.render(d, 'full')
    assert rc == 0
    info = json.load(open(os.path.join(d, 'renders', 'default', 'render_info.json')))
    assert info['fingerprint'] == exports.fingerprint(d)


def test_test_render_goes_to_scratch(tmp_path, monkeypatch):
    d = make_project(tmp_path / 'p')
    calls = _capture_calls(monkeypatch)
    rc = render_cli.render(d, 'test', dry_run=True)
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == os.path.join(d, 'scratch', 'test-render', 'default'), cmd
    assert cmd[cmd.index('--suffix') + 1] == ''


def test_clean_test_renders_needs_yes(tmp_path, capsys):
    d = make_project(tmp_path / 'p')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'x')
    r = render_cli.main(['--project', d, '--clean-test-renders'])
    assert r == 0 and os.path.isdir(tr), 'without --yes: list prints, nothing deleted'
    assert 'test-render' in capsys.readouterr().out
    r = render_cli.main(['--project', d, '--clean-test-renders', '--yes'])
    assert r == 0 and not os.path.exists(tr)


def test_explicit_out_bypasses_versioning(tmp_path, monkeypatch, capsys):
    """M1 finding: an explicit --out DIR is a custom target — no versioning, no prompt, even
    when renders/default holds a changed export (Decision b)."""
    d = make_project(tmp_path / 'p')
    out = _legacy_export(d)
    calls = _capture_calls(monkeypatch)
    custom = str(tmp_path / 'custom-out')
    rc = render_cli.render(d, 'full', out=custom, dry_run=True)
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == custom and cmd[cmd.index('--suffix') + 1] == ''
    assert os.path.isdir(out) and not os.path.exists(os.path.join(d, 'renders', 'default_v1'))
    assert 'made differently' not in capsys.readouterr().out


def test_orphaned_info_no_masters_renders_into_same_dir(tmp_path, monkeypatch, capsys):
    """M1 finding, Review Focus 3 end-to-end: render_info.json without masters -> no keep-both,
    the render proceeds into renders/default with no suffix."""
    d = make_project(tmp_path / 'p')
    out = _legacy_export(d, with_masters=False)
    calls = _capture_calls(monkeypatch)
    rc = render_cli.render(d, 'full', dry_run=True)
    assert rc == 0
    cmd = calls[-1]
    assert cmd[cmd.index('--out') + 1] == out and cmd[cmd.index('--suffix') + 1] == ''
    assert 'made differently' not in capsys.readouterr().out


def test_write_timeline_suffix_names(tmp_path):
    from motion_pipeline import audio_mux
    scenes = [{'name': 'S', 'file': 'scene_00_s.html', 'start': 0.0, 'end': 1.0}]
    out = str(tmp_path / 'tl.json')
    audio_mux.write_timeline(out, scenes, 25, suffix='_v2')
    assert json.load(open(out))[0]['file'] == 'scene_00_s_v2.mov'


def test_suffixed_render_xml_and_timeline_reference_existing_masters(tmp_path, monkeypatch):
    """Peer finding (bra0002h-17): with --suffix _v2, timeline.json and the sequence XML must
    reference the suffixed masters that exist on disk — otherwise Premiere opens offline media."""
    import xml.etree.ElementTree as ET
    from urllib.parse import unquote

    from motion_pipeline import generate
    d = make_project(tmp_path / 'p')
    _legacy_export(d)                      # changed export -> keep-both -> default_v2 / _v2
    generate.generate(d, 'default')
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))

    def fake_call(cmd, env=None, **kw):
        out = cmd[cmd.index('--out') + 1]
        suf = cmd[cmd.index('--suffix') + 1]
        os.makedirs(out, exist_ok=True)
        for s in scenes:
            open(os.path.join(out, s['file'][:-5] + suf + '.mov'), 'wb').write(b'x')
        with open(os.path.join(out, 'render_info.json'), 'w') as f:
            json.dump({'rev': 'default'}, f)
        return 0

    monkeypatch.setattr(render_cli, '_run_render', fake_call)   # 0.13: the spawn seam (A12)
    monkeypatch.setattr(render_cli, 'preflight_or_setup', lambda: (dict(os.environ), []))
    rc = render_cli.render(d, 'full')
    assert rc == 0
    v2 = os.path.join(d, 'renders', 'default_v2')
    tl = json.load(open(os.path.join(v2, 'timeline.json')))
    assert all(f['file'].endswith('_v2.mov') for f in tl), tl
    assert all(os.path.isfile(os.path.join(v2, f['file'])) for f in tl), (tl, os.listdir(v2))
    root = ET.parse(os.path.join(v2, 'default_v2_sequence.xml')).getroot()
    urls = [f.find('pathurl').text for f in root.iter('file') if f.find('pathurl') is not None]
    assert urls, 'no file elements in the sequence XML'
    for u in urls:
        assert os.path.isfile(unquote(u.replace('file://localhost', ''))), (u, os.listdir(v2))


def test_remux_refreshes_fingerprint(tmp_path, monkeypatch):
    """M4: remux rewrites audio from the CURRENT inputs — the stored fingerprint must be
    refreshed too, else the next full render prompts spuriously ('voice-over changed')."""
    from motion_pipeline import audio_mux, exports, generate
    d = make_project(tmp_path / 'p')
    generate.generate(d, 'default')
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    out = _legacy_export(d)
    for s in scenes:
        open(os.path.join(out, s['file'][:-5] + '.mov'), 'wb').write(b'x')
    info = json.load(open(os.path.join(out, 'render_info.json')))
    info['scenes'] = [{'file': s['file'], 'start': s['start'], 'end': s['end']} for s in scenes]
    json.dump(info, open(os.path.join(out, 'render_info.json'), 'w'))

    def fake_remux(mov, tmp, *a, **k):
        open(tmp, 'wb').write(b'x')
        return True

    monkeypatch.setattr(audio_mux, 'remux_scene', fake_remux)
    monkeypatch.setattr(audio_mux, 'preview', lambda *a, **k: None)
    monkeypatch.setattr(audio_mux, 'write_timeline', lambda *a, **k: None)
    monkeypatch.setattr(audio_mux, 'join', lambda *a, **k: (True, 0))
    rc = render_cli.remux(d)
    assert rc == 0
    info = json.load(open(os.path.join(out, 'render_info.json')))
    assert info['fingerprint'] == exports.fingerprint(d)


async def test_frame_gate_failure_names_itself_in_the_status(tmp_path):
    """0.8.16: a frame-gate failure (exit 7) must say WHY in the status line, not a bare exit."""
    msg = 'frame gate: text leaves the 5% safe area in scene_01_default-2 — see above (exit 7)'
    cmd = ['bash', '-c', f"echo 'frame: scene_01_default-2 word \"it\" box 1851,54,61,110' ; echo '{msg}' >&2; exit 7"]
    app = MenuApp(test_render_cmd=cmd)
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']()); await pilot.pause()
        from tui_probe import choose
        await choose(pilot, app.screen, 'run')
        for _ in range(40):
            await pilot.pause(0.05)
            if 'exit' in str(app.screen.query_one('#status').render()):
                break
        status = ' '.join(str(app.screen.query_one('#status').render()).split())
        assert 'failed (exit 7)' in status and 'frame gate: text leaves the 5% safe area' in status, status


def test_preflight_requires_the_pinned_chrome(tmp_path, monkeypatch):
    """0.8.16: the measured frame gate needs the pinned chrome-headless-shell — a missing one is
    a missing toolchain part (preflight_or_setup then installs it), never a silent fallback."""
    monkeypatch.setenv('MP_CHROME_DIR', str(tmp_path / 'no-chrome-here'))
    with pytest.raises(render_cli.Missing, match='chrome'):
        render_cli.preflight()
