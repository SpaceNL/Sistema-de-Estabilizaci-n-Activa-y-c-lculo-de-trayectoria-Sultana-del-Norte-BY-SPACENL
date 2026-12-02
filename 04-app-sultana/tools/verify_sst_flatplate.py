"""Independent SST-Vm flat-plate check using published NASA quantities.

This is a method check on a coarse reference grid, separate from the rocket.
Source: https://tmbwg.github.io/turbmodels/flatplate_sst.html
"""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import threading
import time

import numpy as np

from app.services.su2_sufficiency import parse_config
from app.services.su2_runtime import Su2Runtime,solver_command,supervise

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'out/sst-audit-20261019'


def consistent_boundary_conditions():
    """SU2 8.5 STANDARD_AIR/Sutherland defaults; Reynolds sets the density."""
    t=300.; gas=287.058; mach=.2; gamma=1.4
    mu=1.716e-5*(t/273.15)**1.5*(273.15+110.4)/(t+110.4)
    speed=mach*math.sqrt(gamma*gas*t); rho=5e6*mu/speed; pressure=rho*gas*t
    return dict(temperature_k=t,speed_mps=speed,density_kg_m3=rho,viscosity_pa_s=mu,
        static_pressure_pa=pressure,total_pressure_pa=pressure*(1+(gamma-1)/2*mach**2)**(gamma/(gamma-1)),
        total_temperature_k=t*(1+(gamma-1)/2*mach**2))


def benchmark_execution_gate(execution,rows,expected_iterations,fields_finite):
    """Screening gate: two final contiguous 500-iteration windows, CD drift <=1%.

    1% consumes at most one third of the preregistered 3% coarse-code screening
    tolerance; this is not an uncertainty bound or a physical validation.
    """
    required=('rms[Rho]','rms[RhoU]','rms[RhoV]','rms[RhoE]','rms[k]','rms[w]')
    complete=(execution.get('status')=='completed' and execution.get('returncode')==0 and
        len(rows)>=1000 and rows[-1].get('Inner_Iter')==expected_iterations-1 and
        all(b.get('Inner_Iter',-1)-a.get('Inner_Iter',-1)==1 for a,b in zip(rows[-1000:-1],rows[-999:])))
    residuals=bool(rows) and all(rows[-1].get(k) is not None and math.isfinite(rows[-1][k]) and rows[-1][k]<=-6 for k in required)
    stable=False; indicator=None
    if complete:
        a=np.array([r.get('CD',float('nan')) for r in rows[-1000:-500]])
        b=np.array([r.get('CD',float('nan')) for r in rows[-500:]])
        if np.isfinite(a).all() and np.isfinite(b).all():
            x=np.arange(500.)-249.5
            indicator=max(abs(b.mean()-a.mean()),abs(np.dot(x,b-b.mean())/np.dot(x,x)*500),2*b.std())
            stable=indicator<=.01*abs(b.mean())
    return dict(passed=bool(complete and residuals and stable and fields_finite),
        completed=bool(complete),residuals_met=bool(residuals),cd_stability_met=bool(stable),
        cd_indicator_abs=indicator,fields_finite=bool(fields_finite),
        criterion='Two final contiguous 500 windows, CD max(mean drift, trend, 2sigma)<=1%; residuals<=1e-6')


def write(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')


def main():
    p=argparse.ArgumentParser(); p.add_argument('action',choices=('prepare','run','report'))
    p.add_argument('--case',type=Path,required=True)
    p.add_argument('--consistent-boundaries',action='store_true')
    args=p.parse_args(); case=args.case.resolve()
    if args.action=='prepare':
        case.mkdir(parents=True,exist_ok=False)
        inputs=BASE/'benchmark-inputs'
        shutil.copy2(inputs/'mesh_flatplate_turb_137x97.su2',case/'mesh.su2')
        config=parse_config((inputs/'upstream-flatplate.cfg').read_text())
        # Translate obsolete option names from the published SU2 example only.
        for key in ('EXT_ITER','ADJ_SHARP_LIMITER_COEFF','REF_SHARP_EDGES','SENS_REMOVE_SHARP',
                    'SOLUTION_ADJ_FILENAME','RESTART_ADJ_FILENAME','VOLUME_ADJ_FILENAME',
                    'GRAD_OBJFUNC_FILENAME','SURFACE_ADJ_FILENAME'):
            config.pop(key,None)
        config.update(MESH_FILENAME='mesh.su2',ITER='6000',CONV_STARTITER='6001',
            SST_OPTIONS='(V1994m, VORTICITY)',FREESTREAM_TURBULENCEINTENSITY=str(math.sqrt(9e-9/(1.5*.2**2))),
            FREESTREAM_TURB2LAMVISCRATIO='.009',HISTORY_OUTPUT='(ITER, RMS_RES, AERO_COEFF)',
            SCREEN_OUTPUT='(INNER_ITER, RMS_DENSITY, RMS_TKE, RMS_DISSIPATION, DRAG)',
            OUTPUT_FILES='(PARAVIEW, SURFACE_PARAVIEW)',OUTPUT_WRT_FREQ='6000',
            VOLUME_OUTPUT='(COORDINATES, SOLUTION, PRIMITIVE)',WRT_FORCES_BREAKDOWN='YES')
        boundary=consistent_boundary_conditions() if args.consistent_boundaries else None
        if boundary:
            config['MARKER_INLET']=f"(inlet, {boundary['total_temperature_k']:.16g}, {boundary['total_pressure_pa']:.16g}, 1, 0, 0)"
            config['MARKER_OUTLET']=f"(outlet, {boundary['static_pressure_pa']:.16g}, farfield, {boundary['static_pressure_pa']:.16g})"
        (case/'config.cfg').write_text(''.join(f'{k}= {v}\n' for k,v in config.items()),encoding='utf-8')
        write(case/'preregistered.json',dict(hypothesis='SST-Vm reproduces the published flat-plate load and Cf scale',
            grid='137 x 97 nodes / 13056 quadrilateral cells',initial_state='uniform cold',
            source='https://tmbwg.github.io/turbmodels/flatplate_sst.html',
            reference_cf_x097=[.00265845195545244,.00266477116],reference_cd=[.00277329,.00282596960],
            reference_area_m2=2.,mach=.2,reynolds_length=5000000.,
            model='SST-Vm (V1994m + VORTICITY), flow second/turbulence first order',
            turbulence_k_over_a2=9e-9,viscosity_ratio=.009,
            tolerance_cf_relative=.03,tolerance_cd_relative=.03,
            rationale='Coarse-grid screening envelope spans two published codes plus 3%; not a discretization uncertainty or a rocket validation.',
            refutation='Finite converged prediction outside preregistered bands; incomplete convergence is inconclusive.',
            boundary_pressure_normalization=boundary,
            boundary_note='Consistent derived static/total pressure for current SU2 Sutherland defaults' if boundary else 'Legacy upstream pressure constants; compare to actual initialized pressure before attributing discrepancy to SST.',
            seconds_limit=1800,memory_gb=6,threads=2,
            hashes={f.name:sha256(f.read_bytes()).hexdigest() for f in inputs.iterdir() if f.is_file()}))
        print(str(case),flush=True); return
    if args.action=='run':
        runtime=Su2Runtime('native',str((ROOT/'third_party/su2-native/SU2_CFD.exe').resolve()),parallelism='openmp')
        started=time.monotonic(); record=dict(status='running',solver_sha256=sha256(Path(runtime.executable).read_bytes()).hexdigest())
        def progress(line):
            if line.startswith('CFD_STATUS'): print(line,flush=True)
        try:
            with (case/'run.log').open('w',encoding='utf-8') as log:
                supervise(solver_command(runtime,case,2,6),case,'SST-Vm flatplate benchmark',log,progress,
                    threading.Event(),started+1800,6,runtime)
            record.update(status='completed',returncode=0)
        except Exception as exc:
            record.update(status='inconclusive',error=str(exc)); raise
        finally:
            record['wall_time_s']=time.monotonic()-started; write(case/'execution.json',record)
        return
    import csv
    import pyvista as pv
    with (case/'history.csv').open() as f:
        rows=[{k.strip().strip('"'):float(v) for k,v in row.items()} for row in csv.DictReader(f,skipinitialspace=True)]
    field=pv.read(case/'surface_flow.vtu'); x=field.points[:,0]
    friction=np.asarray(field['Skin_Friction_Coefficient'])
    cf=np.abs(friction[:,0]) if friction.ndim==2 else np.abs(friction)
    ordered=np.argsort(x); unique,idx=np.unique(x[ordered],return_index=True)
    at097=float(np.interp(.970084071,unique,cf[ordered][idx]))
    cd=float(rows[-1]['CD']); required=('rms[Rho]','rms[RhoU]','rms[RhoV]','rms[RhoE]','rms[k]','rms[w]')
    available={k:rows[-1].get(k) for k in required}
    execution=json.loads((case/'execution.json').read_text())
    finite=all(np.isfinite(field[k]).all() for k in field.point_data) and np.isfinite(field.points).all()
    config=parse_config((case/'config.cfg').read_text())
    gate=benchmark_execution_gate(execution,rows,int(config['ITER']),finite)
    residuals_ok=gate['passed']
    spec=json.loads((case/'preregistered.json').read_text())
    def inside(v,reference,tolerance): return reference[0]*(1-tolerance)<=v<=reference[1]*(1+tolerance)
    compatible=inside(at097,spec['reference_cf_x097'],spec['tolerance_cf_relative']) and inside(cd,spec['reference_cd'],spec['tolerance_cd_relative'])
    report=dict(cf_x097=at097,cd=cd,residuals=available,iterative_gate_met=residuals_ok,execution_gate=gate,
        quantities_in_coarse_screening_band=compatible,
        conclusion='screening-compatible' if compatible and residuals_ok else 'inconclusive' if not residuals_ok else 'outside-screening-band',
        rocket_validation=False,experimental_validation=False)
    write(case/'benchmark-report.json',report); print(json.dumps(report),flush=True)


if __name__=='__main__': main()
