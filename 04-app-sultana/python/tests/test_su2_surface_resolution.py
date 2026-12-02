"""Regression contracts for bounded CAD sampling, not visual smoothing."""
from dataclasses import replace
import importlib
import inspect
import math

import numpy as np
import pytest

from app.services.cfd_contract import CfdCaseRequest, _validate_request


def request(**values):
    return CfdCaseRequest('resolution', 'steady', 20., 0., 0., 0., (0.,)*4, False, **values)


def test_resolution_profile_is_optional_and_invalid_scales_are_rejected():
    legacy = request()
    assert getattr(legacy, 'surface_resolution', None) == 'legacy'
    refined = replace(legacy, surface_resolution='cad_local_v1', surface_refinement_scale=.8)
    _validate_request(refined)
    for value in (0., -1., float('nan'), True, 2.):
        with pytest.raises(ValueError):
            _validate_request(replace(refined, surface_refinement_scale=value))
    with pytest.raises(ValueError):
        _validate_request(replace(refined, surface_resolution='unknown'))


def test_local_size_limit_is_bounded_and_does_not_modify_farfield():
    resolution = importlib.import_module('app.services.su2_surface_resolution')
    control = resolution.LocalSurfaceSizing(.096, .02, 1., {7}, {8}, 1.)
    assert control(2, 7, 0., 0., 1.01, .02) == pytest.approx(.004)
    assert control(2, 8, 0., 0., .5, .02) == pytest.approx(.01)
    assert control(3, 7, 0., 0., 1.01, .3) == .3
    assert control(2, 9, 0., 0., .5, .02) == .02
    assert control(2, 99, 0., 0., 3., .3) == .3
    assert control(1, 99, 3., 3., 3., .3) == .3
    # Local refinement must not enlarge an already smaller mesh constraint.
    assert control(2, 7, 0., 0., 1.01, .0005) == .0005


def test_mid_facet_samples_detect_sphere_error_with_all_vertices_on_cad():
    resolution = importlib.import_module('app.services.su2_surface_resolution')
    import gmsh
    gmsh.initialize()
    try:
        gmsh.model.add('sphere-metric')
        sphere = gmsh.model.occ.addSphere(0., 0., 0., 1.)
        gmsh.model.occ.synchronize()
        face = gmsh.model.getBoundary([(3, sphere)], oriented=False)[0][1]
        vertices = np.eye(3)
        result = resolution.measure_cad_facets(vertices, np.array([[0, 1, 2]]), np.array([face]))
        # The centroid is distance 1-sqrt(1/3) from the unit sphere.
        assert result['complete'] is True
        assert result['sample_count'] == 4
        assert result['cad_distance_max_m'] == pytest.approx(1.-math.sqrt(1./3.))
        assert result['edge_max_m'] == pytest.approx(math.sqrt(2.))
        assert 0 < result['normal_angle_max_deg'] < 90
    finally:
        gmsh.finalize()


def test_degenerate_facet_cannot_report_complete_geometry_metrics():
    resolution = importlib.import_module('app.services.su2_surface_resolution')
    with pytest.raises(ValueError):
        resolution.measure_cad_facets(np.zeros((3, 3)), np.array([[0, 1, 2]]), np.array([1]))


def test_main_cylinder_is_not_mislabelled_as_rear_fin_by_its_lower_bound():
    resolution = importlib.import_module('app.services.su2_surface_resolution')
    import gmsh
    gmsh.initialize()
    try:
        gmsh.model.add('region-classifier')
        tube = gmsh.model.occ.addCylinder(0., 0., .2, 0., 0., .6, .05)
        cone = gmsh.model.occ.addCone(0., 0., .8, 0., 0., .2, .05, 0.)
        gmsh.model.occ.synchronize()
        faces = [f for _, t in ((3, tube), (3, cone)) for _, f in gmsh.model.getBoundary([(3, t)], oriented=False)]
        sizing, regions = resolution.identify_resolution_regions({'rocket': faces}, {'body_length_m': 1.}, .02)
        wall = next(f for f in faces if gmsh.model.getType(2, f) == 'Cylinder')
        assert sizing.diameter_m == pytest.approx(.1)
        assert wall in regions['body'] and wall not in regions['rear']
    finally:
        gmsh.finalize()


def test_topological_profile_refines_the_nose_join_below_inflated_tube_bound():
    resolution = importlib.import_module('app.services.su2_surface_resolution')
    assert 'topological_boundaries' in inspect.signature(resolution.identify_resolution_regions).parameters, \
        'Missing exact ogive boundary ownership; Z cutoff misses the join curve'
    import gmsh
    gmsh.initialize()
    try:
        gmsh.model.add('nose-join-resolution')
        tube=gmsh.model.occ.addCylinder(0.,0.,.2,0.,0.,.6,.05)
        nose=gmsh.model.occ.addCone(0.,0.,.8,0.,0.,.2,.05,0.)
        gmsh.model.occ.synchronize()
        faces=[f for t in (tube,nose) for _,f in gmsh.model.getBoundary([(3,t)],oriented=False)]
        legacy,_=resolution.identify_resolution_regions({'rocket':faces},{'body_length_m':1.},.02,.8)
        refined,regions=resolution.identify_resolution_regions({'rocket':faces},{'body_length_m':1.},.02,.8,
                                                              topological_boundaries=True)
        side=next(f for f in regions['ogive'] if gmsh.model.getType(2,f)=='Cone')
        curves=[c for _,c in gmsh.model.getBoundary([(2,side)],oriented=False)]
        join=next(c for c in curves if gmsh.model.getType(1,c)=='Circle')
        lo,hi=gmsh.model.getParametrizationBounds(1,join)
        point=gmsh.model.getValue(1,join,((lo+hi)/2).tolist())
        assert point[2] < refined.nose_start_z_m
        assert legacy(1,join,*point,.02)==pytest.approx(.02)
        assert refined(1,join,*point,.02)==pytest.approx(.0033333333333333335)
        # Unknown farfield entities near the axis are not nose boundaries.
        assert refined(1,999999,0.,0.,3.,.3)==.3
    finally:
        gmsh.finalize()


def test_new_topological_resolution_is_opt_in_without_reinterpreting_old_profiles():
    refined=replace(request(),surface_resolution='cad_local_v2',surface_refinement_scale=.8)
    _validate_request(refined)
    assert request().surface_resolution=='legacy'
    _validate_request(replace(request(),surface_resolution='cad_local_v1'))


def test_topological_profile_includes_periodic_seams_cancelled_by_combined_boundary():
    from collections import Counter
    import gmsh
    resolution=importlib.import_module('app.services.su2_surface_resolution')
    gmsh.initialize()
    try:
        gmsh.model.add('periodic-nose-seam')
        tube=gmsh.model.occ.addCylinder(0.,0.,.2,0.,0.,.6,.05)
        nose=gmsh.model.occ.addCone(0.,0.,.8,0.,0.,.2,.05,0.)
        gmsh.model.occ.synchronize()
        faces=[f for t in (tube,nose) for _,f in gmsh.model.getBoundary([(3,t)],oriented=False)]
        sizing,regions=resolution.identify_resolution_regions({'rocket':faces},{'body_length_m':1.},.02,.8,
                                                             topological_boundaries=True)
        side=next(f for f in regions['ogive'] if gmsh.model.getType(2,f)=='Cone')
        _,loops=gmsh.model.occ.getCurveLoops(side)
        counts=Counter(abs(int(c)) for loop in loops for c in loop)
        seam=next(c for c,count in counts.items() if count==2 and gmsh.model.occ.getMass(1,c)>1e-6)
        lo,hi=gmsh.model.getParametrizationBounds(1,seam)
        point=gmsh.model.getValue(1,seam,((lo+hi)/2).tolist())
        assert sizing(1,seam,*point,.02)==pytest.approx(.0033333333333333335)
    finally:
        gmsh.finalize()


def test_cylinder_chord_control_refines_surface_and_periodic_boundary_without_changing_default():
    import gmsh
    resolution=importlib.import_module('app.services.su2_surface_resolution')
    method=getattr(resolution,'cylinder_resolution_limits',None)
    assert callable(method), 'Missing separate diagnostic cylinder chord-size control'
    gmsh.initialize()
    try:
        gmsh.model.add('cylinder-chord-control')
        tube=gmsh.model.occ.addCylinder(0.,0.,0.,0.,0.,1.,.0252)
        gmsh.model.occ.synchronize()
        faces=[f for _,f in gmsh.model.getBoundary([(3,tube)],oriented=False)]
        side=next(f for f in faces if gmsh.model.getType(2,f)=='Cylinder')
        original=method(faces)
        assert set(original)=={(2,side)}
        assert original[(2,side)]==pytest.approx(.006597344572538566)
        refined=method(faces,chord_error_target_m=1e-5)
        # R=25.2mm, sagitta=10um: chord length 1.4197182819mm.
        assert refined[(2,side)]==pytest.approx(.001419718281913705,rel=1e-10)
        _,loops=gmsh.model.occ.getCurveLoops(side)
        curves={abs(int(c)) for loop in loops for c in loop}
        for curve in curves:
            assert refined[(1,curve)]==pytest.approx(.001419718281913705,rel=1e-10)
        assert (2,999999) not in refined
        assert any(dim==0 for dim,_ in refined)
        assert method(faces,chord_error_target_m=.01)[(2,side)]==original[(2,side)]
    finally:
        gmsh.finalize()


@pytest.mark.parametrize('target',[0.,-1.,float('nan'),float('inf'),True])
def test_cylinder_chord_control_rejects_invalid_targets_before_using_gmsh(target):
    resolution=importlib.import_module('app.services.su2_surface_resolution')
    method=getattr(resolution,'cylinder_resolution_limits',None)
    assert callable(method), 'Missing separate diagnostic cylinder chord-size control'
    with pytest.raises(ValueError):
        method([],chord_error_target_m=target)
