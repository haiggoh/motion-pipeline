"""align_whisper.py — optional whisper.cpp speech-model engine, snapped to the transcript
(Task 17). Engine found live (never hardcoded); no model is ever downloaded by tests — the
U2 probe needs the user's permission and pins the whisper.cpp -ojf JSON layout."""
import difflib
import hashlib
import os
import re
import shutil
import subprocess
import tempfile

from .util import load_json, load_kit_module

# K8: the TLS shim is the vendored tls kit (lib/tls/tls_trust.py, door-kit managed — never
# hand-edited). inject() runs once at import: it makes `ssl` use the OS trust store and returns
# False (fail-open, never raises) when truststore is not importable.
# review 2026-12-14: a corrupt kit file or a raising inject() must never crash the
# importer — fail open exactly like the base's try/except around inject_into_ssl.
try:
    _tls = load_kit_module('motion_pipeline_vendored_tls', os.path.join('tls', 'tls_trust.py'))
except Exception:
    _tls = None
if _tls is not None:
    try:
        _tls.inject()
    except Exception:
        pass


class Missing(Exception):
    pass


WHISPER_SRC_TAG = 'b5907'   # newest whisper.cpp tag with release assets (2026-11-22)
WHISPER_CACHE_BIN = os.path.join(os.path.expanduser('~'), '.cache', 'motion-pipeline', 'bin')


def find_cli():
    """The whisper-cli binary or None. MP_WHISPER_CLI (set-but-missing fails loudly), PATH,
    or the app's own cache bin (what ensure_cli installs for non-Homebrew users, spec B4
    fallback)."""
    cli_env = os.environ.get('MP_WHISPER_CLI')
    if cli_env:
        if not (os.path.isfile(cli_env) and os.access(cli_env, os.X_OK)):
            raise ValueError(f'MP_WHISPER_CLI is set but is not an executable: {cli_env}')
        return cli_env
    found = shutil.which('whisper-cli')
    if found:
        return found
    cached = os.path.join(WHISPER_CACHE_BIN, 'whisper-cli')
    if os.path.isfile(cached) and os.access(cached, os.X_OK):
        return cached
    return None


def find_engine(model='base'):
    """(cli, model) or None. MP_WHISPER_CLI or whisper-cli on PATH; MP_WHISPER_MODEL, else in
    MP_MODELS_DIR / ~/.cache/motion-pipeline/models: model='medium' -> ggml-medium.bin only;
    'base' -> the newest ggml-*.bin EXCEPT medium (0.9.0: one medium download must not move
    every base project onto it). Set-but-missing env vars fail loudly naming them."""
    cli = find_cli()
    if not cli:
        return None
    mdir_env = os.environ.get('MP_MODELS_DIR')
    if mdir_env and not os.path.isdir(mdir_env):
        raise ValueError(f'MP_MODELS_DIR is set but is not a directory: {mdir_env}')
    mdir = mdir_env or os.path.join(os.path.expanduser('~'), '.cache', 'motion-pipeline', 'models')
    model_env = os.environ.get('MP_WHISPER_MODEL')
    if model_env:
        if not os.path.isfile(model_env):
            raise ValueError(f'MP_WHISPER_MODEL is set but is not a file: {model_env}')
        return cli, model_env
    if os.path.isdir(mdir):
        if model == 'medium':
            p = os.path.join(mdir, MEDIUM_NAME)
            return (cli, p) if os.path.isfile(p) else None
        models = sorted((f for f in os.listdir(mdir)
                         if f.startswith('ggml-') and f.endswith('.bin') and f != MEDIUM_NAME),
                        key=lambda f: os.path.getmtime(os.path.join(mdir, f)))
        if models:
            return cli, os.path.join(mdir, models[-1])
    return None


_PP_RE = re.compile(r'progress = (\d+)%')   # observed 2026-11-21: whisper_print_progress_callback: progress = 100%


def transcribe(cli, model, wav16k, language, prompt, progress_pct=None):
    """Run whisper-cli and return [{text, start, end}] — the -ojf JSON layout is pinned by the
    recorded fixture tests/fixtures/whisper_ojf_sample.json (U2 probe when the user allows).
    With -pp, whisper's stderr progress lines are parsed and reported via progress_pct(pct)."""
    with tempfile.TemporaryDirectory() as td:
        base = os.path.join(td, 'out')
        cmd = [cli, '-m', model, '-l', language or 'auto', '-ml', '1', '-sow', '-ojf',
               '-tp', '0', '-tpi', '0', '-bs', '5', '-bo', '5', '-np', '-pp',
               '--prompt', prompt, '-f', wav16k, '-of', base]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        stderr_tail = []
        for line in proc.stderr:
            stderr_tail.append(line)
            if len(stderr_tail) > 50:
                stderr_tail.pop(0)
            m = _PP_RE.search(line)
            if m and progress_pct:
                progress_pct(int(m.group(1)))
        rc = proc.wait(timeout=3600)
        if rc != 0:
            raise ValueError(f'whisper-cli failed ({rc}): {"".join(stderr_tail)[-300:]}')
        # -ojf output name changed upstream: whisper.cpp 1.9.6 writes <of>.json, older <of>.ojf.json
        out = next((base + s for s in ('.json', '.ojf.json') if os.path.isfile(base + s)), None)
        if out is None:
            raise ValueError(f'whisper-cli wrote no JSON output ({base}.json / .ojf.json): '
                             f'{"".join(stderr_tail)[-300:]}')
        data = load_json(out)
    words = data.get('words')
    if words is None and isinstance(data.get('segments'), list):  # segment-word layouts
        words = [w for s in data['segments'] for w in s.get('words', [])]
    if words is None and isinstance(data.get('transcription'), list):
        # whisper.cpp 1.9.6: with -ml 1 one segment per word, offsets in ms; special tokens
        # ([_BEG_] …) arrive as empty-text segments
        words = [{'text': s['text'], 'start': s['offsets']['from'] / 1000.0,
                  'end': s['offsets']['to'] / 1000.0}
                 for s in data['transcription'] if str(s.get('text', '')).strip()]
    if not isinstance(words, list):
        raise ValueError(f'whisper -ojf JSON has no word list (keys: {sorted(data)})')  # noqa: TRY004 — ValueError = the CLI's readable 'error:' path, not a traceback
    return [{'text': str(w.get('text', w.get('word', ''))).strip(),
             'start': float(w['start']), 'end': float(w['end'])} for w in words]


def _norm(tok):
    t = re.sub(r'[^\wß]', '', tok.casefold(), flags=re.UNICODE)
    return t.replace('ß', 'ss')


BREAK_S = 8.0   # an unmatched gap longer than its words' natural length + this = an instrumental break
MIN_WORD_S = 0.1   # no word (so no scene) is zero-length; a run without room pushes later words


def _pairs(a, b):
    """Order-preserving global alignment (match +2, mismatch/gap -1) -> [(i, j)] of equal tokens.
    0.8.14: difflib's greedy longest-block-first paired a song's FIRST chorus with its LAST clean
    repeat and dropped everything in between (user's song: 114/355 matched; this: 239/355)."""
    n, m = len(a), len(b)
    if n * m > 4_000_000:
        # shortcut: the O(n*m) Python DP is capped at ~2000x2000 tokens; longer talks keep greedy
        # difflib (speech rarely repeats whole passages) — upgrade to a banded DP if one misaligns
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        return [(i1 + k, j1 + k) for tag, i1, i2, j1, _j2 in sm.get_opcodes() if tag == 'equal'
                for k in range(i2 - i1)]
    def hit(i, j):
        return 2 if a[i] and a[i] == b[j] else -1
    S = [[-(i + j) if i == 0 or j == 0 else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        Si, Sp = S[i], S[i - 1]
        for j in range(1, m + 1):
            Si[j] = max(Sp[j - 1] + hit(i - 1, j - 1), Sp[j] - 1, Si[j - 1] - 1)
    i, j, out = n, m, []
    while i > 0 and j > 0:
        if S[i][j] == S[i - 1][j - 1] + hit(i - 1, j - 1):
            if hit(i - 1, j - 1) > 0:
                out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif S[i][j] == S[i - 1][j] - 1:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def snap(recognised, transcript_words, classical_timing, model_path):
    """Align recognised tokens to transcript tokens (order-preserving); matched words take the
    recognised start/end. An unmatched run goes where whisper heard unmatched sound between its
    neighbours; else it is spread over the gap — across an instrumental break (gap > natural
    length + BREAK_S) it sits at natural pace right before the next matched word. Monotonic."""
    rec = [_norm(r['text']) for r in recognised]
    tr = [_norm(w['text']) for w in transcript_words]
    pairs = _pairs(rec, tr)
    out: list = [None] * len(tr)
    for i, j in pairs:
        out[j] = {'start': float(recognised[i]['start']), 'end': float(recognised[i]['end'])}
    matched = len(pairs)
    used = {i for i, _j in pairs}
    spare = [r for i, r in enumerate(recognised) if i not in used]   # heard, but matched nothing
    durs = sorted(w['end'] - w['start'] for w in classical_timing['words'] if w['end'] > w['start'])
    dur = durs[len(durs) // 2] if durs else 0.4                        # natural pace per word
    times = list(out)
    j = 0
    while j < len(times):
        if times[j]:
            j += 1
            continue
        k = j
        while k < len(times) and times[k] is None:
            k += 1
        lo = times[j - 1]['end'] if j else 0.0
        hi = times[k]['start'] if k < len(times) else None
        need = (k - j) * dur
        heard = [r for r in spare if r['start'] >= lo - 1e-9 and (hi is None or r['end'] <= hi + 1e-9)]
        if heard:
            lo, hi = min(r['start'] for r in heard), max(r['end'] for r in heard)
        elif hi is None:
            hi = lo + need
        elif hi - lo > need + BREAK_S:
            lo = hi - need
        hi = max(hi, lo + (k - j) * MIN_WORD_S)   # e.g. a repeated line whisper heard once
        step = (hi - lo) / (k - j)
        for t in range(k - j):
            times[j + t] = {'start': lo + t * step, 'end': lo + (t + 1) * step}
        j = k
    words_out = []
    prev_end = 0.0
    for w, t, m in zip(transcript_words, times, out, strict=True):
        start = max(float(t['start']), prev_end)
        # pushed: keep its length; never under MIN_WORD_S — whisper itself can report a matched
        # token with start == end (0.8.15: 'me' at 59.91 in the user's song)
        end = max(float(t['end']), start + max(float(t['end']) - float(t['start']), MIN_WORD_S))
        words_out.append({'id': w['id'], 'word': w['text'], 'start': round(start, 3),
                          'end': round(end, 3), 'confidence': 0.9 if m else 0.5})
        prev_end = end
    sections = {}
    for s in classical_timing['sections']:
        first = next((w for w in transcript_words if w.get('section') == s), None)
        if first:
            sections[s] = next(o['start'] for o in words_out if o['id'] == first['id'])
    with open(model_path, 'rb') as _f:
        sha = hashlib.sha256(_f.read(65536)).hexdigest()[:12]
    return {'source': str(model_path),
            'method': (f'whisper.cpp {os.path.basename(model_path)} (sha256 {sha}) snapped to '
                       f'transcript; unmatched (placed between matches) for {len(tr) - matched} words'),
            'sections': {k: round(v, 3) for k, v in sections.items()},
            'words': words_out}


MODEL_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin'
MODEL_SHA256 = '60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe'
MODEL_SIZE = 147951465
MODEL_NAME = 'ggml-base.bin'
# 0.9.0 Task W: the optional step-5 model, downloaded only when a project picks it. Pin verified
# 2026-12-06 against HF's LFS record and a local shasum. projects/test: base 274/342 lyric words
# matched, medium 290/342 (6.8 s vs 3.7 s).
MEDIUM_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium.bin'
MEDIUM_SHA256 = '6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208'
MEDIUM_SIZE = 1533763059
MEDIUM_NAME = 'ggml-medium.bin'


def _ssl_context():
    """The vendored tls kit's client context: the OS trust store via truststore when importable
    (works behind TLS-inspecting proxies whose root CA is installed system-wide), else Python's
    default — verification is never disabled (the kit only clears VERIFY_X509_STRICT)."""
    return _tls.client_context() if _tls is not None else None


# 0.9.1: urlopen tried getaddrinfo's addresses one at a time with NO timeout, so on a network with
# dead IPv6 every AAAA waited out the kernel SYN timeout (~75 s) before IPv4 was tried — measured
# 2026-12-06: ~612 s at "downloading 0%", then 1.5 GB in about a minute. A stalled transfer also
# hung for ever with Retry disabled. Bounded now: a stall raises, which the TUI shows as failed:.
CONNECT_TIMEOUT = 10   # s per address attempt
READ_TIMEOUT = 60      # s without a byte once connected


def _interleaved_connect(address, timeout=None, source_address=None):
    """socket.create_connection with the address families interleaved (RFC 8305 order, tried one
    at a time, no racing) and CONNECT_TIMEOUT per attempt, then `timeout` for I/O — so one dead
    family costs one CONNECT_TIMEOUT, not the kernel SYN timeout per address."""
    import itertools
    import socket
    host, port = address
    if not isinstance(timeout, (int, float)):   # http.client's _GLOBAL_DEFAULT_TIMEOUT sentinel
        timeout = None
    if isinstance(timeout, (int, float)) and timeout <= 0:
        timeout = None      # 0 would mean non-blocking, not "no I/O timeout" (review Minor)
    infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    lead = [i for i in infos if i[0] == infos[0][0]]
    other = [i for i in infos if i[0] != infos[0][0]]
    order = [i for pair in itertools.zip_longest(lead, other) for i in pair if i is not None]
    err = None
    for fam, typ, proto, _, sa in order:
        s = None
        try:
            # inside the try like create_connection: a family the kernel lacks (EAFNOSUPPORT)
            # must skip to the next address, not abort the whole connect (review Important)
            s = socket.socket(fam, typ, proto)
            s.settimeout(CONNECT_TIMEOUT if timeout is None else min(CONNECT_TIMEOUT, timeout))
            if source_address:
                s.bind(source_address)
            s.connect(sa)
            s.settimeout(timeout)
            return s
        except OSError as e:
            err = e
            if s is not None:
                s.close()
    raise err or OSError(f'no address found for {host}')


def _open_url(url):
    """urlopen with _interleaved_connect for http(s) (redirects included) and READ_TIMEOUT."""
    import http.client
    import urllib.request

    # __init__ assigns self._create_connection = socket.create_connection (3.11 and 3.14), so a
    # class attribute would be shadowed: replace it on the instance
    class _HTTP(http.client.HTTPConnection):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._create_connection = _interleaved_connect

    class _HTTPS(http.client.HTTPSConnection):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._create_connection = _interleaved_connect

    class _HTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(_HTTP, req)

    ctx = _ssl_context()

    class _HTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(_HTTPS, req, context=ctx)

    opener = urllib.request.build_opener(_HTTPHandler(), _HTTPSHandler(context=ctx))
    return opener.open(url, timeout=READ_TIMEOUT)


def ensure_model(models_dir, url=None, progress=None, model='base'):
    """model='medium' (0.9.0 Task W): the same for ggml-medium.bin against the MEDIUM_* pin,
    run only when a project picks it in step 3; MP_MODEL_URL applies to base only.
    Return the ggml-base.bin path, downloading+verifying it when missing (spec B4: the
    speech model installs itself on first launch). An existing file is accepted on a SIZE
    check only — never re-hashed on every launch. Streams to <dir>/ggml-base.bin.part,
    verifies size + sha256, then os.replace()s into place; a mismatch deletes the .part and
    raises ValueError naming expected/actual. url overrides, else MP_MODEL_URL (set but not
    http(s)/file -> loud error), else MODEL_URL. Tests never hit the network (file:// or a
    127.0.0.1 server). progress(done, total) is called per chunk. http(s) goes through
    _open_url: bounded connect per address family and READ_TIMEOUT, so a stall raises."""
    import hashlib
    if model == 'medium':
        name, want_url, want_sha, want_size = MEDIUM_NAME, MEDIUM_URL, MEDIUM_SHA256, MEDIUM_SIZE
    elif model == 'base':
        name, want_url, want_sha, want_size = MODEL_NAME, MODEL_URL, MODEL_SHA256, MODEL_SIZE
    else:
        raise ValueError(f'unknown speech model {model!r} — want "base" or "medium"')
    dst = os.path.join(models_dir, name)
    if os.path.isfile(dst) and os.path.getsize(dst) == want_size:
        return dst
    if url is None and model == 'base':   # explicit argument wins over the env override (review finding)
        env_url = os.environ.get('MP_MODEL_URL')
        if env_url is not None:
            if not env_url.startswith(('http://', 'https://', 'file://')):
                raise ValueError(f'MP_MODEL_URL is set but is not an http(s)/file URL: {env_url!r}')
            url = env_url
    url = url or want_url
    os.makedirs(models_dir, exist_ok=True)
    part = dst + '.part'
    h = hashlib.sha256()
    done = 0
    try:
        with _open_url(url) as r, open(part, 'wb') as f:
            total = int(r.headers.get('Content-Length') or want_size)
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except Exception:
        if os.path.exists(part):
            os.remove(part)
        raise
    got_sha = h.hexdigest()
    if done != want_size or got_sha != want_sha:
        os.remove(part)
        raise ValueError(f'model download from {url} failed verification: size {done} '
                         f'(want {want_size}), sha256 {got_sha} (want {want_sha})')
    os.replace(part, dst)
    return dst


def download_model(models_dir, log=print):
    """Legacy alias for ensure_model (kept for callers/tests)."""
    return ensure_model(models_dir)


def ensure_cli(progress=None):
    """Return a working whisper-cli path, installing it when missing (spec B4 fallback for
    non-Homebrew users; the brew formula also carries whisper-cpp for brew installs).
    Order: anything find_cli() already sees; else download the whisper.cpp source tarball
    and build with Command Line Tools' cmake+clang (no Homebrew needed on macOS); if cmake
    is unavailable, fall back to the macOS x64 release binary under Rosetta. The binary
    lands in ~/.cache/motion-pipeline/bin. progress(stage) is optional. Tests never hit the
    network — the download/build steps are injectable via env (MP_WHISPER_SRC_TAG,
    MP_WHISPER_TARBALL)."""
    found = find_cli()
    if found:
        return found
    bin_dir = WHISPER_CACHE_BIN
    os.makedirs(bin_dir, exist_ok=True)
    dst = os.path.join(bin_dir, 'whisper-cli')
    tag = os.environ.get('MP_WHISPER_SRC_TAG', WHISPER_SRC_TAG)
    if progress:
        progress(f'downloading whisper.cpp {tag} source')
    tarball = os.environ.get('MP_WHISPER_TARBALL')  # tests: point at a local file:// tarball
    if tarball is None:
        tarball = f'https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/{tag}'
    src_dir = os.path.join(bin_dir, f'src-{tag}')
    os.makedirs(src_dir, exist_ok=True)
    r = subprocess.run(['bash', '-c',
                        (f'curl -fsSL {tarball} | tar xz -C {src_dir!r} --strip-components 1 '
                         f'--exclude "*whisper-bin*"')],
                       capture_output=True, text=True, timeout=600, check=False)
    if r.returncode != 0 and not os.path.isdir(src_dir):
        raise ValueError(f'cannot fetch whisper.cpp source: {r.stderr[-200:]}')
    cmake = shutil.which('cmake')
    if cmake:
        if progress:
            progress('building whisper-cli (Command Line Tools cmake)')
        r = subprocess.run(['cmake', '-S', src_dir, '-B', os.path.join(src_dir, 'build'),
                            '-DWHISPER_BUILD_TESTS=OFF', '-DWHISPER_BUILD_EXAMPLES=ON',  # whisper-cli is an example target
                            '-DBUILD_SHARED_LIBS=OFF',  # standalone binary: it is copied out of the build tree
                            '-DGGML_NATIVE=ON'],
                           capture_output=True, text=True, timeout=1800, check=False)
        if r.returncode != 0:
            raise ValueError(f'whisper.cpp cmake configure failed: {r.stderr[-300:]}')
        r = subprocess.run(['cmake', '--build', os.path.join(src_dir, 'build'),
                            '--target', 'whisper-cli', '-j'],
                           capture_output=True, text=True, timeout=3600, check=False)
        built = os.path.join(src_dir, 'build', 'bin', 'whisper-cli')
        if r.returncode != 0 or not os.path.isfile(built):
            raise ValueError(f'whisper-cli build failed: {r.stderr[-300:]}')
        shutil.copy2(built, dst)
        os.chmod(dst, 0o755)
        return dst
    # no cmake: Rosetta x64 prebuilt from the release assets
    if progress:
        progress('cmake not found — downloading the x64 prebuilt (Rosetta)')
    url = os.environ.get('MP_WHISPER_PREBUILT_URL') or \
        f'https://github.com/ggml-org/whisper.cpp/releases/download/{tag}/whisper-bin-x64.zip'
    zpath = os.path.join(bin_dir, 'whisper-bin-x64.zip')
    r = subprocess.run(['curl', '-fsSL', url, '-o', zpath], capture_output=True, timeout=600, check=False)
    if r.returncode != 0:
        raise ValueError('cannot install whisper-cli: no cmake for a source build and the '
                         f'x64 prebuilt download failed ({r.stderr.decode()[-200:]}) — '
                         'install with: brew install whisper-cpp')
    r = subprocess.run(['ditto', '-x', '-k', zpath, os.path.join(bin_dir, 'x64')],
                       capture_output=True, timeout=120, check=False)
    if r.returncode != 0:
        raise ValueError(f'cannot unzip the whisper prebuilt: {r.stderr.decode()[-200:]}')
    pre = None
    for root, _dirs, files in os.walk(os.path.join(bin_dir, 'x64')):
        if 'whisper-cli' in files:
            pre = os.path.join(root, 'whisper-cli')
            break
    if not pre:
        raise ValueError('the x64 prebuilt zip has no whisper-cli inside')
    shutil.copy2(pre, dst)
    os.chmod(dst, 0o755)
    return dst
