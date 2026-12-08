"""part 2 Part A Task 2: upgrades.py — an ordered row table applied once per older project:
verified backup FIRST (byte-compared), then each pending row, then the mp_version stamp; a row
that raises restores the backup and leaves the stamp. ai_graphics/ and renders are never copied
or touched. Project folders use a space + non-ASCII name (Review Focus 2)."""
import filecmp
import json
import os
import re

import pytest
from projfix import make_project

from motion_pipeline import fonts, generate, project, transcript, upgrades

NAME = 'Sevenone ADF — test'


def _unstamped(tmp_path, with_pages=True):
    d = make_project(tmp_path / NAME, NAME)
    if with_pages:
        generate.generate(d)                     # writes src/scenes.json (rebuild-pages applies)
    p = json.load(open(os.path.join(d, 'project.json')))
    p.pop('mp_version', None)
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    return d


def _fonts_right(d):
    """New-shape fonts whose stored weights equal the faces' real weights (fonts row: no-op)."""
    p = project.load(d)
    p['fonts'] = fonts.normalise_fonts(p['fonts'], d)
    project.save(d, p)


def _plant_ai(d):
    os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
    open(os.path.join(d, 'ai_graphics', 'x.html'), 'w').write('<i>ai</i>')
    os.makedirs(os.path.join(d, 'renders'), exist_ok=True)
    open(os.path.join(d, 'renders', 'a.mov'), 'wb').write(b'mov')
    return open(os.path.join(d, 'ai_graphics', 'x.html'), 'rb').read()


def _ids(steps):
    return [s.id for s in steps]


def test_rows_are_never_newer_than_the_app():
    assert upgrades.STEPS, 'the table is empty'
    app = project.version_tuple(project.package_version())
    assert all(project.version_tuple(s.version) <= app for s in upgrades.STEPS), \
        [(s.id, s.version) for s in upgrades.STEPS]


def test_backup_is_byte_identical_and_excludes_ai_graphics(tmp_path):
    d = _unstamped(tmp_path)
    _plant_ai(d)
    b = upgrades.backup(d, 'unversioned')
    assert os.path.dirname(b) == os.path.join(d, 'backups')
    assert os.path.basename(b).startswith('pre-upgrade-unversioned-')
    assert not os.path.exists(os.path.join(b, 'ai_graphics'))
    assert not os.path.exists(os.path.join(b, 'renders'))
    copied = []
    for root, _dirs, files in os.walk(b):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), b)
            copied.append(rel)
            assert filecmp.cmp(os.path.join(b, rel), os.path.join(d, rel), shallow=False), rel
    for must in ('project.json', 'transcript_model.json', 'timing.json', 'scheme.json',
                 os.path.join('src', 'scenes.json')):
        assert must in copied, (must, copied)


def test_corrupt_backup_copy_aborts_before_any_row(tmp_path, monkeypatch):
    d = _unstamped(tmp_path)
    before = open(os.path.join(d, 'project.json'), 'rb').read()
    real = upgrades.shutil.copy2

    def corrupt(src, dst, *a, **k):
        real(src, dst, *a, **k)
        if os.path.basename(src) == 'timing.json':
            with open(dst, 'r+b') as f:
                f.write(b'X')                   # one byte differs
    monkeypatch.setattr(upgrades.shutil, 'copy2', corrupt)
    with pytest.raises(OSError, match='timing.json'):
        upgrades.backup(d, 'unversioned')
    r = upgrades.run(d)
    assert r.error and 'timing.json' in r.error, r
    assert r.applied == []
    assert open(os.path.join(d, 'project.json'), 'rb').read() == before   # nothing applied


def test_run_stamps_and_reports_both_rows(tmp_path):
    d = _unstamped(tmp_path)
    _fonts_right(d)
    p = project.load(d)
    p.pop('mp_version', None)
    p['fonts']['roles']['headline']['weight'] = 400        # stored 400 on the Bold (700) face
    project.save(d, p)
    r = upgrades.run(d)
    assert r.error is None, r.error
    assert r.from_version == 'unversioned' and r.to_version == project.package_version()
    assert os.path.isdir(r.backup_dir)
    after = project.load(d)
    assert after['fonts']['roles']['headline']['weight'] == 700
    assert after['mp_version'] == project.package_version()
    assert r.applied == ["Fonts: each role now uses its face's real weight",
                         'Chapters and pages rebuilt with the current splitter']


def test_legacy_fonts_shape_upgrades(tmp_path):
    d = _unstamped(tmp_path, with_pages=False)              # make_project's {'family': ...} shape
    assert 'fonts-real-weight' in _ids(upgrades.pending(d))
    r = upgrades.run(d)
    assert r.error is None, r.error
    roles = project.load(d)['fonts']['roles']
    assert {k: v['weight'] for k, v in roles.items()} == fonts.DEFAULT_WEIGHTS


def test_no_pending_stamps_without_backup(tmp_path):
    d = _unstamped(tmp_path, with_pages=False)
    _fonts_right(d)
    p = project.load(d)
    p.pop('mp_version', None)
    project.save(d, p)
    assert upgrades.pending(d) == []
    r = upgrades.run(d)
    assert r.backup_dir is None and r.applied == [] and r.error is None
    assert project.load(d)['mp_version'] == project.package_version()
    assert not os.path.exists(os.path.join(d, 'backups'))


def test_current_project_returns_none(tmp_path):
    d = make_project(tmp_path / NAME, NAME)                 # stamped by default_project
    assert upgrades.run(d) is None


def test_failing_row_restores_and_keeps_stamp(tmp_path, monkeypatch):
    d = _unstamped(tmp_path)
    ai_before = _plant_ai(d)
    before = open(os.path.join(d, 'project.json'), 'rb').read()
    src_before = open(os.path.join(d, 'src', 'scenes.json'), 'rb').read()

    def boom(pd, p):
        q = project.load(pd)
        q['wpm'] = 200
        project.save(pd, q)                      # mutate first, then fail
        raise RuntimeError('boom')
    monkeypatch.setattr(upgrades, 'STEPS', upgrades.STEPS + [upgrades.Step(
        version=upgrades.STEPS[0].version, id='boom', notice='never shown',
        applies=lambda pd, p: True, apply=boom)])
    r = upgrades.run(d)
    assert r.error and 'boom' in r.error, r
    assert open(os.path.join(d, 'project.json'), 'rb').read() == before
    assert open(os.path.join(d, 'src', 'scenes.json'), 'rb').read() == src_before
    assert 'mp_version' not in json.load(open(os.path.join(d, 'project.json')))
    assert open(os.path.join(d, 'ai_graphics', 'x.html'), 'rb').read() == ai_before
    assert os.path.isdir(r.backup_dir)


def test_ordinary_save_does_not_hide_pending_rows(tmp_path):
    d = _unstamped(tmp_path)
    assert upgrades.pending(d)
    project.save(d, project.load(d))             # any screen's Save in the new version
    assert upgrades.pending(d), 'a plain save stamped the project and hid its upgrade'


def test_adding_a_row_is_one_table_entry(tmp_path, monkeypatch):
    d = _unstamped(tmp_path)
    row = upgrades.Step(version=upgrades.STEPS[0].version, id='new-row', notice='n',
                        applies=lambda pd, p: True, apply=lambda pd, p: None)
    monkeypatch.setattr(upgrades, 'STEPS', upgrades.STEPS + [row])
    assert 'new-row' in _ids(upgrades.pending(d))


def test_version_compare_is_int_tuple_not_string(tmp_path):
    # '0.8.9' < '0.8.17' as int tuples but NOT lexicographically — a string-returning
    # version_tuple() would leave this legacy project permanently un-upgraded.
    d = _unstamped(tmp_path, with_pages=False)
    p = project.load(d)
    p['mp_version'] = '0.8.9'
    project.save(d, p)
    assert _ids(upgrades.pending(d)) == ['fonts-real-weight']


def test_pending_order_is_the_table_order(tmp_path):
    d = _unstamped(tmp_path)          # legacy fonts shape + src/scenes.json: both rows pending
    assert _ids(upgrades.pending(d)) == ['fonts-real-weight', 'rebuild-pages']


def test_stamp_exactly_current_has_nothing_pending(tmp_path):
    d = _unstamped(tmp_path, with_pages=False)
    p = project.load(d)
    p['mp_version'] = project.package_version()
    project.save(d, p)
    assert upgrades.pending(d) == []      # '<' must stay strict: at the current stamp nothing is pending


def test_rebuild_pages_row_reprepares_model_and_scenes(tmp_path):
    d = _unstamped(tmp_path)
    scenes = os.path.join(d, 'src', 'scenes.json')
    stale = '{"chapters": ["stale"]}'
    open(scenes, 'w').write(stale)
    open(os.path.join(d, 'transcript_model.json'), 'w').write('{}')
    r = upgrades.run(d)
    assert r.error is None, r.error
    assert open(scenes).read() != stale, 'rebuild-pages left the stale scenes.json in place'
    fresh = transcript.load(os.path.join(d, 'transcript.txt'))
    assert json.load(open(os.path.join(d, 'transcript_model.json'))) == fresh


def test_backup_copies_the_menu_owned_docs_and_stamp_format(tmp_path):
    d = _unstamped(tmp_path, with_pages=False)
    for doc in ('AGENTS.md', 'MOTION_GRAPHICS_PLAYBOOK.md'):
        open(os.path.join(d, doc), 'w').write(f'# {doc}\n')
    b = upgrades.backup(d, 'unversioned')
    assert re.fullmatch(r'pre-upgrade-unversioned-\d{8}-\d{6}', os.path.basename(b)), b
    copied = {os.path.relpath(os.path.join(r, f), b)
              for r, _ds, fs in os.walk(b) for f in fs}
    for doc in ('AGENTS.md', 'MOTION_GRAPHICS_PLAYBOOK.md', 'project.json', 'scheme.json'):
        assert doc in copied, (doc, sorted(copied))


# ---- 0.9.6 Task 4.5: the M1 QC gap pins (code is correct today; each test must bite) ----

def _tree_hash(root):
    import hashlib
    h = hashlib.sha256()
    for r, _ds, fs in os.walk(root):
        for f in sorted(fs):
            p = os.path.join(r, f)
            h.update(os.path.relpath(p, root).encode())
            h.update(open(p, 'rb').read())
    return h.hexdigest()


def test_successful_upgrade_leaves_ai_graphics_untouched(tmp_path):
    """M1 gap #2: hash the ai_graphics/ tree before and after a SUCCESSFUL run — a step
    writing into ai_graphics on the happy path must fail this."""
    d = _unstamped(tmp_path)
    _plant_ai(d)
    before = _tree_hash(os.path.join(d, 'ai_graphics'))
    r = upgrades.run(d)
    assert r.error is None, r.error
    assert _tree_hash(os.path.join(d, 'ai_graphics')) == before


def test_failing_row_that_creates_a_file_is_restored(tmp_path, monkeypatch):
    """M1 gap #4: a failing row that CREATES a file after the backup -> _restore removes it."""
    d = _unstamped(tmp_path)

    def boom(pd, p):
        open(os.path.join(pd, 'src', 'scenes2.json'), 'w').write('{}')   # create, then fail
        raise RuntimeError('boom')
    monkeypatch.setattr(upgrades, 'STEPS', upgrades.STEPS + [upgrades.Step(
        version=upgrades.STEPS[0].version, id='boom', notice='never shown',
        applies=lambda pd, p: True, apply=boom)])
    r = upgrades.run(d)
    assert r.error and 'boom' in r.error, r
    assert not os.path.exists(os.path.join(d, 'src', 'scenes2.json')), \
        '_restore did not remove the file the failing row created'


def test_rebuild_pages_never_calls_the_aligner(tmp_path, monkeypatch):
    """M1 gap #1b: rebuild-pages must not re-align (re-alignment is the render step's job).
    The fixture itself calls the aligner (projfix), so patch only AFTER _unstamped."""
    from motion_pipeline import align
    d = _unstamped(tmp_path)

    def no_align(*a, **k):
        raise AssertionError('rebuild-pages called the aligner')
    monkeypatch.setattr(align, 'estimate_timings', no_align)
    monkeypatch.setattr(align, 'save_timing', no_align)
    r = upgrades.run(d)
    assert r.error is None, r.error
    assert any('rebuilt' in n for n in r.applied), r.applied   # the row really ran
