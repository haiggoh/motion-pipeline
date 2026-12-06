"""0.9.1: the speech-model download must not stall on a network with dead IPv6.

Found 2026-12-06 dogfooding 0.9.0: the app's socket sat SYN_SENT on IPv6 for ~612 s at
"downloading 0%" (an IPv4 probe connected in 0.85 s; an IPv6 probe never did). urlopen tried
getaddrinfo's addresses one by one with no timeout, so every unreachable AAAA waited out the
kernel SYN timeout before IPv4 was tried; a stalled transfer also hung forever with Retry disabled.

Offline by construction: a 127.0.0.1 server, a patched resolver, and a fake socket that holds an
unreachable-IPv6 connect like the kernel does (until its timeout, or SYN_CAP when it has none).
"""
import errno
import hashlib
import http.server
import os
import socket
import threading
import time

import pytest

from motion_pipeline import align_whisper

BLOB = os.urandom(200_000)
SYN_CAP = 1.0          # stand-in for the kernel's ~75 s SYN timeout
DEAD_V6 = ['2001:db8::1', '2001:db8::2', '2001:db8::3', '2001:db8::4']   # RFC 3849, never routed
HOST = 'models.mp-test.invalid'
HOST2 = 'cdn.mp-test.invalid'      # a redirect's second hop (HuggingFace -> its CDN)


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/redir':
            self.send_response(302)
            self.send_header('Location', f'http://{HOST2}:{self.server.server_address[1]}/m.bin')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if self.path == '/stall':
            self.send_response(200)
            self.send_header('Content-Length', str(len(BLOB)))
            self.end_headers()
            self.wfile.write(BLOB[:1000])
            self.wfile.flush()
            time.sleep(3)          # stalls mid-transfer
            return
        self.send_response(200)
        self.send_header('Content-Length', str(len(BLOB)))
        self.end_headers()
        self.wfile.write(BLOB)

    def log_message(self, format, *args):   # quiet test server
        pass


@pytest.fixture
def net(monkeypatch, tmp_path):
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    real_gai, real_sock = socket.getaddrinfo, socket.socket

    def gai(host, p, *a, **k):
        if host not in (HOST, HOST2):
            return real_gai(host, p, *a, **k)
        v6 = [(socket.AF_INET6, socket.SOCK_STREAM, 6, '', (ip, int(p), 0, 0)) for ip in DEAD_V6]
        return v6 + [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', int(p)))]

    class DeadV6Socket(real_sock):
        def connect(self, sa):
            if sa[0] in DEAD_V6:
                t = self.gettimeout()
                time.sleep(SYN_CAP if t is None else min(t, SYN_CAP))
                if t is not None and t <= SYN_CAP:
                    raise TimeoutError('timed out')
                raise OSError(errno.ETIMEDOUT, 'Operation timed out')
            return super().connect(sa)

    monkeypatch.setattr(socket, 'getaddrinfo', gai)
    monkeypatch.setattr(socket, 'socket', DeadV6Socket)
    monkeypatch.setattr(align_whisper, 'MODEL_SHA256', hashlib.sha256(BLOB).hexdigest())
    monkeypatch.setattr(align_whisper, 'MODEL_SIZE', len(BLOB))
    monkeypatch.delenv('MP_MODEL_URL', raising=False)
    yield f'http://{HOST}:{port}', tmp_path / 'models'
    srv.shutdown()


def test_dead_ipv6_falls_back_to_ipv4_within_one_connect_timeout(net, monkeypatch):
    base, mdir = net
    monkeypatch.setattr(align_whisper, 'CONNECT_TIMEOUT', 0.25, raising=False)
    t0 = time.monotonic()
    out = align_whisper.ensure_model(str(mdir), url=f'{base}/m.bin')
    took = time.monotonic() - t0
    assert open(out, 'rb').read() == BLOB
    # interleaved families: one dead AAAA (0.25 s) then IPv4. Serial order with the timeout would
    # cost 4 x 0.25 = 1.0 s; the old code (no timeout) 4 x SYN_CAP = 4 s.
    assert took < 0.7, f'download took {took:.2f}s — IPv4 was not tried right after one dead IPv6'


def test_stalled_transfer_fails_fast_and_leaves_no_part_file(net, monkeypatch):
    base, mdir = net
    monkeypatch.setattr(align_whisper, 'CONNECT_TIMEOUT', 0.25, raising=False)
    monkeypatch.setattr(align_whisper, 'READ_TIMEOUT', 0.3, raising=False)
    t0 = time.monotonic()
    with pytest.raises(OSError):       # a timeout, so the TUI shows failed: and enables Retry
        align_whisper.ensure_model(str(mdir), url=f'{base}/stall')
    assert time.monotonic() - t0 < 2.0, 'a stalled transfer must not wait for the server'
    assert not os.path.exists(mdir / 'ggml-base.bin.part')
    assert not os.path.exists(mdir / 'ggml-base.bin')


def test_file_urls_still_work_without_the_network_path(tmp_path, monkeypatch):
    src = tmp_path / 'src.bin'
    src.write_bytes(BLOB)
    monkeypatch.setattr(align_whisper, 'MODEL_SHA256', hashlib.sha256(BLOB).hexdigest())
    monkeypatch.setattr(align_whisper, 'MODEL_SIZE', len(BLOB))
    out = align_whisper.ensure_model(str(tmp_path / 'm'), url='file://' + str(src))
    assert open(out, 'rb').read() == BLOB


def test_connect_accepts_the_stdlib_default_timeout_sentinel(net):
    """http.client passes socket._GLOBAL_DEFAULT_TIMEOUT when a caller gives no timeout; the
    connect helper must treat it as 'no I/O timeout', not compare it to a number (found by the
    no-read-timeout mutant: TypeError '<' between object and float)."""
    base, _ = net
    port = int(base.rsplit(':', 1)[1])
    s = align_whisper._interleaved_connect((HOST, port), socket._GLOBAL_DEFAULT_TIMEOUT)
    try:
        assert s.getpeername()[0] == '127.0.0.1'
        assert s.gettimeout() is None
    finally:
        s.close()


def test_unsupported_address_family_is_skipped_not_fatal(net, monkeypatch):
    """Final-review (GLM 5.3) Important: socket.socket() sat OUTSIDE the try in
    _interleaved_connect, so a kernel without IPv6 (OSError EAFNOSUPPORT, while DNS still
    returns AAAAs) aborted the whole loop and the IPv4 address was never tried. The
    constructor must be inside the try, like socket.create_connection puts it."""
    base, _ = net
    port = int(base.rsplit(':', 1)[1])
    real_sock = socket.socket          # already DeadV6Socket from the net fixture

    def no_v6_socket(fam, typ, proto):
        if fam == socket.AF_INET6:
            raise OSError(errno.EAFNOSUPPORT, 'Address family not supported by protocol')
        return real_sock(fam, typ, proto)

    monkeypatch.setattr(socket, 'socket', no_v6_socket)
    s = align_whisper._interleaved_connect((HOST, port), 0.3)
    try:
        assert s.getpeername()[0] == '127.0.0.1', 'IPv4 was never tried after the v6 family failed'
    finally:
        s.close()


def test_zero_timeout_means_no_io_timeout_not_nonblocking(net):
    """Final-review Minor: timeout=0 put the socket in non-blocking mode (settimeout(0)), so
    even a reachable address raised BlockingIOError. A non-positive caller timeout means
    'no I/O timeout' (like the stdlib sentinel), not non-blocking."""
    base, _ = net
    port = int(base.rsplit(':', 1)[1])
    s = align_whisper._interleaved_connect((HOST, port), 0)
    try:
        assert s.getpeername()[0] == '127.0.0.1'
        assert s.gettimeout() is None, f'timeout 0 became {s.gettimeout()} (non-blocking)'
    finally:
        s.close()


def test_a_redirect_hop_also_falls_back_within_one_connect_timeout(net, monkeypatch):
    """HuggingFace answers a model URL with a cross-host 302 to its CDN; the second host must get
    the same bounded connect, not the stdlib's."""
    base, mdir = net
    monkeypatch.setattr(align_whisper, 'CONNECT_TIMEOUT', 0.25, raising=False)
    t0 = time.monotonic()
    out = align_whisper.ensure_model(str(mdir), url=f'{base}/redir')
    took = time.monotonic() - t0
    assert open(out, 'rb').read() == BLOB
    assert took < 1.0, f'two hops took {took:.2f}s — a hop did not fall back after one dead IPv6'


def test_https_connects_through_the_bounded_connect(net, monkeypatch):
    """The real model URLs are https: the HTTPS connection must use the interleaved, bounded
    connect too. Stopped at the TLS handshake (no TLS server needed); the TCP peer and the time
    it took to get there are what is checked."""
    import ssl
    import urllib.error
    base, _ = net
    port = int(base.rsplit(':', 1)[1])
    monkeypatch.setattr(align_whisper, 'CONNECT_TIMEOUT', 0.25, raising=False)
    seen = {}

    class Stop(Exception):
        pass

    class Ctx(ssl.SSLContext):
        def wrap_socket(self, sock, *a, **k):
            seen['peer'] = sock.getpeername()[0]
            seen['took'] = time.monotonic() - t0
            raise Stop

    monkeypatch.setattr(align_whisper, '_ssl_context', lambda: Ctx(ssl.PROTOCOL_TLS_CLIENT))
    t0 = time.monotonic()
    with pytest.raises((Stop, urllib.error.URLError)):
        align_whisper._open_url(f'https://{HOST}:{port}/m.bin')
    assert seen.get('peer') == '127.0.0.1', seen
    assert seen['took'] < 0.7, f'HTTPS TCP connect took {seen["took"]:.2f}s — not the bounded connect'
