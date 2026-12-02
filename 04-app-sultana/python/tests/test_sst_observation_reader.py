"""Local balances must close before blaming an update or a boundary condition."""
import importlib
import importlib.util
import pytest


def api(name):
    assert importlib.util.find_spec('app.services.sst_observation'), 'Missing observation reader'
    return getattr(importlib.import_module('app.services.sst_observation'),name)


def test_reader_sums_signed_terms_and_distinguishes_clipped_update(tmp_path):
    path=tmp_path/'trace.csv'
    path.write_text('phase,iteration,point,variable,a,b,c,d\n'
        'convective,10,2,1,3,0,0,0\n'
        'convective,10,2,1,-1,0,0,0\n'
        'diffusive,10,2,1,-4,0,0,0\n'
        'source,10,2,1,1,0,0,0\n'
        'after_source,10,2,1,-1,100,0,0\n'
        'after_boundary,10,2,1,-1,100,0,0\n'
        'before_update,10,2,1,100,-200,0.1,1\n'
        'limits,10,2,1,90,1000,1,0.001\n'
        'after_update,10,2,1,90,0,0,0\n')
    r=api('read_observation')(path)['nodes']['2']['omega']
    assert r['balance_sum']==-1.
    assert r['balance_closure_abs']==0.
    assert r['native_rhs_sign_closure_abs']==0.
    assert r['raw_linear_update']==-200.
    assert r['relaxed_requested_update']==-20.
    assert r['applied_update']==-10.
    assert r['at_lower_limit']
    assert r['clipping_detected']


def test_reader_never_invents_missing_transport_or_boundary_terms(tmp_path):
    p=tmp_path/'trace.csv'
    p.write_text('phase,iteration,point,variable,a,b,c,d\nafter_source,1,2,1,1,2,0,0\n')
    r=api('read_observation')(p)['nodes']['2']['omega']
    assert r['balance_closure_abs'] is None
    assert r['applied_update'] is None
    assert r['instrumentation_complete'] is False


def test_causal_gate_requires_every_requested_node_both_variables_and_final_closed_balances():
    import copy
    import numpy as np
    node=dict(iteration=1499,instrumentation_complete=True,balance_sum=2.,
              balance_closure_abs=0.,native_rhs_sign_closure_abs=0.)
    local={'nodes':{str(i):{'k':copy.deepcopy(node),'omega':copy.deepcopy(node)} for i in (0,1)}}
    maps=[(0,[0.,0.,0.]),(1,[1.,0.,0.])]
    validate=api('validate_observation_coverage')
    kw=dict(requested_nodes=[0,1],reference_points=np.array([[0.,0.,0.],[1.,0.,0.]]),
            final_iteration=1499,equivalent=True)
    assert validate(local,maps,**kw)['local_causal_interpretation_enabled']
    assert not validate(local,maps[:1],**kw)['local_causal_interpretation_enabled']
    assert not validate(local,maps+maps[:1],**kw)['local_causal_interpretation_enabled']
    local['nodes']['0']['omega']['instrumentation_complete']=False
    assert not validate(local,maps,**kw)['local_causal_interpretation_enabled']
    local['nodes']['0']['omega']['instrumentation_complete']=True
    local['nodes']['0']['omega']['balance_closure_abs']=1.
    assert not validate(local,maps,**kw)['local_causal_interpretation_enabled']


def test_observation_report_cli_uses_registered_new_mesh_nodes_not_historical_ids(tmp_path):
    import json
    from pathlib import Path
    import subprocess
    import sys
    import numpy as np
    import pyvista as pv
    from hashlib import sha256
    from app.services.su2_mesh_io import write_su2_mesh
    points=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]])
    grid=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],points)
    grid['Omega']=np.arange(4,dtype=float)+1
    surface=grid.extract_surface().cast_to_unstructured_grid()
    # Native SU2 exports floating solution arrays, not VTK extraction IDs.
    surface.point_data.remove('vtkOriginalPointIds')
    surface.cell_data.clear()
    for name in ('off','on'):
        folder=tmp_path/name;folder.mkdir()
        write_su2_mesh(folder/'mesh.su2',points,np.array([[0,1,2,3]]),
            np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]]),np.array(['rocket']*4),['rocket'])
        (folder/'config.cfg').write_text('SOLVER= INC_RANS\n')
        execution=dict(status='completed',solver_sha256='a'*64,
            config_sha256=sha256((folder/'config.cfg').read_bytes()).hexdigest(),
            mesh_sha256=sha256((folder/'mesh.su2').read_bytes()).hexdigest(),
            step_sha256='b'*64,threads=2,iterations=1,trace_nodes=[2])
        (folder/'execution.json').write_text(json.dumps(execution))
        (folder/'history.csv').write_text('Inner_Iter,rms[w]\n0,-3\n')
        grid.save(folder/'flow_000000.vtu');surface.save(folder/'surface_000000.vtu')
    on=tmp_path/'on'
    grid.save(on/'mesh_preview.vtu')
    (on/'laboratory.json').write_text(json.dumps(dict(air_density_kg_m3=1.,speed_mps=1.,ref_area_m2=1.)))
    lines=['phase,iteration,point,variable,a,b,c,d','node_map,0,2,0,0,1,0,2']
    for var in (0,1):
        lines.extend(f'{phase},0,2,{var},{values}' for phase,values in (
            ('convective','3,0,0,0'),('diffusive','-1,0,0,0'),('source','-1,0,0,0'),
            ('after_source','1,0,0,0'),('after_boundary','1,0,0,0'),
            ('before_update','10,-1,0.2,-1'),('limits','1e-10,1e10,1,0.001'),
            ('after_update','9.8,0,0,0')))
    (on/'sst-observation.csv').write_text('\n'.join(lines)+'\n')
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([sys.executable,str(root/'tools/report_sst_observation.py'),
        '--off',str(tmp_path/'off'),'--on',str(on),'--output',str(tmp_path/'report')],
        cwd=root,capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stderr
    summary=json.loads(result.stdout)
    assert set(summary['dominant'])=={'2'}
    assert summary['node_mapping_verified'] is True
