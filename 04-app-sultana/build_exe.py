"""Build a versioned experimental Windows onefile with native SU2/OpenMP.

Usage: .venv/Scripts/python.exe build_exe.py [--output-dir DIRECTORY] [--presentation | --cfd-demo DIRECTORY]
The previous output/SultanaSimulator.exe is never overwritten.
"""
from __future__ import annotations
import argparse
from datetime import datetime
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
CFD_DEMO_FILES = ('execution.json', 'snapshot.json', 'volume.vtu', 'surface.vtu', 'geometry/rocket.stl')
SU2_ARCHIVE_SHA256 = '4466fe21aedb5e0bad57afd45f829acbdec6ec79fe8c3f8954ddea06a4b4bc11'
SU2_BINARY_SHA256 = '3cb60646b31c08e468441be9f3497601960d4bb31349e6329982bcdeed599248'


def build_environment() -> dict[str, str]:
    """Resolve Windows DLLs from our Python/OS, never unrelated PATH tools.

    Qt uses Windows' unversioned ICU API. A Poppler ICU on PATH has the same
    filename but version-suffixed exports, producing a broken frozen Qt import.
    Package hooks still collect their own dependencies from package directories.
    """
    environment = os.environ.copy()
    windows = Path(os.environ['SystemRoot'])
    directories = (Path(sys.executable).parent, Path(sys.base_prefix),
                   Path(sys.base_prefix)/'DLLs', windows/'System32', windows)
    environment['PATH'] = os.pathsep.join(map(str, directories))
    return environment


def data_resources() -> list[Path]:
    """Keep runtime data, excluding CAD working copies and archived originals."""
    data = ROOT/'data'
    resources = [p for p in sorted(data.iterdir()) if p.name != 'models']
    resources += [p for p in sorted((data/'models').iterdir()) if p.is_file()]
    return resources


def core_module() -> Path:
    build = ROOT / 'build/windows-release'
    modules = sorted((build / 'Release').glob('sultana_core*.pyd')) or sorted(build.glob('sultana_core*.pyd'))
    if not modules:
        raise RuntimeError('No se encontró sultana_core. Compila primero el núcleo C++.')
    return modules[0]


def solver_binary() -> Path:
    path = ROOT/'third_party/su2-native/SU2_CFD.exe'
    if not path.is_file():
        raise RuntimeError('Falta SU2 8.5.0 Windows/OpenMP integrado; no se usará un solver externo.')
    if sha256(path.read_bytes()).hexdigest() != SU2_BINARY_SHA256:
        raise RuntimeError('SU2 integrado no coincide con el SHA256 del binario aprobado.')
    return path


def write_manifest(directory: Path, *, presentation: bool = False, cfd_demo: Path | None = None) -> Path:
    import pefile
    binary = solver_binary()
    imports = sorted(entry.dll.decode('ascii') for entry in pefile.PE(str(binary)).DIRECTORY_ENTRY_IMPORT)
    versions = {name: importlib.metadata.version(name) for name in
        ('pyinstaller', 'PySide6', 'vtk', 'pyvista', 'gmsh', 'tetgen', 'psutil', 'numpy')}
    data = dict(schema_version=1, experimental=True, platform='Windows x64',
        presentation_only=False, filtered_display=presentation,
        solver=dict(version='8.5.0', parallelism='openmp', default_threads=2,
                    archive_sha256=SU2_ARCHIVE_SHA256, sha256=sha256(binary.read_bytes()).hexdigest(),
                    imported_dlls=imports, source='https://github.com/su2code/SU2/releases/tag/v8.5.0'),
        geometry_sha256=sha256((ROOT/'data/models/cohete_cfd_cerrado.step').read_bytes()).hexdigest(),
        core_sha256=sha256(core_module().read_bytes()).hexdigest(), versions=versions,
        python_sources={str(p.relative_to(ROOT/'python')).replace('\\','/'): sha256(p.read_bytes()).hexdigest()
                        for p in sorted((ROOT/'python/app').rglob('*.py'))},
        qualification=dict(clean_windows_verified=False, aerodynamic_validation=False))
    if cfd_demo is not None:
        data['cfd_demo'] = {name: sha256((cfd_demo/name).read_bytes()).hexdigest() for name in CFD_DEMO_FILES}
    directory.mkdir(parents=True, exist_ok=True)
    target = directory/'bundle-manifest.json'
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    return target


def build_command(output_dir: Path, *, presentation: bool = False, cfd_demo: Path | None = None) -> list[str]:
    binary = solver_binary()
    module = core_module()
    kutta = ROOT/'tools/kutta/kutta.exe'
    if not kutta.is_file():
        raise RuntimeError('Falta Kutta: ejecuta primero build_kutta.py.')
    work = ROOT/'build'/('pyinstaller-su2-presentation' if presentation or cfd_demo else 'pyinstaller-su2-native')
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onefile',
        '--name', 'SultanaSimulator', '--distpath', str(output_dir),
        '--workpath', str(work), '--specpath', str(work),
        '--paths', str(ROOT/'python'), '--paths', str(module.parent),
        '--add-data', f'{ROOT / "configs"};configs',
        '--add-binary', f'{module};.', '--add-binary', f'{kutta};tools/kutta',
        '--add-data', f'{ROOT / "kutta/LICENSE"};tools/kutta',
        '--add-binary', f'{binary};third_party/su2-native',
        '--add-data', f'{ROOT / "third_party/su2-native/LICENSE.md"};third_party/su2-native',
        '--add-data', f'{ROOT / "third_party/su2-native/AUTHORS.md"};third_party/su2-native',
        '--add-data', f'{ROOT / "third_party/su2-native/PROVENANCE.json"};third_party/su2-native',
        '--add-data', f'{output_dir / "bundle-manifest.json"};.',
        '--splash', str(ROOT/'data/assets/space_nl_boot_splash.png'), '--splash-center', 'primary',
        '--icon', str(ROOT/'data/assets/space_nl.ico')]
    if presentation:
        marker = output_dir/'presentation-ui'
        marker.write_text('filtered\n', encoding='ascii')
        command += ['--add-data', f'{marker};.']
    elif cfd_demo is None:
        command += ['--clean']
    if cfd_demo is not None:
        for name in CFD_DEMO_FILES:
            destination = Path('cfd-demo')/Path(name).parent
            command += ['--add-data', f'{cfd_demo/name};{destination.as_posix()}']
    for resource in data_resources():
        relative = resource.relative_to(ROOT)
        destination = relative if resource.is_dir() else relative.parent
        command += ['--add-data', f'{resource};{destination.as_posix()}']
    for package in ('pyvista', 'pyvistaqt', 'vtkmodules', 'gmsh', 'tetgen', 'manifold3d', 'psutil', 'pyarrow', 'rocketcea'):
        command += ['--collect-all', package]
    command += [str(ROOT/'python/app/bootstrap.py')]
    return command


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT/'output'/datetime.now().strftime('experimental-su2-%Y%m%d-%H%M%S'))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--presentation', action='store_true', help='Abrir el simulador completo con datos provisionales ocultos.')
    mode.add_argument('--cfd-demo', type=Path, help='Abrir el laboratorio con un campo CFD histórico incluido.')
    args = parser.parse_args(argv)
    target = args.output_dir.resolve()
    if (target/'SultanaSimulator.exe').exists() or target == (ROOT/'output').resolve():
        raise RuntimeError('Usa una carpeta nueva; no se sobrescribirá una entrega existente.')
    cfd_demo = args.cfd_demo.resolve() if args.cfd_demo else None
    write_manifest(target, presentation=args.presentation, cfd_demo=cfd_demo)
    subprocess.run(build_command(target, presentation=args.presentation, cfd_demo=cfd_demo),
                   cwd=ROOT, env=build_environment(), check=True)
    executable = target/'SultanaSimulator.exe'
    if not executable.is_file():
        raise RuntimeError('PyInstaller terminó sin generar el ejecutable esperado.')
    (target/'SHA256.txt').write_text(f'{sha256(executable.read_bytes()).hexdigest()}  {executable.name}\n', encoding='ascii')
    print(f'[OK] EXE experimental: {executable}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
