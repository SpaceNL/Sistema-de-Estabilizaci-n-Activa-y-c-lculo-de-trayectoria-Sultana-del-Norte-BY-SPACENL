"""Catch executable workers accidentally re-entering the GUI or external Python."""
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize('kind', ['live', 'postprocess'])
def test_frozen_workers_use_explicit_executable_entry(kind, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', 'SultanaSimulator.exe')
    case = tmp_path / 'caso ángulo con espacios'
    if kind == 'live':
        from app.services.su2_live import snapshot_command
        command = snapshot_command(case, 'main', 250, 1., 2., 1801.)
        assert command == ['SultanaSimulator.exe', '--su2-live', str(case.resolve()),
                           'main', '250', '1.0', '2.0', '1801.0']
    else:
        from app.services.su2_case import postprocess_command
        assert postprocess_command(case, 'finalize') == [
            'SultanaSimulator.exe', '--su2-postprocess', 'finalize', str(case.resolve())]


@pytest.mark.parametrize('module', ['app.services.su2_live', 'app.services.su2_case'])
def test_reader_entrypoints_reject_invalid_arguments_without_starting_gui(module):
    target = importlib.import_module(module)
    assert callable(getattr(target, 'main', None)), 'worker needs a reusable main(argv)'
    with pytest.raises(SystemExit) as exc:
        target.main(['--not-an-argument'])
    assert exc.value.code == 2


def test_dispatch_rejects_unknown_internal_mode_before_gui():
    from app import worker_dispatch
    with pytest.raises(SystemExit) as exc:
        worker_dispatch.dispatch(['--su2-invalid'])
    assert exc.value.code == 2


def test_headless_live_entry_reports_missing_field_without_qt(tmp_path):
    # Run the actual dispatcher in a new interpreter: importing Qt would fail
    # the assertion even if no visible window happened to appear.
    import os
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    code = ('import sys; from app.worker_dispatch import dispatch; '
            f'rc=dispatch(["--su2-live",{str(tmp_path)!r},"main","250","0","1","1800"]); '
            'assert "PySide6.QtWidgets" not in sys.modules; raise SystemExit(rc)')
    run = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=20)
    assert run.returncode == 2, run.stderr
    assert 'ModuleNotFoundError' not in run.stderr


def test_invalid_headless_mesh_is_logged_and_nonzero(tmp_path):
    from app.worker_dispatch import dispatch
    case = tmp_path / 'malla con ángulos'
    case.mkdir()
    code = dispatch(['--su2-mesh', str(case)])
    assert code != 0
    assert json.loads((case/'mesh_audit.json').read_text())['valid'] is False


def test_source_worker_command_retains_python_module(tmp_path, monkeypatch):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    from app.services.su2_case import postprocess_command
    assert postprocess_command(tmp_path, 'finalize')[1:4] == ['-u', '-m', 'app.services.su2_case']


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows no-console worker')
def test_no_console_worker_repairs_inherited_pipe_without_losing_output():
    import os
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    code = ('from app.worker_dispatch import restore_worker_streams; '
            'restore_worker_streams(); print("WORKER_PIPE_OK",flush=True)')
    run = subprocess.run([str(pythonw), '-c', code], capture_output=True, env=env, timeout=20)
    assert run.returncode == 0, run.stderr
    assert b'WORKER_PIPE_OK' in run.stdout


def test_package_diagnostics_requires_explicit_destination_without_gui():
    from app.package_check import main
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_no_handle_package_diagnostics_owns_fresh_directory_once(tmp_path, monkeypatch):
    from app.worker_dispatch import dispatch
    from app.services import su2_runtime
    interpreter = sys.executable
    monkeypatch.setattr(su2_runtime, 'find_runtime', lambda: su2_runtime.Su2Runtime('native', interpreter))
    output = tmp_path/'diagnóstico nuevo'
    with monkeypatch.context() as no_handles:
        no_handles.setattr(sys, 'platform', 'no-inherited-handles')
        no_handles.setattr(sys, 'stdout', None)
        no_handles.setattr(sys, 'stderr', None)
        result = dispatch(['--package-check', str(output)])
    assert result == 0
    assert json.loads((output/'package-check.json').read_text())['help_returncode'] == 0
    assert (output/'worker.log').is_file()


def test_preexisting_diagnostic_directory_is_rejected_without_mutation(tmp_path):
    from app.worker_dispatch import dispatch
    output = tmp_path/'existing'
    output.mkdir()
    (output/'evidence.txt').write_text('keep')
    assert dispatch(['--package-check', str(output)]) == 1
    assert sorted(p.name for p in output.iterdir()) == ['evidence.txt']
