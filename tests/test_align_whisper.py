"""Task 17 tests (plan 2026-11-16): whisper engine — no download; a fake whisper-cli writes the
recorded fixture (tests/fixtures/whisper_ojf_sample.json). U2 probe NOT run (needs the user's
model-download permission); the parser is pinned to that fixture instead."""
import json
import os

import pytest

from motion_pipeline import align, align_whisper

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures',
                       'whisper_ojf_sample.json')

TR_WORDS = [{'id': 'w0', 'text': 'Das', 'section': 'S'},
            {'id': 'w1', 'text': 'ist', 'section': 'S'},
            {'id': 'w2', 'text': 'ein', 'section': 'S'},
            {'id': 'w3', 'text': 'Test.', 'section': 'S'},
            {'id': 'w4', 'text': 'Zweiter', 'section': 'S'},
            {'id': 'w5', 'text': 'Satz', 'section': 'S'},
            {'id': 'w6', 'text': 'hier.', 'section': 'S'}]

CLASSICAL = {'sections': {'S': 0.0},
             'words': [{'id': f'w{i}', 'start': 0.0 + i * 0.3, 'end': 0.3 + i * 0.3}
                       for i in range(7)]}


def test_snap_matches_transcript_words(tmp_path):
    rec = json.load(open(FIXTURE))['words']
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x' * 100)
    doc = align_whisper.snap(rec, TR_WORDS, CLASSICAL, str(model))
    align = doc['words']
    # matched words take the recognised times
    assert abs(align[0]['start'] - 1.0) < 1e-6
    assert abs(align[3]['end'] - 1.94) < 1e-6
    assert 'unmatched (placed between matches) for 0 words' in doc['method']
    assert 'sha256' in doc['method'][:40]


def test_snap_places_a_trailing_unmatched_run_after_the_last_match(tmp_path):
    """0.8.14: unmatched words used to take the classical (reading-pace) times, which lag a
    song and were clamped onto one instant. A trailing run now follows the last matched word
    at natural pace — after it, never zero-length."""
    rec = json.load(open(FIXTURE))['words'][:2]  # recognise only 'Das ist'
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    doc = align_whisper.snap(rec, TR_WORDS, CLASSICAL, str(model))
    assert 'unmatched (placed between matches) for 5 words' in doc['method']
    w = doc['words']
    assert abs(w[2]['start'] - w[1]['end']) < 1e-6                  # right after 'ist'
    assert all(x['end'] > x['start'] for x in w[2:]), w[2:]
    assert abs((w[2]['end'] - w[2]['start']) - 0.3) < 1e-6          # classical pace (0.3 s/word)
    align.validate_timing({'source': 'x', 'method': 'm', 'sections': {}, 'words': w})


def test_auto_falls_back_without_engine(tmp_path, monkeypatch):
    monkeypatch.delenv('MP_WHISPER_CLI', raising=False)
    monkeypatch.delenv('MP_WHISPER_MODEL', raising=False)
    monkeypatch.setenv('HOME', str(tmp_path))  # no fnm pin / models in this HOME
    if os.path.exists(os.path.expanduser('~/.local/share/fnm')):
        pytest.skip('fnm pin present on this machine')
    assert align_whisper.find_engine() is None  # no cli on PATH, no model -> auto uses classical


def test_explicit_whisper_without_engine_fails_named(tmp_path, monkeypatch):
    monkeypatch.delenv('MP_WHISPER_CLI', raising=False)
    monkeypatch.delenv('MP_WHISPER_MODEL', raising=False)
    monkeypatch.setenv('HOME', str(tmp_path))
    from motion_pipeline import align
    tr = {'sections': [{'name': 'S'}], 'words': TR_WORDS}
    with pytest.raises(align_whisper.Missing, match='speech model — install it in step 3'):  # 0.10.0 Task 3: inputs is step 3 now
        align.align_auto('/no/audio.wav', tr, {'aligner': 'whisper'})


def test_bad_model_env_fails_loudly(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_WHISPER_MODEL', str(tmp_path / 'nope.bin'))
    with pytest.raises(ValueError, match='MP_WHISPER_MODEL'):
        align_whisper.find_engine()


@pytest.mark.parametrize('suffix', ['.json', '.ojf.json'])  # whisper.cpp 1.9.6 writes <of>.json
def test_transcribe_parses_recorded_fixture(tmp_path, suffix):
    """A fake whisper-cli writes the recorded -ojf fixture; the parser reads word times. The
    output name changed upstream (user 2026-11-30: 1.9.6 writes <of>.json, older <of>.ojf.json)."""
    fake = tmp_path / 'whisper-cli'
    fake.write_text('#!/bin/bash\n'
                    'base=""\n'
                    'while [ $# -gt 0 ]; do case "$1" in -of) base="$2"; break;; esac; shift; done\n'
                    f'cp "{FIXTURE}" "$base{suffix}"\n')
    fake.chmod(0o755)
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    rec = align_whisper.transcribe(str(fake), str(model), '/tmp/vo.wav', 'de', 'Das ist ein Test.')
    assert len(rec) == 7 and rec[0]['text'] == 'Das' and abs(rec[0]['start'] - 1.0) < 1e-6


def test_transcribe_parses_whisper_196_transcription_layout(tmp_path):
    """whisper.cpp 1.9.6 -ojf: one segment per word under 'transcription' (offsets in ms, special
    tokens as empty-text segments). Fixture = REAL 1.9.6 output of `say "This is a test of the
    timing."` (user 2026-11-30: 'exit 1' in Transcript + voiceover)."""
    fixture = os.path.join(os.path.dirname(FIXTURE), 'whisper_196_transcription_sample.json')
    fake = tmp_path / 'whisper-cli'
    fake.write_text('#!/bin/bash\n'
                    'while [ $# -gt 0 ]; do case "$1" in -of) base="$2"; break;; esac; shift; done\n'
                    f'cp "{fixture}" "$base.json"\n')
    fake.chmod(0o755)
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    rec = align_whisper.transcribe(str(fake), str(model), '/tmp/vo.wav', 'en', 'x')
    assert [w['text'] for w in rec] == ['This', 'is', 'our', 'test', 'of', 'the', 'timing.']
    assert rec[0]['start'] == 0.0 and abs(rec[0]['end'] - 0.33) < 1e-9
    assert abs(rec[-1]['start'] - 1.52) < 1e-9 and abs(rec[-1]['end'] - 2.0) < 1e-9


def test_transcribe_without_output_file_raises_a_readable_error(tmp_path):
    fake = tmp_path / 'whisper-cli'
    fake.write_text('#!/bin/bash\necho "some whisper log line" >&2\n')   # rc 0, writes nothing
    fake.chmod(0o755)
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    with pytest.raises(ValueError, match='no JSON output'):
        align_whisper.transcribe(str(fake), str(model), '/tmp/vo.wav', 'de', 'x')


# ---- Task 18 (spec B4): the speech model installs itself (sha256-pinned, no network in tests) ----

def _fake_model(tmp_path, monkeypatch, content=b'fake-model-bytes'):
    import hashlib
    src = tmp_path / 'fake.bin'
    src.write_bytes(content)
    monkeypatch.setattr(align_whisper, 'MODEL_SHA256', hashlib.sha256(content).hexdigest())
    monkeypatch.setattr(align_whisper, 'MODEL_SIZE', len(content))
    return src


def test_ensure_model_places_file_atomically(tmp_path, monkeypatch):
    src = _fake_model(tmp_path, monkeypatch)
    mdir = str(tmp_path / 'models')
    seen = []
    out = align_whisper.ensure_model(mdir, url='file://' + str(src),
                                     progress=lambda d, t: seen.append((d, t)))
    assert out == os.path.join(mdir, 'ggml-base.bin')
    assert os.path.isfile(out) and open(out, 'rb').read() == b'fake-model-bytes'
    assert not os.path.exists(out + '.part')
    assert seen and seen[-1][0] == seen[-1][1]   # progress reached 100%


def test_ensure_model_bad_sha_deletes_part_and_names_hashes(tmp_path, monkeypatch):
    src = _fake_model(tmp_path, monkeypatch, content=b'wrong')
    monkeypatch.setattr(align_whisper, 'MODEL_SHA256', '0' * 64)
    mdir = str(tmp_path / 'models')
    with pytest.raises(ValueError) as ei:
        align_whisper.ensure_model(mdir, url='file://' + str(src))
    assert 'sha256' in str(ei.value) and '0' * 64 in str(ei.value)
    assert not os.path.exists(os.path.join(mdir, 'ggml-base.bin.part'))
    assert not os.path.exists(os.path.join(mdir, 'ggml-base.bin'))


def test_ensure_model_existing_file_not_rehashed(tmp_path, monkeypatch):
    _fake_model(tmp_path, monkeypatch)
    mdir = str(tmp_path / 'models')
    os.makedirs(mdir)
    dst = os.path.join(mdir, 'ggml-base.bin')
    dst_bytes = b'x' * align_whisper.MODEL_SIZE   # right size, WRONG sha — must still be accepted
    open(dst, 'wb').write(dst_bytes)
    out = align_whisper.ensure_model(mdir, url='file:///nonexistent/unreachable')
    assert out == dst and open(dst, 'rb').read() == dst_bytes   # unreachable url never opened


def test_ensure_model_bad_mp_model_url_is_loud(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_MODEL_URL', 'ftp://x')
    with pytest.raises(ValueError, match='MP_MODEL_URL'):
        align_whisper.ensure_model(str(tmp_path / 'm'), url=None)


def test_ensure_model_explicit_url_beats_env(tmp_path, monkeypatch):
    """Review finding: an explicit url argument must win over MP_MODEL_URL."""
    src = _fake_model(tmp_path, monkeypatch)
    monkeypatch.setenv('MP_MODEL_URL', 'file:///nonexistent/env-url')
    out = align_whisper.ensure_model(str(tmp_path / 'm'), url='file://' + str(src))
    assert open(out, 'rb').read() == b'fake-model-bytes'   # the explicit url was used


# ---- PR #3 salvage (install without Homebrew): OS trust store for the model download, and a
# standalone whisper-cli source build (whisper-cli is an EXAMPLES target; EXAMPLES=OFF fails) ----

def test_ssl_context_falls_back_to_default_without_truststore(monkeypatch):
    import ssl
    import sys
    monkeypatch.setitem(sys.modules, 'truststore', None)   # import truststore -> ImportError
    ctx = align_whisper._ssl_context()
    assert type(ctx) is ssl.SSLContext   # ssl.create_default_context(), not a truststore ctx


def test_ssl_context_prefers_truststore_when_importable(monkeypatch):
    import ssl
    import sys
    import types
    class FakeCtx(ssl.SSLContext):
        pass
    monkeypatch.setitem(sys.modules, 'truststore', types.SimpleNamespace(SSLContext=FakeCtx))
    assert isinstance(align_whisper._ssl_context(), FakeCtx)


def test_https_download_uses_the_trust_store_ssl_context(monkeypatch):
    """HTTPS model downloads use _ssl_context() (the OS trust store via truststore: works behind
    TLS-inspecting proxies). 0.9.1 moved the download off urllib.request.urlopen onto _open_url,
    so this observes the context the HTTPS connection actually receives; connect() is stubbed
    before any socket opens, so nothing touches the network."""
    import http.client
    import ssl
    import urllib.error
    marker = ssl.create_default_context()
    monkeypatch.setattr(align_whisper, '_ssl_context', lambda: marker)
    seen = {}

    class Stop(Exception):
        pass

    def connect(self):
        seen['context'] = self._context
        seen['host'] = self.host
        raise Stop

    monkeypatch.setattr(http.client.HTTPSConnection, 'connect', connect)
    with pytest.raises((Stop, urllib.error.URLError)):
        align_whisper._open_url('https://models.mp-test.invalid/ggml-base.bin')
    assert seen.get('host') == 'models.mp-test.invalid'
    assert seen['context'] is marker


def test_ensure_cli_cmake_builds_example_target_standalone(tmp_path, monkeypatch):
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: None)
    monkeypatch.setattr(align_whisper, 'WHISPER_CACHE_BIN', str(tmp_path / 'bin'))
    monkeypatch.setattr(align_whisper.shutil, 'which',
                        lambda name: '/fake/cmake' if name == 'cmake' else None)
    calls = []

    class R:
        returncode = 0
        stderr = ''

    def fake_run(argv, **_kw):
        calls.append(list(argv))
        if '--build' in argv:   # build step: materialise the binary the code then copies
            built = os.path.join(argv[2], 'bin', 'whisper-cli')
            os.makedirs(os.path.dirname(built), exist_ok=True)
            open(built, 'wb').write(b'bin')
        return R()

    monkeypatch.setattr(align_whisper.subprocess, 'run', fake_run)
    out = align_whisper.ensure_cli()
    assert out == os.path.join(str(tmp_path / 'bin'), 'whisper-cli') and os.path.isfile(out)
    configure = next(c for c in calls if '-S' in c)
    assert '-DWHISPER_BUILD_EXAMPLES=ON' in configure   # whisper-cli lives in examples/
    assert '-DBUILD_SHARED_LIBS=OFF' in configure       # binary is copied out of the build tree
    assert '-DWHISPER_BUILD_TESTS=OFF' in configure


# --- 0.8.14: repeated choruses + instrumental breaks (user's sung project: 114/355 matched) ---
def _words(tokens, t0, dur=0.4):
    return [{'text': t, 'start': round(t0 + k * dur, 3), 'end': round(t0 + (k + 1) * dur, 3)}
            for k, t in enumerate(tokens)]


def _tr(tokens):
    return [{'id': f'w{k}', 'text': t, 'section': 'S'} for k, t in enumerate(tokens)]


def _classical(n, dur=0.43):
    return {'sections': {'S': 0.0},
            'words': [{'id': f'w{k}', 'start': k * dur, 'end': (k + 1) * dur} for k in range(n)]}


CHORUS = 'sing it loud and sing it clear the night is ours the light is near'.split()
VERSE = 'walking down the empty road i count the stars above me'.split()


def test_snap_repeated_chorus_does_not_jump_to_the_last_repeat(tmp_path):
    """difflib grabbed the longest identical block — the LAST clean chorus — and paired the
    transcript's FIRST chorus with it, throwing away everything recognised in between (the
    user's song: 268 recognised tokens dropped, 114/355 matched). A misheard verse sits where
    whisper heard SOMETHING: its words go there, not onto one instant."""
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    tokens = CHORUS + VERSE + CHORUS
    noisy_first = list(CHORUS)
    noisy_first[3], noisy_first[9] = 'end', 'hours'            # two misheard words in chorus 1
    misheard_verse = 'walk in town the empire rode high come the starts of love we'.split()
    rec = _words(noisy_first, 10.0) + _words(misheard_verse, 20.0) + _words(CHORUS, 30.0)
    doc = align_whisper.snap(rec, _tr(tokens), _classical(len(tokens)), str(model))
    w = doc['words']
    assert abs(w[0]['start'] - 10.0) < 1e-6, w[0]               # chorus 1 at the FIRST repeat
    assert abs(w[len(CHORUS) + len(VERSE)]['start'] - 30.0) < 1e-6   # chorus 2 at the last one
    verse = w[len(CHORUS):len(CHORUS) + len(VERSE)]
    assert verse[0]['start'] >= 20.0 - 1e-6 and verse[-1]['end'] <= 20.0 + 0.4 * 14 + 1e-6, verse
    assert all(x['end'] > x['start'] for x in w), [x for x in w if x['end'] <= x['start']][:3]
    align.validate_timing({'source': 'x', 'method': 'm', 'sections': {}, 'words': w})


def test_snap_unmatched_run_skips_an_instrumental_break(tmp_path):
    """Unmatched words between two matched ones are spread over the gap — but across a long
    gap (an instrumental break) they sit at natural pace right BEFORE the next matched word,
    never drifting through the break, and never zero-length."""
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    tokens = VERSE[:5] + ['la', 'la', 'la', 'la'] + VERSE[5:]
    rec = _words(VERSE[:5], 10.0) + _words(VERSE[5:], 40.0)     # 'la' x4 not recognised; 28 s gap
    doc = align_whisper.snap(rec, _tr(tokens), _classical(len(tokens)), str(model))
    run = doc['words'][5:9]
    assert all(x['end'] > x['start'] for x in run), run
    assert run[0]['start'] > 30.0, run                           # not right after 12.0, not spread
    assert run[-1]['end'] <= 40.0 + 1e-6, run
    short = VERSE[:5] + ['la', 'la'] + VERSE[5:]
    rec2 = _words(VERSE[:5], 10.0) + _words(VERSE[5:], 13.0)     # 1 s gap: spread evenly over it
    w2 = align_whisper.snap(rec2, _tr(short), _classical(len(short)), str(model))['words'][5:7]
    assert abs(w2[0]['start'] - 12.0) < 1e-6 and abs(w2[1]['end'] - 13.0) < 1e-6, w2


def test_snap_run_with_no_gap_gets_a_minimum_length_and_pushes_later_words(tmp_path):
    """0.8.14: a line the transcript repeats but whisper heard once sits between two matched
    words with NO time gap (user's song: 15 words at 59.88 s). Each word gets >= MIN_WORD_S;
    the following words move later keeping their own length, and the push dissolves at a gap."""
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    tokens = VERSE[:4] + ['still', 'believe', 'still'] + VERSE[4:]
    rec = _words(VERSE[:4], 10.0) + _words(VERSE[4:8], 11.6) + _words(VERSE[8:], 30.0)  # no gap at 11.6
    w = align_whisper.snap(rec, _tr(tokens), _classical(len(tokens)), str(model))['words']
    assert all(x['end'] - x['start'] >= align_whisper.MIN_WORD_S - 1e-6 for x in w), \
        [x for x in w if x['end'] - x['start'] < align_whisper.MIN_WORD_S][:3]
    assert abs(w[-1]['start'] - (30.0 + 0.4 * (len(VERSE) - 9))) < 1e-6   # push gone after the gap
    align.validate_timing({'source': 'x', 'method': 'm', 'sections': {}, 'words': w})


def test_snap_a_matched_word_whisper_reported_with_no_duration_gets_the_minimum(tmp_path):
    """0.8.15 full render of the user's song: 'me' (w64) matched a recognised token whose start
    == end (59.91) — a zero-length word on screen. MIN_WORD_S applies to matched words too."""
    model = tmp_path / 'ggml-base.bin'
    model.write_bytes(b'x')
    rec = _words(VERSE[:6], 10.0)
    rec[3] = dict(rec[3], end=rec[3]['start'])                  # whisper: zero-duration token
    w = align_whisper.snap(rec, _tr(VERSE[:6]), _classical(6), str(model))['words']
    assert all(x['end'] - x['start'] >= align_whisper.MIN_WORD_S - 1e-6 for x in w), w
    align.validate_timing({'source': 'x', 'method': 'm', 'sections': {}, 'words': w})


# ---- K8: TLS trust goes through the vendored tls kit (inject once, fail-open) ----

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_vendored_tls_inject_called_once_at_import_and_idempotent():
    """2f: align_whisper loads lib/tls/tls_trust.py BY PATH and calls inject() once at import;
    a second call is a no-op (the kit patches ssl exactly once)."""
    import subprocess
    import sys
    code = (
        'import os, sys, types\n'
        'calls = []\n'
        'fake = types.ModuleType("truststore")\n'
        'fake.inject_into_ssl = lambda: calls.append(1)\n'
        'fake.SSLContext = object\n'
        'sys.modules["truststore"] = fake\n'
        'from motion_pipeline import align_whisper as aw\n'
        'assert aw._tls.__file__ == os.path.join(sys.argv[1], "lib", "tls", "tls_trust.py"), \\\n'
        '    aw._tls.__file__\n'
        'assert calls == [1], calls\n'
        'assert aw._tls.inject() is True and calls == [1]\n'
        'print("OK")\n'
    )
    r = subprocess.run([sys.executable, '-c', code, ROOT], capture_output=True, text=True)
    assert r.returncode == 0 and 'OK' in r.stdout, r.stderr


def test_vendored_tls_inject_fails_open_when_truststore_is_missing():
    """2f: without truststore, inject() returns False and never raises."""
    import subprocess
    import sys
    code = (
        'import sys\n'
        'sys.modules["truststore"] = None\n'   # import truststore -> ImportError
        'from motion_pipeline import align_whisper as aw\n'
        'assert aw._tls.inject() is False\n'
        'print("OK")\n'
    )
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert r.returncode == 0 and 'OK' in r.stdout, r.stderr


def test_vendored_tls_inject_that_raises_never_crashes_import():
    """Review 2026-12-14 (K8): the import-time inject() is fail-open — a raising
    truststore.inject_into_ssl (platform skew, a bad shim) must not crash the importer;
    the default context is used instead (verification never disabled)."""
    import subprocess
    import sys
    code = (
        'import sys, types\n'
        'def boom():\n'
        '    raise RuntimeError("boom")\n'
        'fake = types.ModuleType("truststore")\n'
        'fake.inject_into_ssl = boom\n'
        'fake.SSLContext = object\n'
        'sys.modules["truststore"] = fake\n'
        'from motion_pipeline import align_whisper as aw\n'   # must not raise
        'assert aw._tls is not None, "the kit still loads; only the inject was swallowed"\n'
        'print("OK")\n'
    )
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert r.returncode == 0 and 'OK' in r.stdout, r.stderr


def test_corrupt_vendored_kit_file_never_crashes_import():
    """Review 2026-12-14 (K8): a corrupt lib/tls/tls_trust.py must fail open like a
    missing one — align_whisper is imported by entry points, not only downloads."""
    import subprocess
    import sys
    code = (
        'import sys\n'
        'import motion_pipeline.util as u\n'
        'def boom(name, rel):\n'
        '    raise RuntimeError("corrupt kit file")\n'
        'u.load_kit_module = boom\n'
        'from motion_pipeline import align_whisper as aw\n'   # must not raise
        'assert aw._tls is None\n'
        'assert aw._ssl_context() is None\n'
        'print("OK")\n'
    )
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert r.returncode == 0 and 'OK' in r.stdout, r.stderr


def test_ssl_context_delegates_to_the_vendored_tls_kit(monkeypatch):
    import types
    marker = object()
    monkeypatch.setattr(align_whisper, '_tls',
                        types.SimpleNamespace(client_context=lambda cafile=None: marker))
    assert align_whisper._ssl_context() is marker
