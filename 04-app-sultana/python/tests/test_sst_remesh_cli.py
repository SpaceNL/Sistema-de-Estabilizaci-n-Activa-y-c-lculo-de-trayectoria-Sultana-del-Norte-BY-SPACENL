"""Exercise the real reader/proof producer with two reordered tetra meshes."""
from hashlib import sha256
import json,subprocess,sys
from pathlib import Path
import numpy as np
import pyvista as pv
import pytest
from app.services.su2_mesh_io import write_su2_mesh
from app.services.sst_trial_protocol import retained_node_identity
from test_sst_comparison_cli import produce_equivalence


def setup_cases(tmp_path,*,new_residual=.01,bad_native_volume=False,restart=False):
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[.25,.25,.25]])
    tets=np.array([[4,1,2,3],[0,4,2,3],[0,1,4,3],[0,1,2,4]])
    boundary=np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    paths=[]
    for i,name in enumerate(('base','trial')):
        folder=tmp_path/name;folder.mkdir();paths.append(folder);(folder/'geometry').mkdir()
        # Protocol fixture identity, not a claim that these bytes are a CAD model.
        (folder/'geometry/source.step').write_bytes(b'fixed test CAD identity')
        permutation=np.arange(5) if not i else np.array([4,3,1,0,2])
        inverse=np.argsort(permutation);p=points[permutation];cells=inverse[tets]
        primary=int(inverse[4]);residual=np.full(5,1. if not i else new_residual)
        write_su2_mesh(folder/'mesh.su2',p,cells,inverse[boundary],np.array(['rocket']*4),['rocket'])
        (folder/'config.cfg').write_text('SOLVER= INC_RANS\nKIND_TURB_MODEL= SST\nITER= 251\n'+('RESTART_SOL= YES\n' if restart else ''))
        log=float(np.log10(residual[0]))
        (folder/'history.csv').write_text('Inner_Iter,rms[P],rms[U],rms[V],rms[W],rms[k],rms[w]\n'+
            ''.join(f'{k},-7,-7,-7,-7,-7,{log}\n' for k in range(251)))
        execution=dict(status='completed',iterations=251,cold_start=True,solver_sha256='a'*64,
            config_sha256=sha256((folder/'config.cfg').read_bytes()).hexdigest(),
            step_sha256=sha256((folder/'geometry/source.step').read_bytes()).hexdigest(),
            mesh_sha256=sha256((folder/'mesh.su2').read_bytes()).hexdigest(),threads=2,trace_nodes=[primary])
        (folder/'execution.json').write_text(json.dumps(execution))
        (folder/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,speed_mps=1.,ref_area_m2=1.)))
        grid=pv.UnstructuredGrid(np.column_stack((np.full(4,4),cells)).ravel(),np.full(4,pv.CellType.TETRA),p)
        grid['Residual_Omega']=residual
        for prefix in ('flow','surface'):grid.save(folder/f'{prefix}_000250.vtu')
        for file,contents in [('mesh_audit.json',dict(valid=True,min_sicn=.1)),
            ('surface_frontier_audit.json',dict(valid=True,intersection_scan_complete=True))]:
            (folder/file).write_text(json.dumps(contents))
        lines=['iteration,point,variable,phase,a,b,c,d',f'0,{primary},0,node_map,.25,.25,.25,0']
        volume=1/48 if i and bad_native_volume else 1/24
        for variable in (0,1):
            d=(100. if not i else 1.) if variable else 0.
            for phase,values in [('convective',(0,0,0,0)),('diffusive',(d,0,0,0)),('source',(0,0,0,0)),
                ('after_source',(d,0,0,0)),('after_boundary',(d,0,0,0)),('before_update',(1,0,1,-d)),
                ('after_update',(1,0,0,0)),('limits',(.0001,1e10,1.2,.001)),('source_context',(0,1,1,volume))]:
                lines.append(f'250,{primary},{variable},{phase},'+','.join(map(str,values)))
        (folder/'sst-observation.csv').write_text('\n'.join(lines)+'\n')
    reg=dict(anchor_body_m=[.25,.25,.25],region_bounds_body_m=[-1,-1,-1,2,2,2],
        region_sample_points_body_m=[[.25,.25,.25],[.1,.1,.1],[.2,.1,.1],[.1,.2,.1],[.1,.1,.2]],
        control_mesh_sha256=sha256((paths[0]/'mesh.su2').read_bytes()).hexdigest(),
        trial_mesh_sha256=sha256((paths[1]/'mesh.su2').read_bytes()).hexdigest(),
        **{k:execution[k] for k in ('solver_sha256','config_sha256','step_sha256')})
    (tmp_path/'registration.json').write_text(json.dumps(reg))
    return paths


def run(tmp_path,cases,*,proofs=True,empty_proof=None):
    root=Path(__file__).resolve().parents[2]
    cmd=[sys.executable,str(root/'tools/report_sst_remesh.py'),'--baseline',str(cases[0]),
        '--trial',str(cases[1]),'--registration',str(tmp_path/'registration.json'),'--output',str(tmp_path/'report')]
    if proofs:
        for case in cases:cmd.extend(['--equivalence',str(produce_equivalence(tmp_path,case))])
    else:
        (tmp_path/'empty-proof.json').write_text(json.dumps({} if empty_proof is None else empty_proof));cmd.extend(['--equivalence',str(tmp_path/'empty-proof.json')])
    subprocess.run(cmd,check=True,capture_output=True,text=True)
    return json.loads((tmp_path/'report/comparison.json').read_text())


def test_reordered_meshes_compare_by_verified_physical_anchor(tmp_path):
    cases=setup_cases(tmp_path);result=run(tmp_path,cases)
    assert result['classification']['status']=='requires-further-evidence'
    assert result['classification']['accepted'] is False
    assert result['control']['anchor_node_id']==4 and result['trial']['anchor_node_id']==0
    # Anchor density24; four registered samples interpolate to28.8 each.
    assert result['control']['metrics']['region_density_l2']==pytest.approx(np.sqrt(778.752))
    assert result['control']['metrics']['region_density_l2']!=pytest.approx(result['control']['metrics']['nodal_region_density_l2'])
    from app.services.su2_diagnostics import _read_exported_mesh
    assert not retained_node_identity(*[_read_exported_mesh(c/'mesh.su2')[0] for c in cases])


def test_missing_equivalence_cannot_promote_remesh_diagnostic(tmp_path):
    result=run(tmp_path,setup_cases(tmp_path),proofs=False)
    assert result['classification']['status']=='inconclusive'


def test_valid_json_of_wrong_proof_shape_is_inconclusive_not_a_crash(tmp_path):
    result=run(tmp_path,setup_cases(tmp_path),proofs=False,empty_proof=[])
    assert result['classification']['status']=='inconclusive'


def test_global_density_increase_closes_hypothesis_despite_anchor_improvement(tmp_path):
    result=run(tmp_path,setup_cases(tmp_path,new_residual=10.))
    assert result['classification']['status']=='hypothesis-closed'


def test_native_dual_volume_mismatch_blocks_density_comparison(tmp_path):
    result=run(tmp_path,setup_cases(tmp_path,bad_native_volume=True))
    assert result['classification']['status']=='inconclusive'
    assert 'dual volume' in result['classification']['reason']


def test_restart_in_actual_configuration_cannot_masquerade_as_uniform_start(tmp_path):
    result=run(tmp_path,setup_cases(tmp_path,restart=True))
    assert result['classification']['status']=='inconclusive'
    assert 'uniform' in result['classification']['reason']


def test_region_sample_outside_either_mesh_is_inconclusive(tmp_path):
    cases=setup_cases(tmp_path)
    path=tmp_path/'registration.json';r=json.loads(path.read_text())
    r['region_sample_points_body_m'].append([1.,1.,1.]);path.write_text(json.dumps(r))
    result=run(tmp_path,cases)
    assert result['classification']['status']=='inconclusive'
    assert 'covered' in result['classification']['reason']


def test_field_with_same_points_but_wrong_tets_cannot_interpolate_region(tmp_path):
    cases=setup_cases(tmp_path);case=cases[1]
    path=case/'flow_000250.vtu';grid=pv.read(path)
    wrong=pv.UnstructuredGrid(np.array([4,0,1,2,3]),np.array([pv.CellType.TETRA]),grid.points)
    wrong['Residual_Omega']=grid['Residual_Omega'];wrong.save(path)
    result=run(tmp_path,cases)
    assert result['classification']['status']=='inconclusive'
    assert 'connectivity' in result['classification']['reason']
