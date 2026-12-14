"""util.py — tiny IO helpers so file handles always close (ruff SIM115 sweep, 0.8.2).

`load_json(p)` leaks a handle until GC; these one-liners are the package's
 sanctioned way to read files and keep the lint rule honest without scattering `with`.
"""
import importlib.util
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT_LIB = os.path.join(REPO_ROOT, 'lib')

SURFACES = ('auto', 'terminal', 'herdr', 'desktop')

# Claude Code reads these from the shell: when set, plain `claude` already has a route
_CREDENTIAL_VARS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL',
                    'CLAUDE_CODE_OAUTH_TOKEN')
# set only inside a RUNNING Claude Code session: an env that has them was inherited from one
# (e.g. Terminal.app started by a session), so its credentials are that session's, not the user's
_SESSION_MARKERS = ('CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_CODE_SESSION_ID')
_SESSION_VARS = _SESSION_MARKERS + (
    'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_PROJECT_DIR', 'CLAUDE_ENV_FILE',
    'CLAUDE_CODE_MESSAGING_SOCKET', 'CLAUDE_CODE_MESSAGING_TOKEN', 'CLAUDE_CODE_CHILD_NOTES_DIR',
    'CLAUDE_CODE_SESSION_ATTENDED')


def leaked_vars(env):
    """The parent-session vars (its markers + credentials) a new window must not inherit; ()
    when the env is a real shell's. Lives here (not claude_session) because claude_session
    imports free_agents — this is the acyclic home both openers share."""
    if not any(env.get(m) for m in _SESSION_MARKERS):
        return ()
    return tuple(v for v in _SESSION_VARS + _CREDENTIAL_VARS if v in env)


def read_text(path, errors='strict'):
    with open(path, encoding='utf-8', errors=errors) as f:
        return f.read()


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def dump_json(path, data):
    import os
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    os.replace(tmp, path)


# ---- vendored kits (K8, plan 2026-12-12-native-surface-spawning) ------------------------
# lib/spawn + lib/tls are vendored from run-to-completion with `door-kit vendor --kit <kit>` and
# are NEVER hand-edited here; .rtc/pre-flight.sh re-checks them (checksums + staleness) before
# any release. Paths resolve relative to this file, never a hardcoded checkout (portable repos).

def kit_spawn_sh():
    """The vendored spawn kit's entry point."""
    return os.path.join(KIT_LIB, 'spawn', 'spawn.sh')


def kit_labels():
    """Shared UI wording (surface toggle, needs-broker) read from the vendored labels.json —
    the same file csl reads; never re-typed."""
    return load_json(os.path.join(KIT_LIB, 'spawn', 'labels.json'))


def load_kit_module(name, relpath):
    """Load a vendored kit module by path under a unique sys.modules name, so two consumers'
    copies never collide (plan Global Constraints: never via sys.path)."""
    path = os.path.join(KIT_LIB, relpath)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def spawn_argv(surface, cwd, title, prompt_file, argv, model=None):
    """`spawn.sh open` argv for the vendored kit (lib/spawn/CONTRACT.md §1): the cwd is
    real-pathed HERE (Desktop refuses symlinked paths), the prompt travels in --prompt-file
    (appended as the last positional argument, or q= in the desktop draft link), and --model
    names what a desktop link cannot carry (pick=)."""
    args = ['sh', kit_spawn_sh(), 'open', '--surface', surface,
            '--cwd', os.path.realpath(cwd), '--title', title]
    if prompt_file:
        args += ['--prompt-file', prompt_file]
    if model:
        args += ['--model', model]
    return args + ['--', *argv]
