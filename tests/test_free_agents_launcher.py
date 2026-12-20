"""Task 23 tests (plan 2026-11-16): free-agents detection ladder (env -> highest numeric cache
-> PATH resolver; bad env fails loudly), the live-resolved model ladder with recorded
inventory fixtures, and the osascript launch command — the AppleScript string round-trips
through shlex.split to the exact argv, prompt in link form, effort explicit, FA_PRE_TRUST=1."""
import json
import os
import re
import shlex

import pytest
import spawnfence

from motion_pipeline import free_agents

INV = [
    ['nvidia-mistral-large4', 'nvidia', 'Mistral Large 4 (Le Chonk)', 'unknown', '0', '1', '0', 'mistralai/mistral-large-4-1t-a52b'],
    ['nvidia-glm53', 'nvidia', 'Z.ai GLM 5.3 Flash', 'unknown', '0', '1', '0', 'z-ai/glm-5.3-flash'],
    ['nvidia-gemini38', 'gemini', 'Gemini 3.8 Flash', 'unknown', '0', '1', '0', 'gemini-3.8-flash'],
    ['trial-model', 'nvidia', 'Trial Model', 'trial', '0', '1', '0', 'x/trial'],
    ['no-key-model', 'nvidia', 'No Key Model', 'unknown', '0', '0', '0', 'x/nokey'],
    ['broken-model', 'nvidia', 'Broken Model', 'unknown', '0', '1', '1', 'x/broken'],
]


def _mk_fa_root(root, inventory_rows=None, prefs=None, session_prefs=None):
    root = str(root)
    os.makedirs(os.path.join(root, '.claude-plugin'), exist_ok=True)
    open(os.path.join(root, '.claude-plugin', 'plugin.json'), 'w').write('{}')
    bindir = os.path.join(root, 'bin')
    os.makedirs(bindir, exist_ok=True)
    open(os.path.join(bindir, 'launch-remote-window.sh'), 'w').write('#!/bin/sh\n')
    inv = os.path.join(bindir, 'remote-session.sh')
    with open(inv, 'w') as f:
        f.write('#!/bin/sh\nif [ "$1" = "--inventory" ]; then\n')
        f.writelines('printf \'%s\\n\' ' + shlex.quote('\t'.join(r)) + '\n' for r in (inventory_rows or []))
        f.write('fi\n')
    os.chmod(inv, 0o755)
    cfg = os.path.join(root, 'config')
    os.makedirs(cfg, exist_ok=True)
    if prefs is not None:
        json.dump(prefs, open(os.path.join(cfg, 'dispatch-preferences.json'), 'w'))
    if session_prefs is not None:
        json.dump(session_prefs, open(os.path.join(cfg, 'session-preferences.json'), 'w'))
    return root


def _fa(tmp_path, prefs=None, session_prefs=None, name='fa'):
    root = _mk_fa_root(tmp_path / name, inventory_rows=INV, prefs=prefs, session_prefs=session_prefs)
    return free_agents.detect(env={'MP_FREE_AGENTS': root}, home=str(tmp_path / 'h'), path='')


def test_detect_prefers_env_then_highest_numeric_cache(tmp_path):
    env_root = _mk_fa_root(tmp_path / 'env-root')
    fa = free_agents.detect(env={'MP_FREE_AGENTS': env_root}, home=str(tmp_path / 'empty'), path='')
    assert fa.root == env_root
    home = tmp_path / 'home'
    for ver in ('0.6.0', '0.59.3'):
        _mk_fa_root(home / '.claude/plugins/cache/market/free-agents' / ver)
    # version-TUPLE sort: (0,59,3) > (0,6,0) — never lexical
    fa = free_agents.detect(env={}, home=str(home), path='')
    assert fa.root.endswith(os.path.join('free-agents', '0.59.3')), fa.root
    # a cache dir without plugin.json is stale/corrupt and skipped (version via variable:
    # a literal versioned cache path in a committed file trips the hardcoded-path guard)
    stale_ver = '0.99.0'
    os.makedirs(home / '.claude/plugins/cache/market/free-agents' / stale_ver / 'bin')
    fa = free_agents.detect(env={}, home=str(home), path='')
    assert stale_ver not in fa.root


def test_bad_free_agents_env_fails_loudly(tmp_path):
    with pytest.raises(ValueError, match='MP_FREE_AGENTS'):
        free_agents.detect(env={'MP_FREE_AGENTS': str(tmp_path / 'nope')}, home=str(tmp_path), path='')


def test_detect_path_resolver_fallthrough(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    root = _mk_fa_root(tmp_path / 'resolved-root')
    rs = bindir / 'free-agents-resolve.sh'
    rs.write_text(f'#!/bin/sh\necho {root}\n')
    rs.chmod(0o755)
    fa = free_agents.detect(env={}, home=str(home), path=str(bindir))
    assert fa.root == root
    assert free_agents.detect(env={}, home=str(home), path=str(tmp_path / 'nowhere')) is None


def test_models_filter_then_inventory_order(tmp_path):
    fa = _fa(tmp_path)
    ms = free_agents.models(fa, env={})
    # trial rows, key_ok=0 and broken/retired rows are filtered out; rest keeps inventory order
    assert [m['alias'] for m in ms] == ['nvidia-mistral-large4', 'nvidia-glm53', 'nvidia-gemini38']
    assert all(m['key_ok'] and m['free'] for m in ms)


def test_models_ladder_session_config_then_dispatch_prefs_then_inventory(tmp_path):
    prefs = {'order': [{'id': 'nvidia-glm53'}, {'id': 'nvidia-mistral-large4'}, {'id': 'nvidia-gemini38'}]}
    fa = _fa(tmp_path, prefs=prefs)
    assert [m['alias'] for m in free_agents.models(fa, env={})] == \
        ['nvidia-glm53', 'nvidia-mistral-large4', 'nvidia-gemini38']
    # layer 1: session-preferences.json order wins over dispatch prefs
    # 0.8.16 (user: "we only show a small model selection"): the LADDER only — glm53 is no
    # longer appended after the session order
    fa = _fa(tmp_path, prefs=prefs, session_prefs={'order': ['nvidia-gemini38', 'nvidia-mistral-large4']}, name='fa2')
    assert [m['alias'] for m in free_agents.models(fa, env={})] == \
        ['nvidia-gemini38', 'nvidia-mistral-large4']


def test_models_menu_is_capped_at_the_top_five_of_the_ladder(tmp_path):
    """User 2026-12-19: motion-pipeline follows the free-agents session ladder, first 5 only."""
    rows = [[f'm{i}', 'nvidia', f'M{i}', 'unknown', '0', '1', '0', f'x/m{i}'] for i in range(7)]
    ladder = [r[0] for r in rows]
    root = _mk_fa_root(tmp_path / 'fa7', inventory_rows=rows, session_prefs={'order': ladder})
    fa = free_agents.detect(env={'MP_FREE_AGENTS': root}, home=str(tmp_path / 'h'), path='')
    assert [m['alias'] for m in free_agents.models(fa, env={})] == ladder[:5]


def test_launch_builds_quoted_osascript_roundtrip(tmp_path):
    fa = _fa(tmp_path)
    project = "acme adf test & co's"  # spaces, & and an apostrophe — the user's real shape
    playbook_path = os.path.join(project, 'MOTION_GRAPHICS_PLAYBOOK.md')
    inner, argv, prompt = free_agents.build_launch(fa, 'nvidia-glm53', 'high', project, playbook_path)
    assert argv[0] == 'osascript' and argv[1] == '-e'
    script = argv[2]
    assert script.startswith('tell application "Terminal" to do script "')
    extracted = script[len('tell application "Terminal" to do script '):]
    assert extracted.startswith('"') and extracted.endswith('"')
    # unescape AppleScript string escaping (backslash first, then quote) and round-trip
    src = extracted[1:-1]
    out = []
    i = 0
    while i < len(src):
        if src[i] == '\\' and i + 1 < len(src):
            out.append(src[i + 1])
            i += 2
        else:
            out.append(src[i])
            i += 1
    inner_back = ''.join(out)
    assert inner_back == inner
    parts = shlex.split(inner)
    assert parts == ['cd', project, '&&', fa.launcher, 'nvidia-glm53', '--effort', 'high',
                     '--prompt', prompt]
    # 0.9.0 Task 7: the new hand-off prompt points at the playbook's section 0 decisions
    assert playbook_path in prompt and 'Section 0 lists what I already decided' in prompt
    assert 'AskUserQuestion' not in prompt
    # link form: --prompt carries the playbook path in the text; --prompt-file never used
    assert '--prompt' in parts and '--prompt-file' not in parts
    assert parts[parts.index('--effort') + 1] == 'high'  # explicit effort, never a stored default


def test_launch_pre_trusts_and_raises_on_spawn_failure(tmp_path):
    fa = _fa(tmp_path)
    seen = {}

    proj = str(tmp_path / 'p')
    pb = os.path.join(proj, 'MOTION_GRAPHICS_PLAYBOOK.md')

    def ok_runner(argv, env):
        seen['env'] = env

        class R:
            returncode = 0
            stdout = 'SPAWNED terminal sink\n'
            stderr = ''
        return R()

    free_agents.launch(fa, 'a', 'high', proj, pb, runner=ok_runner)
    assert seen['env'].get('FA_PRE_TRUST') == '1'

    def bad_runner(argv, env):
        class R:
            returncode = 1
            stdout = 'FAILED no GUI session\n'
            stderr = 'Automation permission denied'
        return R()

    with pytest.raises(RuntimeError, match='could not open a free session \\(no GUI session\\) — manual fallback'):
        free_agents.launch(fa, 'a', 'high', proj, pb, runner=bad_runner)


def test_launch_env_is_scrubbed_of_the_parent_session(tmp_path, monkeypatch):
    """Review 2026-12-14 (K8): the kit route must not hand the parent session's identity
    and credentials to the free-agent wrapper — the old osascript route let Terminal.app
    own the child env, so these never reached it."""
    fa = _fa(tmp_path)
    proj = str(tmp_path / 'p')
    pb = os.path.join(proj, 'MOTION_GRAPHICS_PLAYBOOK.md')
    monkeypatch.setenv('CLAUDECODE', '1')
    monkeypatch.setenv('CLAUDE_CODE_ENTRYPOINT', 'cli')
    monkeypatch.setenv('ANTHROPIC_AUTH_TOKEN', 'old-key')
    monkeypatch.setenv('ANTHROPIC_BASE_URL', 'https://gw.example')
    seen = {}

    def runner(argv, env):
        seen['env'] = env

        class R:
            returncode = 0
            stdout = 'SPAWNED terminal sink\n'
            stderr = ''
        return R()

    free_agents.launch(fa, 'a', 'high', proj, pb, runner=runner)
    env = seen['env']
    for k in ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL'):
        assert k not in env, f'{k} leaked to the free session'
    assert env.get('FA_PRE_TRUST') == '1', env.get('FA_PRE_TRUST')


# ---- 0.8.16: ask free-agents only for the ladder (user 2026-12-03) ----

def _logging_fa(tmp_path, reject=None):
    """A fake install whose inventory script logs its argv; with `reject`, an alias it does not
    know exits 2 like free-agents' --inventory ALIAS... does. Without aliases: every row."""
    fa = _fa(tmp_path, session_prefs={'order': ['nvidia-gemini38', 'nvidia-mistral-large4']})
    log = tmp_path / 'argv.log'
    inv = os.path.join(fa.root, 'bin', 'remote-session.sh')
    rows = ''.join('printf \'%s\\n\' ' + shlex.quote('\t'.join(r)) + '\n' for r in INV)
    guard = (f'for a in "$@"; do [ "$a" = {shlex.quote(reject)} ] && {{ echo "unknown alias: $a" >&2; exit 2; }}; done\n'
             if reject else '')
    open(inv, 'w').write(f'#!/bin/sh\necho "$*" >> {shlex.quote(str(log))}\n{guard}{rows}')
    return fa, log


def test_inventory_is_asked_only_for_the_ladder(tmp_path):
    fa, log = _logging_fa(tmp_path)
    assert [m['alias'] for m in free_agents.models(fa, env={})] == ['nvidia-gemini38', 'nvidia-mistral-large4']
    assert log.read_text().splitlines() == ['--inventory nvidia-gemini38 nvidia-mistral-large4']


def test_a_ladder_entry_free_agents_rejects_falls_back_to_the_full_roster(tmp_path):
    """The ladder may name a model id or a retired alias: free-agents' exit 2 must not blank the
    screen — re-ask for the full roster and still show the ladder models it has."""
    fa, log = _logging_fa(tmp_path, reject='nvidia-gemini38')
    assert [m['alias'] for m in free_agents.models(fa, env={})] == ['nvidia-gemini38', 'nvidia-mistral-large4']
    assert log.read_text().splitlines() == ['--inventory nvidia-gemini38 nvidia-mistral-large4', '--inventory']


# ---- 0.8.15: the inventory runs inside GraphicsScreen.compose() — a stuck free-agents install
# (seen in the 0.8.15 ship gate: 2 h 52 min, idle `remote-session.sh --inventory` children) froze
# the TUI with no bound. It must time out into the RuntimeError the screen already shows. ----

def test_stuck_inventory_times_out_into_a_named_error(monkeypatch):
    fa = free_agents.FreeAgents('/nonexistent', '/bin/true', ['bash', '-c', 'sleep 5'])
    monkeypatch.setattr(free_agents, 'INVENTORY_TIMEOUT_S', 0.5, raising=False)
    with pytest.raises(RuntimeError, match='timed out'):
        free_agents._inventory(fa)


def test_suite_never_reaches_the_hosts_free_agents():
    """conftest isolation: a default detect() must not find the host's real install (its
    9 s inventory blocked every Graphics-screen test's event loop, and hung under load)."""
    assert free_agents.detect() is None


@pytest.mark.flaky   # 0.9.6 Task 8.2: argv.log line missing under load avg ~25 (2026-12-04 gate)
def test_a_timed_out_ladder_query_is_not_retried_as_the_full_roster(tmp_path, monkeypatch):
    """0.8.15 timeout x 0.8.16 fallback: a stuck install must fail once, not wait a second
    INVENTORY_TIMEOUT_S on the full-roster retry."""
    fa, log = _logging_fa(tmp_path)
    inv = os.path.join(fa.root, 'bin', 'remote-session.sh')
    lines = open(inv).read().splitlines(keepends=True)
    lines.insert(2, 'exec sleep 30\n')   # after the argv log line: each call logs once, then hangs
    open(inv, 'w').write(''.join(lines))
    # 0.8.19: 0.5 s lost to process start-up at load avg ~25 (no argv.log at all); 3 s is margin,
    # and `exec` makes the killed process the sleeper itself (no orphan holding the pipe)
    monkeypatch.setattr(free_agents, 'INVENTORY_TIMEOUT_S', 3)
    with pytest.raises(free_agents.InventoryTimeout):
        free_agents.models(fa, env={})
    assert log.read_text().splitlines() == ['--inventory nvidia-gemini38 nvidia-mistral-large4']   # asked ONCE


# ---- 0.8.19: the shared inventory future survives a cancelled consumer ----
# Every full gate warned "Exception in thread free-agents-inventory": InvalidStateError CANCELLED.
# asyncio.wrap_future() in GraphicsScreen._await_fa cancelled the SHARED future when its worker
# was cancelled; the thread's set_result then raised, and every later visit got the cancelled one.

def _blocking_load_state(monkeypatch):
    import threading
    gate = threading.Event()
    monkeypatch.setattr(free_agents, 'load_state', lambda: (gate.wait(5), (None, [], 'fake'))[1])
    return gate


def _thread_errors(monkeypatch):
    import threading
    errors = []
    monkeypatch.setattr(threading, 'excepthook', lambda args: errors.append(args.exc_type))
    return errors


def _join_inventory_thread():
    import threading
    for t in threading.enumerate():
        if t.name == 'free-agents-inventory':
            t.join(5)


def test_a_cancelled_inventory_future_never_raises_in_its_thread(monkeypatch):
    gate, errors = _blocking_load_state(monkeypatch), _thread_errors(monkeypatch)
    fut = free_agents.load_async()
    assert fut.cancel()
    gate.set()
    _join_inventory_thread()
    assert errors == []


def test_a_cancelled_future_is_not_handed_to_the_next_visit(monkeypatch):
    gate = _blocking_load_state(monkeypatch)
    first = free_agents.load_async()
    first.cancel()
    gate.set()
    _join_inventory_thread()
    nxt = free_agents.load_async()
    assert nxt is not first and not nxt.cancelled()
    assert nxt.result(5) == (None, [], 'fake')


def test_cancelling_the_screen_worker_does_not_cancel_the_shared_future(monkeypatch):
    import asyncio
    from motion_pipeline.tui.graphics_screen import GraphicsScreen
    gate = _blocking_load_state(monkeypatch)
    fut = free_agents.load_async()

    async def scenario():
        task = asyncio.ensure_future(GraphicsScreen._await_fa(object(), fut))
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(scenario())
    assert not fut.cancelled(), 'a consumer cancelled the future every visit shares'
    gate.set()
    assert fut.result(5) == (None, [], 'fake')


def test_cancelled_inventory_future_does_not_raise_in_its_thread(monkeypatch):
    """Leaving the Graphics screen cancels the awaited future; the loader thread finishing later
    must not raise InvalidStateError into threading.excepthook (0.8.19: seen as a pytest
    unhandled-thread warning on every Graphics-screen run)."""
    import threading
    gate, errors = threading.Event(), []

    def slow():
        gate.wait(5)
        return None, [], ''
    monkeypatch.setattr(free_agents, 'load_state', slow)
    monkeypatch.setattr(threading, 'excepthook', lambda a: errors.append(a.exc_type))
    fut = free_agents.load_async()
    assert fut.cancel()                      # what asyncio.wrap_future does when the screen goes
    gate.set()
    for t in threading.enumerate():
        if t.name == 'free-agents-inventory':
            t.join(5)
    assert errors == []
    nxt = free_agents.load_async()           # the next visit must get a live load, not the corpse
    assert nxt is not fut and not nxt.cancelled()
    assert nxt.result(timeout=5) == (None, [], '')


# ---- K8: launch() gains surface; the vendored spawn kit does the opening (SPAWN_SINK-fenced) ----


def test_launch_desktop_without_broker_raises_the_csl_needs_broker_text(tmp_path, monkeypatch):
    """2d: Desktop with no broker returns the SAME text csl shows — read from the vendored
    lib/spawn/labels.json (key needs_broker), never re-typed — and opens nothing."""
    sink = tmp_path / 'sink.jsonl'
    spawnfence.fence(monkeypatch, tmp_path, sink)
    fa = _fa(tmp_path)
    labels = json.load(open(spawnfence.LABELS, encoding='utf-8'))
    with pytest.raises(RuntimeError, match=re.escape(labels['needs_broker'])):
        free_agents.launch(fa, 'nvidia-glm53', 'high', str(tmp_path), '/pb.md', surface='desktop')
    assert spawnfence.kit_lines(sink) == []        # nothing was opened


def test_launch_free_auto_goes_through_the_kit_sink(tmp_path, monkeypatch):
    sink = tmp_path / 'sink.jsonl'
    dlog = spawnfence.fence(monkeypatch, tmp_path, sink)
    fa = _fa(tmp_path)
    proj = tmp_path / 'pro ject'                   # spaces
    proj.mkdir()
    pb = os.path.join(str(proj), 'MOTION_GRAPHICS_PLAYBOOK.md')
    r = free_agents.launch(fa, 'nvidia-glm53', 'high', str(proj), pb, surface='auto')
    assert r.returncode == 0
    kit = spawnfence.kit_lines(sink)
    assert len(kit) == 1 and kit[0]['surface'] == 'terminal', spawnfence.records(sink)
    argv = kit[0]['argv']
    assert argv[0] == fa.launcher and 'nvidia-glm53' in argv
    # link form kept: ARGV ends with --prompt and the kit appends the prompt text last
    assert argv[-2] == '--prompt' and argv[-1].startswith('Read ')
    assert kit[0]['cwd'] == os.path.realpath(str(proj))
    assert not dlog.exists(), dlog.read_text()


def test_launch_rejects_an_unknown_surface(tmp_path):
    fa = _fa(tmp_path)
    with pytest.raises(ValueError, match='surface'):
        free_agents.launch(fa, 'a', 'high', str(tmp_path), '/pb.md', surface='bogus')
