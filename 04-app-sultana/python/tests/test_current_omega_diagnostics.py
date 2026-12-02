"""Local equation residuals must never be inferred from the omega solution."""
import numpy as np
import pytest

from app.services import su2_diagnostics
from app.services.su2_sufficiency import parse_config


def test_residual_instrumentation_preserves_numerics_and_adds_native_evidence():
    configure = getattr(su2_diagnostics, 'local_residual_capture_config', None)
    assert callable(configure), 'Local residual capture configuration is missing'
    original = ('SOLVER= INC_RANS\nITER= 1500\nCFL_NUMBER= 2\nMUSCL_FLOW= YES\n'
                'CONV_RESIDUAL_MINVAL= -6\nHISTORY_OUTPUT= (ITER, RMS_RES, AERO_COEFF)\n'
                'VOLUME_OUTPUT= (COORDINATES, SOLUTION, PRIMITIVE)\n')
    config = parse_config(configure(original))
    assert {k:v for k,v in config.items() if k not in ('HISTORY_OUTPUT','VOLUME_OUTPUT','RESTART_SOL')} == {
        'SOLVER':'INC_RANS','ITER':'1500','CFL_NUMBER':'2','MUSCL_FLOW':'YES','CONV_RESIDUAL_MINVAL':'-6'}
    # Native MAX_RES also writes log10(0)=-inf for initially zero transverse
    # equations. Capture only omega MAX so strict product history readers can
    # still inspect every requested column without dropping non-finite data.
    assert config['HISTORY_OUTPUT'] == '(ITER, RMS_RES, AERO_COEFF, MAX_DISSIPATION, LINSOL, CFL_NUMBER)'
    assert config['VOLUME_OUTPUT'] == '(COORDINATES, SOLUTION, PRIMITIVE, RESIDUAL)'
    assert config['RESTART_SOL'] == 'NO'
    assert parse_config(configure(configure(original))) == config


def test_local_report_separates_high_wall_omega_from_dominant_equation_residual(tmp_path):
    import pyvista as pv
    grid = pv.UnstructuredGrid([4,0,1,2,3], [pv.CellType.TETRA],
                               np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]]))
    grid['Omega'] = [5e10,2.,3.,4.]
    grid['Residual_Omega'] = [0.,-3.,4.,0.]
    grid.save(tmp_path/'flow.vtu')
    report = su2_diagnostics.local_residual_report(tmp_path/'flow.vtu',None,count=2)
    assert report.get('omega_field_maximum') == {
        'point_id':0,'value':5e10,'coordinates_body_m':[0.,0.,0.],'equation_residual':0.}
    assert report['omega']['dominant_nodes'][0]['point_id'] == 2
    assert report['omega'].get('exported_node_rms') == pytest.approx(2.5)
    assert report['omega']['captured_squared_residual_share'] == 1.


def test_capture_refuses_a_restart_instead_of_silently_changing_initial_state():
    configure = getattr(su2_diagnostics, 'local_residual_capture_config', None)
    assert callable(configure), 'Local residual capture configuration is missing'
    with pytest.raises(ValueError,match='restart'):
        configure('SOLVER= INC_RANS\nRESTART_SOL= YES\n')


def test_probe_refuses_to_overwrite_an_existing_evidence_case(tmp_path):
    import importlib.util
    from pathlib import Path
    source = Path(__file__).resolve().parents[2]/'tools/diagnose_current_omega.py'
    spec = importlib.util.spec_from_file_location('current_omega_probe',source)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    case = tmp_path/'cold-native-residuals'
    case.mkdir()
    evidence = case/'run.log'
    evidence.write_text('previous evidence')
    with pytest.raises(FileExistsError):
        probe.run(tmp_path/'missing-origin',tmp_path)
    assert evidence.read_text() == 'previous evidence'


def test_volume_only_refinement_preserves_every_original_point_and_boundary_face():
    refine = getattr(su2_diagnostics,'refine_interior_tetra_stars',None)
    assert callable(refine), 'Fixed-frontier local volume refinement is missing'
    points = np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[.2,.2,.2]])
    cells = np.array([[0,1,2,4],[0,1,4,3],[0,4,2,3],[4,1,2,3]])
    boundary = np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    new_points,new_cells,evidence = refine(points,cells,boundary,[4])
    assert np.array_equal(new_points[:5],points)
    assert len(new_points)==9 and len(new_cells)==16
    tetra = new_points[new_cells]
    volumes = np.linalg.det(tetra[:,1:]-tetra[:,:1])/6.
    assert np.all(volumes>0)
    assert volumes.sum()==pytest.approx(1./6.)
    from app.services.su2_step import verify_volume_frontier
    assert verify_volume_frontier(new_cells,boundary)['valid']
    assert evidence['subdivided_tetrahedra']==4
    with pytest.raises(ValueError,match='interior'):
        refine(points,cells,boundary,[0])


def test_rejection_readout_guards_native_residual_correspondence_and_marks_floor_as_association():
    readout = getattr(su2_diagnostics,'omega_rejection_readout',None)
    assert callable(readout), 'Native omega rejection readout is missing'
    local = {'omega':{'exported_node_rms':.01,'max_abs_residual':1.,'dominant_nodes':[
        {'squared_residual_share':.9,'k':1e-10,'omega':100.},
        {'squared_residual_share':.05,'k':.1,'omega':1e-4}]}}
    result = readout(local,native_rms=.01,native_max=1.)
    assert result['rejection_equation']=='omega'
    assert result['criterion']==1e-6
    assert result['sst_floor_squared_residual_share_at_least']==pytest.approx(.95)
    assert result['numerical_correction_proven'] is False
    assert result['floor_association_is_not_causal_proof'] is True
    with pytest.raises(ValueError,match='native'):
        readout(local,native_rms=.001,native_max=1.)


def test_stencil_readout_detects_fluid_node_connected_only_to_dirichlet_walls():
    inspect = getattr(su2_diagnostics,'fluid_stencil_report',None)
    assert callable(inspect), 'Fluid stencil connectivity evidence is missing'
    points = np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[.2,.2,.2]])
    cells = np.array([[0,1,2,4],[0,1,4,3],[0,4,2,3],[4,1,2,3]])
    wall = np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    before=inspect(cells,wall,[4])
    assert before['4']['fluid_component_nodes']==1
    assert before['4']['fluid_edge_neighbors']==0
    assert before['4']['wall_edge_neighbors']==4
    _,refined,_=su2_diagnostics.refine_interior_tetra_stars(points,cells,wall,[4])
    after=inspect(refined,wall,[4])
    assert after['4']['fluid_component_nodes']==5
    assert after['4']['fluid_edge_neighbors']==4


def test_rejection_readout_exposes_isolated_stencil_share_without_declaring_a_fix():
    local={'omega':{'exported_node_rms':.01,'max_abs_residual':1.,'dominant_nodes':[
        {'point_id':4,'squared_residual_share':.9,'k':1e-10,'omega':100.}]},
        'fluid_stencils':{'4':{'fluid_component_nodes':1,'fluid_edge_neighbors':0}}}
    result=su2_diagnostics.omega_rejection_readout(local,native_rms=.01,native_max=1.)
    assert result.get('isolated_fluid_stencil_point_ids')==[4]
    assert result.get('isolated_fluid_stencil_squared_residual_share_at_least')==pytest.approx(.9)
    assert result['numerical_correction_proven'] is False


def test_shared_interior_face_refinement_connects_fluid_components_and_retains_external_faces():
    connect = getattr(su2_diagnostics,'connect_interior_fluid_stencils',None)
    assert callable(connect), 'Conformal interior face corridor refinement is missing'
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[0,0,-1],[.2,.2,.2],[.2,.2,-.2]])
    cells=[]
    for tetra,center in (([0,1,2,3],5),([0,2,1,4],6)):
        for vertex in range(4):
            child=tetra.copy(); child[vertex]=center; cells.append(child)
    boundary=np.array([[0,1,3],[0,2,3],[1,2,3],[0,1,4],[0,2,4],[1,2,4]])
    refined_points,refined_cells,proof=connect(points,np.asarray(cells),boundary,boundary,[5])
    assert np.array_equal(refined_points[:len(points)],points)
    assert proof['split_interior_faces']==[[0,1,2]]
    assert proof['shared_face_nodes']==1
    from app.services.su2_step import verify_volume_frontier
    assert verify_volume_frontier(refined_cells,boundary)['valid']
    tetra=refined_points[refined_cells]
    volume=np.linalg.det(tetra[:,1:]-tetra[:,:1])/6.
    assert np.all(volume>0)
    assert volume.sum()==pytest.approx(1./3.)
    after=su2_diagnostics.fluid_stencil_report(refined_cells,boundary,[5,6])
    assert after['5']['fluid_component_nodes']==after['6']['fluid_component_nodes']==5
    assert proof['connected_to_original_main_fluid_component'] is True
