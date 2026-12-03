"""0.8.13 Task 4 step 6: tools/check_hf_latest.py — the release gate keeps the hyperframes pin
at npm's latest (user 2026-12-01: "bump the pin per release"). npm is faked on PATH; the lock
file is passed via --lock. Exit 1 = behind or unverifiable or stale hold."""
import json
import os
import stat
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'tools', 'check_hf_latest.py')


def _fake_npm(tmp_path, out='9.9.9', rc=0):
    b = tmp_path / 'bin'
    b.mkdir(exist_ok=True)
    n = b / 'npm'
    n.write_text(f'#!/bin/sh\necho {out}\n' if not rc else f'#!/bin/sh\nexit {rc}\n')
    n.chmod(n.stat().st_mode | stat.S_IEXEC)
    return str(b)


def _lock(tmp_path, pin):
    p = tmp_path / 'versions.lock.json'
    p.write_text(json.dumps({'hyperframes': pin}))
    return str(p)


def _run(tmp_path, pin, npm_out='9.9.9', npm_rc=0, hold=None):
    env = dict(os.environ, PATH=_fake_npm(tmp_path, npm_out, npm_rc) + ':' + os.environ['PATH'])
    env.pop('MP_HF_PIN_HOLD', None)
    if hold is not None:
        env['MP_HF_PIN_HOLD'] = hold
    return subprocess.run([sys.executable, SCRIPT, '--lock', _lock(tmp_path, pin)],
                          capture_output=True, text=True, env=env)


def test_behind_exits_1_naming_both_versions(tmp_path):
    r = _run(tmp_path, '0.8.31', npm_out='0.10.6')
    assert r.returncode == 1 and '0.8.31' in r.stderr and '0.10.6' in r.stderr, r.stderr


def test_equal_exits_0(tmp_path):
    assert _run(tmp_path, '0.10.6', npm_out='0.10.6').returncode == 0


def test_npm_unreachable_exits_1_not_a_pass(tmp_path):
    r = _run(tmp_path, '0.10.6', npm_rc=1)
    assert r.returncode == 1 and 'unreachable' in r.stderr, r.stderr


def test_matching_hold_exits_0_loud(tmp_path):
    """MP_HF_PIN_HOLD == npm latest exactly: the one skipped version is named and the hold
    expires by itself when a newer one is published."""
    r = _run(tmp_path, '0.10.6', npm_out='0.10.7', hold='0.10.7')
    assert r.returncode == 0 and 'HOLD' in r.stdout and '0.10.7' in r.stdout, (r.returncode, r.stdout)


def test_stale_hold_exits_1_naming_it(tmp_path):
    r = _run(tmp_path, '0.10.6', npm_out='0.10.7', hold='0.10.6')
    assert r.returncode == 1 and '0.10.6' in r.stderr and 'hold' in r.stderr.lower(), r.stderr


def test_help_exit_0_unknown_flag_exit_2():
    assert subprocess.run([sys.executable, SCRIPT, '--help']).returncode == 0
    assert subprocess.run([sys.executable, SCRIPT, '--bogus'], capture_output=True).returncode == 2


def test_npm_missing_from_path_exits_1_unreachable(tmp_path):
    """M3: npm absent from PATH (FileNotFoundError path), not just npm exiting non-zero."""
    env = dict(os.environ, PATH='/usr/bin:/bin')
    env.pop('MP_HF_PIN_HOLD', None)
    r = subprocess.run([sys.executable, SCRIPT, '--lock', _lock(tmp_path, '0.10.6')],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 1 and 'unreachable' in r.stderr, (r.returncode, r.stderr[-200:])


def test_preflight_wires_the_gate():
    """M3: .rtc/pre-flight.sh actually invokes check_hf_latest.py (wiring pin)."""
    text = open(os.path.join(ROOT, '.rtc', 'pre-flight.sh')).read()
    assert 'check_hf_latest.py' in text


def test_one_transient_npm_failure_is_retried(tmp_path):
    """0.8.15: the 0.8.15 ship pre-flight failed on ONE 'npm unreachable' while npm answered on
    the next three tries (load average ~12). One hiccup must not fail a release: retry once;
    a lasting failure still exits 1 (test_npm_unreachable_exits_1_not_a_pass)."""
    b = tmp_path / 'bin'
    b.mkdir()
    flag = tmp_path / 'called-once'
    n = b / 'npm'
    n.write_text(f'#!/bin/sh\nif [ ! -e {flag} ]; then : > {flag}; exit 1; fi\necho 0.10.6\n')
    n.chmod(n.stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, PATH=str(b) + ':' + os.environ['PATH'])
    env.pop('MP_HF_PIN_HOLD', None)
    r = subprocess.run([sys.executable, SCRIPT, '--lock', _lock(tmp_path, '0.10.6')],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, (r.returncode, r.stderr)
    assert flag.exists()                                     # the first call really failed
