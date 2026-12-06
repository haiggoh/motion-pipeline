"""part 2 Part C Task 8: per-project ai_graphics/skills.json, the projects-wide
skills-used.json rebuilt on every playbook write, and the playbook's skills section."""
import json
import os
import re
import shutil

import pytest
from projfix import make_project

from motion_pipeline import config, playbook, project, render_cli, skills_registry


def _section(text, heading):
    m = re.search(rf'^## {re.escape(heading)}\n(.*?)(?=^## |\Z)', text, re.MULTILINE | re.DOTALL)
    assert m, f'no "## {heading}" section'
    return m.group(1)


def _skills(pd, skills):
    d = os.path.join(pd, 'ai_graphics')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'skills.json'), 'w') as f:
        json.dump(skills, f)


def _root(tmp_path):
    root = tmp_path / 'projects'
    root.mkdir()
    config.set_projects_root(str(root))
    return root


def test_load_project_skills_absent_ok_malformed_raises(tmp_path):
    pd = make_project(str(tmp_path / 'p'))
    assert skills_registry.load_project_skills(pd) == []
    _skills(pd, [{'name': 'x'}])          # missing "source"
    with pytest.raises(ValueError, match='skills\\.json'):
        skills_registry.load_project_skills(pd)


def test_rebuild_aggregates_two_projects(tmp_path):
    root = _root(tmp_path)
    a = make_project(str(root / 'Sevenone ADF — test'))
    b = make_project(str(root / 'P&G'))
    _skills(a, [{'name': 'gsap-flip', 'source': 'github 12k stars', 'used_for': 'card flips'}])
    _skills(b, [{'name': 'gsap-flip', 'source': 'github 12k stars', 'used_for': 'hero reveal'},
                {'name': 'chart-kit', 'source': 'npm 3k', 'used_for': 'bars'}])
    used = skills_registry.rebuild(str(root))
    assert used['gsap-flip'] == {'source': 'github 12k stars', 'projects': [
        {'project': 'P&G', 'used_for': 'hero reveal'},
        {'project': 'Sevenone ADF — test', 'used_for': 'card flips'}]}
    assert used['chart-kit']['projects'] == [{'project': 'P&G', 'used_for': 'bars'}]
    assert json.load(open(root / 'skills-used.json')) == used


def test_deleted_project_entries_persist(tmp_path):
    root = _root(tmp_path)
    gone = make_project(str(root / 'gone'))
    _skills(gone, [{'name': 'old-skill', 'source': 'web', 'used_for': 'x'}])
    skills_registry.rebuild(str(root))
    shutil.rmtree(gone)
    now = make_project(str(root / 'now'))
    _skills(now, [{'name': 'new-skill', 'source': 'web'}])
    used = skills_registry.rebuild(str(root))
    assert used['old-skill']['projects'] == [{'project': 'gone', 'used_for': 'x'}]
    assert used['new-skill']['projects'] == [{'project': 'now', 'used_for': ''}]


def test_malformed_project_is_skipped_not_fatal(tmp_path, capsys):
    root = _root(tmp_path)
    bad = make_project(str(root / 'bad'))
    d = os.path.join(bad, 'ai_graphics')
    os.makedirs(d)
    with open(os.path.join(d, 'skills.json'), 'w') as f:
        f.write('not json{')
    good = make_project(str(root / 'good'))
    _skills(good, [{'name': 's', 'source': 'web'}])
    used = skills_registry.rebuild(str(root))
    assert 's' in used and used['s']['projects'][0]['project'] == 'good'
    assert 'bad' not in {q['project'] for e in used.values() for q in e['projects']}
    assert 'bad' in capsys.readouterr().err


def test_rebuild_is_atomic(tmp_path, monkeypatch):
    root = _root(tmp_path)
    p = root / 'skills-used.json'
    original = '{"keep": {"source": "x", "projects": [{"project": "gone", "used_for": ""}]}}\n'
    p.write_text(original)

    def boom(*a, **k):
        raise OSError('disk full')
    monkeypatch.setattr(os, 'replace', boom)
    with pytest.raises(OSError):
        skills_registry.rebuild(str(root))
    assert p.read_text() == original          # the old file is byte-identical


def test_no_projects_root_skips_rebuild(tmp_path, monkeypatch):
    cfg = tmp_path / 'cfg'
    cfg.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))   # no config.json -> no projects_root
    assert config.projects_root() is None
    d = make_project(str(tmp_path / 'p'))
    text = open(playbook.write_playbook(d)).read()
    assert '## 11 Skills' in text
    assert not (tmp_path / 'skills-used.json').exists()


def test_playbook_lists_known_skills(tmp_path):
    root = _root(tmp_path)
    earlier = make_project(str(root / 'earlier'))
    _skills(earlier, [{'name': 'gsap-flip', 'source': 'github 12k stars', 'used_for': 'card flips'}])
    skills_registry.rebuild(str(root))
    d = make_project(str(root / 'now'))
    s11 = _section(open(playbook.write_playbook(d)).read(), '11 Skills')
    assert '`gsap-flip`' in s11 and '`earlier`' in s11
    used = json.load(open(root / 'skills-used.json'))
    assert used['gsap-flip']['projects'][0]['project'] == 'earlier'


@pytest.mark.parametrize('dec, has, lacks', [
    ('look-up', ['suggest 3–5', 'look up'], ['built-ins only']),
    (None, ['look up'], ['built-ins only']),
    ('built-ins', ['built-ins only', 'unless the user asks'], ['suggest 3–5']),
])
def test_skills_section_follows_decision(tmp_path, dec, has, lacks):
    root = _root(tmp_path)
    d = make_project(str(root / 'p'))
    p = project.load(d)
    if dec is not None:
        p['decisions'] = {'skills': dec}
    project.save(d, p)
    s11 = _section(open(playbook.write_playbook(d)).read(), '11 Skills')
    for h in has:
        assert h in s11, (dec, h, s11)
    for x in lacks:
        assert x not in s11, (dec, x, s11)


def test_check_graphics_validates_skills_json(tmp_path):
    pd = make_project(str(tmp_path / 'p'))
    _skills(pd, [{'name': 's', 'source': 'web'}])
    assert render_cli.main(['--check-graphics', pd]) == 0     # skills.json is not "unreferenced"
    _skills(pd, [{'name': 's'}])                              # missing source
    assert render_cli.main(['--check-graphics', pd]) == 3


def test_rebuild_leaves_an_unchanged_file_alone_but_writes_a_change(tmp_path):
    """0.9.1 (GLM review Minor 4 of 0.9.0): rebuild runs on every playbook write and every Graphics
    screen visit; with nothing changed it must not rewrite skills-used.json (backup/Finder noise)."""
    root = _root(tmp_path)
    a = make_project(str(root / 'a'))
    _skills(a, [{'name': 'gsap-flip', 'source': 'web', 'used_for': 'flips'}])
    skills_registry.rebuild(str(root))
    f = root / 'skills-used.json'
    before = os.stat(f)
    os.utime(f, ns=(before.st_atime_ns, before.st_mtime_ns - 5_000_000_000))   # 5 s in the past
    before = os.stat(f)
    skills_registry.rebuild(str(root))
    after = os.stat(f)
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns), 'unchanged file was rewritten'
    _skills(a, [{'name': 'gsap-flip', 'source': 'web', 'used_for': 'card flips'}])
    used = skills_registry.rebuild(str(root))
    assert json.load(open(f)) == used and used['gsap-flip']['projects'][0]['used_for'] == 'card flips'
