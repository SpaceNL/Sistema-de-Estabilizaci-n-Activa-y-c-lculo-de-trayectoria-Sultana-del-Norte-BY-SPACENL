"""Saved cases must outlive the onefile extraction, without CAD substitution."""
from dataclasses import replace
import json
from pathlib import Path
import sys

import pytest

from app.services.cfd_contract import CfdCaseRequest
from app.services.cfd_experiments import save_cases, load_cases


def bundled_model(root, content=b'approved geometry fixture'):
    path = root/'data/models/cohete_cfd_cerrado.step'
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    return path


def make_request(path):
    return CfdCaseRequest('persistent', 'steady', 20,0,0,0,(0,0,0,0),False, rocket_stl_path=str(path), cores=2)


def test_saved_bundled_model_reloads_after_extraction_directory_changes(tmp_path, monkeypatch):
    first, second = tmp_path/'_MEI old', tmp_path/'_MEI new'
    old = bundled_model(first)
    current = bundled_model(second)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr('app.runtime.application_root', lambda: first)
    path = tmp_path/'cases.json'
    save_cases(path, [make_request(old)], selected=[True])
    old.unlink()  # Only the disposable fixture: simulates onefile cleanup.
    monkeypatch.setattr('app.runtime.application_root', lambda: second)
    cases, selected = load_cases(path)
    assert cases[0].rocket_stl_path == str(current.resolve())
    assert Path(cases[0].rocket_stl_path).is_file()
    assert selected == (True,)


def test_external_model_with_same_name_is_never_replaced_by_bundle(tmp_path, monkeypatch):
    root = tmp_path/'_MEI'
    bundled_model(root)
    external = tmp_path/'cohete_cfd_cerrado.step'
    external.write_bytes(b'user external geometry')
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr('app.runtime.application_root', lambda: root)
    path = tmp_path/'external.json'
    save_cases(path, [make_request(external)])
    external.unlink()
    cases, _ = load_cases(path)
    assert cases[0].rocket_stl_path == str(external)
    assert 'bundled_geometry' not in json.loads(path.read_text())


def test_changed_bundled_geometry_is_rejected_instead_of_silently_migrating(tmp_path, monkeypatch):
    first, second = tmp_path/'_MEI old', tmp_path/'_MEI new'
    old = bundled_model(first)
    bundled_model(second, b'different geometry')
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr('app.runtime.application_root', lambda: first)
    path = tmp_path/'cases.json'
    save_cases(path, [make_request(old)])
    monkeypatch.setattr('app.runtime.application_root', lambda: second)
    with pytest.raises(ValueError, match='SHA256'):
        load_cases(path)


def test_bundled_binding_cannot_escape_model_directory(tmp_path, monkeypatch):
    root = tmp_path/'_MEI'
    model = bundled_model(root)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr('app.runtime.application_root', lambda: root)
    path = tmp_path/'cases.json'
    save_cases(path, [make_request(model)])
    value = json.loads(path.read_text())
    value['bundled_geometry'] = [{'case_index':0,'path':'../private.step','sha256':'0'*64}]
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='integrada'):
        load_cases(path)
