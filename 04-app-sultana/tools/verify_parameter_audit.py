"""Generate append-only configuration and numerical audit evidence; never accept a case."""
from __future__ import annotations
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

from app.services.config_loader import load_scenario
from app.services.parameter_audit import audit_scenario,compare_scenarios,audit_cfd_inputs,inspect_step
from app.services.su2_sufficiency import history_diagnostics,physical_quantities,comparison_budget,mass_balance_diagnostics

ROOT=Path(__file__).resolve().parents[1]


def write(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--case',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--inspect-cad',action='store_true')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    if args.inspect_cad:
        write(args.output/'cad-inventory.json',inspect_step(ROOT/'data/models/cohete_cfd_cerrado.step'))
    base=load_scenario(ROOT/'configs/vehicle/sultana_4canard.yaml',ROOT/'configs/environments/guadalupe_example.yaml')
    reports={'base':audit_scenario(base)}; comparisons={}
    for path in (ROOT/'configs/scenarios').glob('*/vehicle.yaml'):
        env=path.with_name('environment.yaml')
        if not env.is_file(): continue
        try:
            scenario=load_scenario(path,env)
            reports[path.parent.name]=audit_scenario(scenario)
            comparisons[path.parent.name]=compare_scenarios(base,scenario)
        except Exception as exc:
            reports[path.parent.name]={'audit_error':str(exc),'physical_validation':False}
    write(args.output/'parameters.json',dict(schema_version=1,scenarios=reports,scenario_differences=comparisons))
    meta=json.loads((args.case/'laboratory.json').read_text(encoding='utf-8'))
    cfg=(args.case/'config.cfg').read_text(encoding='utf-8')
    inputs=audit_cfd_inputs(meta,cfg)
    with (args.case/'history.csv').open(encoding='utf-8-sig') as f:
        rows=[{k.strip().strip('"'):float(v) for k,v in row.items()} for row in csv.DictReader(f,skipinitialspace=True)]
    # Auxiliary native maxima may contain log10(0)=-inf at startup. Preserve raw
    # history and explicitly select physical quantities/RMS for this diagnostic.
    from app.services.su2_sufficiency import QUANTITIES,RESIDUALS
    selected=[{k:v for k,v in row.items() if k in (*QUANTITIES,*RESIDUALS,'Inner_Iter')} for row in rows]
    physical=[]
    for row in selected:
        q=physical_quantities(row,density=meta['air_density_kg_m3'],velocity=meta['inlet_velocity_body_mps'],
            area=meta['ref_area_m2'],length=meta['ref_length_m'])
        physical.append(dict(CD=q['drag_n'],**dict(zip(('CFx','CFy','CFz'),q['force_n'])),
            **dict(zip(('CMx','CMy','CMz'),q['moment_nm'])),Inner_Iter=row['Inner_Iter']))
    evaluation=dict(schema_version=1,case=str(args.case.resolve()),inputs=inputs,
        coefficient_windows=history_diagnostics(selected),physical_windows=history_diagnostics(physical),
        physical_window_units='CF*=N, CM*=N m, CD=projected drag N (diagnostic mapping only)',
        budget=comparison_budget(drag_reference_n=.0283900783,length_m=.902),
        mass_balance=mass_balance_diagnostics(None,density=meta['air_density_kg_m3'],speed=meta['speed_mps'],
            area=meta['ref_area_m2'],force_budget=.00035487597875),
        omitted_auxiliary_columns=[k for k in rows[0] if k not in selected[0]],
        physical_validation=False,acceptance_modified=False,
        source_hashes={name:sha256((args.case/name).read_bytes()).hexdigest() for name in
            ('laboratory.json','config.cfg','mesh.su2','history.csv','geometry/source.step')})
    write(args.output/'cfd-evaluation.json',evaluation)
    lines=['# Auditoría de parámetros y CFD','',
        'Informe diagnóstico: no cambia escenarios, geometría ni aceptación.','',
        '## Diferencias entre escenarios','']
    for name,differences in comparisons.items():
        lines.append(f'### {name}\n')
        for d in differences:
            lines.append(f"- {d['path']}: base `{d['base_value']}` → escenario `{d['scenario_value']}`.")
    lines+=['','## Hallazgos físicos','']
    for name,r in reports.items():
        lines.append(f'### {name}\n')
        for finding in r.get('findings',[]): lines.append(f"- {finding['status']}: {finding['key']}. {finding['reason']}")
        if 'mass_consistency' in r: lines.append(f"- CG implícito del propelente: {r['mass_consistency']['implied_propellant_cg_from_nose_m']} m desde nariz.")
    lines+=['','## Caso CFD histórico','',f"- Turbulencia efectiva: {inputs['derived']['turbulence_intensity_percent']:.6f} %; no es una medición ambiental.",
        f"- q calculada: {inputs['derived']['dynamic_pressure_pa']:.9f} Pa.",
        f"- Re por longitud: {inputs['derived']['reynolds_length']:.3f}.",
        '- Origen de momentos configurado, no CG medido. Masa y CG pendientes no bloquean CFD manual estacionario.',
        '- Balance de masa discreto: pendiente de instrumentación, no sustituido por el campo interpolado.',
        '- Ventanas, fuentes, valores configurados/efectivos y hashes completos en los dos JSON adjuntos.',
        '- No hay validación experimental ni suficiencia demostrada de momentos/fricción.']
    (args.output/'informe.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(dict(output=str(args.output),scenarios=len(reports),input_discrepancies=len(inputs['discrepancies'])),ensure_ascii=True))


if __name__=='__main__': main()
