"""Explicit native/WSL SU2 discovery and cancellable process supervision."""
from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path, PureWindowsPath
import queue
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


@dataclass(frozen=True)
class Su2Runtime:
    kind: str
    executable: str
    mpi: str = ""
    distribution: str = ""
    parallelism: str = 'mpi'


@dataclass(frozen=True)
class Su2Status:
    available: bool
    message: str
    execution_backend: str = "CPU/MPI"


def wsl_path(path: Path) -> str:
    win = PureWindowsPath(str(path.resolve()))
    if len(win.drive) != 2 or win.drive[1] != ":":
        raise ValueError("WSL necesita un caso en una unidad local Windows, no una ruta UNC")
    return "/mnt/" + win.drive[0].lower() + "/" + "/".join(win.parts[1:])


def install_roots(root: Path) -> tuple[Path, ...]:
    from app.runtime import writable_root
    roots = [root.resolve(), writable_root().resolve()]
    # A locally built executable may live below output/ or output/<app>/.
    # Search only adjacent ancestors positively identified as this project.
    for base in tuple(roots):
        roots.extend(parent for parent in base.parents if (parent / "python/app").is_dir())
    return tuple(dict.fromkeys(roots))


def find_runtime(root: Path | None = None) -> Su2Runtime | None:
    if getattr(sys, 'frozen', False):
        from app.runtime import application_root
        bundled = application_root()/'third_party/su2-native/SU2_CFD.exe'
        return Su2Runtime('native', str(bundled.resolve()), parallelism='openmp') if bundled.is_file() else None
    if root is None:
        from app.runtime import application_root
        root = application_root()
    name = "SU2_CFD.exe" if sys.platform == "win32" else "SU2_CFD"
    options = [Path(os.environ["SU2_RUN"]) / name] if os.environ.get("SU2_RUN") else []
    roots = install_roots(root)
    options += [base / "third_party/su2/install/bin" / name for base in roots]
    native = next((str(p.resolve()) for p in options if p.is_file()), None) or shutil.which("SU2_CFD")
    if native:
        if os.environ.get('SULTANA_SU2_PARALLELISM') == 'openmp':
            return Su2Runtime('native', native, parallelism='openmp')
        return Su2Runtime("native", native, shutil.which("mpiexec") or "")
    if sys.platform != "win32" or not shutil.which("wsl"):
        return None
    distro = os.environ.get("SULTANA_SU2_WSL_DISTRO", "Ubuntu")
    binary = next((base / "third_party/su2/install/bin/SU2_CFD" for base in roots
                   if (base / "third_party/su2/install/bin/SU2_CFD").is_file()), None)
    candidate = wsl_path(binary) if binary else ""
    try:
        if candidate:
            check = subprocess.run(["wsl", "-d", distro, "--exec", "test", "-x", candidate],
                                   capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            executable = candidate if check.returncode == 0 else ""
        else:
            check = subprocess.run(["wsl", "-d", distro, "--exec", "which", "SU2_CFD"],
                                   capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            executable = check.stdout.strip() if check.returncode == 0 else ""
        mpi_check = subprocess.run(["wsl", "-d", distro, "--exec", "which", "mpiexec"],
                                  capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not executable:
        return None
    return Su2Runtime("wsl", executable, mpi_check.stdout.strip() if mpi_check.returncode == 0 else "", distro)


def su2_status() -> Su2Status:
    runtime = find_runtime()
    if runtime is None:
        if getattr(sys, 'frozen', False):
            return Su2Status(False, 'Falta el solver integrado: restaura el paquete experimental; no se usará un solver externo.', 'CPU/OpenMP')
        return Su2Status(False, "SU2 no instalado: consulta README y scripts/install_su2_wsl.sh.")
    missing = [name for name in ("gmsh", "tetgen", "manifold3d", "pyvista", "psutil") if importlib.util.find_spec(name) is None]
    if missing:
        return Su2Status(False, f"SU2 encontrado, faltan {', '.join(missing)}: instala el extra [cfd].")
    backend = 'CPU/OpenMP' if runtime.parallelism == 'openmp' else 'CPU/MPI'
    return Su2Status(True, f"SU2 disponible ({runtime.kind}, {backend}); TetGen/Gmsh disponible. Cada malla/caso debe validarse.", backend)


def mesh_command(case: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--su2-mesh", str(case.resolve())]
    return [sys.executable, "-u", str(Path(__file__).with_name("su2_mesh.py")), str(case.resolve())]


def solver_command(runtime: Su2Runtime, case: Path, cores: int, memory_gb: int = 6) -> list[str]:
    if runtime.parallelism == 'openmp':
        if runtime.kind != 'native' or not 1 <= cores <= 64:
            raise ValueError('OpenMP integrado requiere un solver nativo y 1–64 hilos')
        return [runtime.executable, 'config.cfg', '--threads', str(cores)]
    if cores > 1 and not runtime.mpi:
        raise ValueError("Se solicitaron procesos MPI, pero falta mpiexec; instala MPI o usa cores=1")
    solver = ([runtime.mpi, "-n", str(cores)] if cores > 1 else []) + [runtime.executable, "config.cfg"]
    if runtime.kind == "native":
        return solver
    # Limit inherited virtual memory per rank, conservatively sharing the budget.
    limit_kb = max(256 * 1024, memory_gb * 1024 * 1024 // cores)
    # File-based launcher avoids WSL's second command-line parser stripping
    # embedded quotes around shell positional arguments.
    launcher = case / "launch_su2.sh"
    launcher.write_text('#!/bin/sh\nset -eu\ncd "$1"\nshift\necho $$ > .su2.pid\nulimit -v "$1"\nshift\nexec "$@"\n', encoding="utf-8", newline="\n")
    return ["wsl", "-d", runtime.distribution, "--exec", "setsid", "--wait", "sh", wsl_path(launcher),
            wsl_path(case), str(limit_kb), *solver]


def stop_process(process: subprocess.Popen, case: Path, runtime: Su2Runtime | None) -> None:
    if runtime and runtime.kind == "wsl":
        pid_path = case / ".su2.pid"
        if pid_path.is_file():
            pid = pid_path.read_text().strip()
            if pid.isdigit() and int(pid) > 1:
                try:
                    subprocess.run(["wsl", "-d", runtime.distribution, "--exec", "pkill", "-KILL", "-s", pid],
                                   capture_output=True, timeout=8, creationflags=NO_WINDOW)
                except (OSError, subprocess.TimeoutExpired):
                    pass  # Still terminate/reap the owned Windows launcher below.
    if sys.platform == "win32":
        try:
            result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, timeout=8, creationflags=NO_WINDOW)
            fallback = result.returncode != 0
        except (OSError, subprocess.TimeoutExpired):
            fallback = True
        if fallback:
            import psutil
            try:
                children = psutil.Process(process.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                children = []
            for child in reversed(children):
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
            if process.poll() is None:
                process.kill()
            # Keep ownership until descendants and root have actually exited.
            for child in children:
                try:
                    child.wait()
                except psutil.NoSuchProcess:
                    pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def child_environment(runtime: Su2Runtime | None, command: list[str]) -> dict[str, str]:
    env = os.environ.copy()
    threads = command[command.index('--threads')+1] if runtime and runtime.parallelism == 'openmp' and '--threads' in command else '1'
    env['OMP_NUM_THREADS'] = threads
    env['OMP_DYNAMIC'] = 'FALSE'
    env['PYINSTALLER_SUPPRESS_SPLASH_SCREEN'] = '1'
    env.pop('PYINSTALLER_RESET_ENVIRONMENT', None)
    # Source commands still need their module path when started in a case dir.
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[2]) + os.pathsep + env.get('PYTHONPATH', '')
    return env


def supervise(command: list[str], case: Path, phase: str, log, progress, cancel: threading.Event,
              deadline: float, memory_gb: int, runtime: Su2Runtime | None = None) -> None:
    from app.services.cfd import CfdRunFailure
    if cancel.is_set():
        raise CfdRunFailure(phase, "cancelado", case / "run.log")
    if time.monotonic() >= deadline:
        raise CfdRunFailure(phase, "timeout: límite de pared", case / "run.log")
    env = child_environment(runtime, command)
    process = subprocess.Popen(command, cwd=case, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", env=env,
                               creationflags=NO_WINDOW, start_new_session=sys.platform != "win32")
    lines: queue.Queue[str | None] = queue.Queue()
    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            lines.put(line)
        lines.put(None)
    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    last = ""
    last_status = 0.
    started = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            if cancel.is_set() or now >= deadline:
                raise CfdRunFailure(phase, "cancelado" if cancel.is_set() else "timeout: límite de pared", case / "run.log", last)
            if now - last_status >= 1:
                progress(f"CFD_STATUS phase={phase};remaining_s={max(0, deadline-now):.0f};elapsed_s={now-started:.0f}")
                if not runtime or runtime.kind != "wsl":
                    import psutil
                    try:
                        parent = psutil.Process(process.pid)
                        total_rss = sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)] if p.is_running())
                        if total_rss > memory_gb * 1024**3:
                            raise CfdRunFailure(phase, "límite de memoria excedido", case / "run.log", last)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                last_status = now
            try:
                line = lines.get(timeout=.1)
            except queue.Empty:
                continue
            if line is None:
                break
            log.write(line); log.flush()
            last = line.strip()
            if last:
                progress(last)
        code = process.wait(timeout=5)
        if code:
            raise CfdRunFailure(phase, f"SU2/mallador salió con código {code}", case / "run.log", last)
    except BaseException:
        stop_process(process, case, runtime)
        raise
    finally:
        reader.join(timeout=2)
        if process.stdout:
            process.stdout.close()
