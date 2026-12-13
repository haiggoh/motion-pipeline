#!/bin/sh
# test_doors.sh — every door listed in README "Requirements and floor" must probe WORKS or
# REASON at the base floor (never CRASH, never SILENT). Run: sh tests/test_doors.sh
# The probe classifier (floor-sandbox.sh): WORKS = exit 0 + stdout; REASON = non-zero +
# a stderr line naming the dependency or an install command; SILENT/CRASH fail here.
# floor-sandbox.sh comes from run-to-completion (the door-kit source): resolved from PATH,
# else from the newest installed plugin cache. Never a skip — a missing tool is a FAIL.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
fail=0
STEPS=$(mktemp)
T=$(mktemp -d)
trap 'rm -f "$STEPS"; rm -rf "$T"' EXIT
printf 'true\n' > "$STEPS"

SANDBOX=$(command -v floor-sandbox.sh 2>/dev/null || true)
if [ -z "$SANDBOX" ]; then
  for d in ~/.claude/plugins/cache/haiggoh/run-to-completion/*/bin; do
    [ -x "$d/floor-sandbox.sh" ] && SANDBOX=$d/floor-sandbox.sh
  done
fi
if [ -z "$SANDBOX" ]; then
  echo "FAIL floor-sandbox.sh not found — install run-to-completion (the door-kit source) or put its bin on PATH"
  exit 1
fi

probe() { # <name> <cmd>
  name=$1; cmd=$2
  out=$("$SANDBOX" macos "$STEPS" --probe "$cmd" 2>/dev/null | tail -1)
  case $out in
    WORKS*|REASON*) printf 'ok   %s: %s\n' "$name" "$out" ;;
    *) printf 'FAIL %s: %s\n' "$name" "$out"; fail=1 ;;
  esac
}

# the dev door (README route): --help is static (works at any floor); --version runs the
# checkout app when the venv exists (WORKS) and prints the venv reason when it does not (REASON)
probe dev-door-help "sh '$ROOT/bin/motion-pipeline-dev' --help"
probe dev-door-version "sh '$ROOT/bin/motion-pipeline-dev' --version"
# the pyproject-script door: a thin forwarder to the dev door
probe cli-door "sh '$ROOT/bin/motion-pipeline' --version"

# no-venv copy (kit present, no .venv, no TTY): must print the classifier-compliant venv
# reason (`needs venv:`), REASON specifically — never the old exit-3 message (CRASH class).
mkdir -p "$T/repo/bin" "$T/repo/lib"
cp "$ROOT/bin/motion-pipeline-dev" "$T/repo/bin/"
cp -R "$ROOT/lib/door" "$T/repo/lib/"
NV_OUT=$("$SANDBOX" macos "$STEPS" --probe "sh '$T/repo/bin/motion-pipeline-dev' --version" 2>/dev/null | tail -1)
case $NV_OUT in
  REASON*needs*venv*) printf 'ok   no-venv-reason: %s\n' "$NV_OUT" ;;
  *) printf 'FAIL no-venv-reason: expected the `needs venv:` reason, got: %s\n' "$NV_OUT"; fail=1 ;;
esac

# Installed-route door: reached through a SYMLINK with a readlink-less PATH, the chase must
# fall back to `ls -l` (the 0.5.2-era keyswitch door measured the CRASH here). Through the
# symlink the door must reach the REAL checkout — a readlink-only chase lands on the link's
# dir and prints the broken-install reason instead (mutation-checked: a REASON verdict alone
# does NOT catch it — the reason's identity does).
ln -s "$ROOT/bin/motion-pipeline-dev" "$T/mpd-link"
VS_OUT=$("$SANDBOX" macos "$STEPS" --probe "sh '$T/mpd-link' --version" 2>/dev/null | tail -1)
case $VS_OUT in
  *"command not found"*|*door-kit*|*"needs install"*)
    printf 'FAIL via-symlink: the chase must resolve the real root silently (got: %s)\n' "$VS_OUT"; fail=1 ;;
  WORKS*|REASON*) printf 'ok   via-symlink: %s\n' "$VS_OUT" ;;
  *) printf 'FAIL via-symlink: %s\n' "$VS_OUT"; fail=1 ;;
esac

# Broken-install guard: a wrapper copy whose ROOT has no lib/door must print ONE reason
# (REASON, `needs door-kit:` — matches floor-sandbox's classifier regex), never the raw
# source crash (CRASH). Planted negative for the kit guard.
mkdir -p "$T/broken/bin"
cp "$ROOT/bin/motion-pipeline-dev" "$T/broken/bin/"
probe broken-install "sh '$T/broken/bin/motion-pipeline-dev' --version"
# the shim's sibling-missing guard (same class)
mkdir -p "$T/broken2/bin"
cp "$ROOT/bin/motion-pipeline" "$T/broken2/bin/"
probe broken-shim "sh '$T/broken2/bin/motion-pipeline' --version"

# Bare RELATIVE symlink target: a link in the door's own dir pointing at the real wrapper by
# bare name, invoked by ABSOLUTE path. The chase must join the link's directory; a valid
# install must reach the real door (WORKS/REASON), never the door-kit guard reason.
ln -s motion-pipeline-dev "$ROOT/bin/.t-mpd-link"
BARE_OUT=$("$SANDBOX" macos "$STEPS" --probe "sh '$ROOT/bin/.t-mpd-link' --version" 2>/dev/null | tail -1)
rm -f "$ROOT/bin/.t-mpd-link"
case $BARE_OUT in
  *"command not found"*|*door-kit*|*"needs install"*)
    printf 'FAIL bare-rel-link: the chase must resolve the link dir silently (got: %s)\n' "$BARE_OUT"; fail=1 ;;
  WORKS*|REASON*) printf 'ok   bare-rel-link: %s\n' "$BARE_OUT" ;;
  *) printf 'FAIL bare-rel-link: %s\n' "$BARE_OUT"; fail=1 ;;
esac

if [ "$fail" -eq 0 ]; then
  echo "all doors WORKS/REASON at the base floor"
fi
exit "$fail"
