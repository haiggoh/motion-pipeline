"""0.9.3: the conftest Finder fence — a fake `open` first on PATH logs instead of opening Finder."""
import os
import shutil
import subprocess


def test_open_on_path_is_the_fence_not_the_system_one():
    found = shutil.which('open')
    assert found and found != '/usr/bin/open' and 'openfence' in found, found


def test_a_reached_open_is_logged_not_run(open_calls, tmp_path):
    subprocess.run(['open', '-R', str(tmp_path)], check=True)
    assert open_calls() == [f'-R {tmp_path}']


def test_a_child_process_hits_the_fence_too(open_calls, tmp_path):
    subprocess.run(['sh', '-c', f'open "{tmp_path}"'], check=True, env=dict(os.environ))
    assert open_calls() == [str(tmp_path)]
