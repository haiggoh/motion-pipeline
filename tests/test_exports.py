"""0.8.13 exports.py tests (plan 2026-12-01-motion-pipeline-0.8.13-export-versioning.md, Task 1):
input fingerprint, versioned export discovery, keep-both rename. Fixtures via projfix."""
import json
import os

from projfix import make_project

from motion_pipeline import exports


def _write_json(path, obj):
    with open(path, 'w') as f:
        json.dump(obj, f)


def _legacy_export(d, variant='default', with_masters=True, fingerprint=None):
    """A pre-0.8.13 export folder under <d>/renders/<variant>."""
    out = os.path.join(d, 'renders', variant)
    os.makedirs(out, exist_ok=True)
    if with_masters:
        open(os.path.join(out, 'scene_00_a.mov'), 'wb').write(b'fake master')
        open(os.path.join(out, f'{variant}_preview.mp4'), 'wb').write(b'fake preview')
        open(os.path.join(out, f'{variant}_sequence.xml'), 'w').write('<xmeml/>')
        _write_json(os.path.join(out, 'timeline.json'),
                    [{'scene': 'A', 'file': 'scene_00_a.mov', 'start': 0.0, 'end': 1.0,
                      'start_frame': 0, 'end_frame': 25}])
    info = {'rev': variant, 'parts': ['scene_00_a']}
    if fingerprint is not None:
        info['fingerprint'] = fingerprint
    _write_json(os.path.join(out, 'render_info.json'), info)
    return out


def test_changes_label_text_style_and_zones():
    old = {'project:text_style': 'a', 'project:zones': 'x'}
    new = {'project:text_style': 'b', 'project:zones': 'y'}
    assert exports.changes(old, new) == ['text animation', 'keep-out zones']


def test_changes_unknown_old():
    assert exports.changes(None, {'project:fps': 'x'}) == ['rendered before 0.8.13']


def test_changes_dedupes_labels_and_names_unknown_keys():
    old = {'project:vo': '', 'file:timing.json': 'a', 'project:custom_key': '1'}
    new = {'project:vo': 'x', 'file:timing.json': 'b', 'project:custom_key': '2'}
    assert exports.changes(old, new) == ['voice-over', 'timing / transcript', 'custom_key']


def test_fingerprint_moves_on_resolution_edit(tmp_path):
    d = make_project(tmp_path / 'p')
    fp1 = exports.fingerprint(d)
    pj = json.load(open(os.path.join(d, 'project.json')))
    pj['resolution'] = [1280, 720]
    _write_json(os.path.join(d, 'project.json'), pj)
    fp2 = exports.fingerprint(d)
    diff = sorted(k for k in fp2 if fp1.get(k) != fp2[k])
    assert diff == ['project:resolution'], diff
    assert fp1['app_version'] and fp1['hyperframes']


def test_fingerprint_ignores_generated_scene_html(tmp_path):
    d = make_project(tmp_path / 'p')
    src = os.path.join(d, 'src')
    os.makedirs(src)
    open(os.path.join(src, 'graphic.js'), 'w').write('// v1')
    fp1 = exports.fingerprint(d)
    open(os.path.join(src, 'scene_00_x.html'), 'w').write('<html>generated</html>')
    _write_json(os.path.join(src, 'scenes.json'), [{'file': 'scene_00_x.html'}])
    fp2 = exports.fingerprint(d)
    assert fp1['tree:src'] == fp2['tree:src']
    open(os.path.join(src, 'graphic.js'), 'w').write('// v2')
    assert exports.fingerprint(d)['tree:src'] != fp2['tree:src']


def test_latest_prefers_highest_version(tmp_path):
    d = make_project(tmp_path / 'p')
    for v in ('default', 'default_v1', 'default_v3'):
        os.makedirs(os.path.join(d, 'renders', v))
    assert exports.latest(d, 'default') == (os.path.join(d, 'renders', 'default_v3'), 3)
    assert exports.suffix(None) == '' and exports.suffix(3) == '_v3'
    d2 = make_project(tmp_path / 'q')
    assert exports.latest(d2, 'default') == (os.path.join(d2, 'renders', 'default'), None)


def test_state_orphaned_info_no_masters(tmp_path):
    d = make_project(tmp_path / 'p')
    _legacy_export(d, with_masters=False, fingerprint={'project:fps': 'foreign'})
    st = exports.state(d, 'default')
    assert st.has_masters is False and st.changed == [] and st.version is None


def test_state_legacy_export_counts_changed(tmp_path):
    d = make_project(tmp_path / 'p')
    _legacy_export(d)   # render_info.json without 'fingerprint'
    st = exports.state(d, 'default')
    assert st.has_masters is True
    assert st.changed == ['rendered before 0.8.13'], st.changed


def test_state_matching_fingerprint_not_changed(tmp_path):
    d = make_project(tmp_path / 'p')
    _legacy_export(d, fingerprint=exports.fingerprint(d))
    st = exports.state(d, 'default')
    assert st.changed == [], st.changed


def test_keep_both_renames_legacy_to_v1(tmp_path):
    d = make_project(tmp_path / 'pro ject')   # space in the project path (Review Focus 1)
    _legacy_export(d)
    new_dir, suf = exports.keep_both(d, 'default')
    assert (new_dir, suf) == (os.path.join(d, 'renders', 'default_v2'), '_v2')
    assert not os.path.exists(os.path.join(d, 'renders', 'default'))
    v1 = os.path.join(d, 'renders', 'default_v1')
    assert os.path.isfile(os.path.join(v1, 'scene_00_a_v1.mov'))
    assert os.path.isfile(os.path.join(v1, 'default_v1_preview.mp4'))
    assert os.path.isfile(os.path.join(v1, 'default_v1_sequence.xml'))
    tl = json.load(open(os.path.join(v1, 'timeline.json')))
    assert all(f['file'].endswith('_v1.mov') for f in tl), tl
    info = json.load(open(os.path.join(v1, 'render_info.json')))
    assert info['parts'] == ['scene_00_a_v1'], info
    xml = open(os.path.join(v1, 'default_v1_sequence.xml')).read()
    assert 'default_v1/scene_00_a_v1.mov' in xml, xml[:400]
    assert os.path.isdir(new_dir) and os.listdir(new_dir) == []


def test_keep_both_bumps_existing_version(tmp_path):
    d = make_project(tmp_path / 'p')
    for v in ('default_v1', 'default_v3'):
        os.makedirs(os.path.join(d, 'renders', v))
    new_dir, suf = exports.keep_both(d, 'default')
    assert (new_dir, suf) == (os.path.join(d, 'renders', 'default_v4'), '_v4')
    assert os.path.isdir(os.path.join(d, 'renders', 'default_v1'))
    assert os.path.isdir(os.path.join(d, 'renders', 'default_v3'))


# ---- Task 2b: test renders live under scratch/ and can be deleted safely ----

def test_test_render_dirs_lists_non_empty_scratch_dirs(tmp_path):
    d = make_project(tmp_path / 'p')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'12345')
    os.makedirs(os.path.join(d, 'scratch', 'test-render', 'empty'))   # empty -> not listed
    bg = os.path.join(d, 'scratch', 'bg-test')
    os.makedirs(bg)
    open(os.path.join(bg, 'x'), 'wb').write(b'12')
    ai = os.path.join(d, 'scratch', 'ai-test')
    os.makedirs(ai)
    open(os.path.join(ai, 'y'), 'wb').write(b'1')
    dirs = exports.test_render_dirs(d)
    assert (tr, 5) in dirs and (bg, 2) in dirs and (ai, 1) in dirs, dirs
    assert all('empty' not in p for p, _ in dirs)


def test_delete_test_renders_refuses_symlink_escape(tmp_path):
    d = make_project(tmp_path / 'p')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'x')
    outside = tmp_path / 'outside'
    outside.mkdir()
    open(outside / 'keep.txt', 'w').write('keep')
    os.symlink(str(outside), os.path.join(d, 'scratch', 'test-render', 'evil'))
    removed = exports.delete_test_renders(d)
    assert removed == [tr], removed
    assert not os.path.exists(tr)
    assert (outside / 'keep.txt').exists(), 'symlink target outside scratch/ must not be touched'


def test_delete_test_renders_refuses_symlinked_bg_test(tmp_path):
    """bg-test/ai-test are listed WITHOUT an islink filter, so delete's own realpath guard is
    the only thing between a symlinked bg-test and an outside dir (M1 finding)."""
    d = make_project(tmp_path / 'p')
    outside = tmp_path / 'outside'
    outside.mkdir()
    open(outside / 'keep.txt', 'w').write('keep')
    os.makedirs(os.path.join(d, 'scratch'))
    os.symlink(str(outside), os.path.join(d, 'scratch', 'bg-test'))
    removed = exports.delete_test_renders(d)
    assert removed == [], removed
    assert (outside / 'keep.txt').exists(), 'symlinked bg-test must be refused by the realpath guard'


def test_fingerprint_vo_file_is_content_hash_not_mtime(tmp_path):
    """M4: the VO fingerprint must be content-based — touching mtime of a byte-identical
    file must NOT read as 'voice-over changed'."""
    d = make_project(tmp_path / 'p')
    pj = json.load(open(os.path.join(d, 'project.json')))
    vo = os.path.join(d, 'vo.mp3')
    open(vo, 'wb').write(b'VO')
    pj['vo'] = 'vo.mp3'
    _write_json(os.path.join(d, 'project.json'), pj)
    fp1 = exports.fingerprint(d)
    os.utime(vo, (0, 0))          # same bytes, new mtime
    assert exports.fingerprint(d)['vo_file'] == fp1['vo_file']
    open(vo, 'wb').write(b'VO2')  # real change
    assert exports.fingerprint(d)['vo_file'] != fp1['vo_file']
