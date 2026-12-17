"""0.13.0 Task 5 (D20/D19): --check-graphics FAILS (exit 1) when the current effective text
mode ignores the manifest's picks, warns on a typed {"other": …} mode with no picks, and
licences every ai_graphics/images file."""
import json
import os
import subprocess
import sys

from projfix import ROOT, make_project

from motion_pipeline import project, render_cli

TAKEOVER_IGNORED = "text.takeover picks are ignored: text mode is '{}'"
KEYWORDS_IGNORED = "text.keywords picks are ignored: text mode is '{}'"
OTHER_WARN = ('check-graphics: warning: text mode "other: keep it calm" has no text picks — '
              'every spoken word will show (pick a preset, or add text.takeover/keywords picks)')

PICKS = {'keywords': ['w1'], 'takeover': [{'from': 'w1', 'to': 'w3'}]}


def _setup(tmp_path, mode=None, text=None, name='p'):
    d = make_project(str(tmp_path / name))
    p = project.load(d)
    if mode is not None:
        p.setdefault('decisions', {})['text_mode'] = mode
    project.save(d, p)
    if text is not None:
        os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
        with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
            json.dump({'graphics': [], 'text': text}, f)
    return d


def _check(d):
    return subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                          capture_output=True, text=True, cwd=ROOT)


def test_takeover_picks_error_under_full_and_keywords(tmp_path):
    for mode in ('full', 'keywords'):
        d = _setup(tmp_path, mode, {'takeover': PICKS['takeover']}, name=f't-{mode}')
        r = _check(d)
        assert r.returncode == 1, (mode, r.stdout, r.stderr)
        assert TAKEOVER_IGNORED.format(mode) in r.stderr, r.stderr


def test_keywords_picks_error_under_takeover(tmp_path):
    d = _setup(tmp_path, 'takeover', {'keywords': PICKS['keywords']})
    r = _check(d)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert KEYWORDS_IGNORED.format('takeover') in r.stderr, r.stderr


def test_typed_and_none_picks_never_error(tmp_path):
    d = _setup(tmp_path, {'other': 'keep it calm'}, PICKS, name='typed')
    assert _check(d).returncode == 0
    d = _setup(tmp_path, 'none', PICKS, name='nonemode')
    assert _check(d).returncode == 0


def test_other_without_picks_warns(tmp_path):
    d = _setup(tmp_path, {'other': 'keep it calm'}, {})
    r = _check(d)
    assert r.returncode == 0, r.stderr
    assert OTHER_WARN in r.stdout, r.stdout


def test_other_text_mode_without_picks_warns_before_render(tmp_path, capfd):
    d = _setup(tmp_path, {'other': 'keep it calm'}, {})
    rc = render_cli.render(d, 'test', dry_run=True)
    cap = capfd.readouterr()
    assert rc == 0, cap.err
    assert OTHER_WARN in cap.out, cap.out


_IMG_HTML = '<div id="g1"><img src="images/x.png" alt="x"></div>'


def _with_image(tmp_path, name, html: 'str | None' = _IMG_HTML, licences=True, entry=True):
    d = _setup(tmp_path, name=name)
    gdir = os.path.join(d, 'ai_graphics')
    os.makedirs(os.path.join(gdir, 'images'), exist_ok=True)
    with open(os.path.join(gdir, 'images', 'x.png'), 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\nstub')
    if html is not None:
        with open(os.path.join(gdir, 'x.html'), 'w') as f:
            f.write(html)
    if licences:
        with open(os.path.join(gdir, 'images', 'LICENSES.md'), 'w') as f:
            f.write('x.png — Test Source — CC0\n')
    if entry:
        with open(os.path.join(gdir, 'manifest.json'), 'w') as f:
            json.dump({'graphics': [{'id': 'g1', 'file': 'x.html', 'anchor': {'word': 'w1'}}],
                       'text': {}}, f)
    return d


def test_image_without_licence_line_fails(tmp_path):
    d = _with_image(tmp_path, 'a', licences=False)
    r = _check(d)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert 'images/x.png has no line in ai_graphics/images/LICENSES.md' in r.stderr, r.stderr


def test_licensed_image_loaded_by_declared_html_passes(tmp_path):
    d = _with_image(tmp_path, 'b')
    r = _check(d)
    assert r.returncode == 0, r.stderr
    assert 'OK' in r.stdout, r.stdout


def test_unlicensed_and_unreferenced_are_named(tmp_path):
    d = _with_image(tmp_path, 'c', html=None, licences=False, entry=False)
    r = _check(d)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert 'unreferenced file: images/x.png' in r.stderr, r.stderr
    assert 'images/x.png has no line in ai_graphics/images/LICENSES.md' in r.stderr, r.stderr
