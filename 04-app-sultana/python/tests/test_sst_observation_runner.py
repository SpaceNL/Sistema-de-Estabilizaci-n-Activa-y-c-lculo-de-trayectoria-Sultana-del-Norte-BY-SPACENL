import importlib.util,json,math
from hashlib import sha256
from pathlib import Path
import numpy as np
import pytest

spec=importlib.util.spec_from_file_location('sst_observation_runner',Path(__file__).resolve().parents[2]/'tools/run_sst_observation.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


def test_campaign_resources_are_explicit_and_old_defaults_remain():
    assert runner.laboratory_resources(started=10)==dict(deadline=1810,time_limit_s=1800,memory_gb=6)
    r=runner.laboratory_resources(started=10,unlimited_time=True,memory_gb=12)
    assert math.isinf(r['deadline']) and r['time_limit_s'] is None and r['memory_gb']==12
    for memory in (0,13,True):
        with pytest.raises(ValueError):runner.laboratory_resources(started=10,memory_gb=memory)


def spatial():
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[.25,.25,.25]])
    triangles=np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    reg=dict(step_sha256='a'*64,mesh_sha256='b'*64,observations=[dict(node_id=4,point_body_m=points[4].tolist(),kind='air')])
    return points,triangles,np.array(['rocket']*4),reg


def test_registration_uses_coordinates_mesh_hash_and_air_wall_membership():
    points,triangles,labels,reg=spatial()
    def check():return runner.registered_nodes(reg,points,triangles,labels,step_hash='a'*64,mesh_hash='b'*64)
    assert check()==[4]
    reg['mesh_sha256']='c'*64
    with pytest.raises(ValueError,match='hash'):check()
    reg['mesh_sha256']='b'*64;reg['observations'][0]['point_body_m'][0]+=.001
    with pytest.raises(ValueError,match='coordinate'):check()
    reg['observations']=[dict(node_id=0,point_body_m=points[0].tolist(),kind='air')]
    with pytest.raises(ValueError,match='identity'):check()
    reg['observations'][0]['kind']='wall';assert check()==[0]
    reg['observations']*=2
    with pytest.raises(ValueError,match='Duplicate'):check()


def test_complete_audit_reuse_requires_identical_inputs_transform_and_auditor(tmp_path,monkeypatch):
    origin=tmp_path/'origin';case=tmp_path/'case';origin.mkdir();case.mkdir()
    for directory in (origin,case):
        (directory/'mesh.su2').write_bytes(b'immutable solver input')
        (directory/'surface_frontier.npz').write_bytes(b'immutable retained surface')
    identity=runner.observation_audit_identity(case,0.)
    proof=dict(valid=True,retained_frontier_match=True,quality_valid=True,min_sicn=.1,
        surface=dict(valid=True,intersection_scan_complete=True),volume_frontier=dict(valid=True),observation_audit_identity=identity)
    (origin/'export_audit.json').write_text(json.dumps(proof))
    called=[]
    monkeypatch.setattr(runner,'audit_exported_mesh',lambda *a,**kw:called.append(True) or dict(valid=False))
    assert runner.audit_observation_input(case,origin,0.)['reused'] is True and not called
    for change in ('mesh','transform','auditor','incomplete','bool-quality','malformed'):
        changed=json.loads(json.dumps(proof));z=0.
        if change=='mesh':(case/'mesh.su2').write_bytes(b'different mesh')
        elif change=='transform':z=1.
        elif change=='auditor':changed['observation_audit_identity']['sources']['tools/run_sst_observation.py']='0'*64
        elif change=='incomplete':changed['surface']['intersection_scan_complete']=False
        elif change=='bool-quality':changed['min_sicn']=True
        else:changed['surface']=None
        (origin/'export_audit.json').write_text(json.dumps(changed))
        result=runner.audit_observation_input(case,origin,z)
        assert result['valid'] is False and not result.get('reused')
        (case/'mesh.su2').write_bytes(b'immutable solver input')
    assert len(called)==6


@pytest.mark.parametrize('time_arguments,expected_limit',[(['--unlimited-time'],None),(['--time-limit-s','3600'],3600)])
def test_actual_runner_passes_unlimited_deadline_twelve_gib_and_registered_nodes(tmp_path,monkeypatch,time_arguments,expected_limit):
    from app.services.su2_mesh_io import write_su2_mesh
    points,triangles,labels,_=spatial()
    cells=np.array([[4,1,2,3],[0,4,2,3],[0,1,4,3],[0,1,2,4]])
    origin=tmp_path/'origin';origin.mkdir();(origin/'geometry').mkdir()
    write_su2_mesh(origin/'mesh.su2',points,cells,triangles,labels,['rocket'])
    # A reader fixture, not an aerodynamic mesh/CAD claim or a solver run.
    for name in ('mesh_preview.vtu','surface_frontier.npz'):(origin/name).write_bytes(b'fixture')
    (origin/'config.cfg').write_text('SOLVER= INC_RANS\nHISTORY_OUTPUT= (ITER,RMS_RES)\nRESTART_SOL= NO\n')
    for name,data in [('mesh_audit.json',dict(valid=True,min_sicn=.1)),('surface_frontier_audit.json',dict(valid=True,intersection_scan_complete=True)),
        ('surface_frontier_extraction.json',dict(complete=True)),('volume_frontier_audit.json',dict(valid=True)),
        ('laboratory.json',dict(geometry=dict(longitudinal_origin_step_m=0)))]:
        (origin/name).write_text(json.dumps(data))
    (origin/'geometry/source.step').write_bytes(b'current registered fixture CAD')
    (origin/'geometry/source.hinges.json').write_text('{}')
    reg=dict(step_sha256=runner.digest(origin/'geometry/source.step'),mesh_sha256=runner.digest(origin/'mesh.su2'),
        observations=[dict(node_id=4,point_body_m=points[4].tolist(),kind='air')])
    registration=tmp_path/'spatial.json';registration.write_text(json.dumps(reg))
    instrumentation = [
        'SU2_CFD/include/SultanaSSTTrace.hpp',
        'SU2_CFD/include/solvers/CScalarSolver.hpp',
        'SU2_CFD/include/solvers/CScalarSolver.inl',
        'SU2_CFD/src/integration/CIntegration.cpp',
        'SU2_CFD/src/solvers/CTurbSSTSolver.cpp',
        'SU2_CFD/src/solvers/CIncEulerSolver.cpp',
    ]
    source_root = tmp_path / 'out/sst-audit-20261019/source/SU2-8.5.0'
    for name in instrumentation:
        path = source_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode('ascii'))
    production_root = runner.ROOT
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    digest = runner.digest
    monkeypatch.setattr(runner, 'digest', lambda path: digest(
        production_root / path.relative_to(tmp_path)
        if path.is_relative_to(tmp_path) and path.relative_to(tmp_path).parts[0] in {'tools', 'python'}
        else path
    ))
    solver=tmp_path/'solver.exe';solver.write_bytes(b'not executable; test supervisor is substituted')
    monkeypatch.setattr(runner,'audit_exported_mesh',lambda *a,**kw:dict(valid=True))
    monkeypatch.setattr(runner,'require_retained_frontier',lambda *a:None)
    monkeypatch.setenv('SULTANA_SST_TRACE','before');monkeypatch.setenv('SULTANA_SST_TRACE_NODES','before')
    observed=[]
    def supervise(command,case,phase,log,progress,cancel,deadline,memory,runtime):
        import os
        assert memory==12 and command[-2:]==['--threads','2']
        if expected_limit is None:assert math.isinf(deadline)
        else:assert 3590<deadline-runner.time.monotonic()<=3600
        assert os.environ['SULTANA_SST_TRACE_NODES']=='4'
        assert 'ITER= 251' in (case/'config.cfg').read_text()
        observed.append(True)
    monkeypatch.setattr(runner,'supervise',supervise)
    output=tmp_path/'case with spaces'
    runner.main(['--origin',str(origin),'--solver',str(solver),'--output',str(output),
        '--iterations','251',*time_arguments,'--memory-gb','12','--registration',str(registration),'--trace'])
    receipt=json.loads((output/'execution.json').read_text())
    assert observed and receipt['status']=='completed' and receipt['wall_time_limit_s']==expected_limit
    assert receipt['step_sha256']==reg['step_sha256'] and receipt['trace_nodes']==[4]
    assert receipt['memory_gb']==12 and receipt['original_inputs_unchanged']
