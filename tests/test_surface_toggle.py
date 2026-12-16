"""tests/test_surface_toggle.py — K8 (plan 2026-12-12-native-surface-spawning): the launch
screen's surface toggle reads its wording from the vendored lib/spawn/labels.json (never
re-typed), the release artifact carries the vendored kits, and the ship gate runs
`door-kit check` for both. Every opener is SPAWN_SINK-fenced (spawnfence): no real window,
tab or draft is ever opened.

Run: .venv/bin/python -m pytest tests/test_surface_toggle.py -q
"""
import asyncio
import json
import os
import re
import subprocess

import pytest
import spawnfence
from projfix import make_project
from spawnfence import LABELS, REPO

from motion_pipeline import free_agents
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.graphics_screen import GraphicsScreen
from motion_pipeline.util import kit_labels

WANT_KIT_FILES = ('lib/spawn/spawn.sh', 'lib/spawn/pretrust.py', 'lib/spawn/labels.json',
                  'lib/spawn/door-kit.json', 'lib/tls/tls_trust.py', 'lib/tls/door-kit.json')


# ---- 2e: the launch screen exposes the toggle; wording comes from labels.json ----

@pytest.mark.asyncio
async def test_launch_screen_surface_toggle_uses_labels_wording(tmp_path, monkeypatch):
    """The switch is a cycle row above the body (0.12 D1): its head is the shared labels.json
    `surface_line` wording, and Right steps the surface."""
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    labels = json.load(open(LABELS, encoding='utf-8'))
    assert kit_labels() == labels                       # the screen reads this file, not a copy
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await asyncio.sleep(0.8)
        menu = app.screen.query_one('#actions-above-list')
        head = labels['surface_line'].replace('{current}', '').rstrip(': ')
        assert str(menu.get_option('surface').prompt).startswith(head + '  ❮ '), \
            str(menu.get_option('surface').prompt)
        # 2026-12-14: binary toggle — 'auto' (Claude Code in the current terminal, 0.11.0
        # behavior) ⇄ 'desktop' (forces the 3p Claude Desktop app)
        menu.focus()
        menu.highlighted = menu.get_option_index('surface')
        for surf in ('desktop', 'auto'):
            await pilot.press('right')
            await pilot.pause()
            assert app.screen._surface == surf, str(menu.get_option('surface').prompt)
            assert str(menu.get_option('surface').prompt).startswith(head + '  ❮ ')


def test_labels_json_carries_the_shared_wording():
    labels = json.load(open(LABELS, encoding='utf-8'))
    assert '{current}' in labels['surface_line'] and '{current}' in labels['surface_toggle']
    assert '{key}' in labels['surface_toggle']
    assert 'broker' in labels['needs_broker']


# ---- 2h: the built release artifact contains the vendored kits ----

def test_release_artifact_will_contain_the_vendored_kits():
    """pre-package.sh builds dist/mp-<v>.tar.gz with `git archive HEAD` (no pathspec) and
    test_release_asset.py pins archive == every tracked file, so a listed, not-ignored kit
    file WILL ship. RED before `door-kit vendor` wrote lib/spawn + lib/tls."""
    listed = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard',
                             '--', 'lib/spawn', 'lib/tls'],
                            cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    for want in WANT_KIT_FILES:
        assert want in listed, f'{want} is not a listed repo file — it would not ship'
        r = subprocess.run(['git', 'check-ignore', '-v', want], cwd=REPO,
                           capture_output=True, text=True)
        assert r.returncode != 0, f'{want} is git-ignored: {r.stdout}'
    pkg = open(os.path.join(REPO, '.rtc', 'pre-package.sh'), encoding='utf-8').read()
    assert re.search(r'git\s+.*archive\s+.*HEAD', pkg), 'pre-package.sh must archive HEAD wholesale'


# ---- the ship gate runs door-kit check for both kits ----

def test_preflight_wires_door_kit_check_for_spawn_and_tls():
    pf = open(os.path.join(REPO, '.rtc', 'pre-flight.sh'), encoding='utf-8').read()
    assert re.search(r'for .* in spawn tls', pf), 'pre-flight must loop over both kits'
    assert 'door-kit' in pf and '--against' in pf and 'RTC_ROOT' in pf
    ship = json.load(open(os.path.join(REPO, 'rtc-ship.json'), encoding='utf-8'))
    assert any('door-kit' in str(v) for k, v in ship.items() if k.startswith('_comment')), \
        'rtc-ship.json must document the door-kit gate'


def test_door_kit_check_clean_against_rtc_source():
    root = spawnfence.rtc_root()
    dk = os.path.join(root, 'bin', 'door-kit')
    if not os.path.isfile(dk):
        pytest.skip(f'rtc checkout absent at {root}')
    for kit in ('spawn', 'tls'):
        r = subprocess.run([dk, 'check', '--kit', kit, '--against', root, '.'],
                           cwd=REPO, capture_output=True, text=True)
        assert r.returncode == 0, f'{kit}: {r.stdout}{r.stderr}'


def test_door_kit_check_exit1_on_hand_edited_vendored_file(tmp_path):
    import shutil
    root = spawnfence.rtc_root()
    dk = os.path.join(root, 'bin', 'door-kit')
    if not os.path.isfile(dk):
        pytest.skip(f'rtc checkout absent at {root}')
    repo = tmp_path / 'repo'
    shutil.copytree(os.path.join(REPO, 'lib', 'spawn'), repo / 'lib' / 'spawn')
    target = repo / 'lib' / 'spawn' / 'spawn.sh'
    target.write_text(target.read_text(encoding='utf-8') + '\n# hand edit\n')
    r = subprocess.run([dk, 'check', '--kit', 'spawn', '.'], cwd=str(repo),
                       capture_output=True, text=True)
    assert r.returncode == 1 and 'spawn.sh' in r.stdout + r.stderr


def test_door_kit_check_exit4_when_rtc_source_unavailable(tmp_path):
    import shutil
    root = spawnfence.rtc_root()
    dk = os.path.join(root, 'bin', 'door-kit')
    if not os.path.isfile(dk):
        pytest.skip(f'rtc checkout absent at {root}')
    repo = tmp_path / 'repo'
    shutil.copytree(os.path.join(REPO, 'lib', 'tls'), repo / 'lib' / 'tls')
    r = subprocess.run([dk, 'check', '--kit', 'tls', '--against', str(tmp_path / 'no-rtc'), '.'],
                       cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 4, r.stdout + r.stderr
