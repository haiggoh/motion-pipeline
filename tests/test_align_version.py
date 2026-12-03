"""0.8.15 (user 2026-12-02: 'fix them at the source … I don't want to have to manually fix every
future project'): timing.json is the one derived file a project KEEPS between renders, and its
freshness fingerprint covered the inputs but not the aligner code. So 0.8.14's better lyric timing
never reached a project aligned before it. ALIGN_VERSION is part of the fingerprint, and a code
hash pins it: changing the alignment/parsing code without bumping ALIGN_VERSION fails the suite."""
import hashlib
import inspect
import json
import os

from motion_pipeline import align, align_whisper, transcript

# the code timing.json depends on: the whole transcript parser module (word ids/text), both
# aligners, and the placement constants (a changed BREAK_S/MIN_WORD_S changes timing too)
ALIGN_CODE = (transcript, align.align, align.estimate_timings, align.align_auto,
              align_whisper._norm, align_whisper._pairs, align_whisper.snap)


def _code_sha():
    text = ''.join(inspect.getsource(f) for f in ALIGN_CODE)
    text += repr((align_whisper.BREAK_S, align_whisper.MIN_WORD_S))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def test_aligner_code_change_requires_an_align_version_bump():
    got = _code_sha()
    assert align.ALIGN_SOURCE_SHA.get(align.ALIGN_VERSION) == got, (
        f'alignment code changed (sha {got}) — bump align.ALIGN_VERSION and record '
        f'ALIGN_SOURCE_SHA[{align.ALIGN_VERSION + 1}] = {got!r}, so every existing project '
        're-aligns on its next render instead of keeping timing from the old code')


def _project(tmp_path):
    from projfix import make_project
    d = make_project(tmp_path / 'p', 'p')
    from motion_pipeline import project
    p = project.load(d)
    t = os.path.join(d, 'timing.json')
    doc = json.load(open(t))
    doc['inputs'] = align.inputs_fingerprint(d, p)
    json.dump(doc, open(t, 'w'))
    return d, p


def test_timing_from_an_older_aligner_is_stale(tmp_path, monkeypatch):
    d, p = _project(tmp_path)
    assert align.timing_is_fresh(d, p)
    monkeypatch.setattr(align, 'ALIGN_VERSION', align.ALIGN_VERSION + 1)   # the code moved on
    assert not align.timing_is_fresh(d, p)


def test_timing_written_before_versioning_is_stale(tmp_path):
    """The user's real case: a 0.8.14-or-older timing.json — its fingerprint has no version."""
    d, p = _project(tmp_path)
    t = os.path.join(d, 'timing.json')
    doc = json.load(open(t))
    doc['inputs'] = align.inputs_fingerprint(d, p, _version=None)   # the pre-0.8.15 formula
    json.dump(doc, open(t, 'w'))
    assert not align.timing_is_fresh(d, p)
