"""Door contracts for the floor rollout (Task 7): both bin doors print ONE reason at a
no-CLT base floor (never SILENT, never a download), the TTY bootstrap offer never fires
non-interactively, and a broken install classifies REASON. Framework-free like the floor
rollout's other door tests. Dual mode: python3 tests/test_doors.py AND pytest-collected.
Usage: python3 tests/test_doors.py"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV = os.path.join(ROOT, "bin", "motion-pipeline-dev")
SHIM = os.path.join(ROOT, "bin", "motion-pipeline")


def _no_python_env(home):
    """Worst spawner PATH: /usr/bin:/bin with DEVELOPER_DIR=/nonexistent makes
    /usr/bin/python3 fail (xcrun resolves DEVELOPER_DIR), which the door must detect
    instead of executing blindly; HOME is isolated so no private door-kit uv is found.
    Each fetch-tool stub writes a marker when invoked — no door path may call it (Do-not 9)."""
    stub = os.path.join(home, "stub-bin")
    os.makedirs(stub, exist_ok=True)
    for tool in ("curl", "uv"):
        with open(os.path.join(stub, tool), "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\ntouch "$0.was-called"\nexit 1\n')
        os.chmod(os.path.join(stub, tool), 0o755)
    env = {"PATH": stub + ":/usr/bin:/bin", "DEVELOPER_DIR": "/nonexistent",
           "HOME": home, "TMPDIR": home}
    flags = [os.path.join(stub, t + ".was-called") for t in ("curl", "uv")]
    return env, flags


def _run(argv, env, stdin_text=None):
    return subprocess.run(argv, input=stdin_text, capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=120)


def _fake_repo(tmp, with_kit=True):
    """A checkout copy the tests may mutate: bin door + (optionally) the vendored kit,
    never a .venv — the reason path is what these tests exercise."""
    repo = os.path.join(tmp, "repo")
    os.makedirs(os.path.join(repo, "bin"))
    shutil.copy(DEV, os.path.join(repo, "bin", "motion-pipeline-dev"))
    if with_kit:
        os.makedirs(os.path.join(repo, "lib"))
        shutil.copytree(os.path.join(ROOT, "lib", "door"), os.path.join(repo, "lib", "door"))
    return repo


def test_dev_door_reason_path():
    """Spawn seam (macOS): the worst spawner PATH — from a venv-less checkout copy the
    dev door prints ONE reason on stderr, exit 3, and never downloads (Do-not 9)."""
    home = tempfile.mkdtemp()
    env, flags = _no_python_env(home)
    repo = _fake_repo(home)
    r = _run([os.path.join(repo, "bin", "motion-pipeline-dev"), "--version"], env)
    problems = []
    if r.returncode != 3:
        problems.append(f"dev door rc={r.returncode} (must be 3); stderr={r.stderr!r}")
    for needle in ("needs venv:", "uv venv", ".venv", "no admin rights"):
        if needle not in r.stderr:
            problems.append("dev door reason must name the dependency and root-free "
                            f"route; missing {needle!r} in {r.stderr!r}")
    if r.stdout.strip():
        problems.append(f"dev door must not print to stdout on the reason path: {r.stdout!r}")
    for flag in flags:
        if os.path.exists(flag):
            problems.append("the dev door must never download (stub "
                            f"{os.path.basename(flag[:-11])} was invoked)")
    return problems


def test_shim_forwards_reason_path():
    """The pyproject-script door forwards to the real door under the same worst PATH
    (venv-less checkout copy): identical reason contract, no download."""
    home = tempfile.mkdtemp()
    env, flags = _no_python_env(home)
    repo = _fake_repo(home)
    shutil.copy(SHIM, os.path.join(repo, "bin", "motion-pipeline"))
    r = _run([os.path.join(repo, "bin", "motion-pipeline"), "--version"], env)
    problems = []
    if r.returncode != 3:
        problems.append(f"shim rc={r.returncode} (must be 3); stderr={r.stderr!r}")
    if "needs venv:" not in r.stderr:
        problems.append(f"shim must forward the door reason; stderr={r.stderr!r}")
    for flag in flags:
        if os.path.exists(flag):
            problems.append("the shim must never download (stub was invoked)")
    return problems


def test_broken_install_is_reason_never_crash():
    """A wrapper copy whose ROOT has no lib/door prints ONE classifier-compliant reason
    (`needs door-kit:`), never the raw source crash (the 0.5.2-era keyswitch door's class)."""
    home = tempfile.mkdtemp()
    env, flags = _no_python_env(home)
    repo = _fake_repo(home, with_kit=False)
    r = _run([os.path.join(repo, "bin", "motion-pipeline-dev"), "--version"], env)
    problems = []
    if r.returncode != 1:
        problems.append(f"broken install rc={r.returncode} (must be 1); stderr={r.stderr!r}")
    if "needs door-kit:" not in r.stderr:
        problems.append("broken install must print the `needs door-kit:` reason; "
                        f"stderr={r.stderr!r}")
    for flag in flags:
        if os.path.exists(flag):
            problems.append("broken install must never download")
    return problems


def test_happy_path_runs_the_checkout_app():
    """With the checkout venv present the door execs the real app (--version prints the
    package version + the checkout banner); without one it must print the reason — either
    contract is pass/fail checked here, never skipped."""
    r = _run([DEV, "--version"], dict(os.environ))
    if os.access(os.path.join(ROOT, ".venv", "bin", "python"), os.X_OK):
        problems = []
        if r.returncode != 0:
            problems.append("door rc="
                            f"{r.returncode} with a venv present; stderr={r.stderr!r}")
        if "motion_pipeline" not in r.stdout:
            problems.append("door must exec the real entry: version output missing "
                            f"({r.stdout[:120]!r})")
        if "motion-pipeline (DEV) — checkout" not in r.stderr:
            problems.append(f"checkout banner missing: {r.stderr[:200]!r}")
        return problems
    if r.returncode != 3 or "needs venv:" not in r.stderr:
        return [f"no venv in this checkout: expected rc 3 + the venv reason, got rc={r.returncode} {r.stderr[:200]!r}"]
    return []


def test_tty_offer_declined_installs_nothing():
    """DOOR_ASSUME_TTY=1 (the kit's TEST-ONLY knob) + answer n: no uv, no download, ONE
    reason, exit 3."""
    home = tempfile.mkdtemp()
    env, flags = _no_python_env(home)
    env["DOOR_ASSUME_TTY"] = "1"
    repo = _fake_repo(home)
    r = _run(["sh", os.path.join(repo, "bin", "motion-pipeline-dev"), "--version"], env,
             stdin_text="n\n")
    problems = []
    if r.returncode != 3:
        problems.append(f"declined offer rc={r.returncode} (must be 3); stderr={r.stderr!r}")
    if "needs venv:" not in r.stderr:
        problems.append(f"declined offer must print the venv reason; stderr={r.stderr!r}")
    for flag in flags:
        if os.path.exists(flag):
            problems.append("a declined offer must not run uv or curl")
    return problems


def test_tty_offer_accepted_bootstraps_then_execs():
    """DOOR_ASSUME_TTY=1 + answer y with a STUB uv that builds a fake venv: the door must
    run the bootstrap, then exec the venv python (spawn seam: the full offer→bootstrap→
    exec chain). A failing bootstrap prints ONE reason and exits 3."""
    home = tempfile.mkdtemp()
    env, flags = _no_python_env(home)
    env["DOOR_ASSUME_TTY"] = "1"
    stub = env["PATH"].split(":")[0]
    uv = os.path.join(stub, "uv")
    with open(uv, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\n'
                'if [ "$1" = venv ]; then\n'
                '  dir=; shift; [ "${1:-}" = --python ] && shift 2; dir="${1:-}"; shift || true\n'
                '  mkdir -p "$dir/bin"\n'
                '  printf \'#!/bin/sh\\necho "motion_pipeline 0.0.0-fake"\\n\' > "$dir/bin/python"\n'
                '  chmod 755 "$dir/bin/python"\n'
                '  exit 0\n'
                'fi\n'
                'exit 0\n')  # pip install: succeed (stub venv is already "complete")
    os.chmod(uv, 0o755)
    os.remove(os.path.join(stub, "uv.was-called")) if os.path.exists(
        os.path.join(stub, "uv.was-called")) else None
    repo = _fake_repo(home)
    r = _run(["sh", os.path.join(repo, "bin", "motion-pipeline-dev"), "--version"], env,
             stdin_text="y\n")
    problems = []
    if r.returncode != 0:
        problems.append(f"bootstrap+exec rc={r.returncode} (must be 0); stderr={r.stderr!r}")
    if "0.0.0-fake" not in r.stdout:
        problems.append(f"door must exec the bootstrapped venv python; stdout={r.stdout!r}")
    if "motion-pipeline (DEV) — checkout" not in r.stderr:
        problems.append(f"checkout banner missing after bootstrap: {r.stderr[:200]!r}")
    for flag in flags:
        if os.path.exists(flag):
            problems.append("bootstrap with uv present must not download")
    return problems


def test_doors_source_the_kit():
    """Regression guard (summon-skills 0.5.0 lesson): the door must source BOTH kit
    libraries — forgetting door-uv.sh breaks the private-uv route with
    'door_need_uv: not found'. Also pins the render_scene progress line keeping stderr
    (check-code SILENT-STDERR fix, floor rollout Task 7)."""
    problems = []
    with open(DEV, encoding="utf-8") as f:
        door = f.read()
    for needle in ("lib/door/door.sh", "lib/door/door-uv.sh"):
        if needle not in door:
            problems.append(f"dev door must source {needle}")
    scene = os.path.join(ROOT, "tools", "render_scene.sh")
    with open(scene, encoding="utf-8") as f:
        for line in f:
            if '"code":"capture"' in line and "grep -o" in line and "2>/dev/null" in line:
                problems.append("render_scene.sh progress grep swallows stderr again: "
                                f"{line.strip()}")
    return problems


def test_readme_documents_the_doors():
    """The README's "Requirements and floor" table must list both doors (the floor
    contract's user-facing home)."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    problems = []
    if "## Requirements and floor" not in readme:
        problems.append("README lacks the '## Requirements and floor' section")
    for door in ("bin/motion-pipeline-dev", "bin/motion-pipeline"):
        if door not in readme:
            problems.append(f"README floor table must name the door {door}")
    return problems


CHECKS = [("dev door reason path (no CLT, spawn seam)", test_dev_door_reason_path),
          ("shim forwards the reason path", test_shim_forwards_reason_path),
          ("broken install is REASON never CRASH", test_broken_install_is_reason_never_crash),
          ("happy path runs the checkout app", test_happy_path_runs_the_checkout_app),
          ("TTY offer declined installs nothing", test_tty_offer_declined_installs_nothing),
          ("TTY offer accepted bootstraps then execs",
           test_tty_offer_accepted_bootstraps_then_execs),
          ("doors source the kit + render_scene keeps stderr", test_doors_source_the_kit),
          ("README documents the doors", test_readme_documents_the_doors)]


def main():
    failures = []
    for name, fn in CHECKS:
        if os.uname().sysname != "Darwin" and "no CLT" in name:
            print(f"  SKIP: {name} (the CLT-shim simulation is macOS-only)")
            continue
        problems = fn()
        for p in problems:
            print(f"  FAIL: {name}: {p}")
        if not problems:
            print(f"  PASS: {name}")
        failures.extend(problems)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
