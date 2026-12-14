"""K8 review 2026-12-14: the vendored-kit ship gate (.rtc/pre-flight.sh).

The door-kit gate must (1) run BEFORE the network/pytest checks its own usage text
promises, (2) exit with a failing door-kit's rc — never 0, and (3) FAIL, never skip,
when a kit manifest is missing. Run: .venv/bin/python -m pytest tests/test_pre_flight_gate.py
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GATE = REPO / ".rtc" / "pre-flight.sh"


def _run_gate(env_extra, *args):
    env = dict(os.environ)
    env.update(env_extra)
    return subprocess.run(["bash", str(GATE), *args], cwd=str(REPO), env=env,
                          capture_output=True, text=True, timeout=180)


def test_help_and_bogus_flag_exit_before_any_work():
    assert _run_gate({}, "--help").returncode == 0
    assert _run_gate({}, "--bogus").returncode == 2


def _fake_rtc(exit_code):
    """A temp RTC_ROOT whose bin/door-kit exits as told: lets the gate's rc
    propagation be observed without touching the vendored kit."""
    d = tempfile.mkdtemp()
    bindir = Path(d) / "bin"
    bindir.mkdir()
    dk = bindir / "door-kit"
    dk.write_text(f"#!/bin/sh\nexit {exit_code}\n")
    dk.chmod(0o755)
    return d


def test_failing_door_kit_rc_propagates():
    r = _run_gate({"RTC_ROOT": _fake_rtc(3)})
    assert r.returncode == 3, f"the gate must exit with door-kit's rc 3, got {r.returncode}: {r.stderr}"


def test_the_kit_gate_runs_before_the_heavy_checks():
    """The usage text advertises the gate 'then the flaky shard'; the rc-propagation
    test above only stays fast while that order holds (otherwise the network checks
    and the flaky pytest shard run first)."""
    text = GATE.read_text(encoding="utf-8")
    assert text.index("door-kit check") < text.index("check_hf_latest.py"), \
        "the door-kit gate must run before the network/pytest checks, as its usage says"
    assert text.index("door-kit check") < text.index("check_ffmpeg_latest.py")


def test_a_missing_kit_manifest_fails_never_skips():
    """Both manifests absent must FAIL the release, not silently skip the whole gate
    (a gate that covers nothing looks identical to a clean gate)."""
    text = GATE.read_text(encoding="utf-8")
    assert 'if [ ! -f "lib/$_kit/door-kit.json" ]' in text, \
        "each kit manifest must be a hard precondition, not an if-present wrapper"
    assert "[ -f lib/spawn/door-kit.json ] || [ -f lib/tls/door-kit.json ]" not in text, \
        "no skip-when-absent wrapper around the gate"
    assert '"lib/$_kit/door-kit.json" ]' in text and "exit 1" in text


def test_rtc_ship_json_has_no_duplicate_keys():
    """Review 2026-12-14 (K8): rtc-ship.json shipped _comment_kits twice — duplicate
    keys are undefined by RFC 8259 and strict validators reject the manifest."""
    dup = []
    def hook(pairs):
        for k, _v in pairs:
            if k == "_comment_kits":
                dup.append(k)
        return dict(pairs)
    json.loads((REPO / "rtc-ship.json").read_text(encoding="utf-8"), object_pairs_hook=hook)
    assert dup == ["_comment_kits"], f"duplicate keys in rtc-ship.json: {dup}"