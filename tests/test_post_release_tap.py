"""post-release.sh tap bump must survive a stale tap clone (2026-12-01 defect: the tap's
hourly auto-bump moved origin/main, the push went non-fast-forward, the wys guard refused it
as a force-push, and the release shipped with the formula NOT bumped — hit on v0.8.9–v0.8.12).

Fixture: a bare repo plays the tap's origin; a clone of it is MP_TAP_DIR; a fake product repo
(VERSION + dist/mp-<v>.tar.gz) is the cwd. A second commit lands on origin/main AFTER the clone
(simulating the bot), then post-release.sh must fetch+rebase and push fast-forward."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, '.rtc', 'post-release.sh')

FORMULA = f'''class MotionPipeline < Formula
  url "https://github.com/haiggoh/motion-pipeline/releases/download/v0.0.1/mp-0.0.1.tar.gz"
  sha256 "{'0' * 64}"
end
'''


def _run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, f'{cmd} failed: {r.stderr[-400:]}'
    return r


def _fixture(tmp_path, version='9.9.9'):
    # the script's identity check matches '*github.com/haiggoh/homebrew-tap*' in the origin URL —
    # a file:// bare repo under that path satisfies it AND keeps fetch/push offline
    origin = tmp_path / 'github.com' / 'haiggoh' / 'homebrew-tap.git'
    origin.parent.mkdir(parents=True)
    _run(['git', 'init', '-q', '--bare', '-b', 'main', str(origin)], tmp_path)
    tap = tmp_path / 'tap'
    _run(['git', 'clone', '-q', f'file://{origin}', str(tap)], tmp_path)
    _run(['git', 'config', 'user.email', 't@t'], tap)
    _run(['git', 'config', 'user.name', 't'], tap)
    (tap / 'Formula').mkdir()
    (tap / 'Formula' / 'motion-pipeline.rb').write_text(FORMULA)
    _run(['git', 'add', '-A'], tap)
    _run(['git', 'commit', '-qm', 'init'], tap)
    _run(['git', 'push', '-q', 'origin', 'main'], tap)
    prod = tmp_path / 'prod'
    prod.mkdir()
    _run(['git', 'init', '-q', '-b', 'main', str(prod)], tmp_path)
    (prod / 'VERSION').write_text(version + '\n')
    (prod / 'dist').mkdir()
    (prod / 'dist' / f'mp-{version}.tar.gz').write_bytes(b'fake-tarball')
    return origin, tap, prod


def _bot_bump(origin, tmp_path):
    """Advance origin/main with an unrelated commit after the tap was cloned (the auto-bump)."""
    other = tmp_path / 'other'
    _run(['git', 'clone', '-q', str(origin), str(other)], tmp_path)
    _run(['git', 'config', 'user.email', 'bot@t'], other)
    _run(['git', 'config', 'user.name', 'bot'], other)
    f = other / 'Formula' / 'free-agents.rb'
    f.write_text('class FreeAgents < Formula\nend\n')
    _run(['git', 'add', '-A'], other)
    _run(['git', 'commit', '-qm', 'bump: free-agents'], other)
    _run(['git', 'push', '-q', 'origin', 'main'], other)


def test_post_release_pushes_fast_forward_over_stale_tap(tmp_path):
    origin, tap, prod = _fixture(tmp_path)
    _bot_bump(origin, tmp_path)   # origin/main now ahead of the tap clone
    env = dict(os.environ, MP_TAP_DIR=str(tap))
    r = subprocess.run(['bash', SCRIPT], cwd=prod, env=env, capture_output=True, text=True)
    assert r.returncode == 0, f'post-release failed on a stale tap clone: {r.stderr[-500:]}'
    assert 'tap pushed' in r.stdout
    # the bump landed ON TOP of the bot's commit, and the push was a fast-forward
    tip = _run(['git', 'log', '--format=%s', '-2', 'main'], origin).stdout.splitlines()
    assert tip[0] == 'motion-pipeline 9.9.9', tip
    assert tip[1].startswith('bump: free-agents'), tip
    local = _run(['git', 'rev-parse', 'main'], tap).stdout.strip()
    remote = _run(['git', 'rev-parse', 'main'], origin).stdout.strip()
    assert local == remote, 'tap clone did not end up at origin/main'
    formula = (tap / 'Formula' / 'motion-pipeline.rb').read_text()
    assert 'download/v9.9.9/mp-9.9.9.tar.gz' in formula
