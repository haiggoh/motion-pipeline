"""Task 22 tests (plan 2026-11-16): the menu-owned MOTION_GRAPHICS_PLAYBOOK.md is rendered with
LIVE project facts (resolution, palette hex, scene row, word id, check command with the real
project path) and is REGENERATED on every write — a hand edit is overwritten; the project's
AGENTS.md lists it as menu-owned."""
import json
import os

from projfix import make_project

from motion_pipeline import generate, playbook
from motion_pipeline.scheme import derive_palette, resolve_variant


def test_playbook_has_live_facts(tmp_path):
    pd = make_project(tmp_path / 'p')
    generate.generate(pd)
    out = playbook.write_playbook(pd)
    assert out == os.path.join(pd, 'MOTION_GRAPHICS_PLAYBOOK.md')
    assert os.path.isfile(out)
    text = open(out).read()
    p = json.load(open(os.path.join(pd, 'project.json')))
    W, H = p['resolution']
    assert f'frame {W}x{H} at {p["fps"]} fps' in text                     # resolution + fps, live
    pal = derive_palette(resolve_variant(pd, 'default'))
    assert any(h in text for h in pal.values())                           # a palette hex
    scenes = json.load(open(os.path.join(pd, 'src', 'scenes.json')))
    assert scenes[0]['name'] in text                                      # a scene row
    words = json.load(open(os.path.join(pd, 'transcript_model.json')))['words']
    assert any(w['id'] in text for w in words)                            # a word id
    assert f'motion-pipeline --check-graphics {pd}' in text               # check command, real path
    assert f'motion-pipeline --render-test {pd}' in text                  # render-test command


def test_playbook_regenerated_not_hand_edited(tmp_path):
    pd = make_project(tmp_path / 'p')
    generate.generate(pd)
    out = playbook.write_playbook(pd)
    with open(out, 'a') as f:
        f.write('\n# HAND EDIT — must be overwritten\n')
    playbook.write_playbook(pd)
    assert '# HAND EDIT' not in open(out).read()                          # regenerated, byte-level
    agents = open(os.path.join(pd, 'AGENTS.md')).read()
    assert 'MOTION_GRAPHICS_PLAYBOOK.md' in agents                        # listed as menu-owned


def test_playbook_sections_present(tmp_path):
    pd = make_project(tmp_path / 'p')
    generate.generate(pd)
    text = open(playbook.write_playbook(pd)).read()
    # 0.9.0 Part C: section 0 is generated from the in-app decisions; sections 10 (text modes)
    # and 11 (skills) were added by Tasks 7-8; 0.11.5 inserted the storyboard as section 1, so
    # every later section number moved up by one (skills is now §12)
    for h in ('## 0 Decisions already made', '## 1 Read the text first', '## 2 The three zones',
              '## 3 Files and manifest', '## 4 The page API + mp_lib', '## 5 Timing rules',
              '## 6 Layout rules', '## 7 Determinism rules', '## 8 Sound design',
              '## 9 Check your work', '## 10 Done criteria + hand back',
              '## 11 Text modes and keep-out zones', '## 12 Skills'):
        assert h in text, h


def test_playbook_explains_chapters_vs_pages(tmp_path):
    """0.8.3 (6e): the playbook explains chapters (motion graphics) vs pages (text animation),
    '#chapter' anchors resolving to the chapter's first page, and page-name anchors."""
    pd = make_project(tmp_path / 'p')
    generate.generate(pd)
    text = open(playbook.write_playbook(pd)).read()
    assert '## Chapters vs pages (0.8.3)' in text
    assert "MP.at('#Intro')` = chapter start" in text
    assert "'#default 2'" in text
    agents = open(os.path.join(pd, 'AGENTS.md')).read()
    assert 'CHAPTERS' in agents and '`<chapter> 1..N`' in agents


def test_playbook_has_zones_and_manifest_entries(tmp_path):
    pd = make_project(tmp_path / 'p')
    p = json.load(open(os.path.join(pd, 'project.json')))
    p['zones'] = [{'section': 'Welcome', 'rect': [760, 440, 400, 200]}]
    json.dump(p, open(os.path.join(pd, 'project.json'), 'w'))
    words = json.load(open(os.path.join(pd, 'transcript_model.json')))['words']
    w = next(w for w in words if w['section'] == 'Welcome')
    ag = os.path.join(pd, 'ai_graphics')
    os.makedirs(ag)
    open(os.path.join(ag, 'pulse.js'), 'w').write('window.__pulse = 1;\n')
    json.dump({'graphics': [{'id': 'pulse', 'file': 'pulse.js', 'anchor': {'word': w['id']},
                             'layer': 'below'}]}, open(os.path.join(ag, 'manifest.json'), 'w'))
    generate.generate(pd)
    text = open(playbook.write_playbook(pd)).read()
    assert '[760, 440, 400, 200]' in text        # live zone rect in the zones table
    assert '`pulse`' in text                     # live manifest entry listed


# ---- 0.10.0 Task 7.1 (RED until 7.2): style skill hints, consented look-up, conversational brief ----

def _pb7(tmp_path, dec=None):
    from motion_pipeline import project
    pd = make_project(tmp_path / 'p7')
    if dec is not None:
        p = project.load(pd)
        p['decisions'] = dec
        project.save(pd, p)
    return open(playbook.write_playbook(pd)).read()


def test_style_hint_reaches_playbook(tmp_path):
    """The chosen style's skill hint must reach the rendered playbook (the AI reads it there)."""
    text = _pb7(tmp_path, {'style': '3d-lowpoly'})
    # 0.13.0 (D11): hints are catalogue rows — legacy 3d-lowpoly maps to the 3d genre
    assert 'https://github.com/CloudAI-X/threejs-skills' in text, 'style hint missing from the playbook'


def test_skill_lookup_needs_two_consents(tmp_path):
    """§12 carries both consent questions, and no install instruction precedes them."""
    text = _pb7(tmp_path)
    s11 = text.split('## 12 Skills', 1)[1]
    may, per_find = 'May I look up skills', 'Use it?'
    assert may in s11 and per_find in s11, s11
    assert s11.index(may) < s11.index(per_find), 'consent (a) must precede consent (b)'
    assert 'install' not in s11[:s11.index(per_find)].lower(), 'nothing may be installed before the per-find yes'


def test_playbook_has_no_skills_question_in_ask_list(tmp_path):
    """The legacy 'skills' decision is never asked: it must not appear in section 0's ask list."""
    text = _pb7(tmp_path)     # no decisions at all: every question is skipped
    s0 = text.split('## 0 Decisions already made', 1)[1].split('## 1', 1)[0]
    ask = s0.split('Ask only these', 1)[1]
    assert '`skills`' not in ask and 'Skills memory' not in ask, ask


def test_playbook_builds_on_answers_rule_present(tmp_path):
    """Phrase-level check: the playbook tells the AI to build on answers already given (copy whose
    delivery IS the text)."""
    text = _pb7(tmp_path, {'style': 'bold-shapes', 'density': 'key-moments'})
    assert 'build on the answers already given' in text.lower(), 'conversation rule missing'
