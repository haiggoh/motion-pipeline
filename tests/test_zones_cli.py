"""0.10.0 Task 3: keep-out zones and the background test leave the main menu (their screens
stay wired, so reviving a row is a one-line STEPS change), saved zones still reach the playbook
and the generated pages, and the AI sets zones through the CLI (--set-zone/--clear-zones) via
project.set_zone/clear_zones — never by editing project.json (project_AGENTS.md)."""
import json
import os
import re

import pytest
from projfix import make_project
from textual.widgets import Input, Static
from tui_probe import choose

from motion_pipeline import __main__, generate, playbook
from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen

MENU_KEYS = ['project', 'colours', 'fonts', 'inputs', 'design', 'graphics', 'render']


def zones_of(d):
    with open(os.path.join(d, 'project.json')) as f:
        return json.load(f)['zones']


def project_json_bytes(d):
    with open(os.path.join(d, 'project.json'), 'rb') as f:
        return f.read()


@pytest.mark.asyncio
async def test_menu_has_no_zones_or_bgtest_rows_but_screens_stay_wired(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)   # no project.json -> graphics gate closed, label says why
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen())
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        ids = [menu.get_option_at_index(i).id for i in range(menu.option_count)]
        assert 'zones' not in ids and 'bgtest' not in ids, ids
        assert [k for k, _ in STEPS] == MENU_KEYS, STEPS
        prompts = [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
        prompts = [p for p in prompts if p.strip()]   # spaced menu: blank separator rows
        assert prompts[0].startswith('0) ') and prompts[6].startswith('6) '), prompts
        assert prompts[-1] == 'Quit', prompts
        assert '(step 3)' in prompts[5], prompts[5]   # gated graphics row names the inputs step
        hint = str(app.screen.query_one('.hint', Static).render())
        assert '0-6 step' in hint, hint
        # reviving a row is a one-line STEPS change: the screens stay wired
        assert 'zones' in app.SCREENS and 'bgtest' in app.SCREENS
        from motion_pipeline.tui.zones_screen import ZonesScreen
        assert [a for a, _ in ZonesScreen.ACTIONS] == ['save', 'delete', 'view']


@pytest.mark.asyncio
async def test_zones_screen_still_working_via_helpers(tmp_path):
    d = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = d
    async with app.run_test(size=(100, 40)) as pilot:
        scr = app.SCREENS['zones']()
        app.push_screen(scr)
        await pilot.pause()
        scr.query_one('#section', Input).value = 'Welcome'
        scr.query_one('#rect', Input).value = '760,440,400,200'
        await choose(pilot, scr, 'save')
        await pilot.pause()
        assert zones_of(d) == [{'section': 'Welcome', 'rect': [760, 440, 400, 200], 'aspect': '16:9'}]


def test_saved_zones_still_reach_playbook_and_render(tmp_path):
    pd = make_project(tmp_path / 'p')
    p = json.load(open(os.path.join(pd, 'project.json')))
    p['zones'] = [{'section': 'Welcome', 'rect': [760, 440, 400, 200]}]
    json.dump(p, open(os.path.join(pd, 'project.json'), 'w'))
    generate.generate(pd)
    text = open(playbook.write_playbook(pd)).read()
    assert '- `Welcome`: [[760, 440, 400, 200]]' in text          # playbook zones_table
    scenes = json.load(open(os.path.join(pd, 'src', 'scenes.json')))
    page = next(s['file'] for s in scenes if s['name'] == 'Welcome')
    html = open(os.path.join(pd, 'src', page)).read()
    assert 'zones: [[760, 440, 400, 200]]' in html                 # MP.zones in the page


def test_cli_help_documents_zone_flags(capsys):
    """M4 review: assert on the SHIPPED --help output (the real entry point), not the USAGE
    constant — dropping epilog=USAGE would silently undocument the flags while the old test stayed green."""
    with pytest.raises(SystemExit) as ei:
        __main__.main(['--help'])
    assert ei.value.code == 0
    out = capsys.readouterr().out
    assert '--set-zone' in out and '--clear-zones' in out, out


def test_set_zone_cli_writes_validated_zone(tmp_path, capsys):
    d = make_project(tmp_path / 'p')
    rc = __main__.main(['--set-zone', d, '--section', 'Welcome', '--rect', '760,440,400,200'])
    assert rc == 0, capsys.readouterr().err
    assert zones_of(d) == [{'section': 'Welcome', 'rect': [760, 440, 400, 200], 'aspect': '16:9'}]
    # setting the same section again updates it, never duplicates
    rc = __main__.main(['--set-zone', d, '--section', 'Welcome', '--rect', '10,20,100,100'])
    assert rc == 0, capsys.readouterr().err
    assert zones_of(d) == [{'section': 'Welcome', 'rect': [10, 20, 100, 100], 'aspect': '16:9'}]


def test_set_zone_cli_refuses_bad_rect(tmp_path, capsys):
    d = make_project(tmp_path / 'p')
    before = project_json_bytes(d)
    rc = __main__.main(['--set-zone', d, '--section', 'Welcome', '--rect', '1900,0,100,100'])
    assert rc == 2, capsys.readouterr()
    assert 'outside the 1920×1080 frame' in capsys.readouterr().err
    assert project_json_bytes(d) == before                          # byte-unchanged


def test_set_zone_cli_refuses_unknown_section(tmp_path, capsys):
    d = make_project(tmp_path / 'p')
    before = project_json_bytes(d)
    rc = __main__.main(['--set-zone', d, '--section', 'Nope', '--rect', '10,20,100,100'])
    assert rc == 2
    assert 'Nope' in capsys.readouterr().err
    assert project_json_bytes(d) == before


@pytest.mark.parametrize('rect', ['a,b,c,d',    # non-integer rect
                                  '10,20,30',    # 3 values, not x,y,w,h
                                  '10,20,0,0'])  # w/h <= 0
def test_set_zone_cli_refuses_malformed_rect(tmp_path, capsys, rect):
    """QC M1 row C (trust boundary): every malformed rect exits 2 and leaves project.json
    byte-unchanged."""
    d = make_project(tmp_path / 'p')
    before = project_json_bytes(d)
    rc = __main__.main(['--set-zone', d, '--section', 'Welcome', '--rect', rect])
    assert rc == 2, capsys.readouterr()
    assert project_json_bytes(d) == before


@pytest.mark.parametrize('argv_tail', [['--rect', '10,20,100,100'],   # missing --section
                                       ['--section', 'Welcome']])     # missing --rect
def test_set_zone_cli_refuses_missing_args(tmp_path, capsys, argv_tail):
    """QC M1 row C: --set-zone without --section or --rect exits 2, byte-unchanged."""
    d = make_project(tmp_path / 'p')
    before = project_json_bytes(d)
    rc = __main__.main(['--set-zone', d] + argv_tail)
    assert rc == 2, capsys.readouterr()
    assert project_json_bytes(d) == before


def test_clear_zones_cli_removes_one_then_all(tmp_path, capsys):
    d = make_project(tmp_path / 'p')
    __main__.main(['--set-zone', d, '--section', 'Welcome', '--rect', '10,20,100,100'])
    __main__.main(['--set-zone', d, '--section', 'Explore', '--rect', '200,20,100,100'])
    rc = __main__.main(['--clear-zones', d, '--section', 'Welcome'])
    assert rc == 0, capsys.readouterr().err
    assert [z['section'] for z in zones_of(d)] == ['Explore']
    rc = __main__.main(['--clear-zones', d])
    assert rc == 0, capsys.readouterr().err
    assert zones_of(d) == []


def test_no_stale_step_numbers():
    """Review Focus 1: after the two rows leave the menu the keys are 0-6 — grep the package
    for `step N` / `N-M step`; every hit must match the new numbering."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pkg = os.path.join(root, 'motion_pipeline')
    singles, ranges = [], []
    for dirpath, _dirs, files in os.walk(pkg):
        if '__pycache__' in dirpath:
            continue
        for f in files:
            if not f.endswith(('.py', '.md')):
                continue
            text = open(os.path.join(dirpath, f)).read()
            rel = os.path.relpath(os.path.join(dirpath, f), root)
            for m in re.finditer(r'step ([0-9])', text, re.IGNORECASE):   # 0.10.0 QC M1: case-insensitive, 'Step 5' counts too
                singles.append((rel, int(m.group(1))))
            for m in re.finditer(r'([0-9])-([0-9]) step', text, re.IGNORECASE):
                ranges.append((rel, (int(m.group(1)), int(m.group(2)))))
    bad = [h for h in singles if h[1] > 6]
    assert not bad, f'stale step numbers (menu keys are 0-6 now): {bad}'
    assert all(r == (0, 6) for _f, r in ranges), f'stale step-range hints: {ranges}'
    app_src = open(os.path.join(pkg, 'tui', 'app.py')).read()
    assert '0-6 step' in app_src
