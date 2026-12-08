"""0.8.16 Task 5 (user: guard = plan + MEASURE): tools/check_frame.mjs loads a staged scene in
the pinned chrome-headless-shell, measures every word span at rest (transforms/opacity
neutralised) and fails when one leaves the 5% safe area. Planted pages, real browser."""
import os
import shutil
import subprocess

import pytest

from motion_pipeline import render_cli
from render_env import require_disk_or_skip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, 'tools', 'check_frame.mjs')
MODULES = os.path.join(ROOT, 'node_modules')


def _env_or_fail():
    chrome = render_cli.chrome_path()
    if not os.path.isfile(chrome) or not os.path.isdir(os.path.join(MODULES, 'puppeteer-core')) \
            or not shutil.which('node'):
        pytest.fail(f'frame-gate toolchain missing (chrome {chrome}, {MODULES}/puppeteer-core, node) '
                    '— run motion-pipeline --setup-render / npm ci; never a silent skip')
    return chrome


def _site(tmp_path, spans, css=''):
    """A minimal staged page: absolutely positioned .line divs, one span each."""
    site = tmp_path / 'work_scene_00_t' / 'site'
    site.mkdir(parents=True)
    lines = ''.join(f'<div class="line" style="position:absolute;left:{x}px;top:{y}px;'
                    f'font-size:{fs}px;white-space:nowrap"><span style="display:inline-block;'
                    f'transform:scale(0.2);opacity:0">{text}</span></div>' for x, y, fs, text in spans)
    (site / 'index.html').write_text(
        '<!doctype html><html><head><style>body{margin:0;width:1920px;height:1080px;'
        f'overflow:hidden;font-family:Helvetica}}{css}</style></head><body>{lines}</body></html>')
    return site


def _run(site, *extra, chrome=None):
    return subprocess.run(['node', GATE, '--site', str(site), '--width', '1920', '--height', '1080',
                           '--margin', '0.05', '--chrome', chrome or render_cli.chrome_path(),
                           '--modules', MODULES, *extra],
                          capture_output=True, text=True, timeout=120)


def test_help_and_bad_flag():
    r = subprocess.run(['node', GATE, '--help'], capture_output=True, text=True)
    assert r.returncode == 0 and '--site' in r.stdout and 'exit' in r.stdout, r.stdout
    r = subprocess.run(['node', GATE, '--nope'], capture_output=True, text=True)
    assert r.returncode == 2 and 'usage' in r.stderr.lower(), r.stderr


def test_clean_page_passes(tmp_path):
    _env_or_fail()
    r = _run(_site(tmp_path, [(200, 300, 60, 'inside'), (900, 800, 60, 'also inside')]))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert 'frame gate: OK' in r.stdout


def test_word_past_the_right_margin_fails_naming_it(tmp_path):
    _env_or_fail()
    r = _run(_site(tmp_path, [(200, 300, 60, 'fine'), (1700, 300, 60, 'overflowing')]))
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert 'frame: scene_00_t word "overflowing"' in r.stdout and 'outside safe 96,54,1728,972' in r.stdout
    assert '"fine"' not in r.stdout


def test_word_below_the_bottom_margin_fails(tmp_path):
    _env_or_fail()
    r = _run(_site(tmp_path, [(200, 1040, 60, 'low')]))
    assert r.returncode == 1 and 'word "low"' in r.stdout, (r.stdout, r.stderr)


def test_hidden_initial_state_is_measured_at_rest(tmp_path):
    """The spans start at scale(0.2)/opacity 0 (a style's hidden state): measured as displayed
    at rest, a word that only fits while shrunk must still fail."""
    _env_or_fail()
    r = _run(_site(tmp_path, [(1500, 300, 120, 'shrunkfits')]))
    assert r.returncode == 1 and 'word "shrunkfits"' in r.stdout, (r.stdout, r.stderr)


def test_font_wider_than_planned_fails(tmp_path):
    """Review focus 5: the layout's 0.52 char-width estimate vs a font forced 3x wider."""
    _env_or_fail()
    css = '.line span{letter-spacing:1.2em}'
    # planned: 12 chars x 60 px x 0.52 = 374 px from x=900 -> right 1274, fits; real: ~1.2 em
    # extra per glyph -> ~1224 px -> right ~2124, past the 1824 px safe edge
    r = _run(_site(tmp_path, [(900, 300, 60, 'widefontword')], css=css))
    assert r.returncode == 1 and 'word "widefontword"' in r.stdout, (r.stdout, r.stderr)


def test_bleed_lets_words_leave_the_safe_area(tmp_path):
    _env_or_fail()
    r = _run(_site(tmp_path, [(1700, 300, 60, 'overflowing')]), '--bleed')
    assert r.returncode == 0, (r.stdout, r.stderr)


def test_missing_chrome_is_a_setup_error(tmp_path):
    r = _run(_site(tmp_path, [(200, 300, 60, 'x')]), chrome=str(tmp_path / 'no-chrome'))
    assert r.returncode == 3 and 'chrome' in r.stderr.lower(), (r.returncode, r.stderr)


def test_relative_modules_dir_works(tmp_path):
    """A relative --modules (as render_scene.sh may pass) crashed createRequire (exit 3)."""
    chrome = _env_or_fail()
    r = subprocess.run(['node', GATE, '--site', str(_site(tmp_path, [(200, 300, 60, 'ok')])),
                        '--width', '1920', '--height', '1080', '--chrome', chrome,
                        '--modules', 'node_modules'], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, (r.stdout, r.stderr)


LYRICS = ("Oh, baby, baby, I want it all and I want it now, don't you ever let me go away. "
          "Wanna hold you, wanna know you, we will never lose this one, my lovely baby. ") * 6


def _stage(tmp_path, style_name, text):
    import json

    from projfix import make_project

    from motion_pipeline import align, generate, project, transcript
    pd = make_project(str(tmp_path / 'proj'))
    p = project.load(pd)
    p['text_style'] = style_name
    project.save(pd, p)
    tr = transcript.parse('# Song\n' + text + '\n')
    with open(os.path.join(pd, 'transcript_model.json'), 'w') as f:
        json.dump(tr, f)
    align.save_timing(os.path.join(pd, 'timing.json'), align.estimate_timings(tr, wpm=140))
    generate.generate(pd)
    out = tmp_path / 'out'
    env = dict(os.environ, MP_PYTHON=os.path.join(ROOT, '.venv', 'bin', 'python'),
               PATH=os.path.join(MODULES, '.bin') + os.pathsep + os.environ['PATH'])
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', pd,
                        '--variant', 'default', '--mode', 'full', '--out', str(out), '--stage-only'],
                       capture_output=True, text=True, env=env, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    return sorted(out.glob('work_*/site'))


@pytest.mark.parametrize('style_name', ['slide-up', 'one-word-center'])
def test_generated_lyrics_pass_the_real_frame_gate(tmp_path, style_name):
    """Delivery level: what generate PLANS must pass what the browser MEASURES (0.8.16: slide-up
    planned with the 0.52 estimate overflowed 5 of 7 real scenes, up to 230 px past the frame)."""
    chrome = _env_or_fail()
    require_disk_or_skip()          # 0.9.6 Task 8: skip below the disk guard's need, never fail
    sites = _stage(tmp_path, style_name, LYRICS)
    assert sites
    for site in sites:
        r = subprocess.run(['node', GATE, '--site', str(site), '--width', '1920', '--height', '1080',
                            '--chrome', chrome, '--modules', MODULES], capture_output=True, text=True)
        assert r.returncode == 0, (site.parent.name, r.stdout[-1200:], r.stderr[-400:])


def test_disk_guard_skips_below_15_gb(monkeypatch):
    """0.9.6 Task 8: below the disk need the real-render tests SKIP with the printed reason
    (visible under -rs) — the same contract as a missing toolchain, never a hard failure."""
    import shutil
    from render_env import require_disk_or_skip
    monkeypatch.setattr(shutil, 'disk_usage', lambda _p: type('S', (), {'free': 1_000_000_000})())
    with pytest.raises(pytest.skip.Exception) as ei:
        require_disk_or_skip()
    assert 'needs 15 GB free, have 1.0' in str(ei.value), str(ei.value)


def test_word_inside_the_frame_but_in_the_margin_fails(tmp_path):
    """Discriminates the MARGIN from the frame edge: 'edge' ends at ~1890 px — inside the 1920 px
    frame, past the 1824 px safe edge (user: not too close to the borders either)."""
    _env_or_fail()
    r = _run(_site(tmp_path, [(1760, 300, 60, 'edge')]))
    assert r.returncode == 1 and 'word "edge"' in r.stdout, (r.stdout, r.stderr)


def test_card_text_past_the_margin_fails(tmp_path):
    """Final review: section cards (.card, flex-centred over the whole frame) were never measured."""
    _env_or_fail()
    site = _site(tmp_path, [])
    html = (site / 'index.html').read_text().replace(
        '<body>', '<body><div class="card" style="position:absolute;inset:0;display:flex;'
        'align-items:center;justify-content:center;font-size:240px;opacity:0">Zusammenfassung</div>')
    (site / 'index.html').write_text(html)
    r = _run(site)
    assert r.returncode == 1 and 'card "Zusammenfassung"' in r.stdout, (r.stdout, r.stderr)


def _stage_portrait(tmp_path, style_name, text, chapter):
    import json

    from projfix import make_project

    from motion_pipeline import align, generate, project, transcript
    pd = make_project(str(tmp_path / 'proj'))
    p = project.load(pd)
    p.update(text_style=style_name, aspect='9:16', resolution=[1080, 1920])
    project.save(pd, p)
    tr = transcript.parse(f'# {chapter}\n{text}\n')
    json.dump(tr, open(os.path.join(pd, 'transcript_model.json'), 'w'))
    align.save_timing(os.path.join(pd, 'timing.json'), align.estimate_timings(tr, wpm=140))
    generate.generate(pd)
    out = tmp_path / 'out'
    env = dict(os.environ, MP_PYTHON=os.path.join(ROOT, '.venv', 'bin', 'python'),
               PATH=os.path.join(MODULES, '.bin') + os.pathsep + os.environ['PATH'])
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', pd,
                        '--variant', 'default', '--mode', 'full', '--out', str(out), '--stage-only'],
                       capture_output=True, text=True, env=env, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    return sorted(out.glob('work_*/site'))


@pytest.mark.parametrize('style_name', ['slide-up', 'one-word-center'])
def test_portrait_long_words_and_long_chapter_name_pass_the_real_gate(tmp_path, style_name):
    """Delivery level at 9:16: a 40-char compound AND a long chapter name ('Zusammenfassung'
    was 2416 px wide in a 1080 px frame as a card) — every word and card inside the safe area."""
    chrome = _env_or_fail()
    sites = _stage_portrait(tmp_path, style_name, 'Die Bundesausbildungsförderungsgesetznovelle '
                            'betrifft uns alle. Wir lesen sie gemeinsam.', 'Zusammenfassung')
    assert sites
    for site in sites:
        r = subprocess.run(['node', GATE, '--site', str(site), '--width', '1080', '--height', '1920',
                            '--chrome', chrome, '--modules', MODULES], capture_output=True, text=True)
        assert r.returncode == 0, (style_name, site.parent.name, r.stdout[-1200:], r.stderr[-400:])
