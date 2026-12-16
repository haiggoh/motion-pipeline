"""tools/check_hf_latest.py — the release gate keeps the hyperframes pin at npm's latest
(user 2026-12-01: "bump the pin per release"), SOFTENED 2026-12-15 (user, 0.11.6): the 0.11.5
ship failed twice because npm published a patch while the ~13-minute gate ran, so a pin 1-2
patch versions behind inside the same major.minor now passes with a loud line, and npm being
unreachable is a loud NOT VERIFIED pass rather than a killed release. npm is faked on PATH;
the lock file is passed via --lock. Exit 1 = too far behind, a minor/major gap, a pin ahead,
an unparseable version, or a stale hold."""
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


def test_npm_unreachable_passes_loud_not_verified(tmp_path):
    """0.11.6 (user): npm being unreachable must not kill a 13-minute release — it is a loud
    NOT VERIFIED pass, never a silent one (the old policy failed two 0.11.5 ship attempts)."""
    r = _run(tmp_path, '0.10.6', npm_rc=1)
    assert r.returncode == 0, (r.returncode, r.stderr)
    assert 'NOT VERIFIED' in r.stdout and '0.10.6' in r.stdout, r.stdout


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


def test_npm_missing_from_path_passes_loud_not_verified(tmp_path):
    """M3: npm absent from PATH (FileNotFoundError path), not just npm exiting non-zero —
    and 0.11.6: that is the same loud NOT VERIFIED pass, not a killed release."""
    env = dict(os.environ, PATH='/usr/bin:/bin')
    env.pop('MP_HF_PIN_HOLD', None)
    r = subprocess.run([sys.executable, SCRIPT, '--lock', _lock(tmp_path, '0.10.6')],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0 and 'NOT VERIFIED' in r.stdout, (r.returncode, r.stdout[-200:])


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


# --- 0.11.6 gate softening (user 2026-12-15): a patch published mid-gate must not fail a ship ---

def test_one_patch_behind_passes_loud(tmp_path):
    """The exact 0.11.5 failure: pin 0.10.45, npm published 0.10.46 during the gate."""
    r = _run(tmp_path, '0.10.45', npm_out='0.10.46')
    assert r.returncode == 0, (r.returncode, r.stderr)
    assert '0.10.45' in r.stdout and '0.10.46' in r.stdout and 'behind' in r.stdout, r.stdout


def test_two_patches_behind_pass(tmp_path):
    r = _run(tmp_path, '0.10.44', npm_out='0.10.46')
    assert r.returncode == 0 and 'behind' in r.stdout, (r.returncode, r.stdout)


def test_three_patches_behind_fail(tmp_path):
    """The tolerance is a NUMBER, so a pin drifting three back still fails."""
    r = _run(tmp_path, '0.10.43', npm_out='0.10.46')
    assert r.returncode == 1 and '0.10.43' in r.stderr and '0.10.46' in r.stderr, r.stderr


def test_pin_ahead_of_npm_fails(tmp_path):
    """A pin ahead of npm cannot be a real release — a typo or a local-only build."""
    r = _run(tmp_path, '0.10.47', npm_out='0.10.46')
    assert r.returncode == 1 and 'ahead' in r.stderr.lower(), r.stderr


def test_prerelease_or_untriple_version_fails(tmp_path):
    """A version that is not three dotted numbers cannot be compared — fail closed, so a
    prerelease or a malformed tag can never slip through as 'equal'."""
    r = _run(tmp_path, '0.10.46-beta.1', npm_out='0.10.46')
    assert r.returncode == 1 and '0.10.46-beta.1' in r.stderr, r.stderr


def test_tolerated_gap_is_two_not_three(tmp_path):
    """The guard's own boundary: MAX_PATCH_BEHIND == 2, and 3 must not pass. A check that
    cannot fail is not a check — this is the planted negative for the tolerance."""
    assert _run(tmp_path, '0.10.44', npm_out='0.10.46').returncode == 0      # 2 behind: pass
    assert _run(tmp_path, '0.10.43', npm_out='0.10.46').returncode == 1      # 3 behind: fail
