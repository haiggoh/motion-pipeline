"""part 2 Part C Task 7: the playbook's section 0 is generated from the in-app decisions, the
first prompt agrees with it, the text-mode section follows the decision, the wrap-up asks before
deleting test renders, and the graphics step has no "Open the playbook" action."""
import re

import pytest
from projfix import make_project

from motion_pipeline import decisions, free_agents, playbook, project


def _pb(tmp_path, dec=None, name='p'):
    d = make_project(str(tmp_path / name))
    p = project.load(d)
    if dec is not None:
        p['decisions'] = dec
    project.save(d, p)
    return open(playbook.write_playbook(d)).read()


def _section(text, heading):
    m = re.search(rf'^## {re.escape(heading)}\n(.*?)(?=^## |\Z)', text, re.MULTILINE | re.DOTALL)
    assert m, f'no "## {heading}" section'
    return m.group(1)


def test_section0_lists_answers_and_other_verbatim(tmp_path):
    brief = 'hand-drawn chalk look, "like a lecture board" — no neon'
    text = _pb(tmp_path, {'style': 'bold-shapes', 'density': {'other': brief}})
    s0 = _section(text, '0 Decisions already made')
    assert '- Graphics style — genre — Bold shapes' in s0, s0   # 0.13: legacy id keeps its label
    assert f'- How many graphics — the user\'s own brief: "{brief}"' in s0, s0
    assert 'Start with questions' not in text


def test_section0_ask_only_lists_skipped(tmp_path):
    text = _pb(tmp_path, {'style': 'line-art'})
    s0 = _section(text, '0 Decisions already made')
    # the ASK block only — the style-conversation guidance below it names `style` on purpose
    ask = s0.split('Ask only these', 1)[1].split('Style conversation', 1)[0]
    assert '`density`' in ask and 'Key moments' in ask, ask
    assert '`style`' not in ask
    assert '`chapters`' not in ask and '`skills`' not in ask   # legacy ids are never asked


def test_nothing_skipped_says_ask_for_a_go(tmp_path):
    dec = {q.id: (q.options[0][0] if q.options else ['Welcome']) for q in decisions.questions()}
    s0 = _section(_pb(tmp_path, dec), '0 Decisions already made')
    assert 'Nothing skipped — summarise the plan and ask for a go.' in s0, s0


def test_sfx_none_does_not_ask_loudness(tmp_path):
    ask = _section(_pb(tmp_path, {'sfx': 'none'}), '0 Decisions already made').split('Ask only these', 1)[1]
    assert '`sfx_loudness`' not in ask and '`sfx`' not in ask


def test_no_decisions_asks_the_open_ones_and_states_the_defaults(tmp_path):
    """0.11.5: with nothing answered, the four ASKED questions are listed, and the two
    defaulted decisions (loudness, colour) are stated as defaults the AI may deviate from —
    so section 0 is never empty any more."""
    s0 = _section(_pb(tmp_path), '0 Decisions already made')
    ask = s0.split('Ask only these', 1)[1]
    for q in decisions.questions():
        assert f'`{q.id}`' in ask, (q.id, ask)
    made = s0.split('Ask only these', 1)[0]
    for qid in decisions.DEFAULTED_IDS:
        assert f'`{qid}`' not in ask, (qid, 'a defaulted decision must not be asked')
        assert decisions.DEFAULTED_DEFAULTS[qid] and 'default — deviate' in made, made


def test_prompt_and_section0_agree(tmp_path):
    text = _pb(tmp_path)
    assert '\n## 0 Decisions already made\n' in text
    prompt = free_agents.FIRST_PROMPT.format(playbook='X.md')
    assert prompt == ('Read X.md first and follow it exactly. Section 0 lists what I already decided '
                      'in the app — ask me only the questions it marks as skipped, then summarise and '
                      'ask for a go.')
    assert 'Ask only these' in _section(text, '0 Decisions already made')


def test_wrapup_asks_before_deleting_test_renders(tmp_path):
    s9 = _section(_pb(tmp_path), '10 Done criteria + hand back')
    assert ('Before handing back, ask the user whether to delete the test renders in scratch/ai-test/ '
            '— delete them only on a yes.') in s9, s9


@pytest.mark.parametrize('mode, has, lacks', [
    ('full', ['full text', 'no "text" key'], ['"keywords":', '"takeover":']),
    ('keywords', ['"keywords":'], ['"takeover":']),
    ('takeover', ['"takeover":', 'takeover'], ['"keywords":']),
    ('keywords-takeover', ['"keywords":', '"takeover":'], []),
])
def test_text_mode_section_follows_decision(tmp_path, mode, has, lacks):
    # 0.13.0 (D8): full/keywords mean "no takeovers" only with continuous density
    dec = {'text_mode': mode, **({'density': 'continuous'} if mode in ('full', 'keywords') else {})}
    s10 = _section(_pb(tmp_path, dec, name=mode), '11 Text modes and keep-out zones')
    for h in has:
        assert h in s10, (mode, h, s10)
    for x in lacks:
        assert x not in s10, (mode, x, s10)


def test_text_mode_skipped_or_other_explains_every_mode(tmp_path):
    for i, dec in enumerate((None, {'text_mode': {'other': 'only numbers on screen'}})):
        s10 = _section(_pb(tmp_path, dec, name=f'm{i}'), '11 Text modes and keep-out zones')
        assert '"keywords":' in s10 and '"takeover":' in s10, s10
    assert 'only numbers on screen' in s10


def test_free_launch_carries_new_prompt(tmp_path):
    class FA:
        launcher = '/opt/fa/bin/csl'
    inner, argv, prompt = free_agents.build_launch(FA(), 'gem', 'max', str(tmp_path), '/p/PLAY.md')
    assert 'Section 0 lists what I already decided in the app' in inner
    assert 'AskUserQuestion' not in inner and 'Begin with section 0' not in inner
    assert prompt in argv[-1]   # M4 review: the old disjunct was implied by the first — assert the prompt itself


@pytest.mark.asyncio
async def test_graphics_menu_has_no_open_playbook_row(tmp_path, monkeypatch):
    from motion_pipeline.tui.app import MenuApp
    from motion_pipeline.tui.graphics_screen import GraphicsScreen
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)
    app = MenuApp()
    app.project_dir = make_project(str(tmp_path / 'g'))
    async with app.run_test(size=(100, 40)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen())
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        rows = [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
        assert not any('Open the playbook' in r for r in rows), rows
        for want in ('Show the project folder in Finder', 'Copy the hand-off prompt', 'Check AI graphics'):
            assert any(want in r for r in rows), (want, rows)
        text = str(app.screen.query_one('#instructions').render())
        assert 'Copy the hand-off prompt' in text and 'project folder' in text
        assert 'open the playbook' not in text.lower() and 'edit the playbook' not in text.lower()
        assert 'and the playbook' not in text, text
