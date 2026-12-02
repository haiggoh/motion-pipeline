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
