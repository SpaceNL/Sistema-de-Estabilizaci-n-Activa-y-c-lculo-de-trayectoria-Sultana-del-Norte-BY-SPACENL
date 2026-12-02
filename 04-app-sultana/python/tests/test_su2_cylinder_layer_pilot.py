"""Analytic swept body control, never approval of a complete rocket mesh."""
import importlib
import importlib.util
import math

import numpy as np
import pytest


def pilot(**changes):
    name='app.services.su2_cylinder_layer_pilot'
    assert importlib.util.find_spec(name), 'Missing conforming swept-cylinder wall control'
    options=dict(radius_m=.0252,length_m=.02,outer_radius_m=.04,first_height_m=.0001,
                 normal_layers=3,growth=1.2,angular_segments=24,axial_segments=2,outer_rings=2)
    options.update(changes)
    return importlib.import_module(name).cylinder_layer_pilot(**options)


def test_swept_cylinder_layers_and_outer_volume_have_exact_matching_interface():
    grid,report=pilot()
    assert report['valid'] is True
    assert report['outer_interface_conforming'] is True
    assert report['interface_triangles']==96
    assert report['frontier']['intersection_scan_complete'] is True
    assert report['min_sicn']>=1e-6
    assert grid.n_cells==1440
    assert report['full_rocket_volume_ready'] is False
    assert report['physical_validation'] is False
    radius=np.hypot(grid.points[:,0],grid.points[:,1])
    levels=np.unique(np.round(radius,12))
    assert levels[:4]==pytest.approx([.0252,.0253,.02542,.025564])
    assert levels[-1]==pytest.approx(.04)
    # Independent polygonal-annulus volume, not the exact circular CAD volume.
    expected=12*math.sin(math.pi/12)*(.04**2-.0252**2)*.02
    assert report['tetrahedral_volume_m3']==pytest.approx(expected,rel=1e-12)
    assert report['faceted_cylinder_sagitta_m']>0


def test_halving_first_height_preserves_base_contour_and_angular_axial_sampling():
    _,control=pilot()
    _,trial=pilot(first_height_m=.00005)
    assert trial['first_radial_node_spacing_m']==pytest.approx(.00005)
    assert control['first_radial_node_spacing_m']==pytest.approx(.0001)
    assert control['base_contour_sha256']==trial['base_contour_sha256']
    assert control['faceted_cylinder_sagitta_m']==trial['faceted_cylinder_sagitta_m']


@pytest.mark.parametrize('changes',[
    {'first_height_m':0.}, {'radius_m':float('nan')}, {'normal_layers':True},
    {'outer_radius_m':.0254}, {'angular_segments':2}, {'axial_segments':0},
])
def test_invalid_or_insufficient_outer_domain_rejects_before_meshing(changes):
    with pytest.raises(ValueError):
        pilot(**changes)
