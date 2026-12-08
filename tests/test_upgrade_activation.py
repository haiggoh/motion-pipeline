"""part 2 Part A Task 3: ONE activation choke point (tui/activation.activate_project) upgrades a
project before anything reads or saves it — on launch (last project), on picking/loading one in
step 0, and on 'Continue' — and shows the notice; the CLI upgrades too and prints `upgrade: `
lines. Review Focus 3: opening the same old project twice makes ONE backup and ONE notice."""
import ast
import json
import os
import re
import subprocess
import threading

import pytest
from projfix import ROOT, make_project
from textual.widgets import Button, Input
from tui_probe import choose

from motion_pipeline import config, generate, project, upgrades
from motion_pipeline.tui.activation import ActivationBusy, activate_project
from motion_pipeline.tui.app import MenuApp, MenuScreen
from motion_pipeline.tui.upgrade_notice import UpgradeNoticeScreen

NAME = 'Sevenone ADF — test'
PKG = os.path.join(ROOT, 'motion_pipeline')


def _old_project(parent):
    d = make_project(os.path.join(str(parent), NAME), NAME)
    generate.generate(d)                                    # src/scenes.json: rebuild-pages applies
    p = json.load(open(os.path.join(d, 'project.json')))
    p.pop('mp_version', None)                               # as 0.8.14 left it
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    return d


def _backups(d):
    b = os.path.join(d, 'backups')
    return sorted(os.listdir(b)) if os.path.isdir(b) else []


async def _wait_for(pilot, cond, what, n=400):
    for _ in range(n):
        if cond():
            return
        await pilot.pause(0.05)
    raise AssertionError(f'timed out waiting for {what}')


def html_text(path):
    import html
    return html.unescape(re.sub(r'<[^>]+>', '', open(path).read()).replace('&#160;', ' '))


def _svg_text(app, tmp_path, name):
    """The text a user reads in the screenshot: the overlay's rows (between its ┃ borders),
    unescaped and re-joined — the box wraps at its max-width, so one sentence spans rows."""
    import html
    path = app.save_screenshot(filename=f'{name}.svg', path=str(tmp_path))
    text = html.unescape(re.sub(r'<[^>]+>', '', open(path).read()).replace('&#160;', ' '))
    rows = [ln.split('┃')[1].strip() for ln in text.splitlines() if ln.count('┃') >= 2]
    return ' '.join(rows), path


def _assignments_outside_activation():
    """(file, line) of every assignment that makes a project ACTIVE outside activation.py:
    `app.project_dir = …`, `self.app.project_dir = …`, or `self.project_dir = <not None>` inside
    an App subclass. Returns also the hits found in activation.py (must be >= 1)."""
    outside, inside = [], []
    for root, _d, files in os.walk(PKG):
        for f in files:
            if not f.endswith('.py'):
                continue
            path = os.path.join(root, f)
            tree = ast.parse(open(path).read())
            for cls in [None] + [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
                body = tree if cls is None else cls
                is_app = cls is not None and any(
                    (isinstance(b, ast.Name) and b.id.endswith(('App', 'AppBase')))
                    or (isinstance(b, ast.Attribute) and b.attr == 'App') for b in cls.bases)
                for node in ast.walk(body):
                    if not isinstance(node, ast.Assign):
                        continue
                    for t in node.targets:
                        if not (isinstance(t, ast.Attribute) and t.attr == 'project_dir'):
                            continue
                        obj = t.value
                        on_app = (isinstance(obj, ast.Name) and obj.id == 'app') or (
                            isinstance(obj, ast.Attribute) and obj.attr == 'app'
                            and isinstance(obj.value, ast.Name) and obj.value.id == 'self')
                        on_self_app = (is_app and isinstance(obj, ast.Name) and obj.id == 'self'
                                       and not (isinstance(node.value, ast.Constant) and node.value.value is None))
                        if on_app or on_self_app:
                            (inside if f == 'activation.py' else outside).append(
                                (os.path.relpath(path, ROOT), node.lineno))
    return sorted(set(outside)), sorted(set(inside))


def test_only_activation_assigns_project_dir():
    outside, inside = _assignments_outside_activation()
    assert inside, 'scan found no assignment in activation.py — the scan itself is broken'
    assert outside == [], outside


def test_notice_lines_text(tmp_path):
    d = _old_project(tmp_path)
    r = upgrades.run(d)
    lines = upgrades.notice_lines(d, r)
    b = os.path.basename(r.backup_dir)
    assert lines[0] == f'Backed up to backups/{b}/ — "{NAME}" upgraded to {project.package_version()}:'
    assert lines[1:] == [f'• {n}' for n in r.applied] and len(lines) == 3, lines
    failed = upgrades.Result('unversioned', '0.8.17', r.backup_dir, [], error='RuntimeError: boom')
    assert upgrades.notice_lines(d, failed) == [
        f'Upgrade of "{NAME}" failed and was undone: RuntimeError: boom. Backup: backups/{b}/']


async def test_opening_old_project_shows_notice_once(_isolated_config, tmp_path):
    d = _old_project(_isolated_config)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        scr = app.screen
        scr._load_project(d)                                 # what the picker and Load call
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the notice')
        assert app.project_dir == d
        assert scr.query_one('#dir', Input).value == d       # step 0 filled after the upgrade
        await pilot.pause()                                  # let the pushed notice paint
        text, path = _svg_text(app, tmp_path, 'upgrade-notice')
        assert 'Backed up to backups/pre-upgrade-unversioned-' in text, (text, path)
        assert f'"{NAME}" upgraded to ' in text and 'real weight' in text, (text, path)
        # styled like the other overlays (app CSS by class): centred, step 0 visible behind it
        box = app.screen.query_one('#overlay-box').region
        assert abs(box.x - (app.size.width - box.width) // 2) <= 1, (box, app.size)
        assert 'New / load project' in html_text(path), path
        assert app.screen.focused is not None and app.screen.focused.id == 'btn-ok'
        await pilot.press('enter')                           # OK dismisses
        await pilot.pause()
        assert not isinstance(app.screen, UpgradeNoticeScreen)
        scr._load_project(d)                                 # the SAME project again
        await pilot.pause(0.3)
        assert not isinstance(app.screen, UpgradeNoticeScreen), 'second open showed a notice'
    assert len(_backups(d)) == 1, _backups(d)
    assert project.load(d)['mp_version'] == project.package_version()


async def test_launch_upgrades_the_last_project(_isolated_config, tmp_path):
    d = _old_project(_isolated_config)
    config.set_last_project(d)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the launch notice')
        assert app.project_dir == d
        await pilot.press('enter')
        await pilot.pause()
        assert app.screen.query_one('#dir', Input).value == d   # step 0 shows the project
    assert len(_backups(d)) == 1


async def test_continue_on_old_project_upgrades_then_reaches_menu(_isolated_config):
    d = _old_project(_isolated_config)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        scr = app.screen
        scr.query_one('#name', Input).value = NAME
        await pilot.pause()
        await choose(pilot, scr, 'home')
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the notice')
        assert isinstance(app.screen_stack[-2], MenuScreen), [type(s).__name__ for s in app.screen_stack]
        assert app.project_dir == d


async def test_too_new_last_project_is_not_activated_at_launch(_isolated_config):
    d = make_project(os.path.join(str(_isolated_config), 'future'), 'future')
    p = json.load(open(os.path.join(d, 'project.json')))
    p['mp_version'] = '99.0.0'
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    config.set_last_project(d)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause(0.3)
        assert app.project_dir is None
    assert json.load(open(os.path.join(d, 'project.json')))['mp_version'] == '99.0.0'


def _skip_repo_env():
    """Same guard as test_env_sh._skip_without_repo_env: CLI subprocess tests need the repo's
    own venv; skip with the reason instead of erroring in a fresh worktree."""
    for rel in ('.venv/bin/python', 'node_modules/.bin/hyperframes'):
        if not os.access(os.path.join(ROOT, rel), os.X_OK):
            pytest.skip(f'{rel} missing in the repo — create .venv / run npm ci')


def test_cli_prints_upgrade_lines(tmp_path):
    _skip_repo_env()
    d = _old_project(tmp_path)
    r = subprocess.run([os.path.join(ROOT, '.venv', 'bin', 'python'), '-m', 'motion_pipeline.render_cli',
                        '--check-graphics', d], capture_output=True, text=True, cwd=ROOT)
    assert 'upgrade: Backed up to backups/pre-upgrade-unversioned-' in r.stdout, r.stdout + r.stderr
    assert "upgrade: • Fonts: each role now uses its face's real weight" in r.stdout, r.stdout
    assert project.load(d)['mp_version'] == project.package_version()


def test_cli_prepare_only_also_upgrades(tmp_path):
    d = _old_project(tmp_path)
    r = subprocess.run([os.path.join(ROOT, '.venv', 'bin', 'python'), '-m', 'motion_pipeline.render_cli',
                        '--project', d, '--prepare-only'], capture_output=True, text=True, cwd=ROOT,
                       timeout=300)
    assert 'upgrade: Backed up to backups/pre-upgrade-unversioned-' in r.stdout, r.stdout + r.stderr
    assert project.load(d)['mp_version'] == project.package_version()


async def test_notice_dialog_has_exactly_one_ok_button(_isolated_config, tmp_path):
    d = _old_project(_isolated_config)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.screen._load_project(d)
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the notice')
        await pilot.pause()                           # let the pushed notice paint/mount
        btns = list(app.screen.query(Button))
        assert len(btns) == 1 and btns[0].id == 'btn-ok', [b.id for b in btns]
        text, _path = _svg_text(app, tmp_path, 'notice-title')
        assert 'Project upgraded' in text, text          # the title as actually rendered


async def test_failed_upgrade_shows_error_and_undoes(_isolated_config, tmp_path, monkeypatch):
    d = _old_project(_isolated_config)
    before = open(os.path.join(d, 'project.json'), 'rb').read()

    def boom(pd, p):
        raise RuntimeError('boom')

    monkeypatch.setattr(upgrades, 'STEPS', upgrades.STEPS + [upgrades.Step(
        version=upgrades.STEPS[0].version, id='boom', notice='never shown',
        applies=lambda pd, p: True, apply=boom)])
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.screen._load_project(d)
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the failure notice')
        await pilot.pause()                           # let the pushed notice paint
        text, _path = _svg_text(app, tmp_path, 'upgrade-failed')
        assert 'Upgrade failed' in text and 'failed and was undone' in text and 'boom' in text, text
        await pilot.press('enter')
        await pilot.pause()
    assert open(os.path.join(d, 'project.json'), 'rb').read() == before
    assert 'mp_version' not in json.load(open(os.path.join(d, 'project.json')))


# ---- 0.9.6 Task 4: one activation at a time (refuse, not queue) ----

async def test_second_open_while_upgrading_is_refused(_isolated_config, tmp_path, monkeypatch):
    """0.9.6: a second open while an activation worker runs raises ActivationBusy (refused,
    not queued): one upgrades.run, one backup, the first project becomes active."""
    d1 = _old_project(_isolated_config)
    d2 = _old_project(tmp_path)
    calls = []
    gate = threading.Event()
    real_run = upgrades.run

    def slow_run(pd):
        calls.append(pd)
        gate.wait(15)
        return real_run(pd)

    assert issubclass(ActivationBusy, ValueError), \
        'step 0 shows load errors via except (ValueError, ...): ActivationBusy must stay one'
    monkeypatch.setattr(upgrades, 'run', slow_run)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        activate_project(app, d1)                       # starts the activation worker
        await _wait_for(pilot, lambda: len(calls) == 1, 'the first upgrade to start')
        with pytest.raises(ActivationBusy):
            activate_project(app, d2)                   # refused, not queued
        gate.set()
        await _wait_for(pilot, lambda: app.project_dir == d1, 'the first project to activate')
    assert calls == [d1], calls
    assert len(_backups(d1)) == 1 and not _backups(d2), (_backups(d1), _backups(d2))


async def test_cancelled_worker_does_not_activate(_isolated_config, monkeypatch):
    """0.9.6: a cancelled activation worker must not assign project_dir nor show the notice."""
    import time
    d = _old_project(_isolated_config)
    started = threading.Event()
    real_run = upgrades.run

    def slow_run(pd):
        started.set()
        time.sleep(0.6)
        return real_run(pd)

    monkeypatch.setattr(upgrades, 'run', slow_run)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        activate_project(app, d)
        await _wait_for(pilot, started.is_set, 'the worker to start')
        app.workers.cancel_group(app, 'activation')
        await pilot.pause(1.2)
        assert app.project_dir is None, app.project_dir
        assert not isinstance(app.screen, UpgradeNoticeScreen)


async def test_open_allowed_again_after_a_failed_upgrade(_isolated_config, monkeypatch):
    """0.9.6 Review Focus 3: a finished (failed) worker frees the activation group — the next
    open is allowed again and shows its own notice; nothing activates."""
    d = _old_project(_isolated_config)

    def boom(pd):
        raise RuntimeError('boom')

    monkeypatch.setattr(upgrades, 'run', boom)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        activate_project(app, d)
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the failure notice')
        await pilot.press('enter')
        await pilot.pause()
        activate_project(app, d)                # must NOT raise ActivationBusy
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the second notice')
        assert app.project_dir is None


# ---- 0.9.6 Task 4.5: M1 QC gap pins ----

async def test_worker_run_exception_shows_failed_notice(_isolated_config, tmp_path, monkeypatch):
    """4.5 #5b: an exception ESCAPING upgrades.run in the worker takes the _failed path
    (not result.error) — the failure notice shows it and nothing activates."""
    d = _old_project(_isolated_config)

    def boom(pd):
        raise RuntimeError('boom')

    monkeypatch.setattr(upgrades, 'run', boom)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        activate_project(app, d)
        await _wait_for(pilot, lambda: isinstance(app.screen, UpgradeNoticeScreen), 'the failure notice')
        await pilot.pause()
        text, _path = _svg_text(app, tmp_path, 'worker-raise-failed')
        assert 'Upgrade failed' in text and 'RuntimeError: boom' in text, text
        assert app.project_dir is None


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0,
                    reason='root ignores the 0500 dir mode — the backup would succeed')
def test_cli_prints_upgrade_failure_line(tmp_path):
    """4.5 #5b CLI half: a failed upgrade prints the 'upgrade: … failed and was undone' line.
    The backup cannot be written into a read-only project dir -> run() reports the error."""
    _skip_repo_env()
    d = _old_project(tmp_path)
    os.chmod(d, 0o500)
    try:
        r = subprocess.run([os.path.join(ROOT, '.venv', 'bin', 'python'), '-m', 'motion_pipeline.render_cli',
                            '--check-graphics', d], capture_output=True, text=True, cwd=ROOT)
        assert 'upgrade:' in r.stdout and 'failed and was undone' in r.stdout, r.stdout + r.stderr
    finally:
        os.chmod(d, 0o700)
