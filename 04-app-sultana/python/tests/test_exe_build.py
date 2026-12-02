"""Packaging contracts: preserve old delivery and embed the pinned solver."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path


def builder():
    path = Path(__file__).resolve().parents[2]/'build_exe.py'
    spec = importlib.util.spec_from_file_location('exe_builder_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_targets_new_directory_and_collects_integrated_solver(tmp_path):
    module = builder()
    target = tmp_path/'experimental ángulo'
    assert callable(getattr(module, 'build_command', None)), 'build command needs an inspectable boundary'
    command = module.build_command(target)
    assert command[command.index('--distpath')+1] == str(target)
    assert '--onefile' in command and '--windowed' in command
    assert not any('presentation-ui' in part for part in command)
    assert any('su2-native' in part and 'SU2_CFD.exe' in part for part in command)
    assert str(module.ROOT/'output') != command[command.index('--distpath')+1]


def test_manifest_hashes_bundle_source_and_approved_geometry(tmp_path):
    module = builder()
    assert callable(getattr(module, 'write_manifest', None))
    target = module.write_manifest(tmp_path)
    manifest = json.loads(target.read_text(encoding='utf-8'))
    assert manifest['solver']['version'] == '8.5.0'
    assert manifest['solver']['parallelism'] == 'openmp'
    assert manifest['solver']['default_threads'] == 2
    assert manifest['geometry_sha256'] == sha256((module.ROOT/'data/models/cohete_cfd_cerrado.step').read_bytes()).hexdigest()
    assert manifest['presentation_only'] is False
    assert manifest['qualification']['clean_windows_verified'] is False
    assert len(manifest['solver']['sha256']) == 64
    assert 'app/services/su2_live.py' in manifest['python_sources']


def test_presentation_bundle_embeds_filtered_ui_and_records_default_cad(tmp_path):
    module = builder()
    manifest_path = module.write_manifest(tmp_path, presentation=True)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    command = module.build_command(tmp_path, presentation=True)
    marker = tmp_path/'presentation-ui'
    assert manifest['filtered_display'] is True and manifest['presentation_only'] is False
    assert manifest['geometry_sha256'] == sha256((module.ROOT/'data/models/cohete_cfd_cerrado.step').read_bytes()).hexdigest()
    assert marker.is_file() and f'{marker};.' in command


def test_missing_solver_blocks_build_instead_of_external_fallback(tmp_path, monkeypatch):
    import pytest
    module = builder()
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    with pytest.raises(RuntimeError, match='SU2'):
        module.build_command(tmp_path/'delivery')


def test_replaced_native_solver_is_rejected_before_packaging(tmp_path, monkeypatch):
    import pytest
    module = builder()
    binary = tmp_path/'third_party/su2-native/SU2_CFD.exe'
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'not the approved release binary')
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    with pytest.raises(RuntimeError, match='SHA256'):
        module.solver_binary()


def test_build_dll_search_does_not_collect_unrelated_path_libraries(monkeypatch):
    module = builder()
    monkeypatch.setenv('PATH', r'C:\unrelated-poppler\bin;C:\unrelated-openssl\bin')
    monkeypatch.setenv('KEEP_BUILD_SETTING', 'preserved')
    environment = module.build_environment()
    assert 'unrelated' not in environment['PATH']
    assert str(Path(module.sys.executable).parent) in environment['PATH']
    assert str(Path(os.environ['SystemRoot'])/'System32') in environment['PATH']
    assert environment['KEEP_BUILD_SETTING'] == 'preserved'


def test_clean_build_resolves_qt_icu_to_windows_not_poppler():
    import subprocess
    module = builder()
    command = [module.sys.executable, '-c',
        "from PyInstaller.depend.bindepend import get_imports; "
        "from pathlib import Path; import PySide6; "
        "print(next(p for n,p in get_imports(str(Path(PySide6.__file__).parent/'Qt6Core.dll')) if n.lower()=='icuuc.dll'))"]
    result = subprocess.run(command, env=module.build_environment(), capture_output=True, text=True, check=True)
    assert Path(result.stdout.strip()).resolve() == (Path(os.environ['SystemRoot'])/'System32/icuuc.dll').resolve()


def test_data_resources_exclude_fusion_work_and_original_backups():
    module = builder()
    resources = module.data_resources()
    assert module.ROOT/'data/models/cohete_cfd_cerrado.step' in resources
    assert module.ROOT/'data/models/ensamble_naca_661_212.stl' in resources
    assert module.ROOT/'data' not in resources
    assert module.ROOT/'data/models' not in resources
    assert not any('fusion_su2_work' in str(p) or 'originals' in str(p) for p in resources)
