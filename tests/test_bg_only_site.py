"""0.8.19 background-only chroma check: tools/bg_only_site.py stages a scene's site WITHOUT its AI
graphics, one frame long. A .js graphic builds its own DOM (the user's bg-motion.js: particles +
rings), so CSS-hiding [data-ai-id] left it on screen (spike 2026-12-05) — its script must go."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'tools', 'bg_only_site.py')

PAGE = '''<!doctype html><html><head><style>body{margin:0}</style></head><body>
<div id="root" data-composition-id="s" data-width="1920" data-height="1080" data-fps="25" data-duration="3.850">
<div class="ai-graphic ai-below" data-ai-id="frag" data-anchor="card-x"><p>fragment</p></div>
<div class="line"><span data-id="w0">word</span></div>
</div>
<script src="gsap.min.js"></script>
<script>window.PAGE_OWN = 1;</script>
<script src="ai_graphics/bg-motion.js" data-ai-id="bg-ambience" data-anchor="card-x"></script>
<script data-ai-id="shape1" data-anchor="card-x">
MP.runShapes([], { layer: document.querySelector('[data-ai-id="shape1"]'), sceneName: 's' });
</script>
</body></html>
'''


def _stage(tmp_path, page=PAGE, fps='25'):
    site = tmp_path / 'site'
    (site / 'ai_graphics').mkdir(parents=True)
    (site / 'index.html').write_text(page)
    (site / 'gsap.min.js').write_text('/* gsap */')
    out = tmp_path / 'bg'
    r = subprocess.run([sys.executable, TOOL, '--site', str(site), '--out', str(out), '--fps', fps],
                       capture_output=True, text=True)
    return r, out


def test_ai_scripts_are_removed_and_the_page_keeps_its_own(tmp_path):
    r, out = _stage(tmp_path)
    assert r.returncode == 0, r.stderr
    html = (out / 'index.html').read_text()
    assert '<script' in html and 'window.PAGE_OWN = 1;' in html and 'gsap.min.js' in html
    assert 'bg-motion.js' not in html and 'MP.runShapes' not in html
    assert 'data-ai-id="bg-ambience"' not in html and 'data-ai-id="shape1"' not in html
    assert (out / 'gsap.min.js').is_file(), 'the rest of the site is copied'


def test_ai_layers_are_hidden_and_the_composition_is_one_frame(tmp_path):
    r, out = _stage(tmp_path)
    assert r.returncode == 0, r.stderr
    html = (out / 'index.html').read_text()
    assert '.ai-graphic{display:none!important}' in html.split('</head>')[0]
    assert 'data-duration="0.040"' in html and 'data-duration="3.850"' not in html   # 1/25 s


def test_one_frame_is_never_rounded_below_a_frame(tmp_path):
    """QC (GLM 5.3): 1/30 s at 3 decimals is 0.033 = 0.99 frames — hyperframes could render none."""
    import re
    for fps in (24, 25, 30, 50, 60, 90):
        (tmp_path / str(fps)).mkdir()
        r, out = _stage(tmp_path / str(fps), fps=str(fps))
        assert r.returncode == 0, r.stderr
        d = float(re.search(r'data-duration="([0-9.]+)"', (out / 'index.html').read_text()).group(1))
        assert 1 <= d * fps < 2, (fps, d)


def test_a_page_it_cannot_shorten_is_refused(tmp_path):
    r, _out = _stage(tmp_path, page=PAGE.replace(' data-duration="3.850"', ''))
    assert r.returncode == 3 and 'data-duration' in r.stderr


def test_only_the_composition_roots_duration_becomes_one_frame(tmp_path):
    """0.8.21 deferred minor M-b: count=1 rewrote the FIRST data-duration in the file. An earlier,
    unrelated one (a comment, an AI fragment) must stay; the root's (generate.py) changes."""
    page = PAGE.replace('<style>body{margin:0}</style>',
                        '<style>body{margin:0}</style><!-- data-duration="9.000" -->').replace(
        '<div id="root"', '<div class="ai-graphic" data-ai-id="early" data-duration="7.000"></div>\n<div id="root"')
    assert page.index('data-duration="9.000"') < page.index('data-duration="3.850"')
    r, out = _stage(tmp_path, page=page)
    assert r.returncode == 0, r.stderr
    html = (out / 'index.html').read_text()
    assert 'data-composition-id="s" data-width="1920" data-height="1080" data-fps="25" data-duration="0.040"' in html
    assert 'data-duration="9.000"' in html and 'data-duration="7.000"' in html


def test_a_root_without_duration_is_refused_even_if_others_have_one(tmp_path):
    page = PAGE.replace(' data-duration="3.850"', '').replace(
        '<div class="line">', '<div class="line" data-duration="2.000">')
    r, _out = _stage(tmp_path, page=page)
    assert r.returncode == 3 and 'data-duration' in r.stderr, (r.returncode, r.stderr)


def test_help_runs_and_does_nothing(tmp_path):
    r = subprocess.run([sys.executable, TOOL, '--help'], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0 and '--site' in r.stdout and not os.listdir(tmp_path)
