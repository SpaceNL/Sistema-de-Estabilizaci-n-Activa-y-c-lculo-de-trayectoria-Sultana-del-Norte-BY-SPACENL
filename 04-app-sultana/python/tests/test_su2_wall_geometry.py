"""Distances must use the exterior trimmed CAD wall, not any nearby face."""
from hashlib import sha256
import importlib
from pathlib import Path

import numpy as np
import pytest


def api(name):
    spec = importlib.util.find_spec('app.services.su2_wall_geometry')
    assert spec is not None, 'Missing exterior-wall geometry comparison'
    return getattr(importlib.import_module(spec.name), name)


def sphere_case(tmp_path, *, hollow=False):
    import gmsh
    step = tmp_path / 'pared con acento ó.step'
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal', 0)
        gmsh.option.setString('Geometry.OCCTargetUnit', 'MM')
        gmsh.model.add('analytic-wall')
        # Gmsh STEP writer uses OCC millimetres. The reader must explicitly
        # convert this 1000 mm sphere to SI, independently of the test queries.
        outer = gmsh.model.occ.addSphere(0., 0., 0., 1000.)
        if hollow:
            inner = gmsh.model.occ.addSphere(0., 0., 0., 500.)
            gmsh.model.occ.cut([(3, outer)], [(3, inner)])
        gmsh.model.occ.synchronize()
        gmsh.write(str(step))
    finally:
        gmsh.finalize()
    points = np.array([[1., 0, 0], [0, 1., 0], [0, 0, 1.],
                       [-1., 0, 0], [0, -1., 0], [0, 0, -1.]])
    triangles = np.array([[0,1,2], [1,3,2], [3,4,2], [4,0,2],
                          [1,0,5], [3,1,5], [4,3,5], [0,4,5]])
    frontier = tmp_path / 'surface_frontier.npz'
    np.savez(frontier, points_m=points, triangles=triangles,
             face_ids=np.ones(8, dtype=int), marker_ids=np.zeros(8, dtype=int),
             marker_names=np.array(['rocket']))
    return step, frontier


def test_real_trimmed_cad_and_faceted_wall_distances_are_distinguished(tmp_path):
    compare = api('compare_wall_geometry')
    step, frontier = sphere_case(tmp_path)
    before = sha256(step.read_bytes()).hexdigest()
    report = compare(step, frontier, np.array([[1.,1.,1.]]))
    point = report['queries'][0]
    assert report['comparison_complete'] is True
    assert point['distance_to_nearest_exterior_cad_m'] == pytest.approx(.7320508075688772)
    assert point['distance_to_mesh_wall_m'] == pytest.approx(1.1547005383792515)
    assert point['distance_to_same_cad_face_m'] == pytest.approx(.7320508075688772)
    assert point['inside_external_air'] is True
    assert report['source_sha256'] == before == sha256(step.read_bytes()).hexdigest()
    assert report['global_hausdorff_bound_proven'] is False


def test_closed_cavity_face_is_not_used_as_exterior_wall(tmp_path):
    compare = api('compare_wall_geometry')
    step, frontier = sphere_case(tmp_path, hollow=True)
    report = compare(step, frontier, np.array([[0.,0.,0.], [1.2,0.,0.]]))
    cavity, air = report['queries']
    # The cavity wall is .5 m from the centre, but it is not exposed to
    # external air. Report 1 m to the exterior wall, and flag the query domain.
    assert cavity['distance_to_nearest_exterior_cad_m'] == pytest.approx(1.)
    assert cavity['inside_external_air'] is False
    assert air['distance_to_nearest_exterior_cad_m'] == pytest.approx(.2)
    assert air['inside_external_air'] is True
    assert report['isolated_air_volumes_excluded'] == 1


def test_unknown_frontier_face_cannot_claim_complete_same_wall_comparison(tmp_path):
    compare = api('compare_wall_geometry')
    step, frontier = sphere_case(tmp_path)
    with np.load(frontier) as f:
        values = {key:f[key].copy() for key in f.files}
    values['face_ids'][:] = 999
    np.savez(frontier, **values)
    report = compare(step, frontier, np.array([[1.,1.,1.]]))
    assert report['comparison_complete'] is False
    assert report['queries'][0]['distance_to_same_cad_face_m'] is None
    assert report['unmapped_frontier_face_ids'] == [999]


def test_body_queries_are_explicitly_transformed_to_original_cad_si():
    convert = api('body_to_cad_points')
    result = convert(np.array([[2.,3.,4.]]), z_mid_m=.5)
    np.testing.assert_array_equal(result, np.array([[-4.,3.,2.5]]))
    with pytest.raises(ValueError):
        convert(np.array([[np.nan,0.,0.]]), z_mid_m=.5)


def test_air_node_outside_faceted_body_can_still_lie_inside_exact_cad_solid(tmp_path):
    compare = api('compare_wall_geometry')
    step, frontier = sphere_case(tmp_path)
    point = compare(step, frontier, np.array([[.7,.7,0.]]))['queries'][0]
    # It is beyond the octahedral chord x+y=1, but radius sqrt(.98)<1.
    assert point['distance_to_mesh_wall_m'] == pytest.approx(.282842712474619)
    assert point['distance_to_nearest_exterior_cad_m'] == pytest.approx(.01005050633883342)
    assert point['inside_external_air'] is False
    assert point.get('inside_original_solids') == ['rocket']


def test_nonfinite_or_non_3d_query_is_rejected_before_cad_import(tmp_path):
    compare = api('compare_wall_geometry')
    for invalid in (np.array([[np.nan,0.,0.]]), np.zeros((2,2)), np.empty((0,3))):
        with pytest.raises(ValueError):
            compare(Path('absent.step'), tmp_path/'absent.npz', invalid)
