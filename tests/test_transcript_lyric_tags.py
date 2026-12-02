"""0.8.15 (user 2026-12-02: lyric section tags 'hide them, keep as structure'; fix at the source):
a whole-line `[Chorus]` tag (the lyrics-site format) starts a section like `# Chorus` — it is
never an on-screen word, never timed, never sent to whisper as text. Repeats are numbered."""
import pytest

from motion_pipeline import transcript

LYRICS = '[Intro]\nOh baby\n\n[Chorus]\nsing it\n[Verse 1]\nwalk on\n[Chorus]\nsing again\n'


def test_whole_line_tags_are_sections_not_words():
    m = transcript.parse(LYRICS)
    assert [w['text'] for w in m['words']] == ['Oh', 'baby', 'sing', 'it', 'walk', 'on', 'sing', 'again']
    assert [s['name'] for s in m['sections']] == ['Intro', 'Chorus', 'Verse 1', 'Chorus 2']
    assert [w['section'] for w in m['words']] == ['Intro', 'Intro', 'Chorus', 'Chorus', 'Verse 1',
                                                 'Verse 1', 'Chorus 2', 'Chorus 2']


def test_no_bracket_tag_survives_as_a_word():
    m = transcript.parse('[Verse 1]\nla la\n  [Pre-Chorus]  \nhey\n')
    assert not [w for w in m['words'] if w['text'].startswith('[') or w['text'].endswith(']')], m['words']


def test_lyric_tags_round_trip_byte_equal():
    assert transcript.serialize(transcript.parse(LYRICS)) == LYRICS


def test_inline_brackets_stay_words():
    """Only a WHOLE-LINE tag is structure; brackets inside a sung line are left alone."""
    m = transcript.parse('I [laughs] know\n')
    assert [w['text'] for w in m['words']] == ['I', '[laughs]', 'know']


def test_hash_headings_still_refuse_duplicates():
    with pytest.raises(ValueError, match='duplicate section name'):
        transcript.parse('# A\nx\n# A\ny\n')


def test_tag_lines_keep_every_word_id_stable():
    """AI-owned files anchor graphics/SFX to word ids. Ids were positional over ALL tokens, so
    dropping the tag tokens would silently move every anchor ('w7' onto another word). A tag
    line still consumes the ids its tokens had: every word keeps the id it had before 0.8.15."""
    m = transcript.parse('[Intro]\nOh baby\n[Verse 1]\nla\n')
    assert [(w['text'], w['id']) for w in m['words']] == [('Oh', 'w1'), ('baby', 'w2'), ('la', 'w5')]


def test_legacy_default_section_anchor_still_resolves(tmp_path):
    """Before 0.8.15 a lyrics transcript had ONE section, 'default'; graphics anchored to it meant
    'the whole transcript'. With tags as sections there is no 'default' — the anchor must keep
    working (AI-owned files are never rewritten by the app) and cover every scene."""
    import json
    import os

    from motion_pipeline import ai_layer
    d = tmp_path / 'p'
    (d / 'ai_graphics').mkdir(parents=True)
    (d / 'ai_graphics' / 'g.html').write_text('<i></i>')
    (d / 'ai_graphics' / 'manifest.json').write_text(json.dumps(
        {'graphics': [{'id': 'bg', 'file': 'g.html', 'anchor': {'section': 'default'}, 'layer': 'below'}]}))
    words = transcript.parse(LYRICS)['words']
    (g,) = ai_layer.load_manifest(str(d), words)
    assert g['all_sections'] is True
    assert os.path.isfile(d / 'ai_graphics' / 'manifest.json')


def test_default_anchored_graphic_renders_in_every_scene_of_a_tagged_song(tmp_path):
    import glob
    import json
    import os

    from projfix import make_project

    from motion_pipeline import align, generate
    d = make_project(tmp_path / 'song', 'song')
    tfile = os.path.join(d, json.load(open(os.path.join(d, 'project.json'))).get('transcript') or 'transcript.txt')
    open(tfile, 'w').write(LYRICS)
    tr = transcript.load(tfile)
    open(os.path.join(d, 'transcript_model.json'), 'w').write(json.dumps(tr))
    align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
    open(os.path.join(d, 'ai_graphics', 'g.html'), 'w').write('<i></i>')
    open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w').write(json.dumps(
        {'graphics': [{'id': 'bg', 'file': 'g.html', 'anchor': {'section': 'default'}, 'layer': 'below'}]}))
    generate.generate(d)
    pages = sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html')))
    assert len(pages) >= 4, pages                                  # one+ scene per tag section
    missing = [os.path.basename(p) for p in pages if 'data-ai-id="bg"' not in open(p).read()]
    assert not missing, missing


def test_anchor_on_a_former_tag_word_resolves_to_its_section(tmp_path):
    """The user's manifest anchors a gong to 'w0' — which WAS the '[Intro]' token. After 0.8.15
    that id is structure, not a word: the anchor means 'the start of that tag's section'
    (graphic on the section card, SFX at the section start), never 'unknown word id'."""
    import json
    import os

    from motion_pipeline import ai_layer, audio_mux
    d = tmp_path / 'p'
    (d / 'ai_graphics' / 'sfx').mkdir(parents=True)
    (d / 'ai_graphics' / 'g.html').write_text('<i></i>')
    (d / 'ai_graphics' / 'sfx' / 'hit.wav').write_bytes(b'RIFFfake')
    (d / 'ai_graphics' / 'sfx' / 'LICENSES.md').write_text('sfx/hit.wav — Me — CC0\n')
    (d / 'ai_graphics' / 'manifest.json').write_text(json.dumps({'graphics': [
        {'id': 'hit-chorus', 'file': 'g.html', 'anchor': {'word': 'w3'}, 'layer': 'above',
         'sfx': [{'file': 'sfx/hit.wav', 'offset': 0.0}]}]}))
    model = transcript.parse(LYRICS)                 # w3 = the '[Chorus]' token before 0.8.15
    (d / 'transcript_model.json').write_text(json.dumps(model))
    (g,) = ai_layer.load_manifest(str(d), model['words'])
    assert g['section'] == 'Chorus' and g['element'] == 'card-Chorus', g
    os.makedirs(d / 'src')
    (d / 'src' / 'scenes.json').write_text(json.dumps([
        {'index': 0, 'name': 'Intro 1', 'chapter': 'Intro', 'start': 0.0, 'end': 2.0, 'file': 'a.html'},
        {'index': 1, 'name': 'Chorus 1', 'chapter': 'Chorus', 'start': 2.0, 'end': 4.0, 'file': 'b.html'}]))
    timing = {'words': [{'id': w['id'], 'start': 0.5 * k, 'end': 0.5 * k + 0.4}
                        for k, w in enumerate(model['words'])]}
    (cue,) = audio_mux.sfx_cues(str(d), timing, model)
    assert cue['time'] == 2.0, cue                   # the Chorus section start, not 0.0
