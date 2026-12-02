import io
from pathlib import Path
import sys
import shutil
import subprocess
import threading
import time

import pytest

from app.services.cfd import CfdRunFailure
from app.services.su2_runtime import Su2Runtime, solver_command, supervise, wsl_path


def test_install_roots_preserve_adjacent_project_solver_for_frozen_build(tmp_path, monkeypatch):
    from app.services import su2_runtime
    project = tmp_path / "project"
    (project / "python/app").mkdir(parents=True)
    output = project / "output/SultanaSimulator"
    output.mkdir(parents=True)
    unpacked = tmp_path / "_MEI123"
    monkeypatch.setattr("app.runtime.writable_root", lambda: output)
    roots = su2_runtime.install_roots(unpacked)
    assert output in roots and project in roots


def test_mpi_request_without_mpi_fails_explicitly(tmp_path):
    with pytest.raises(ValueError, match="MPI"):
        solver_command(Su2Runtime("native", "SU2_CFD"), tmp_path, 2)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows discovery")
def test_cold_wsl_start_is_not_reported_as_missing_su2(tmp_path, monkeypatch):
    from app.services import su2_runtime
    binary = tmp_path / "third_party/su2/install/bin/SU2_CFD"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"test binary")
    monkeypatch.setattr(su2_runtime, "install_roots", lambda root: (tmp_path,))
    monkeypatch.setattr(su2_runtime.shutil, "which", lambda name: "wsl" if name == "wsl" else None)
    def probe(command, **kwargs):
        # Cold startup needs 12 seconds; no actual sleeping or external WSL.
        if kwargs["timeout"] < 12:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, 0, "/usr/bin/mpiexec\n" if "which" in command else "", "")
    monkeypatch.setattr(su2_runtime.subprocess, "run", probe)
    runtime = su2_runtime.find_runtime(tmp_path)
    assert runtime is not None and runtime.kind == "wsl"
    assert runtime.executable.endswith("/SU2_CFD") and runtime.mpi == "/usr/bin/mpiexec"


@pytest.mark.parametrize("action", ["cancel", "timeout"])
def test_watchdog_stops_silent_solver_and_its_child(tmp_path, action):
    import psutil
    pidfile = tmp_path / "child.pid"
    code = ("import subprocess,sys,time; from pathlib import Path; "
            "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
            f"Path({str(pidfile)!r}).write_text(str(p.pid)); print('ready',flush=True); time.sleep(60)")
    cancel = threading.Event()
    def progress(line):
        if line == "ready" and action == "cancel":
            cancel.set()
    with pytest.raises(CfdRunFailure) as failure:
        supervise([sys.executable, "-u", "-c", code], tmp_path, "solver", io.StringIO(),
                  progress, cancel, time.monotonic()+8, 1)
    assert failure.value.status == ("cancelled" if action == "cancel" else "timeout")
    assert pidfile.exists()
    assert not psutil.pid_exists(int(pidfile.read_text()))


def test_pre_cancelled_run_does_not_start_a_process(tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CfdRunFailure, match="cancelado"):
        supervise(["nonexistent-solver"], tmp_path, "solver", io.StringIO(), lambda line:None,
                  cancel, time.monotonic()+10, 1)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows taskkill fallback')
@pytest.mark.parametrize('first_wait_times_out', [False, True])
def test_taskkill_timeout_still_terminates_and_reaps_owned_process(tmp_path, monkeypatch, first_wait_times_out):
    from app.services import su2_runtime
    process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
        creationflags=subprocess.CREATE_NO_WINDOW)
    actual_wait = process.wait
    calls = 0
    def interrupted_wait(*args, **kwargs):
        nonlocal calls
        calls += 1
        if first_wait_times_out and calls == 1:
            raise subprocess.TimeoutExpired(process.args, kwargs.get('timeout'))
        return actual_wait(*args, **kwargs)
    def unavailable_taskkill(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 8)
    monkeypatch.setattr(su2_runtime.subprocess, 'run', unavailable_taskkill)
    monkeypatch.setattr(process, 'wait', interrupted_wait)
    try:
        su2_runtime.stop_process(process, tmp_path, None)
        assert process.returncode is not None, 'termination must reap, not only request kill'
        assert not __import__('psutil').pid_exists(process.pid)
    finally:
        if process.poll() is None:
            process.kill()
        actual_wait(timeout=5)


@pytest.mark.skipif(sys.platform != "win32" or not shutil.which("wsl"), reason="WSL Windows only")
def test_wsl_mpi_cancellation_stops_ranks_in_distinct_process_groups(tmp_path):
    # WSL cold startup measured 17.26 s locally; discovery allows 30 s too.
    # This preflight is not part of the cancellation/watchdog deadline below.
    probe = subprocess.run(["wsl","-d","Ubuntu","--","sh","-c","command -v mpiexec; command -v pkill"],
                           capture_output=True, text=True, timeout=30)
    if len(probe.stdout.strip().splitlines()) < 2:
        pytest.skip("Ubuntu MPI/procps missing")
    (tmp_path / "config.cfg").write_text(
        "import os,time\nfrom pathlib import Path\n"
        "Path('rank-'+str(os.getpid())+'.pid').write_text(str(os.getpid()))\n"
        "print('ready',flush=True)\ntime.sleep(60)\n")
    runtime = Su2Runtime("wsl", "/usr/bin/python3", "/usr/bin/mpiexec", "Ubuntu")
    cancel = threading.Event()
    def progress(line):
        if len(list(tmp_path.glob("rank-*.pid"))) >= 2:
            cancel.set()
    with pytest.raises(CfdRunFailure) as failure:
        supervise(solver_command(runtime,tmp_path,2,2), tmp_path,"solver",io.StringIO(),
                  progress,cancel,time.monotonic()+20,2,runtime)
    assert failure.value.status == "cancelled"
    pids = [p.read_text().strip() for p in tmp_path.glob("rank-*.pid")]
    assert len(pids) == 2
    time.sleep(.2)
    for pid in pids:
        state = subprocess.run(["wsl","-d","Ubuntu","--","ps","-p",pid,"-o","stat="],
                               capture_output=True,text=True,timeout=5).stdout.strip()
        assert not state or state.startswith("Z"), f"Rank {pid} sigue vivo: {state}"
