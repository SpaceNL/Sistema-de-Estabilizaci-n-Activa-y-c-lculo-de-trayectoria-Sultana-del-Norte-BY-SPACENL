"""Append-only aggregation of the precision/live experiment; no promotion writes.

Reuses the tested sufficiency diagnostics. Local surface levels are NOT a
systematic boundary-layer/volume family and therefore cannot produce GCI.
"""
from hashlib import sha256
import json
from pathlib import Path

from app.services.su2_sufficiency import checkpoint_field_difference

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'out/cfd'
REPORT = OUT/'precision-live-20261016/campaign-evidence.json'


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def quantity_evidence(diagnostics):
    result = {}
    final = diagnostics['final_physical_quantities']
    for axis, coefficient in enumerate(('CFx', 'CFy', 'CFz', 'CMx', 'CMy', 'CMz')):
        scale = final['force_scale_n'] if axis < 3 else final['moment_scale_nm']
        source = diagnostics['quantities'][coefficient]
        latest, previous = source['last_window'], source['previous_window']
        result[coefficient] = dict(
            units='N' if axis < 3 else 'N m',
            mean=latest['mean']*scale,
            previous_mean=previous['mean']*scale,
            mean_change_abs=source['window_mean_change_abs']*scale,
            standard_deviation=latest['std']*scale,
            half_window_drift_abs=latest['half_window_drift_abs']*scale,
            qualification='inconclusive',
            limitation='Iteration observations only; no spatial/wall/domain uncertainty or physical validation.')
    return result


def main():
    if REPORT.exists():
        raise FileExistsError(f'Report exists; preserve evidence: {REPORT}')
    meshes = []
    for name in ('precision-legacy-1-20261016', 'precision-cad_local_v1-1-20261016-2',
                 'precision-cad_local_v1-0-8-20261016', 'precision-cad_local_v1-0-64-20261016'):
        case = OUT/name
        meshes.append(dict(case=str(case),
            resolution=load(case/'surface_resolution.json'),
            mesh=load(case/'mesh_audit.json'),
            frontier=load(case/'surface_frontier_audit.json'),
            execution=load(case/'execution.json')))
    controls = []
    for mode in ('off', 'on'):
        case = OUT/f'precision-control-{mode}-20261016-1-20261012'
        diagnostics = load(case/'numerical_diagnostics.json')
        controls.append(dict(mode=mode, case=str(case),
            execution=load(case/'execution.json'), diagnostics=diagnostics,
            quantities_si=quantity_evidence(diagnostics),
            disk_bytes=sum(p.stat().st_size for p in case.rglob('*') if p.is_file()),
            peak_rss_bytes=None,
            memory_note='6 GB solver supervision limit; peak RSS was not recorded.',
            native_iterations=[int(p.stem.rsplit('_', 1)[1]) for p in sorted(case.glob('flow_*.vtu'))],
            snapshots=[load(p) for p in sorted((case/'live/main').glob('*/snapshot.json'))]))
    off, on = controls
    if off['diagnostics']['mesh_sha256'] != on['diagnostics']['mesh_sha256']:
        raise ValueError('Output-cost comparison requires exactly the same mesh')
    configs = [(Path(c['case'])/'config.cfg').read_text(encoding='utf-8').splitlines() for c in controls]
    non_output = [[line for line in lines if not line.strip().startswith('OUTPUT_WRT_FREQ')] for lines in configs]
    if non_output[0] != non_output[1]:
        raise ValueError('Output-cost comparison changed a non-output configuration line')
    t0, t1 = (c['execution']['wall_time_s'] for c in controls)
    report = dict(schema_version=1, diagnostic_only=True, physical_validation=False,
        legacy_acceptance_modified=False,
        source_step_sha256=sha256((ROOT/'data/models/cohete_cfd_cerrado.step').read_bytes()).hexdigest(),
        local_surface_levels_only=True, grid_convergence_index=None,
        wall_pilot=load(OUT/'precision-wall-pilot-20261016/wall_layer_audit.json'),
        meshes=meshes, controls=controls,
        cost=dict(total_case_change_fraction=t1/t0-1,
            incremental_execution_change_fraction=(t1-on['execution']['mesh_elapsed_charged_s'])/
                (t0-off['execution']['mesh_elapsed_charged_s'])-1,
            comparable_peak_memory=None,
            limitation='OFF writes every 1000 iterations, ON every 250 plus normalization; '
                       'not a final-only production baseline; single pair, not a timing distribution.'),
        same_grid_final_difference=checkpoint_field_difference(
            Path(off['case'])/'flow_002999.vtu', Path(on['case'])/'flow_002999.vtu'),
        same_grid_iteration_difference={c['mode']: checkpoint_field_difference(
            Path(c['case'])/'flow_001000.vtu', Path(c['case'])/'flow_002999.vtu') for c in controls},
        missing_evidence=['viable wall-normal policy and systematic volume/wake family',
                          'isolated farfield test retaining wall/core mesh',
                          'region-matched spatial pressure/friction/vorticity/Q profiles',
                          'per-iteration pressure/viscous force breakdown',
                          'measured peak RSS and final-only production output-cost control',
                          'experimental measurements'])
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    print(REPORT)


if __name__ == '__main__':
    main()
