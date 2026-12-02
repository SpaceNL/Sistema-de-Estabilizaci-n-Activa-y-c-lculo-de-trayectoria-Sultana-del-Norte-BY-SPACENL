"""Report on/off equivalence and signed local balances; never promote a case."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
import pyvista as pv

from app.services.sst_observation import observation_run_identity,read_case_observation
from app.services.su2_diagnostics import _read_exported_mesh
from app.services.sst_trial_protocol import compare_exported_fields
from app.services.su2_sufficiency import mass_balance_diagnostics,parse_config,history_diagnostics


def read_history(path):
    with path.open(encoding='utf-8-sig') as f:
        raw=list(csv.reader(f,skipinitialspace=True))
    return raw[0],raw[1:]


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')


def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--off',type=Path,required=True)
    p.add_argument('--on',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(argv); args.output.mkdir(parents=True,exist_ok=False)
    a=json.loads((args.off/'execution.json').read_text()); b=json.loads((args.on/'execution.json').read_text())
    if a['status']!='completed' or b['status']!='completed': raise ValueError('On/off controls incomplete')
    observational_inputs_equal=all(a[key]==b[key] for key in ('solver_sha256','config_sha256','mesh_sha256','step_sha256','threads'))
    ha,ra=read_history(args.off/'history.csv'); hb,rb=read_history(args.on/'history.csv')
    history_equal=ha==hb and ra==rb
    if not ra or len(ra)!=a['iterations'] or len(rb)!=b['iterations']:
        raise ValueError('Incomplete on/off history')
    last=b['iterations']-1; field_reports={}
    identities=[observation_run_identity(case,execution,last)
        for case,execution in ((args.off,a),(args.on,b))]
    for kind in ('flow','surface'):
        first=pv.read(args.off/f'{kind}_{last:06d}.vtu'); second=pv.read(args.on/f'{kind}_{last:06d}.vtu')
        same_structure=(np.array_equal(first.cells,second.cells) and np.array_equal(first.celltypes,second.celltypes)
                        and set(first.point_data)==set(second.point_data))
        arrays={key:compare_exported_fields(first[key],second[key]) for key in first.point_data if key in second.point_data}
        field_reports[kind]=dict(same_structure=same_structure,
            coordinates=compare_exported_fields(first.points,second.points),arrays=arrays,
            within_two_ulp=same_structure and compare_exported_fields(first.points,second.points)['within_two_ulp'] and
                all(v['within_two_ulp'] for v in arrays.values()))
    equivalent=observational_inputs_equal and history_equal and all(v['within_two_ulp'] for v in field_reports.values())
    local=read_case_observation(args.on,b,_read_exported_mesh(args.on/'mesh.su2')[0],last,equivalent=equivalent)
    equivalence=dict(schema_version=2,on=identities[1],off=identities[0],
        same_solver_inputs=observational_inputs_equal,history_written_precision_equal=history_equal,
        history_rows=[len(ra),len(rb)],fields=field_reports,observation_equivalence_passed=equivalent,
        node_mapping_verified=local['node_mapping_verified'],
        terminal_balances_verified=local['terminal_balances_verified'],
        local_causal_interpretation_enabled=local['local_causal_interpretation_enabled'],
        historical_acceptance_unchanged=True,physical_validation=False)
    write(args.output/'instrumentation-equivalence.json',equivalence)
    node_mapping_verified=local['node_mapping_verified']
    meta=json.loads((args.on/'laboratory.json').read_text())
    local['mass_balance_by_iteration']={i:mass_balance_diagnostics(fluxes,density=meta['air_density_kg_m3'],
        speed=meta['speed_mps'],area=meta['ref_area_m2'],force_budget=.00035487597875)
        for i,fluxes in local.pop('mass_fluxes_by_iteration').items()}
    write(args.output/'local-balances.json',local)
    print(json.dumps(dict(equivalence=equivalent,node_mapping_verified=node_mapping_verified,
        dominant={str(p):local['nodes'].get(str(p),{}).get('omega') for p in b['trace_nodes']})),flush=True)


if __name__=='__main__': main()
