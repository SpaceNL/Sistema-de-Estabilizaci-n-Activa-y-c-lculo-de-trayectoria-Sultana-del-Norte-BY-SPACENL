"""Bounded, serial neutral CAD mesh trials for the approved 2026-10-16 plan."""
import argparse
from dataclasses import fields
from hashlib import sha256
import json
from pathlib import Path
import sys
import threading
import time

from app.services.cfd_contract import CfdCaseRequest
from app.services.su2_case import prepare_case
from app.services import su2_runtime

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'data/models/cohete_cfd_cerrado.step'
SOURCE_HASH = '47372b29177bfc11e8ff42d5a88d4867ea474dab757f9fc66db821f1ec72d1e6'
ORIGIN = ROOT/'out/cfd/repro-sst2-relocated-cold-controls-1-20261011'


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=('legacy', 'cad_local_v1'), default='cad_local_v1')
    parser.add_argument('--scales', type=float, nargs='+', default=[1., .8, .64])
    args = parser.parse_args()
    if any(not 0 < s <= 1 for s in args.scales):
        parser.error('scales must be in (0,1]')
    original = json.loads((ORIGIN/'laboratory.json').read_text(encoding='utf-8'))
    values = {f.name: original[f.name] for f in fields(CfdCaseRequest) if f.name in original}
    if original['canard_deg'] != [0., 0., 0., 0.]:
        raise ValueError('Only zero-deflection neutral cases are authorized')
    for scale in args.scales:
        started = time.monotonic()
        if sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_HASH:
            raise ValueError('Approved STEP changed')
        request = CfdCaseRequest(**{**values, 'case_name': f'precision-{args.profile}-{scale:g}-20261016',
            'rocket_stl_path': str(SOURCE), 'surface_resolution': args.profile,
            'surface_refinement_scale': scale, 'solver_iterations': 6000,
            'sst_warmup_iterations': 0, 'cores': 2, 'memory_gb': 6, 'wall_time_limit_s': 1800})
        case = prepare_case(ROOT, request)
        audit = json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
        audit['mesh_diagnostics'] = {**original.get('mesh_diagnostics', {}),
            'measure_cad_resolution': True, 'diagnostic_only': True}
        write_json(case/'laboratory.json', audit)
        print(f'MESH_START {case}', flush=True)
        evidence = dict(diagnostic_only=True, physical_validation=False, solver_started=False)
        last_update = 0.
        def progress(line):
            nonlocal last_update
            if line.startswith('CFD_STATUS') and time.monotonic()-last_update > 30:
                print(line, flush=True)
                last_update = time.monotonic()
        try:
            with (case/'run.log').open('w', encoding='utf-8') as log:
                su2_runtime.supervise(su2_runtime.mesh_command(case), case, 'CAD resolution mesh',
                    log, progress, threading.Event(), started+1800, 6)
            evidence.update(status='completed', mesh=json.loads((case/'mesh_audit.json').read_text()))
        except KeyboardInterrupt:
            evidence.update(status='cancelled')
            raise
        except Exception as exc:
            evidence.update(status=getattr(exc, 'status', 'failed'), error=str(exc))
        finally:
            evidence.update(wall_time_s=time.monotonic()-started,
                mesh_only_elapsed_s=time.monotonic()-started,
                source_unchanged=sha256(SOURCE.read_bytes()).hexdigest() == SOURCE_HASH)
            write_json(case/'execution.json', evidence)
            print('MESH_DONE '+json.dumps({'case': str(case), **evidence}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
