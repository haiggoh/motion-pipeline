#!/usr/bin/env bash
# pre-flight.sh — flaky-shard pass: load-sensitive TUI/PTY/venv tests run SEPARATELY at low
# parallelism (Playbook-split-monolithic: the parallel gate must not pay for load flakes).
# 2026-11-21: four ship gates died on rotating flakes (PTY hang, pip timeout, render
# timeout, worker-cancel race) — all local-load, none NVIDIA (this repo's tests make no
# provider calls; tests/test_no_external_api_calls.py guards that).
set -euo pipefail
top="$(git rev-parse --show-toplevel)"
cd "$top"
# 0.8.13: the hyperframes pin must be at npm latest before anything ships
# (tools/check_hf_latest.py; MP_HF_PIN_HOLD names the one version being skipped)
.venv/bin/python tools/check_hf_latest.py || exit 1
# 0.8.14 (user: the most recent ffmpeg too): the static ffmpeg fallback is the newest release and
# its pinned downloads are alive (tools/check_ffmpeg_latest.py; MP_FFMPEG_PIN_HOLD skips one)
.venv/bin/python tools/check_ffmpeg_latest.py || exit 1
.venv/bin/python -m pytest tests -q -p no:cacheprovider -m 'flaky' -rfEs   # serial: PTY/process tests are load-fragile
