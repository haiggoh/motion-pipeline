"""0.13.3: the four minors the 0.13 final review deferred, each RED against v0.13.2 first."""
import json
import os

import pytest
import test_design_screen as tds
from projfix import make_project
from textual.widgets import RadioButton, RadioSet
from tui_probe import on_screen

from motion_pipeline import ai_layer, decisions, generate, playbook, render_cli
from motion_pipeline.tui.design_screen import DesignScreen


# F5 — a commercially usable entry whose licence names a non-commercial part leads with the
# permission, so a weak model reading the line does not stop at "CC BY-NC"
def test_nc_licence_line_leads_with_the_commercial_permission(monkeypatch):
    rows = [e for e in playbook.load_catalogue('skills_catalogue')
            if playbook._NONCOMMERCIAL.search(e['licence'])]
    assert rows, 'planted positive: the shipped catalogue has an NC-with-permission entry'
    for e in rows:
        assert e.get('commercial_use'), (e['name'], e['licence'])   # the conjunct is live data
    for e in rows:
        for short in (True, False):
            line = playbook._entry_line(e, short=short)
            nc = playbook._NONCOMMERCIAL.search(line).start()
            assert 'commercial films allowed' in line[:nc], line
    # the conjunct itself: an NC entry with NO quoted permission must NOT be granted one. The
    # live catalogue has only NC+permission rows, so this pair is planted (dropping the
    # `e.get('commercial_use')` conjunct left the old test green).
    nc_with = {'name': 'NC-With', 'repo_or_url': 'https://example.test/a', 'licence': 'CC BY-NC 4.0',
               'what': 'x', 'commercial_use': 'commercial films allowed for anything you make'}
    nc_only = dict(nc_with, name='NC-Only', repo_or_url='https://example.test/b',
                   commercial_use=None)
    monkeypatch.setattr(playbook, 'load_catalogue',
                        lambda name: [nc_with, nc_only] if name == 'skills_catalogue' else [])
    for short in (True, False):
        assert 'commercial films allowed' in playbook._entry_line(nc_with, short=short)
        line = playbook._entry_line(nc_only, short=short)
        assert 'commercial films allowed' not in line, line
        assert 'CC BY-NC' in line, line          # its licence still shows, just ungranted


# F6 — --stills before step 3 saved timings: a clean exit 2, never a traceback
def test_stills_without_timing_json_exits_2_with_a_message(tmp_path, capsys):
    d = make_project(str(tmp_path / 'p'))
    generate.generate(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    os.remove(os.path.join(d, 'timing.json'))
    assert render_cli._render_test_stills(d, 'w1', scenes) == 2
    assert 'timing.json' in capsys.readouterr().err


# waypoint motion-pipeline-a-malformed — a non-string keywords pick is a clean ValueError
@pytest.mark.parametrize('bad', [{'from': 'w0', 'to': 'w3'}, ['w0'], 3, None, 3.5])
def test_malformed_keyword_pick_is_a_clean_error(tmp_path, bad):
    d = make_project(str(tmp_path / 'p'))
    os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
    with open(os.path.join(d, ai_layer.MANIFEST), 'w') as f:
        json.dump({'graphics': [], 'text': {'keywords': [bad]}}, f)
    words = json.load(open(os.path.join(d, 'transcript_model.json')))['words']
    with pytest.raises(ValueError) as ei:
        ai_layer.load_text_picks(d, words)
    msg = str(ei.value)
    assert 'text.keywords' in msg, msg
    # the NEW branch, not the pre-existing "unknown word id" one: 3/3.5 are hashable and used
    # to reach that older error, so without this line only bad0/bad1 really pin the guard
    assert 'word id strings' in msg, (msg, bad)
    assert repr(bad) in msg, (msg, bad)          # the offending value is named


# reviewer's ruling dispute — EVERY page's labels (the genre page holds the 55-char ones) wrap
# and stay fully visible at 80x24, not only page 1
@pytest.mark.parametrize('qid', [q.id for q in decisions.questions()])
async def test_every_page_labels_fully_visible_at_80x24(tmp_path, qid):
    app, _d = tds._app_with_project(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page(qid)
        await tds._wait_page(scr, pilot, qid)
        q = next(q for q in decisions.questions() if q.id == qid)
        rs = scr.query_one('#options', RadioSet)
        btns = list(rs.query(RadioButton))
        for preset, label in q.options:
            rb = rs.query_one(f'#opt-{preset}', RadioButton)
            lines = rb.label.plain.splitlines()
            # the rendered label must BE the source label (the old assertion compared the label
            # to itself and could never fail)
            assert ''.join(lines).replace(' ', '') == label.replace(' ', ''), \
                (qid, preset, rb.label.plain, label)
            if len(label) > rb.region.width:
                assert len(lines) >= 2, (qid, preset, label)
            assert rb.region.height == len(lines), (qid, preset, rb.region, len(lines))
            assert rb.region.width >= max(len(ln) for ln in lines), (qid, preset)
        # on screen at BOTH ends, not only the last choice: without the focus() that scrolls the
        # options into view, the first choice is what falls off the top
        assert on_screen(app, scr.query_one('#actions')), (qid, 'actions off-screen at 80x24')
        assert on_screen(app, btns[0]), (qid, 'first choice off-screen at 80x24')
        assert on_screen(app, btns[-1]), (qid, 'last choice off-screen at 80x24')
        # goto_page must reset the vertical scroll: a page entered with a stale offset hides the
        # first option above the fold (a `scroll_end`-style mutant below pins this)
        page = scr.query_one('#page')
        assert page.scroll_offset.y == 0, (qid, 'stale vertical scroll', page.scroll_offset.y)
