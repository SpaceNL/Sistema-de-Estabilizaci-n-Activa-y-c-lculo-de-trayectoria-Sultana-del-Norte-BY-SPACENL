"""Bounded real SU2 experiment, serial progression controlled by its caller.

Each invocation creates a fresh mesh from the approved STEP, never modifies CAD,
and preserves accepted/rejected evidence. No campaign auto-launch on failure.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import argparse
import json
from pathlib import Path
import threading
from app.services.cfd_contract import CfdCaseRequest
from app.services.cfd_experiments import manual_inlet, save_cases
from app.services.su2_case import prepare_case, run_case

parser = argparse.ArgumentParser()
parser.add_argument('name')
parser.add_argument('--canards', nargs=4, type=float, default=[0., 0., 0., 0.])
parser.add_argument('--speed', type=float, default=20.)
parser.add_argument('--alpha', type=float, default=0.)
parser.add_argument('--beta', type=float, default=0.)
parser.add_argument('--mesh', type=float, default=.02)
parser.add_argument('--order', type=int, default=2)
parser.add_argument('--warmup', type=int, default=0)
parser.add_argument('--iterations', type=int, default=3000)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
source = root / 'data/models/cohete_cfd_cerrado.step'
original_hash = sha256(source.read_bytes()).hexdigest()
request = CfdCaseRequest(args.name, 'steady', args.speed, args.alpha, args.beta, 0,
    tuple(args.canards), False, cores=2, memory_gb=6, execution_scope='steady',
    rocket_stl_path=str(source), inlet_velocity_schedule=((0., *manual_inlet(args.speed, args.alpha, args.beta)),),
    flow_order=args.order, sst_warmup_iterations=args.warmup, solver_iterations=args.iterations,
    wall_time_limit_s=1800, mesh_size_m=args.mesh)
case = prepare_case(root, request)
save_cases(case / 'experiment.json', [request])
print(f'CASE: {case}', flush=True)
summary = {'source_sha256': original_hash, 'request': asdict(request), 'physics_validated': False}
try:
    result = run_case(case, request, lambda line: print(line, flush=True), threading.Event())
    summary.update(accepted=result.converged, result=asdict(result))
except Exception as exc:
    summary.update(accepted=False, error=str(exc))
finally:
    summary['source_unchanged'] = sha256(source.read_bytes()).hexdigest() == original_hash
    (case / 'experiment_verification.json').write_text(json.dumps(summary, indent=2, default=str), encoding='utf-8')
print('RESULT: ' + json.dumps(summary, default=str), flush=True)
if not summary['accepted'] or not summary['source_unchanged']: raise SystemExit(1)
