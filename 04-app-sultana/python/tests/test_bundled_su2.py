"""Bundled OpenMP must never silently select an external solver or MPI."""
from pathlib import Path
import sys

import pytest

from app.services import su2_runtime as runtime


def frozen_bundle(tmp_path, monkeypatch):
    root = tmp_path/'_MEI test'
    binary = root/'third_party/su2-native/SU2_CFD.exe'
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'bundled test fixture')
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr('app.runtime.application_root', lambda: root)
    monkeypatch.setenv('SU2_RUN', str(tmp_path/'wrong external solver'))
    return root, binary


def test_frozen_runtime_uses_bundled_solver_not_external_path(tmp_path, monkeypatch):
    root, binary = frozen_bundle(tmp_path, monkeypatch)
    def forbidden(*args, **kwargs):
        pytest.fail('bundled mode must not search PATH, WSL or external MPI')
    monkeypatch.setattr(runtime.shutil, 'which', forbidden)
    selected = runtime.find_runtime(tmp_path/'writable-case-root')
    assert selected.executable == str(binary.resolve())
    assert selected.parallelism == 'openmp'
    assert selected.kind == 'native' and selected.mpi == ''


def test_missing_bundled_solver_never_falls_back(tmp_path, monkeypatch):
    root, binary = frozen_bundle(tmp_path, monkeypatch)
    binary.unlink()
    monkeypatch.setattr(runtime.shutil, 'which', lambda name: pytest.fail('external fallback'))
    assert runtime.find_runtime(root) is None


def test_openmp_command_uses_requested_threads_not_mpi(tmp_path):
    selected = runtime.Su2Runtime('native', 'C:/bundle/SU2_CFD.exe', parallelism='openmp')
    assert runtime.solver_command(selected, tmp_path, 2) == [
        'C:/bundle/SU2_CFD.exe', 'config.cfg', '--threads', '2']


def test_legacy_runtime_keeps_mpi_semantics(tmp_path):
    selected = runtime.Su2Runtime('native', 'old-SU2.exe', 'old-mpiexec.exe')
    assert runtime.solver_command(selected, tmp_path, 2) == [
        'old-mpiexec.exe', '-n', '2', 'old-SU2.exe', 'config.cfg']


def test_openmp_environment_is_child_local():
    import os
    before = dict(os.environ)
    selected = runtime.Su2Runtime('native', 'SU2_CFD.exe', parallelism='openmp')
    env = runtime.child_environment(selected, ['SU2_CFD.exe', 'config.cfg', '--threads', '2'])
    assert env['OMP_NUM_THREADS'] == '2'
    assert env['OMP_DYNAMIC'] == 'FALSE'
    assert dict(os.environ) == before


def test_native_help_probe_does_not_require_solver_thread_arguments():
    selected = runtime.Su2Runtime('native', 'SU2_CFD.exe', parallelism='openmp')
    env = runtime.child_environment(selected, ['SU2_CFD.exe', '--help'])
    assert env['OMP_NUM_THREADS'] == '1'


def test_worker_environment_suppresses_splash_without_new_extraction():
    env = runtime.child_environment(None, ['SultanaSimulator.exe', '--su2-live'])
    assert env['PYINSTALLER_SUPPRESS_SPLASH_SCREEN'] == '1'
    assert env.get('PYINSTALLER_RESET_ENVIRONMENT') != '1'


def test_bundled_readonly_output_is_reported_before_geometry_copy(tmp_path, monkeypatch):
    from app.services.su2_case import prepare_case
    from app.services.cfd_contract import CfdCaseRequest
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: (_ for _ in ()).throw(PermissionError('denied')))
    with pytest.raises(ValueError, match='escritura'):
        prepare_case(tmp_path, CfdCaseRequest('readonly','steady',20,0,0,0,(0,0,0,0),False))


def test_frozen_request_defaults_to_two_threads_without_changing_saved_cores(monkeypatch):
    from app.services.cfd_contract import CfdCaseRequest
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    assert CfdCaseRequest('native','steady',20,0,0,0,(0,0,0,0),False).cores == 2
    assert CfdCaseRequest('saved','steady',20,0,0,0,(0,0,0,0),False,cores=4).cores == 4


def test_frozen_backend_description_reports_openmp_not_mpi(monkeypatch):
    from app.services.cfd_contract import select_execution_backend
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    backend = select_execution_backend(mpi_cores=2)
    assert backend.label == 'CPU/OpenMP'
    assert 'OpenMP' in backend.detail and 'MPI' not in backend.detail.replace('OpenMP', '')
