"""0.11.7 (user 2026-12-16, klosterfrau: "whisper medium, but still wasn't quite happy with the
accuracy of many of the word timings"). Measured: whisper.cpp prompted with the transcript's first
120 words hallucinated the opening window ("Runde ist das Schöne, das Beste ...") — 112/230 words
matched, every one of the first 118 placed by interpolation. Unprompted: 230/230. On the song
project the prompt HELPS (medium 290 vs 255 of 342), so it is not simply dropped: a prompted run
that leaves words unmatched is re-run unprompted, and the better-matched result is kept."""
import pytest
from test_whisper_medium import _models

from motion_pipeline import align, align_whisper

WORDS = ['eine', 'marke', 'kann', 'man', 'erkennen', 'an', 'ihrer', 'farbe',
         'doch', 'wirklich', 'starke', 'marken', 'können', 'mehr', 'sie', 'berühren']
TR = {'sections': [{'name': 'S'}],
      'words': [{'id': f'w{i}', 'text': t, 'section': 'S'} for i, t in enumerate(WORDS)]}


def _rec(tokens):
    return [{'text': t, 'start': i * 0.5, 'end': i * 0.5 + 0.4} for i, t in enumerate(tokens)]


def _run(tmp_path, monkeypatch, heard_prompted, heard_plain):
    _models(tmp_path, monkeypatch, 'ggml-base.bin')
    calls = []

    def fake_transcribe(cli, model, wav, lang, prompt, progress_pct=None):
        calls.append(prompt)
        return _rec(heard_prompted if prompt else heard_plain)

    classical = {'words': [{'start': i * 0.5, 'end': i * 0.5 + 0.4} for i in range(len(WORDS))],
                 'sections': ['S']}
    monkeypatch.setattr(align, 'align', lambda a, t: classical)
    monkeypatch.setattr(align.subprocess, 'run', lambda *a, **k: type('R', (), {'returncode': 0})())
    monkeypatch.setattr(align_whisper, 'transcribe', fake_transcribe)
    out = align.align_auto('/no/audio.wav', TR, {'aligner': 'whisper'})
    return out, calls


def _matched(out):
    return sum(w['confidence'] > 0.5 for w in out['words'])


def test_hallucinated_prompted_run_is_replaced_by_the_unprompted_run(tmp_path, monkeypatch):
    garbage = ['runde', 'ist', 'das', 'schöne'] * 2 + WORDS[8:]      # first half never heard
    out, calls = _run(tmp_path, monkeypatch, garbage, WORDS)
    assert len(calls) == 2 and calls[0] and calls[1] == ''
    assert _matched(out) == len(WORDS)


def test_a_fully_matched_prompted_run_is_not_repeated(tmp_path, monkeypatch):
    out, calls = _run(tmp_path, monkeypatch, WORDS, [])
    assert len(calls) == 1
    assert _matched(out) == len(WORDS)


@pytest.mark.parametrize('plain', [WORDS[:4], []])
def test_the_prompted_run_is_kept_when_the_unprompted_one_matches_fewer(tmp_path, monkeypatch, plain):
    prompted = WORDS[:12] + ['la', 'la', 'la', 'la']                  # song-like: 12/16 heard
    out, calls = _run(tmp_path, monkeypatch, prompted, plain)
    assert len(calls) == 2
    assert _matched(out) == 12
