"""Version surfaces must agree (repo-owned pin, ship wiring 2026-11-18).

rtc-ship bumps VERSION + release-manifest.json (+ the CHANGELOG top) and, since 0.9.5, pyproject.toml
and motion_pipeline/__init__.py through rtc-ship.json's kind-regex extra_version_surfaces. All five
stay pinned HERE as the backstop: an incomplete version bump fails the suite gate instead of
shipping drifted surfaces. Parsed, not first-match-grepped (QC
2026-11-18): pyproject via tomllib, exactly one __version__ assignment, CHANGELOG top = the
first `## ` heading, VERSION must be x.y.z."""
import json
import os
import re
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_version_surfaces_agree():
    versions = {
        'VERSION': open(os.path.join(ROOT, 'VERSION')).read().strip(),
        'release-manifest.json': json.load(open(os.path.join(ROOT, 'release-manifest.json')))['version'],
        'pyproject.toml': tomllib.load(open(os.path.join(ROOT, 'pyproject.toml'), 'rb'))['project']['version'],
        'motion_pipeline/__init__.py': _init_version(),
        'CHANGELOG top': re.search(r'^##[ \t]+\[?v?([0-9]+\.[0-9]+\.[0-9]+)\]?',
                                   open(os.path.join(ROOT, 'CHANGELOG.md')).read(), re.MULTILINE).group(1),
    }
    assert re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', versions['VERSION']), versions
    assert all(versions.values()), versions
    assert len(set(versions.values())) == 1, versions


def _init_version():
    src = open(os.path.join(ROOT, 'motion_pipeline', '__init__.py')).read()
    ms = re.findall(r'^__version__\s*=\s*"([^"]+)"', src, re.MULTILINE)
    assert len(ms) == 1, f'want exactly one __version__ assignment, got {ms}'
    return ms[0]


def test_rtc_ship_bumps_pyproject_and_init():
    """0.9.5: rtc-ship.json declares both as kind-regex surfaces, and each pattern hits its file's
    real version line EXACTLY once — rtc_version_surface refuses zero or several matches, so a
    pattern that drifts from the file stops the bump instead of silently skipping it."""
    cfg = json.load(open(os.path.join(ROOT, 'rtc-ship.json')))
    surfaces = {s['path']: s for s in cfg.get('extra_version_surfaces', [])}
    assert set(surfaces) >= {'pyproject.toml', 'motion_pipeline/__init__.py'}, surfaces
    want = open(os.path.join(ROOT, 'VERSION')).read().strip()
    for path in ('pyproject.toml', 'motion_pipeline/__init__.py'):
        s = surfaces[path]
        assert s['kind'] == 'regex', s
        src = open(os.path.join(ROOT, path)).read()
        hits = re.findall(s['pattern'], src, re.MULTILINE)
        assert hits == [want], (path, s['pattern'], hits)
        _, n = re.subn(s['pattern'], r'\1', src, flags=re.MULTILINE)
        assert n == 1, (path, s['pattern'], n)   # the bumper's own sub must hit exactly once too
