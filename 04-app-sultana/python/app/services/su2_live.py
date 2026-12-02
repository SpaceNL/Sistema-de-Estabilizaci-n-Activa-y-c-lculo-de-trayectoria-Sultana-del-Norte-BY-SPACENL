"""Immutable, provisional SU2 iteration snapshots. No result acceptance writes."""
from dataclasses import asdict, dataclass
import csv
import json
import math
from pathlib import Path
import re
import shutil
import sys
import threading
import time

import numpy as np


@dataclass(frozen=True)
class CfdLiveSnapshot:
    case_dir: Path
    stage: str
    iteration: int
    elapsed_s: float
    captured_unix_s: float
    vtk_path: Path
    surface_vtk_path: Path
    available_fields: tuple[str, ...]
    canard_deg: tuple[float, float, float, float]
    inlet_velocity_body_mps: tuple[float, float, float]
    center_of_gravity_body_m: tuple[float, float, float]
    air_density_kg_m3: float
    loads_iteration: int | None = None
    force_n: tuple[float, float, float] | None = None
    moment_nm: tuple[float, float, float] | None = None
    residuals: tuple[tuple[str, float], ...] = ()
    physical_time_s: None = None
    provisional: bool = True

    @property
    def case_id(self):
        return str(self.case_dir.resolve())


def complete_history_rows(case):
    path = case/'history.csv'
    if not path.is_file():
        return []
    # Only newline-terminated rows can be complete while the solver is writing.
    text = path.read_text(encoding='utf-8', errors='replace')
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith(('\n', '\r')):
        lines.pop()
    rows = []
    for row in csv.DictReader(lines, skipinitialspace=True):
        try:
            values = {str(k).strip().strip('"'): float(v) for k, v in row.items() if k is not None}
            if row.get(None) is not None or not all(math.isfinite(v) for v in values.values()):
                continue
            if 'Inner_Iter' in values and values['Inner_Iter'] >= 0:
                rows.append(values)
        except (ValueError, TypeError):
            continue
    return rows


def numbered_pairs(case):
    result = []
    for path in case.glob('flow_*.vtu'):
        match = re.fullmatch(r'flow_(\d+)\.vtu', path.name)
        if match:
            surface = case/f'surface_{match[1]}.vtu'
            if surface.is_file():
                result.append((int(match[1]), path, surface))
    return sorted(result, reverse=True)


def retain_final_aliases(case):
    rows, pairs = complete_history_rows(case), numbered_pairs(case)
    if not rows or not pairs or pairs[0][0] != int(rows[-1]['Inner_Iter']):
        raise ValueError('SU2: campo numerado final no corresponde a la última iteración')
    for source, name in zip(pairs[0][1:], ('flow.vtu', 'surface.vtu')):
        shutil.copy2(source, case/name)


def snapshot_command(case, stage, iteration, started, now, deadline):
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--su2-live', str(case.resolve()), stage,
                str(iteration), str(started), str(now), str(deadline)]
    return [sys.executable, '-u', '-m', 'app.services.su2_live', str(case), stage,
            str(iteration), str(started), str(now), str(deadline)]


def snapshot_from_dict(data):
    data = dict(data)
    for key in ('case_dir', 'vtk_path', 'surface_vtk_path'):
        data[key] = Path(data[key])
    for key in ('available_fields', 'canard_deg', 'inlet_velocity_body_mps',
                'center_of_gravity_body_m', 'force_n', 'moment_nm'):
        if data[key] is not None:
            data[key] = tuple(data[key])
    data['residuals'] = tuple(tuple(row) for row in data['residuals'])
    return CfdLiveSnapshot(**data)


def validate_snapshot_grid(grid, *, surface=False):
    """Check raw indices/coordinates before asking VTK to compute geometry."""
    import pyvista as pv
    if not isinstance(grid, pv.UnstructuredGrid) or not grid.n_points or not grid.n_cells:
        return False
    if not np.isfinite(grid.points).all():
        return False
    nodes_per_cell = 3 if surface else 4
    kind = pv.CellType.TRIANGLE if surface else pv.CellType.TETRA
    if np.any(grid.celltypes != kind):
        return False
    connectivity, offsets = np.asarray(grid.cell_connectivity), np.asarray(grid.offset)
    if (len(offsets) != grid.n_cells+1 or offsets[0] != 0 or offsets[-1] != len(connectivity)
            or np.any(np.diff(offsets) != nodes_per_cell)
            or np.any(connectivity < 0) or np.any(connectivity >= grid.n_points)):
        return False
    for container in (grid.point_data, grid.cell_data):
        for values in container.values():
            data = np.asarray(values)
            if np.issubdtype(data.dtype, np.number) and not np.isfinite(data).all():
                return False
    sizes = np.asarray(grid.compute_cell_sizes()['Area' if surface else 'Volume'])
    return bool(np.isfinite(sizes).all() and np.all(sizes > 0))


class LiveSnapshotMonitor:
    """One I/O reader per solver stage; Qt/VTK actors never leave the GUI thread."""
    def __init__(self, case, *, stage, started, callback=None, cancel=None, deadline=math.inf):
        if stage not in ('main', 'warmup'):
            raise ValueError('Etapa CFD inválida')
        self.case = Path(case).resolve()
        self.stage, self.started, self.callback = stage, started, callback
        self.cancel = cancel or threading.Event()
        self.deadline = deadline
        self._stopped = threading.Event()
        self._observed = {}
        self._published = set()
        self._thread = None
        self._poll_lock = threading.Lock()
        self.last_error = None

    def poll(self, now=None, *, final=False):
        while not self._poll_lock.acquire(timeout=.05):
            if self._stopped.is_set() or self.cancel.is_set() or time.monotonic() >= self.deadline:
                return None
        try:
            return self._poll(now, final=final)
        finally:
            self._poll_lock.release()

    def _poll(self, now=None, *, final=False):
        if self._stopped.is_set() or self.cancel.is_set():
            return None
        now = time.monotonic() if now is None else now
        if now >= self.deadline:
            return None
        try:
            audit = json.loads((self.case/'laboratory.json').read_text(encoding='utf-8'))
            mesh = json.loads((self.case/'mesh_audit.json').read_text())
            quality = float(mesh.get('min_sicn', 0))
            if mesh.get('valid') is not True or not math.isfinite(quality) or quality < 1e-6:
                return None
            if audit.get('geometry', {}).get('format') == 'step':
                frontier = json.loads((self.case/'surface_frontier_audit.json').read_text())
                if frontier.get('valid') is not True or frontier.get('intersection_scan_complete') is not True:
                    return None
            for iteration, volume, surface in numbered_pairs(self.case):
                if iteration in self._published:
                    continue
                signature = tuple((p.stat().st_size, p.stat().st_mtime_ns) for p in (volume, surface))
                previous = self._observed.get(iteration)
                self._observed[iteration] = (signature, now if previous is None or previous[0] != signature else previous[1])
                if not final and (previous is None or previous[0] != signature or now-previous[1] < .9):
                    continue
                result = self._prepare(iteration, volume, surface, audit, now, signature)
                if result is not None:
                    self._published.add(iteration)
                    # Latest-wins: don't queue older states after the newest.
                    self._published.update(i for i, *_ in numbered_pairs(self.case) if i < iteration)
                    return result
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.last_error = str(exc)
        return None

    def _prepare(self, iteration, volume, surface, audit, now, signature):
        from app.services.su2_runtime import supervise
        monitor = self
        class Cancelled:
            def is_set(self):
                return monitor._stopped.is_set() or monitor.cancel.is_set()
        target = self.case/'live'/self.stage/f'{iteration:06d}'
        target.mkdir(parents=True, exist_ok=True)
        try:
            with (target/'reader.log').open('w', encoding='utf-8') as log:
                supervise(snapshot_command(self.case, self.stage, iteration, self.started, now, self.deadline),
                          self.case, 'snapshot CFD', log, lambda _: None, Cancelled(), self.deadline, 2)
            if Cancelled().is_set() or time.monotonic() >= self.deadline:
                return None
            if tuple((p.stat().st_size, p.stat().st_mtime_ns) for p in (volume, surface)) != signature:
                return None
            return snapshot_from_dict(json.loads((target/'snapshot.json').read_text(encoding='utf-8')))
        except Exception as exc:
            self.last_error = str(exc)
            return None

    def _prepare_local(self, iteration, volume, surface, audit, now, signature):
        import pyvista as pv
        from app.services.su2_case import normalise_field
        try:
            grid = pv.read(volume)
            boundary = pv.read(surface)
            if not validate_snapshot_grid(grid) or not validate_snapshot_grid(boundary, surface=True):
                return None
            if not {'Turb_Kin_Energy', 'Omega'} <= set(grid.point_data):
                return None
            target = self.case/'live'/self.stage/f'{iteration:06d}'
            fields = normalise_field(volume, target/'volume.vtu', audit)
            normalise_field(surface, target/'surface.vtu', audit)
            if tuple((p.stat().st_size, p.stat().st_mtime_ns) for p in (volume, surface)) != signature:
                return None
            rows = [r for r in complete_history_rows(self.case) if r['Inner_Iter'] <= iteration]
            row = rows[-1] if rows else {}
            force_keys, moment_keys = ('CFx', 'CFy', 'CFz'), ('CMx', 'CMy', 'CMz')
            q_area = .5*audit['air_density_kg_m3']*sum(v*v for v in audit['inlet_velocity_body_mps'])*audit['ref_area_m2']
            force = tuple(row[k]*q_area for k in force_keys) if all(k in row for k in force_keys) else None
            moment = tuple(row[k]*q_area*audit['ref_length_m'] for k in moment_keys) if all(k in row for k in moment_keys) else None
            snapshot = CfdLiveSnapshot(self.case, self.stage, iteration, now-self.started, time.time(),
                target/'volume.vtu', target/'surface.vtu', fields, tuple(audit['canard_deg']),
                tuple(audit['inlet_velocity_body_mps']), tuple(audit['center_of_gravity_body_m']),
                audit['air_density_kg_m3'], int(row['Inner_Iter']) if row else None, force, moment,
                tuple((k, v) for k, v in row.items() if k.startswith('rms[')))
            if self._stopped.is_set() or self.cancel.is_set() or time.monotonic() >= self.deadline:
                return None
            temporary = target/'snapshot.tmp'
            temporary.write_text(json.dumps(asdict(snapshot), default=str, ensure_ascii=False, allow_nan=False), encoding='utf-8')
            temporary.replace(target/'snapshot.json')
            return snapshot
        except Exception as exc:
            self.last_error = str(exc)
            return None

    def start(self):
        if self.callback is None:
            return
        def reader():
            while not self._stopped.wait(1.):
                snapshot = self.poll()
                if snapshot is not None and not self.cancel.is_set() and not self._stopped.is_set():
                    try:
                        self.callback(snapshot)
                    except Exception as exc:
                        self.last_error = str(exc)
        self._thread = threading.Thread(target=reader, name='SU2-live-reader', daemon=True)
        self._thread.start()

    def stop(self):
        self._stopped.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            # Cancellation interrupts the supervised reader child. Its cleanup
            # may exceed two seconds; never release onefile resources early.
            self._thread.join()


class StreamlineAdvection:
    """Tracer travel along exported steady streamlines, with explicit reseeding.

    Segment transit time uses ds / mean endpoint speed. This is a visual
    quadrature in a frozen velocity field, NOT evolving CFD or URANS time.
    """
    def __init__(self, paths, velocities, *, particles_per_path=1):
        if isinstance(particles_per_path, bool) or not isinstance(particles_per_path, int) or not 1 <= particles_per_path <= 12:
            raise ValueError('Cantidad de trazadores inválida')
        self.paths = []
        self.particles_per_path = particles_per_path
        self.elapsed = 0.
        for points, values in zip(paths, velocities):
            points, values = np.asarray(points), np.asarray(values)
            if len(points) != len(values) or points.ndim != 2 or points.shape[1] != 3: continue
            keep = np.r_[True, np.linalg.norm(np.diff(points, axis=0), axis=1) > 1e-12]
            points, values = points[keep], values[keep]
            speeds = np.linalg.norm(values, axis=1)
            distance = np.linalg.norm(np.diff(points, axis=0), axis=1)
            if (len(points) < 2 or not np.isfinite(points).all() or not np.isfinite(speeds).all()
                    or np.any(speeds <= 1e-12) or np.any(distance <= 0)):
                continue
            transit = distance/((speeds[:-1]+speeds[1:])/2)
            self.paths.append((points.copy(), speeds, np.r_[0., np.cumsum(transit)]))

    def advance(self, dt_s):
        if not math.isfinite(dt_s) or dt_s < 0:
            raise ValueError('Paso visual de trazadores inválido')
        self.elapsed += dt_s
        points, speeds = [], []
        for index, (path, speed, transit) in enumerate(self.paths):
            phase = (index*.61803398875) % 1 if self.particles_per_path > 1 else 0.
            for particle in range(self.particles_per_path):
                t = (self.elapsed + ((particle+phase)/self.particles_per_path)*transit[-1]) % transit[-1]
                points.append([np.interp(t, transit, path[:, axis]) for axis in range(3)])
                speeds.append(float(np.interp(t, transit, speed)))
        return np.asarray(points).reshape(-1, 3), np.asarray(speeds)


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Isolated, cancellable snapshot normalization worker')
    parser.add_argument('case', type=Path); parser.add_argument('stage', choices=('main', 'warmup'))
    parser.add_argument('iteration', type=int); parser.add_argument('started', type=float)
    parser.add_argument('observed_now', type=float); parser.add_argument('deadline', type=float)
    args = parser.parse_args(argv)
    case = args.case.resolve()
    pairs = [row for row in numbered_pairs(case) if row[0] == args.iteration]
    if not pairs:
        return 2
    _, volume, surface = pairs[0]
    signature = tuple((p.stat().st_size, p.stat().st_mtime_ns) for p in (volume, surface))
    audit = json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    worker = LiveSnapshotMonitor(case, stage=args.stage, started=args.started, deadline=args.deadline)
    result = worker._prepare_local(args.iteration, volume, surface, audit, args.observed_now, signature)
    if result is None:
        print(worker.last_error or 'Rejected geometry/fields', flush=True)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
