#!/usr/bin/env bash
# pre-flight.sh — flaky-shard pass: load-sensitive TUI/PTY/venv tests run SEPARATELY at low
# parallelism (Playbook-split-monolithic: the parallel gate must not pay for load flakes).
# 2026-11-21: four ship gates died on rotating flakes (PTY hang, pip timeout, render
# timeout, worker-cancel race) — all local-load, none NVIDIA (this repo's tests make no
# provider calls; tests/test_no_external_api_calls.py guards that).
#
# usage: .rtc/pre-flight.sh [--help]
#   (no args)   the door-kit gate for the vendored lib/ kits (K8), then the flaky shard
#   --help      print this usage, exit 0
case "${1:-}" in
  "") ;;
  -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "usage: .rtc/pre-flight.sh [--help] (no other arguments)" >&2; exit 2 ;;
esac
set -euo pipefail
top="$(git rev-parse --show-toplevel)"
cd "$top"

# ---- K8: vendored kits — lib/spawn + lib/tls come from run-to-completion via door-kit and are
# NEVER edited here. The gate re-checks the manifest checksums AND staleness against the rtc
# source (door-kit check --kit <kit> --against "$RTC_ROOT" .): exit 1 edited/missing, 3 stale,
# 4 rtc source unavailable. Inside a release the rtc source must exist — missing is a FAIL,
# never a skip. RTC_ROOT comes from the env or is self-discovered as the run-to-completion
# checkout next to this repo's canonical checkout (releases run from a git worktree on the dev
# Mac only, so no hardcoded path is needed). Runs FIRST (usage says so): a broken kit must
# fail fast, before the network checks and the load-fragile flaky shard.
for _kit in spawn tls; do
  if [ ! -f "lib/$_kit/door-kit.json" ]; then
    echo "✖ lib/$_kit/door-kit.json is missing — the vendored kit must ship with the release; re-vendor with: \$RTC_ROOT/bin/door-kit vendor --kit $_kit ." >&2
    exit 1
  fi
done
RTC_ROOT="${RTC_ROOT:-}"
if [ -z "$RTC_ROOT" ]; then
  _common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$_common" ] && [ "$(basename "$_common")" = ".git" ]; then
    RTC_ROOT="$(dirname "$(dirname "$_common")")/run-to-completion"
  fi
fi
if [ -z "$RTC_ROOT" ] || [ ! -x "$RTC_ROOT/bin/door-kit" ]; then
  echo "✖ the run-to-completion source is unavailable (RTC_ROOT=${RTC_ROOT:-<unresolved>}, no bin/door-kit) — FAIL (release gate; set RTC_ROOT to the run-to-completion checkout)" >&2
  exit 1
fi
_dk_rc=0
for _kit in spawn tls; do
  "$RTC_ROOT/bin/door-kit" check --kit "$_kit" --against "$RTC_ROOT" . || _dk_rc=$?
done
if [ "$_dk_rc" != 0 ]; then
  echo "✖ door-kit check FAILED (rc=$_dk_rc): a vendored lib/ kit was hand-edited, is stale vs $RTC_ROOT, or the rtc source is unavailable (exit 4) — re-vendor with: $RTC_ROOT/bin/door-kit vendor --kit spawn . && $RTC_ROOT/bin/door-kit vendor --kit tls ." >&2
  exit "$_dk_rc"
fi
echo "✓ door-kit check: lib/spawn + lib/tls clean and current vs $RTC_ROOT"

# 0.8.13: the hyperframes pin must be at npm latest before anything ships
# (tools/check_hf_latest.py; MP_HF_PIN_HOLD names the one version being skipped)
.venv/bin/python tools/check_hf_latest.py || exit 1
# 0.8.14 (user: the most recent ffmpeg too): the static ffmpeg fallback is the newest release and
# its pinned downloads are alive (tools/check_ffmpeg_latest.py; MP_FFMPEG_PIN_HOLD skips one)
.venv/bin/python tools/check_ffmpeg_latest.py || exit 1
.venv/bin/python -m pytest tests -q -p no:cacheprovider -m 'flaky' -rfEs   # serial: PTY/process tests are load-fragile
