"""Task 23 tests (plan 2026-11-16): the "Add motion graphics" step — it sits between inputs and
render as step 6 (render becomes 7), the instructions show live counts + the project path, the
playbook is regenerated on visit, the copy action pipes the link-form prompt to pbcopy, the
free-agents row/Selects appear ONLY when detect() succeeds, and "Check AI graphics" runs the
real --check-graphics as a job with the result in the status line."""
import json
import os

import pytest
from projfix import make_project
from tui_probe import choose, on_screen

from motion_pipeline import free_agents
from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen
from motion_pipeline.tui.graphics_screen import GraphicsScreen


def test_step_list_has_graphics_before_render():
    ids = [k for k, _ in STEPS]
    # 0.10.0 Task 3: zones/bgtest left the menu (their screens stay in SCREENS for a one-line revive)
    assert ids == ['project', 'colours', 'fonts', 'inputs', 'design', 'graphics', 'render']


@pytest.mark.asyncio
async def test_menu_shows_graphics_as_step_5_and_hint_0_to_6(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen())
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        assert menu.numbers['5'] == 'graphics' and menu.numbers['6'] == 'render'  # digit -> step (0.10.0 Task 3: 0-6)
        prompts = [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
        assert any(p.startswith('5) Add motion graphics') for p in prompts) and '6) Render' in prompts
        assert '0-6' in str(app.screen.query_one('.hint').render())


@pytest.mark.asyncio
async def test_instructions_show_live_counts_and_path_and_playbook_regenerated(tmp_path, monkeypatch):
    pd = _freshen(make_project(tmp_path / 'p'))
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
        assert 'Your timings are saved' in text
        # 0.9.0 Task 7: the playbook is app-owned — the instructions never name it, the hand-off
        # prompt (which the AI reads) carries it instead
        assert 'Copy the hand-off prompt' in text and pd in text
        assert os.path.isfile(os.path.join(pd, 'MOTION_GRAPHICS_PLAYBOOK.md'))  # regenerated on visit
        # free-agents absent: no Selects, the install hint + manual route instead
        assert not app.screen.query('#fa-model') and not app.screen.query('#fa-effort')
        assert not app.screen.query('#fa-launch')
        assert 'github.com/haiggoh/free-agents' in str(app.screen.query_one('#fa-install-hint').render())
        # 0.11.5: the manual route's head is folded into the instructions' first line (the
        # screen must still fit 80x24 with the surface row added above)
        assert 'Manual route' in str(app.screen.query_one('#instructions').render()), \
            str(app.screen.query_one('#instructions').render())
        heads = [str(r.render()) for r in app.screen.query('.route-head')]
        assert heads == ['Paid Claude session:', 'Free-Agents Route:'], heads


def _freshen(pd):
    """make_project's timing.json has no inputs fingerprint, so it reads as stale: stamp it."""
    from motion_pipeline import align
    from motion_pipeline import project as pm
    tp = os.path.join(pd, 'timing.json')
    t = json.load(open(tp))
    t['inputs'] = align.inputs_fingerprint(pd, pm.load(pd))
    align.save_timing(tp, t)
    assert align.timing_is_fresh(pd)
    return pd


@pytest.mark.asyncio
async def test_stale_timings_say_out_of_date_not_saved(tmp_path, monkeypatch):
    """Seen 2026-12-07: a project aligned before an ALIGN_VERSION bump was told 'Your timings are
    saved' while Design decisions (same project) said they need a re-align."""
    pd = make_project(tmp_path / 'p')   # no inputs fingerprint: stale
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await _fa_settled(pilot, app)
        text = str(app.screen.query_one('#instructions').render())
        assert 'saved' not in text
        assert 'out of date' in text and 'step 3' in text  # 0.10.0 Task 3: inputs is step 3 now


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
    # 0.9.0 Task 7: the copied prompt points the AI at the playbook's section 0 decisions
    assert 'Read' in text and 'follow it exactly' in text
    assert 'Section 0 lists what I already decided' in text and 'AskUserQuestion' not in text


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
    os.mkdir(os.path.join(pd, 'ai_graphics'))   # 0.10.0: 'check' is dim until ai_graphics/ exists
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


# ---- paid Claude session row (plan 2026-12-05 Task 3) -----------------------------------

from motion_pipeline import claude_session  # noqa: E402

CL_NEEDLES = [w[0].lower() for w in claude_session._KNOWN_WRAPPERS]


def _texts(screen):
    """Everything a user can read: labels, buttons, dropdown values and the job log."""
    from textual.widgets import Button, RichLog, Select, Static
    out = [str(w.render()) for w in screen.query(Static)]
    out += [str(b.label) for b in screen.query(Button)]
    out += [str(s.value) + ' ' + str(s.query_one('SelectCurrent').render()) for s in screen.query(Select)]
    out += [line.text for log in screen.query(RichLog) for line in log.lines]
    return out


async def _open_graphics(pilot, app):
    await pilot.pause()
    app.push_screen(GraphicsScreen())
    await pilot.pause()
    await _fa_settled(pilot, app)


@pytest.mark.asyncio
async def test_paid_row_shows_without_free_agents(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    monkeypatch.setattr(claude_session, 'available', lambda *a, **k: True)
    from textual.widgets import Button, Select
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        assert app.screen.query('#fa-install-hint')                  # free-agents really absent
        bar = app.screen.query_one('#cl-bar')
        assert bar.region.width > 0 and bar.region.height > 0         # laid out on screen
        assert app.screen.query_one('#cl-model', Select).value == 'opus'
        assert app.screen.query_one('#cl-effort', Select).value == 'max'
        btn = app.screen.query_one('#cl-launch', Button)
        assert str(btn.label) == 'Start Claude session' and btn.region.width > 0
        assert btn.styles.border_top[0] == 'round'                   # same frame as the free button
        assert any('Paid Claude session' in str(h.render()) for h in app.screen.query('.route-head'))
        assert not app.screen.query('#cl-install-hint')


@pytest.mark.asyncio
async def test_paid_row_hint_when_nothing_installed(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)   # conftest: no host launchers
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        assert not app.screen.query('#cl-launch') and not app.screen.query('#cl-model')
        hint = str(app.screen.query_one('#cl-install-hint').render())
        assert 'Claude Code is not installed' in hint and 'claude.com/claude-code' in hint


def _record_launch(monkeypatch, result=(True, 'Claude session started and replied'), gate=None):
    calls = []

    def fake(model, effort, project_dir, prompt, **kw):
        calls.append((model, effort, project_dir, prompt))
        if gate is not None:
            gate.wait(10)
        return result
    monkeypatch.setattr(claude_session, 'available', lambda *a, **k: True)
    monkeypatch.setattr(claude_session, 'launch', fake)
    return calls


async def _settle(pilot, cond, timeout=5.0):
    for _ in range(int(timeout / 0.05)):
        if cond():
            return
        await pilot.pause(0.05)
    raise AssertionError('condition never met')


@pytest.mark.asyncio
async def test_paid_launch_passes_selected_model_effort_and_project(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    calls = _record_launch(monkeypatch)
    from textual.widgets import Button, Select, Static
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        app.screen.query_one('#cl-model', Select).value = 'sonnet'
        app.screen.query_one('#cl-effort', Select).value = 'high'
        await pilot.pause()
        app.screen.query_one('#cl-launch', Button).press()
        await _settle(pilot, lambda: calls and 'replied' in str(app.screen.query_one('#status', Static).render()))
        model, effort, project, prompt = calls[0]
        assert (model, effort, project) == ('sonnet', 'high', pd)
        assert prompt == app.screen.hand_off_prompt()                  # the shared first prompt
        assert 'MOTION_GRAPHICS_PLAYBOOK.md' in prompt
        assert str(app.screen.query_one('#status', Static).render()) == 'Claude session started and replied'
        assert str(app.screen.query_one('#error', Static).render()) == ''
        assert app.screen.query_one('#cl-launch', Button).disabled is False   # re-enabled


@pytest.mark.asyncio
async def test_paid_failure_goes_to_the_error_line(tmp_path, monkeypatch):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    _record_launch(monkeypatch, result=(False, 'Claude session did not start — check the new Terminal window'))
    from textual.widgets import Button, Static
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        app.screen.query_one('#cl-launch', Button).press()
        await _settle(pilot, lambda: 'did not start' in str(app.screen.query_one('#error', Static).render()))
        assert str(app.screen.query_one('#status', Static).render()) == ''   # not shown as progress too


@pytest.mark.asyncio
async def test_paid_double_click_launches_once(tmp_path, monkeypatch):
    import threading
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    gate = threading.Event()
    calls = _record_launch(monkeypatch, gate=gate)
    from textual.widgets import Button
    app = MenuApp()
    app.project_dir = pd
    try:
        async with app.run_test(size=(120, 60)) as pilot:
            await _open_graphics(pilot, app)
            btn = app.screen.query_one('#cl-launch', Button)
            btn.press()
            await pilot.pause()
            assert btn.disabled is True                                # in flight: disabled
            btn.press()
            app.screen._launch_paid()                                  # even a direct second call
            await _settle(pilot, lambda: len(calls) >= 1)
            await pilot.pause(0.2)
            gate.set()
            await _settle(pilot, lambda: btn.disabled is False)
            assert len(calls) == 1
    finally:
        gate.set()


@pytest.mark.asyncio
async def test_paid_result_after_leaving_screen_does_not_raise(tmp_path, monkeypatch):
    import threading
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    gate = threading.Event()
    calls = _record_launch(monkeypatch, gate=gate)
    from textual.widgets import Button
    app = MenuApp()
    app.project_dir = pd
    try:
        async with app.run_test(size=(120, 60)) as pilot:
            await _open_graphics(pilot, app)
            app.screen.query_one('#cl-launch', Button).press()
            await _settle(pilot, lambda: len(calls) == 1)
            app.pop_screen()                                           # user leaves mid-launch
            await pilot.pause()
            gate.set()                                                 # the result lands late
            await pilot.pause(0.5)
            assert not isinstance(app.screen, GraphicsScreen)
    finally:
        gate.set()
    # run_test re-raises any exception the app hit; reaching here means none did


@pytest.mark.asyncio
async def test_paid_no_project_shows_error(monkeypatch):
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    calls = _record_launch(monkeypatch)
    from textual.widgets import Button, Static
    app = MenuApp()
    app.project_dir = None
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        app.screen.query_one('#cl-launch', Button).press()
        await pilot.pause(0.2)
        assert 'step 0' in str(app.screen.query_one('#error', Static).render())
        assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('rc,out', [
    (0, 'STARTED pid=1 session=s route=launcher lane=llmgw.example\nREPLIED transcript=/t\n'),
    (0, 'STARTED pid=1 session=s route=launcher lane=llmgw.example\n'),
    (1, 'NOT_STARTED: no new interactive session\n'),
    (1, 'STARTED pid=1 session=s route=launcher lane=llmgw.example\nNO_REPLY within 180s\n'),
    (2, 'bad arguments\n'),
])
async def test_graphics_screen_text_is_route_neutral(tmp_path, monkeypatch, rc, out):
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    calls = _record_launch(monkeypatch, result=claude_session.parse_rtc(rc, out))
    from textual.widgets import Button
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        app.screen.query_one('#cl-launch', Button).press()
        await _settle(pilot, lambda: calls and not app.screen.query_one('#cl-launch', Button).disabled)
        texts = _texts(app.screen)
        assert len(texts) > 5                                          # a real screen, not an empty one
        joined = '\n'.join(texts).lower()
        assert not [n for n in CL_NEEDLES if n in joined]
        assert 'lane=' not in joined and 'llmgw' not in joined and 'route=' not in joined
        assert 'opus' in joined                                        # the dropdown text IS scanned



@pytest.mark.asyncio
async def test_paid_row_does_not_take_the_initial_focus(tmp_path, monkeypatch):
    """The action list keeps the first focus (↑/↓ and Enter work as before) — the new row sits
    above it in the layout but must not steal focus from it."""
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    monkeypatch.setattr(claude_session, 'available', lambda *a, **k: True)
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(120, 60)) as pilot:
        await _open_graphics(pilot, app)
        await pilot.pause()
        assert app.screen.focused is not None and app.screen.focused.id == 'actions', app.screen.focused


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_fa_bar_does_not_push_paid_route_off_screen(tmp_path, monkeypatch, size):
    """0.9.1 Task 8: a Horizontal defaults to height 1fr, so #fa-bar stretched inside
    #fa-slot (height:auto) and pushed the paid route and the manual instructions off-screen."""
    from motion_pipeline import claude_session
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    monkeypatch.setattr(free_agents, 'models', lambda fa, env=None: [
        {'alias': 'nvidia-glm53', 'display': 'Z.ai GLM 5.3 Flash', 'tier': 'unknown',
         'key_ok': True, 'free': True}])
    monkeypatch.setattr(claude_session, 'available', lambda *a, **k: True)
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=size) as pilot:
        await _open_graphics(pilot, app)
        await pilot.pause(0.3)
        scr = app.screen
        # one bordered control row = 4 (stretched it was 63); the point is "content height, not 1fr"
        assert scr.query_one('#fa-bar').region.height <= 4, scr.query_one('#fa-bar').region
        assert scr.query_one('#cl-bar').region.height <= 4, scr.query_one('#cl-bar').region
        assert on_screen(app, scr.query_one('#cl-model')), '#cl-model not on screen'
        instr = scr.query_one('#instructions')
        w, h = scr.size
        assert instr.region.y < h and instr.region.bottom > 0, 'instructions pushed off-screen'
        if h >= 45:
            assert on_screen(app, instr), 'instructions not fully on screen'


@pytest.mark.asyncio
async def test_free_route_headline_is_plain_and_recommendation_sits_in_the_description(tmp_path, monkeypatch):
    """0.9.2 (user): '(recommended — runs on free inference)' moves out of the headline into the
    description underneath it."""
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    monkeypatch.setattr(free_agents, 'models', lambda fa, env=None: [
        {'alias': 'nvidia-glm53', 'display': 'Z.ai GLM 5.3 Flash', 'tier': 'unknown',
         'key_ok': True, 'free': True}])
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await _fa_settled(pilot, app)
        heads = [str(r.render()) for r in app.screen.query('.route-head')]
        assert 'Free-Agents Route:' in heads, heads
        assert not any('recommended' in h.lower() for h in heads), heads
        desc = str(app.screen.query_one('#fa-desc').render())
        assert desc.startswith('Recommended — runs on free inference.'), desc


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_a_long_model_name_does_not_wrap_the_model_dropdown(tmp_path, monkeypatch, size):
    """0.9.2 review (pty): 'Mistral Large 4 (Le Chonk)' wrapped inside the 22-wide dropdown, which grew
    to 4 rows and broke the bar's alignment with the effort dropdown and the launch button."""
    pd = make_project(tmp_path / 'p')
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: object())
    monkeypatch.setattr(free_agents, 'models', lambda fa, env=None: [
        {'alias': 'nvidia-nemotron', 'display': 'Nemotron 3 Ultra 550B (NVIDIA, fallback)',
         'tier': 'unknown', 'key_ok': True, 'free': True}])
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        await _fa_settled(pilot, app)
        heights = {w: app.screen.query_one(f'#{w}').region.height for w in ('fa-model', 'fa-effort', 'fa-launch')}
        assert heights['fa-model'] == heights['fa-effort'] == 3, heights
