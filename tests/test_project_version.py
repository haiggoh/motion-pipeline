"""part 2 Part A Task 1: project.json carries mp_version (the app VERSION that made it); a project
stamped ABOVE this app is refused BEFORE validate(), so a newer key (e.g. 'decisions') never hits
the foreign-key error that wrongly tells the user to move it into ai_graphics/."""
import json
import os

import pytest
from projfix import make_project

from motion_pipeline import project


def _write(d, p):
    with open(os.path.join(d, 'project.json'), 'w') as f:
        json.dump(p, f)


def test_new_project_is_stamped():
    assert project.default_project('x')['mp_version'] == project.package_version()
    assert project.version_tuple(project.package_version())   # the shipped VERSION parses


def test_legacy_project_without_stamp_loads(tmp_path):
    d = make_project(tmp_path / 'Sevenone ADF — test')
    p = json.load(open(os.path.join(d, 'project.json')))
    p.pop('mp_version', None)
    _write(d, p)
    assert 'mp_version' not in project.load(d)


def test_too_new_project_refused_before_foreign_key_check(tmp_path):
    d = make_project(tmp_path / 'Sevenone ADF — test', 'Sevenone ADF — test')
    p = json.load(open(os.path.join(d, 'project.json')))
    p['mp_version'] = '99.0.0'
    p['decisions'] = {'style': 'bold-shapes'}          # a key a newer app owns
    _write(d, p)
    with pytest.raises(project.ProjectTooNew, match='update this app') as e:
        project.load(d)
    msg = str(e.value)
    assert '"Sevenone ADF — test" was made with motion-pipeline 99.0.0' in msg, msg
    assert f'(this app is {project.package_version()})' in msg, msg
    assert 'brew update && brew upgrade motion-pipeline' in msg, msg
    assert 'ai_graphics' not in msg, msg


def test_bad_stamp_names_the_key(tmp_path):
    d = make_project(tmp_path / 'p')
    p = json.load(open(os.path.join(d, 'project.json')))
    p['mp_version'] = '0.8'
    _write(d, p)
    with pytest.raises(ValueError, match='mp_version'):
        project.load(d)
    with pytest.raises(ValueError, match='mp_version'):
        project.version_tuple('0.8')
