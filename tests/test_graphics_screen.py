"""Task 23 tests (plan 2026-11-16): the "Add motion graphics" step — it sits between inputs and
render as step 6 (render becomes 7), the instructions show live counts + the project path, the
playbook is regenerated on visit, the copy action pipes the link-form prompt to pbcopy, the
free-agents row/Selects appear ONLY when detect() succeeds, and "Check AI graphics" runs the
real --check-graphics as a job with the result in the status line."""
import json
import os

import pytest
from projfix import make_project
from tui_probe import choose

from motion_pipeline import free_agents
from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen
from motion_pipeline.tui.graphics_screen import GraphicsScreen


def test_step_list_has_graphics_before_render():
    ids = [k for k, _ in STEPS]
    assert ids == ['project', 'colours', 'fonts', 'zones', 'bgtest', 'inputs', 'textstyle',
                   'graphics', 'render']


@pytest.mark.asyncio
async def test_menu_shows_graphics_as_step_6_and_hint_0_to_7(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen())
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        assert menu.numbers['7'] == 'graphics' and menu.numbers['8'] == 'render'  # digit -> step
        prompts = [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
        assert any(p.startswith('7) Add motion graphics') for p in prompts) and '8) Render' in prompts
        assert '0-8' in str(app.screen.query_one('.hint').render())


@pytest.mark.asyncio
async def test_instructions_show_live_counts_and_path_and_playbook_regenerated(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)  # no free-agents: install hint
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await _fa_settled(pilot, app)
        text = str(app.screen.query_one('#instructions').render())
        tr = json.load(open(os.path.join(pd, 'transcript_model.json')))
        # 0.8.3: sections are called chapters (D1'); pages appear once a generate has run
        assert f'{len(tr["words"])} words' in text and f'{len(tr["sections"])} chapters' in text
        assert 'MOTION_GRAPHICS_PLAYBOOK.md' in text and pd in text
        assert os.path.isfile(os.path.join(pd, 'MOTION_GRAPHICS_PLAYBOOK.md'))  # regenerated on visit
        # free-agents absent: no Selects, the install hint + manual route instead
        assert not app.screen.query('#fa-model') and not app.screen.query('#fa-effort')
        assert not app.screen.query('#fa-launch')
        assert 'github.com/haiggoh/free-agents' in str(app.screen.query_one('#fa-install-hint').render())
        heads = [str(r.render()) for r in app.screen.query('.route-head')]
        assert any('Manual route' in h for h in heads), heads


@pytest.mark.asyncio
async def test_copy_prompt_pipes_link_form_to_pbcopy(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    import motion_pipeline.tui.graphics_screen as gs
    captured = {}
    monkeypatch.setattr(gs, '_pbcopy', lambda text: captured.setdefault('text', text))
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await choose(pilot, app.screen, 'copy')
        await pilot.pause()
    text = captured['text']
    assert os.path.join(pd, 'MOTION_GRAPHICS_PLAYBOOK.md') in text
    assert 'Read' in text and 'follow it exactly' in text and 'AskUserQuestion' in text


@pytest.mark.asyncio
@pytest.mark.flaky  # Select overlay pilot timing under load
async def test_free_agents_row_and_selects_only_when_detected(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    monkeypatch.setattr(free_agents, 'models', lambda fa, env=None: [
        {'alias': 'nvidia-glm53', 'display': 'Z.ai GLM 5.3 Flash', 'tier': 'unknown',
         'key_ok': True, 'free': True}])
    from textual.widgets import Select
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await _fa_settled(pilot, app)
        assert app.screen.query_one('#fa-launch')          # launch button under the dropdowns
        assert 'Free-Agents Route' in str(app.screen.query_one('.route-head').render()) or \
            any('Free-Agents Route' in str(r.render()) for r in app.screen.query('.route-head'))
        sel = app.screen.query_one('#fa-model', Select)
        assert sel.value == 'nvidia-glm53'  # ladder top is the default
        assert app.screen.query_one('#fa-effort', Select).value == 'max'  # 0.8.1: max effort is the default
        from textual.widgets import Button
        assert app.screen.query_one('#fa-launch', Button).styles.border_top[0] == 'round'


@pytest.mark.asyncio
async def test_check_action_runs_real_check_graphics_job(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    # the job runs `python -P -m motion_pipeline.render_cli` (production: brew-installed); in the
    # dev venv the package is not installed, so give the subprocess the repo root via PYTHONPATH
    from projfix import ROOT
    monkeypatch.setenv('PYTHONPATH', ROOT)
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await choose(pilot, app.screen, 'check')
        for _ in range(60):
            await pilot.pause(0.2)
            if 'exit' in str(app.screen.query_one('#status').render()):
                break
        status = str(app.screen.query_one('#status').render())
        assert 'check-graphics exit 0' in status, status


# ---- 0.8.16 (user 2026-12-02: 'entering the add motion graphics submenu takes a long time') ----
# Measured: free_agents.models() ran the inventory script (3.4-8.4 s) synchronously in compose()
# on EVERY visit, so the screen could not draw until it returned.

async def _fa_settled(pilot, app, timeout=5.0):
    for _ in range(int(timeout / 0.05)):
        if getattr(app.screen, '_fa_loaded', False):
            return
        await pilot.pause(0.05)
    raise AssertionError('free-agents section never finished loading')


def _slow_models(delay, calls=None, app=None):
    import time

    def models(fa, env=None):
        if calls is not None:
            calls.append(type(app.screen).__name__ if app is not None else 'x')
        time.sleep(delay)
        return [{'alias': 'm1', 'display': 'Model One', 'tier': 'unknown', 'key_ok': True, 'free': True}]
    return models


@pytest.mark.asyncio
async def test_slow_inventory_shows_loader_and_does_not_block_the_screen(tmp_path, monkeypatch):
    import time

    from textual.widgets import Select
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    monkeypatch.setattr(free_agents, 'models', _slow_models(1.5))
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        t0 = time.monotonic()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        assert time.monotonic() - t0 < 1.2, 'screen waited for the inventory'
        assert isinstance(app.screen, GraphicsScreen)
        assert app.screen.query_one('#instructions')            # the rest of the screen is up
        assert not app.screen.query('#fa-model')
        loader = app.screen.query_one('.op-loader')
        assert loader.display, 'no spinner while the free models load'
        assert 'free' in str(loader.query_one('.op-loader-label').render()).lower()
        await _fa_settled(pilot, app)
        assert app.screen.query_one('#fa-model', Select).value == 'm1'
        assert not app.screen.query_one('.op-loader').display


@pytest.mark.asyncio
async def test_inventory_prefetched_after_first_screen_and_reused_on_visit(tmp_path, monkeypatch):
    """'maybe it should start loading in the background before the user enters it. however it
    should not have the initial load of the first submenu wait on it'."""
    monkeypatch.setattr(free_agents, 'prefetch', lambda: free_agents.load_async())
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    calls = []
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    monkeypatch.setattr(free_agents, 'models', _slow_models(0.3, calls, app))
    async with app.run_test(size=(100, 30)) as pilot:
        for _ in range(60):
            if calls:
                break
            await pilot.pause(0.05)
        assert calls, 'no prefetch at startup'
        assert calls[0] == 'ProjectScreen', f'prefetch ran before the first screen: {calls}'
        for _ in range(60):
            if free_agents._pending.done():
                break
            await pilot.pause(0.05)
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        assert app.screen.query('#fa-model'), 'first visit did not use the prefetched inventory'
        assert not app.screen.query_one('.op-loader').display


@pytest.mark.asyncio
async def test_refresh_adopts_a_new_install_even_when_the_models_match(tmp_path, monkeypatch):
    """Cross-family review (Step 5 Preview): the refresh compared only the model list, so after a
    free-agents update (new cache dir, same models) the screen kept the OLD install and 'Start
    free AI session' would launch a launcher that cache pruning may have deleted."""
    pd = make_project(tmp_path / 'p')
    old = free_agents.FreeAgents(root='/old', launcher='/old/bin/l', inventory_cmd=['true'])
    new = free_agents.FreeAgents(root='/new', launcher='/new/bin/l', inventory_cmd=['true'])
    rows = [{'alias': 'm1', 'display': 'Model One', 'tier': 'unknown', 'key_ok': True, 'free': True}]
    seen = iter([old, new])
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: next(seen))
    monkeypatch.setattr(free_agents, 'models', lambda fa, env=None: list(rows))
    free_agents.load_async().result(timeout=5)          # the first (prefetched) run: old install
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        scr = app.screen                                  # compose showed the prefetched (old) run
        for _ in range(100):                              # the visit's refresh finds the new one
            if scr._fa is new:
                break
            await pilot.pause(0.05)
        assert scr._fa is new, scr._fa.root
