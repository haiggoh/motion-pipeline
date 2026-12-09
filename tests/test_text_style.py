"""Task 4 (0.8.0, user Q1): the text_style field + "Text animation" menu step.

validate() accepts text_style and rejects an unknown name with the valid names listed;
a 0.7.0-era project.json WITHOUT the key loads fine and consumers read DEFAULT ('slide-up');
STEPS gains 'textstyle' after 'inputs' (graphics becomes digit 7, render 8); the menu screen
lists STYLES labels (data-driven: a monkeypatched extra row appears) and saves the choice
into project.json. TUI assertions use visible geometry at 80x24, not just widget presence.
"""
import json
import os

import pytest
from projfix import make_project

from motion_pipeline import project as project_mod
from motion_pipeline import text_styles
from motion_pipeline.tui.app import STEPS


def test_validate_accepts_known_and_rejects_unknown_text_style():
    p = project_mod.default_project('t')
    assert p['text_style'] == text_styles.DEFAULT == 'slide-up'
    for name in text_styles.STYLES:
        p['text_style'] = name
        project_mod.validate(p)  # must not raise
    p['text_style'] = 'bogus-style'
    with pytest.raises(ValueError) as ei:
        project_mod.validate(p)
    msg = str(ei.value)
    assert 'bogus-style' in msg and all(s in msg for s in text_styles.STYLES), msg


def test_legacy_project_without_text_style_loads_and_defaults(tmp_path):
    d = tmp_path / 'legacy'
    d.mkdir()
    p = project_mod.default_project('legacy')
    del p['text_style']  # 0.7.0-era file has no such key
    project_mod.save(str(d), p)  # validate must accept the missing key
    loaded = project_mod.load(str(d))
    assert 'text_style' not in loaded
    assert loaded.get('text_style', text_styles.DEFAULT) == 'slide-up'


def test_steps_has_text_animation_after_inputs():
    ids = [k for k, _ in STEPS]
    # 0.10.0 Task 3: zones/bgtest left the menu (keys 0-6); their screens stay wired in SCREENS
    assert ids == ['project', 'colours', 'fonts', 'inputs', 'design', 'graphics', 'render'], ids


def test_generate_refuses_unknown_text_style_with_valid_names(tmp_path):
    """QC finding: generate() indexed STYLES directly — a bogus text_style raised a bare
    KeyError. Now it raises the same friendly message validate() gives."""
    from motion_pipeline import generate
    pd = make_project(str(tmp_path / 'p'))
    p = project_mod.load(pd)
    p['text_style'] = 'bogus'
    json.dump(p, open(os.path.join(pd, 'project.json'), 'w'))  # write raw, bypassing validate
    with pytest.raises(ValueError) as ei:
        generate.generate(pd)
    assert 'bogus' in str(ei.value) and 'slide-up' in str(ei.value), str(ei.value)


def test_text_styles_importable_before_generate():
    """QC finding: text_styles and generate reference each other — both imports are lazy
    (function-level), so either module must import cleanly first, in either order."""
    import subprocess
    import sys
    for order in ('import motion_pipeline.text_styles, motion_pipeline.generate',
                  'import motion_pipeline.generate, motion_pipeline.text_styles'):
        r = subprocess.run([sys.executable, '-c', order], capture_output=True, text=True)
        assert r.returncode == 0, (order, r.stderr[-300:])


def test_styles_table_shape():
    for name, st in text_styles.STYLES.items():
        assert st.label and st.granularity in ('word', 'letter')
        assert callable(st.layout) and callable(st.tween_js) and st.css
        assert st.tween_js(), f'{name}: tween_js must emit the loop'

# the screen-level assertions moved to tests/test_design_screen.py (the wizard's page 1 is the
# data-driven style list now); model-level tests above stay here.
