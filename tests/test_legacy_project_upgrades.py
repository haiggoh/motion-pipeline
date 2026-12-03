"""0.8.15 (user 2026-12-02: fix pitfalls at the source; 'I don't want to have to manually fix every
future project'): a project exactly as an OLDER version left it must keep working with the current
code — no manual edits. Built the way 0.8.14 wrote it: [tag] lines tokenised as words in one
'default' section, positional word ids, a timing.json without an aligner version, and an
AI-owned manifest anchored to 'default', to a former tag token and to a normal word (with SFX).
Any future change that breaks existing projects this way fails here, before it ships."""
import json
import os
import re

LYRICS = '[Intro]\nOh baby baby\n\n[Chorus]\nsing it loud tonight\n[Verse 1]\nwalk the road\n[Chorus]\nsing it loud again\n'


def _old_model(text):
    """The pre-0.8.15 transcript model: every token a word (tags too), ids positional."""
    words = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for tok in re.findall(r'[^\s*]+', line):
            words.append({'id': f'w{len(words)}', 'text': tok, 'section': 'default',
                          'emphasized': False, 'line': lineno})
    return {'sections': [{'name': 'default', 'char_start': 0}], 'words': words}


def _legacy_project(tmp_path):
    from projfix import make_project

    from motion_pipeline import align, project
    d = make_project(tmp_path / 'legacy', 'legacy')
    p = project.load(d)
    p.pop('vo', None)                       # no VO: estimated timing (no speech model needed)
    project.save(d, p)
    tfile = os.path.join(d, p.get('transcript') or 'transcript.txt')
    open(tfile, 'w').write(LYRICS)
    old = _old_model(LYRICS)
    json.dump(old, open(os.path.join(d, 'transcript_model.json'), 'w'))
    timing = align.estimate_timings(old, wpm=140)
    timing['inputs'] = align.inputs_fingerprint(d, p, _version=None)    # the 0.8.14 formula
    json.dump(timing, open(os.path.join(d, 'timing.json'), 'w'))
    g = os.path.join(d, 'ai_graphics')
    os.makedirs(os.path.join(g, 'sfx'), exist_ok=True)
    open(os.path.join(g, 'g.html'), 'w').write('<i></i>')
    open(os.path.join(g, 'sfx', 'hit.wav'), 'wb').write(b'RIFFfake')
    open(os.path.join(g, 'sfx', 'LICENSES.md'), 'w').write('sfx/hit.wav — Me — CC0\n')
    ids = {w['text']: w['id'] for w in reversed(old['words'])}           # first occurrence
    json.dump({'graphics': [
        {'id': 'bg', 'file': 'g.html', 'anchor': {'section': 'default'}, 'layer': 'below'},
        {'id': 'intro-hit', 'file': 'g.html', 'anchor': {'word': ids['[Intro]']}, 'layer': 'above',
         'sfx': [{'file': 'sfx/hit.wav', 'offset': 0.0}]},
        {'id': 'road', 'file': 'g.html', 'anchor': {'word': ids['road']}, 'layer': 'above'}]},
        open(os.path.join(g, 'manifest.json'), 'w'))
    return d, old, ids


def test_a_project_left_by_0_8_14_prepares_and_generates_unchanged(tmp_path, capsys):
    import glob

    from motion_pipeline import ai_layer, generate, render_cli, transcript
    d, old, ids = _legacy_project(tmp_path)
    manifest_before = open(os.path.join(d, 'ai_graphics', 'manifest.json')).read()
    render_cli.prepare_inputs(d)
    out = capsys.readouterr().out
    assert 'older aligner' in out, out                                # re-aligned once, and said so
    timing = json.load(open(os.path.join(d, 'timing.json')))
    assert all(w['end'] > w['start'] for w in timing['words'])
    new = transcript.load(os.path.join(d, 'transcript.txt'))
    oldw = {w['id']: w['text'] for w in old['words']}
    assert all(oldw[w['id']] == w['text'] for w in new['words'])      # no anchor moved
    os.makedirs(os.path.join(d, 'src'), exist_ok=True)
    open(os.path.join(d, 'src', 'scene_00_default-1.html'), 'w').write('<html>0.8.14 layout</html>')
    generate.generate(d)
    assert not os.path.exists(os.path.join(d, 'src', 'scene_00_default-1.html'))   # old layout gone
    pages = sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html')))
    assert pages and all('data-ai-id="bg"' in open(p).read() for p in pages)
    road_scene = [p for p in pages if 'data-ai-id="road"' in open(p).read()]
    assert len(road_scene) == 1 and ids['road'] in open(road_scene[0]).read()
    entries = ai_layer.load_manifest(d, new['words'])
    assert {e['id']: e['section'] for e in entries}['intro-hit'] == 'Intro'
    assert open(os.path.join(d, 'ai_graphics', 'manifest.json')).read() == manifest_before   # untouched
