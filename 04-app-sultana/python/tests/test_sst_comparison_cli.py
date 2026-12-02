from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import pyvista as pv
import pytest


def fixture(tmp_path,*,new_residual=.1,reorder=False):
    base=tmp_path/'base'; trial=tmp_path/'trial'
    original=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
    candidate=np.vstack((original,[.25,.25,.25]))
    if reorder: candidate[[0,1]]=candidate[[1,0]]
    solver='a'*64
    for folder,points,residual,diffusion,omega in (
            (base,original,[4,1,1,1],100.,-2),(trial,candidate,[.1,.1,.1,.1,new_residual],10.,-3)):
        folder.mkdir()
        # Identity-only proof uses strict SU2 node parsing, not VTK point order.
        text='NDIME= 3\nNELEM= 1\n10 0 1 2 3 0\nNPOIN= '+str(len(points))+'\n'
        text+=''.join(' '.join(map(str,p))+f' {i}\n' for i,p in enumerate(points))
        text+='NMARK= 1\nMARKER_TAG= rocket\nMARKER_ELEMS= 4\n5 0 1 2\n5 0 1 3\n5 0 2 3\n5 1 2 3\n'
        (folder/'mesh.su2').write_text(text)
        (folder/'config.cfg').write_text('SOLVER= INC_RANS\nKIND_TURB_MODEL= SST\nITER= 251\n')
        (folder/'history.csv').write_text('Inner_Iter,rms[P],rms[U],rms[V],rms[W],rms[k],rms[w]\n'+
            ''.join(f'{i},-7,-7,-7,-7,-7,{omega}\n' for i in range(251)))
        (folder/'execution.json').write_text(json.dumps(dict(status='completed',iterations=251,
            cold_start=True,solver_sha256=solver,threads=2,
            mesh_sha256=sha256((folder/'mesh.su2').read_bytes()).hexdigest(),
            step_sha256='b'*64,trace_nodes=[0],
            config_sha256=sha256((folder/'config.cfg').read_bytes()).hexdigest())))
        grid=pv.UnstructuredGrid(np.array([4,0,1,2,3]),np.array([pv.CellType.TETRA]),points)
        grid['Residual_Omega']=np.asarray(residual,float)
        grid.save(folder/'flow_000250.vtu')
        grid.save(folder/'surface_000250.vtu')
        (folder/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,speed_mps=1.,ref_area_m2=1.)))
        for name,value in [('mesh_audit.json',dict(valid=True,min_sicn=.1)),
                           ('surface_frontier_audit.json',dict(valid=True,intersection_scan_complete=True))]:
            (folder/name).write_text(json.dumps(value))
        lines=['iteration,point,variable,phase,a,b,c,d','0,0,0,node_map,0,0,0,0']
        for var in (0,1):
            d=diffusion if var else 0.
            for phase,values in [('convective',(0,0,0,0)),('diffusive',(d,0,0,0)),('source',(0,0,0,0)),
                ('after_source',(d,0,0,0)),('after_boundary',(d,0,0,0)),
                ('before_update',(1,0,1,-d)),('after_update',(1,0,0,0)),('limits',(.0001,1e10,1.2,.001))]:
                lines.append(f'250,0,{var},{phase},'+','.join(map(str,values)))
        (folder/'sst-observation.csv').write_text('\n'.join(lines)+'\n')
    registration=dict(control_mesh_sha256=sha256((base/'mesh.su2').read_bytes()).hexdigest(),
        trial_mesh_sha256=sha256((trial/'mesh.su2').read_bytes()).hexdigest(),
        primary_node_id=0,region_original_node_ids=[0],region_trial_node_ids=[0,4],solver_sha256=solver)
    (tmp_path/'registration.json').write_text(json.dumps(registration))
    (tmp_path/'equivalence.json').write_text(json.dumps(dict(local_causal_interpretation_enabled=True,
        solver_sha256=solver,mesh_sha256=registration['trial_mesh_sha256'])))
    return base,trial


def produce_equivalence(tmp_path,case):
    """Use the actual producer, with matching instrumentation-off fixture outputs."""
    import shutil
    off=tmp_path/(case.name+'-off');shutil.copytree(case,off)
    execution=json.loads((off/'execution.json').read_text());execution['trace']=False
    (off/'execution.json').write_text(json.dumps(execution))
    root=Path(__file__).resolve().parents[2]
    output=tmp_path/(case.name+'-equivalence')
    result=subprocess.run([sys.executable,str(root/'tools/report_sst_observation.py'),
        '--off',str(off),'--on',str(case),'--output',str(output)],
        cwd=root,capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stderr
    return output/'instrumentation-equivalence.json'


def run(tmp_path,base,trial,equivalence=None):
    root=Path(__file__).resolve().parents[2]
    proofs=equivalence or [tmp_path/'equivalence.json']
    proof_args=[arg for path in proofs for arg in ('--equivalence',str(path))]
    result=subprocess.run([sys.executable,str(root/'tools/report_sst_trial.py'),
        '--baseline',str(base),'--trial',str(trial),'--output',str(tmp_path/'report'),
        *proof_args,'--registration',str(tmp_path/'registration.json'),
        '--stage','diagnostic'],cwd=root,capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stderr
    return json.loads((tmp_path/'report/comparison.json').read_text())


def test_registered_remesh_with_new_node_is_compared_without_legacy_node_ids(tmp_path):
    base,trial=fixture(tmp_path)
    proofs=[produce_equivalence(tmp_path,case) for case in (base,trial)]
    result=run(tmp_path,base,trial,proofs)
    assert result['fixed_node_mapping_compatible']
    assert result['classification']['status']=='requires-further-evidence'
    assert result['classification']['accepted'] is False
    assert result['trial']['residual_metrics']['squared_sum']==pytest.approx(.05)
    assert result['primary_node_id']==0
    for key in ('control','trial'):
        assert result[key]['local_balances_verified']
        assert result[key]['observation_coverage']['node_mapping_verified']


def test_new_node_error_cannot_hide_behind_lower_native_rms(tmp_path):
    base,trial=fixture(tmp_path,new_residual=10.)
    result=run(tmp_path,base,trial,[produce_equivalence(tmp_path,case) for case in (base,trial)])
    assert result['classification']['status']=='hypothesis-closed'


def test_reordered_original_points_remain_inconclusive(tmp_path):
    base,trial=fixture(tmp_path,reorder=True)
    result=run(tmp_path,base,trial)
    assert not result['fixed_node_mapping_compatible']
    assert result['classification']['status']=='inconclusive'


def test_empty_solver_hash_cannot_masquerade_as_matched_provenance(tmp_path):
    base,trial=fixture(tmp_path)
    for path in (base/'execution.json',trial/'execution.json',tmp_path/'registration.json',tmp_path/'equivalence.json'):
        value=json.loads(path.read_text());value['solver_sha256']=''
        path.write_text(json.dumps(value))
    assert run(tmp_path,base,trial)['classification']['status']=='inconclusive'


def test_replaced_mesh_connectivity_cannot_reuse_old_execution(tmp_path):
    base,trial=fixture(tmp_path)
    p=trial/'mesh.su2';p.write_text(p.read_text().replace('10 0 1 2 3 0','10 0 2 1 3 0'))
    registration=json.loads((tmp_path/'registration.json').read_text())
    registration['trial_mesh_sha256']=sha256(p.read_bytes()).hexdigest()
    (tmp_path/'registration.json').write_text(json.dumps(registration))
    equivalence=json.loads((tmp_path/'equivalence.json').read_text())
    equivalence['mesh_sha256']=registration['trial_mesh_sha256']
    (tmp_path/'equivalence.json').write_text(json.dumps(equivalence))
    report=run(tmp_path,base,trial)
    assert report['classification']['status']=='inconclusive'
    assert 'mesh' in report['classification']['reason'].lower()


@pytest.mark.parametrize('target,kind',[('base','missing'),('trial','incorrect')])
def test_missing_or_wrong_node_map_is_inconclusive(tmp_path,target,kind):
    base,trial=fixture(tmp_path)
    proofs=[produce_equivalence(tmp_path,case) for case in (base,trial)]
    p=tmp_path/target/'sst-observation.csv';s=p.read_text()
    p.write_text(s.replace('0,0,0,node_map,0,0,0,0\n','' if kind=='missing' else '0,0,0,node_map,1,0,0,0\n'))
    report=run(tmp_path,base,trial,proofs)
    assert report['classification']['status']=='inconclusive'
    key='control' if target=='base' else 'trial'
    assert report[key]['observation_coverage']['node_mapping_verified'] is False


def test_stale_equivalence_cannot_be_reused_after_observation_changes(tmp_path):
    base,trial=fixture(tmp_path)
    proofs=[produce_equivalence(tmp_path,case) for case in (base,trial)]
    # Mapping and terminal equations still close, but equivalence predates this file.
    p=trial/'sst-observation.csv';p.write_text(p.read_text()+'\n')
    report=run(tmp_path,base,trial,proofs)
    assert report['trial']['local_balances_verified'] is True
    assert report['classification']['status']=='inconclusive'


def test_one_mesh_equivalence_does_not_cover_the_other_mesh(tmp_path):
    base,trial=fixture(tmp_path)
    report=run(tmp_path,base,trial,[produce_equivalence(tmp_path,trial)])
    assert report['classification']['status']=='inconclusive'


@pytest.mark.parametrize('defect',['truncated-mesh','null-region','overflow-log'])
def test_incomplete_inputs_always_write_inconclusive_report(tmp_path,defect):
    base,trial=fixture(tmp_path)
    regpath=tmp_path/'registration.json';reg=json.loads(regpath.read_text())
    if defect=='truncated-mesh':
        p=trial/'mesh.su2';p.write_text('NDIME= 3\nNELEM= 1\n')
        reg['trial_mesh_sha256']=sha256(p.read_bytes()).hexdigest()
    elif defect=='null-region':reg['region_original_node_ids']=None
    else:
        p=trial/'history.csv';p.write_text(p.read_text().replace('250,-7,-7,-7,-7,-7,-3','250,-7,-7,-7,-7,-7,400'))
    regpath.write_text(json.dumps(reg))
    report=run(tmp_path,base,trial)
    assert report['classification']['status']=='inconclusive'
