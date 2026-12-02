"""Regression contracts for deterministic meshes and traceable defects."""
from dataclasses import replace
import json
import numpy as np
import pytest
from app.services import su2_step, su2_surface_audit


def test_mesh_fingerprint_ignores_numbering_but_detects_geometry_and_marker_changes():
    points = np.array([[0,0,0], [1,0,0], [0,1,0], [0,0,1]], dtype=float)
    cells = np.array([[0,1,2,3]])
    triangles = np.array([[0,1,2], [0,1,3]])
    markers = np.array([0,1])
    fingerprint = getattr(su2_step, 'mesh_fingerprint', None)
    assert callable(fingerprint), 'Mesh fingerprint not implemented'
    reference = fingerprint(points, cells, triangles, markers)
    perm = np.array([3,2,0,1]); inverse = np.argsort(perm)
    assert fingerprint(points[perm], inverse[cells[:,::-1]], inverse[triangles[::-1,::-1]], markers[::-1]) == reference
    moved = points.copy(); moved[0,0] = .001
    assert fingerprint(moved, cells, triangles, markers) != reference
    assert fingerprint(points, cells, triangles, markers[::-1]) != reference


def test_open_edge_evidence_preserves_exact_nodes_faces_and_coordinates():
    # Open triangular shell. No node welding or triangle edits are legal.
    points = np.array([[0,0,0], [1,0,0], [0,1,0]], dtype=float)
    report = su2_surface_audit.audit_surface(points, [[0,1,2]], [669])
    assert report['open_edges'] == 3
    assert report.get('open_edge_nodes') == [[0,1], [0,2], [1,2]]
    assert report.get('open_edge_face_ids') == [[669], [669], [669]]
    assert report.get('open_edge_coordinates_m') == [[[0.,0.,0.], [1.,0.,0.]],
                                                    [[0.,0.,0.], [0.,1.,0.]],
                                                    [[1.,0.,0.], [0.,1.,0.]]]


def test_mesh_policy_uses_one_thread_even_when_solver_requests_multiple():
    configure = getattr(su2_step, 'configure_reproducible_mesher', None)
    assert callable(configure), 'Reproducible mesh policy not implemented'
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.NumThreads', 4)
        versions = configure()
        assert gmsh.option.getNumber('General.NumThreads') == 1
        assert gmsh.option.getNumber('Mesh.RandomSeed') == 1
        assert versions['threads'] == 1 and versions['random_seed'] == 1
        assert versions['gmsh_version'] == gmsh.__version__
    finally: gmsh.finalize()


def test_defect_to_delaunay_policy_rejects_unknown_faces_and_does_not_touch_valid_frontier():
    policy = getattr(su2_step, 'surface_remesh_faces', None)
    assert callable(policy), 'Targeted remeshing policy not implemented'
    assert policy({'valid':True,'open_edge_face_ids':[]}, {669,671}) == ()
    assert policy({'valid':False,'open_edges':15,'intersection_pairs':[],
                   'intersection_scan_complete':True,
                   'degenerate_triangles':0,'nonmanifold_edges':0,
                   'open_edge_face_ids':[[669],[671],[669]]}, {669,671}) == (669,671)
    with pytest.raises(ValueError):
        policy({'valid':False,'open_edges':1,'open_edge_face_ids':[[999]],
                'intersection_scan_complete':True,
                'intersection_pairs':[],'degenerate_triangles':0,'nonmanifold_edges':0}, {669,671})
    assert policy({'valid':False,'open_edges':1,'open_edge_face_ids':[[669]],
                   'intersection_pairs':[[1,2]],'degenerate_triangles':0,'nonmanifold_edges':0}, {669}) == ()
    assert policy({'valid':False,'open_edges':1,'open_edge_face_ids':[[669]]}, {669}) == ()


def test_local_residual_report_locates_floor_and_reports_missing_fields_without_zero(tmp_path):
    import pyvista as pv
    from app.services import su2_diagnostics
    grid=pv.UnstructuredGrid([4,0,1,2,3], [pv.CellType.TETRA],
                             np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]]))
    grid['Residual_Omega'] = [-1.,0.,0.,0.]
    grid['Omega'] = [1e-4,1.,2.,3.]
    grid['Turb_Kin_Energy'] = [.17,.01,.02,.03]
    grid.save(tmp_path/'flow.vtu'); grid.extract_surface().save(tmp_path/'surface.vtp')
    report=su2_diagnostics.local_residual_report(tmp_path/'flow.vtu',tmp_path/'surface.vtp')
    assert report['omega']['dominant_nodes'][0]['point_id'] == 0
    assert report['omega']['dominant_nodes'][0]['squared_residual_share'] == 1.
    assert report['omega']['dominant_nodes'][0]['wall_distance_m'] == 0.
    assert report['omega']['dominant_nodes'][0]['omega'] == pytest.approx(1e-4)
    assert report['k_residual'] is None


def test_local_residual_quality_uses_incident_mesh_tetrahedra_and_exact_sicn(tmp_path):
    import pyvista as pv
    from app.services import su2_diagnostics
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
    grid=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],points)
    grid['Residual_Omega']=[-1.,0,0,0]
    grid.save(tmp_path/'flow.vtu'); grid.save(tmp_path/'mesh.vtu')
    report=su2_diagnostics.local_residual_report(tmp_path/'flow.vtu',None,mesh_path=tmp_path/'mesh.vtu')
    node=report['omega']['dominant_nodes'][0]
    assert node['incident_tetrahedra'] == 1
    assert 0 < node['incident_min_sicn'] <= 1
    assert node['mesh_point_distance_m'] == 0.
    assert report['mesh_quality_metric'] == 'Gmsh minSICN'


def test_diagnostics_never_reports_nonfinite_field_as_valid(tmp_path):
    import pyvista as pv
    from app.services import su2_diagnostics
    grid=pv.UnstructuredGrid([4,0,1,2,3],[pv.CellType.TETRA],np.eye(4,3))
    grid['Residual_Omega']=[np.nan,0,0,0]; grid.save(tmp_path/'flow.vtu')
    with pytest.raises(ValueError,match='no finito'):
        su2_diagnostics.local_residual_report(tmp_path/'flow.vtu',None)


def test_frontier_retains_original_gmsh_element_node_and_marker_evidence(tmp_path):
    import gmsh
    gmsh.initialize()
    try:
        gmsh.model.add('source evidence'); gmsh.model.addDiscreteEntity(2,669)
        gmsh.model.mesh.addNodes(2,669,[101,102,103],[0,0,.27101,1,0,.27101,0,1,.27101])
        gmsh.model.mesh.addElementsByType(669,2,[501],[101,102,103])
        report=su2_surface_audit.save_gmsh_frontier(tmp_path,{'rocket':[669]})
        assert report['open_edge_gmsh_node_tags'] == [[101,102],[101,103],[102,103]]
        assert report['open_edge_gmsh_element_tags'] == [[501],[501],[501]]
        assert report['open_edge_markers'] == [['rocket'],['rocket'],['rocket']]
        raw=json.loads((tmp_path/'surface_frontier_extraction.json').read_text())
        assert raw['complete'] and raw['raw_triangles'] == raw['extracted_triangles'] == 1
    finally: gmsh.finalize()


def test_cad_curve_incidence_accepts_closed_box_and_sphere_but_rejects_missing_face():
    import gmsh
    check=getattr(su2_step,'cad_topology_evidence',None)
    assert callable(check)
    gmsh.initialize()
    try:
        gmsh.model.add('CAD incidence')
        box=gmsh.model.occ.addBox(0,0,0,1,1,1)
        sphere=gmsh.model.occ.addSphere(3,0,0,1)
        gmsh.model.occ.synchronize()
        for volume in (box,sphere):
            faces=[f for _,f in gmsh.model.getBoundary([(3,volume)],oriented=False)]
            assert check(faces)['closed_curve_incidence']
        assert not check(faces[:0])['closed_curve_incidence']
        box_faces=[f for _,f in gmsh.model.getBoundary([(3,box)],oriented=False)]
        assert not check(box_faces[:-1])['closed_curve_incidence']
    finally: gmsh.finalize()


def test_local_refinement_maps_body_coordinates_without_moving_cad():
    import gmsh
    refine=getattr(su2_step,'add_local_refinement_fields',None)
    assert callable(refine)
    gmsh.initialize()
    try:
        base=gmsh.model.mesh.field.add('MathEval')
        gmsh.model.mesh.field.setString(base,'F','0.02')
        regions=[dict(center_body_m=[.1108,0,-.0308],radius_m=.02,size_m=.0025)]
        combined,balls=refine(base,regions,.5691555,.02,.30)
        assert gmsh.model.mesh.field.getNumbers(combined,'FieldsList').tolist() == [base,*balls]
        assert gmsh.model.mesh.field.getNumber(balls[0],'XCenter') == pytest.approx(.0308)
        assert gmsh.model.mesh.field.getNumber(balls[0],'ZCenter') == pytest.approx(.6799555)
        assert gmsh.model.mesh.field.getNumber(balls[0],'VIn') == .0025
        assert refine(base,[],.5691555,.02,.30) == (base,[])
        with pytest.raises(ValueError):
            refine(base,[dict(center_body_m=[np.nan,0,0],radius_m=.02,size_m=.0025)],.5691555,.02,.30)
        with pytest.raises(ValueError):
            refine(base,[dict(center_body_m=[0,0,0],radius_m=.02,size_m=.03)],.5691555,.02,.30)
    finally: gmsh.finalize()


def test_volume_frontier_matches_all_and_only_external_tetra_faces():
    check=getattr(su2_step,'verify_volume_frontier',None)
    assert callable(check)
    tetra=np.array([[1,2,3,4]])
    surface=np.array([[1,2,3],[1,2,4],[1,3,4],[2,3,4]])
    assert check(tetra,surface)['valid']
    assert not check(tetra,surface[:3])['valid']
    assert not check(tetra,np.vstack((surface,surface[0])))['valid']
    assert not check(np.vstack((tetra,tetra)),surface)['valid']


def test_vertex_contact_between_two_closed_shells_is_not_manifold():
    # Adjacent triangles sharing a vertex within one tetrahedron are legal.
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[-1,0,0],[0,-1,0],[0,0,-1]])
    first=np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    second=np.array([[0,4,5],[0,4,6],[0,5,6],[4,5,6]])
    assert su2_surface_audit.audit_surface(points,first)['valid']
    report=su2_surface_audit.audit_surface(points,np.vstack((first,second)))
    assert not report['valid']
    assert report['nonmanifold_vertices'] == 1
    assert report['nonmanifold_vertex_nodes'] == [0]
    assert not su2_step.verify_volume_frontier([[0,1,2,3],[0,4,5,6]],np.vstack((first,second)))['valid']
    assert su2_step.surface_remesh_faces({**report,'open_edges':1,'open_edge_face_ids':[[669]]},{669}) == ()


def test_reused_su2_file_is_independently_audited_and_hash_bound(tmp_path):
    from app.services import su2_diagnostics
    audit=getattr(su2_diagnostics,'audit_exported_mesh',None)
    assert callable(audit)
    source=tmp_path/'mesh.su2'
    source.write_text('NDIME= 3\nNELEM= 1\n10 0 1 2 3 0\nNPOIN= 4\n'
                      '0 0 0 0\n1 0 0 1\n0 1 0 2\n0 0 1 3\nNMARK= 2\n'
                      'MARKER_TAG= rocket\nMARKER_ELEMS= 3\n5 0 1 2\n5 0 1 3\n5 0 2 3\n'
                      'MARKER_TAG= farfield\nMARKER_ELEMS= 1\n5 1 2 3\n')
    report=audit(source,expected_markers=('rocket','farfield'))
    from hashlib import sha256
    assert report['valid'] and report['mesh_sha256'] == sha256(source.read_bytes()).hexdigest()
    assert report['volume_frontier']['external_faces'] == 4
    assert report['surface']['intersection_scan_complete']
    assert report['retained_frontier_match'] is None
    source.write_text(source.read_text().replace('MARKER_ELEMS= 3','MARKER_ELEMS= 2').replace('5 0 2 3\n',''))
    assert not audit(source,expected_markers=('rocket','farfield'))['valid']


def test_reused_mesh_checks_retained_marker_identity_not_only_triangle_counts(tmp_path):
    from app.services import su2_diagnostics
    audit=getattr(su2_diagnostics,'audit_exported_mesh',None)
    assert callable(audit)
    source=tmp_path/'mesh.su2'
    source.write_text('NDIME= 3\nNELEM= 1\n10 0 1 2 3 0\nNPOIN= 4\n'
                      '0 0 0 0\n1 0 0 1\n0 1 0 2\n0 0 1 3\nNMARK= 2\n'
                      'MARKER_TAG= rocket\nMARKER_ELEMS= 3\n5 0 1 2\n5 0 1 3\n5 0 2 3\n'
                      'MARKER_TAG= farfield\nMARKER_ELEMS= 1\n5 1 2 3\n')
    body=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
    native=np.column_stack((-body[:,2],body[:,1],body[:,0]+.5))
    triangles=np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
    retained=tmp_path/'frontier.npz'
    def save(markers):
        np.savez(retained,points_m=native,triangles=triangles,marker_ids=markers,marker_names=['rocket','farfield'])
    save([0,0,0,1])
    assert audit(source,retained_path=retained,z_mid=.5,expected_markers=('rocket','farfield'))['valid']
    save([1,0,0,0])
    report=audit(source,retained_path=retained,z_mid=.5,expected_markers=('rocket','farfield'))
    assert not report['valid'] and report['retained_frontier_match'] is False
