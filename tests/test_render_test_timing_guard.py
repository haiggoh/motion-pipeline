"""0.13.4: --render-test on a project with NO timing.json — the shipped entry exits 2 with the
message, never the FileNotFoundError traceback that v0.13.3 shipped.

Found by dogfooding the released 0.13.3 through the installed binary: render_test() calls
generate() FIRST, and generate() loads timing.json unconditionally, so the 0.13.3 guard in
_render_test_stills sat one frame too deep to ever fire through the CLI. The 0.13.3 test passed
because it called the helper directly — the QC reviewer's R2 point ("drive the real argv"), whose
fixture fix was not applied. Both routes are pinned here: plain --render-test and --stills."""
import os
import subprocess
import sys

import pytest
from projfix import ROOT, make_project

from motion_pipeline import generate


def _entry(*args):
    return subprocess.run([sys.executable, '-m', 'motion_pipeline', *args],
                          capture_output=True, text=True, cwd=ROOT)


def _project_without_timings(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    generate.generate(d)                       # builds src/ the way a saved project would
    os.remove(os.path.join(d, 'timing.json'))  # the user has not run the align step (3) yet
    return d


@pytest.mark.parametrize('extra', [[], ['--stills', 'w1']],
                         ids=['plain-render-test', 'stills'])
def test_render_test_without_timing_json_exits_2_at_the_entry(tmp_path, extra):
    d = _project_without_timings(tmp_path)
    r = _entry('--render-test', d, *extra)
    assert r.returncode == 2, (r.returncode, r.stdout[-300:], r.stderr[-300:])
    assert 'timing.json' in r.stderr, r.stderr[-300:]
    assert 'save the timings' in r.stderr, r.stderr[-300:]
    # the outcome, not the exit code: the 0.13.3 defect was a traceback with exit 1
    assert 'Traceback' not in r.stderr and 'Traceback' not in r.stdout, \
        (r.stderr[-300:], r.stdout[-300:])
