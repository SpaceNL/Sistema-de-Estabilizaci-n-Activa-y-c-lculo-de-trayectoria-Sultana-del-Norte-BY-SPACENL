"""A conforming layer pilot is not the old compression of existing tetrahedra."""
import importlib
import numpy as np
import pytest


def test_planar_shared_edge_layer_has_positive_tets_and_closed_complete_frontier():
    mod = importlib.import_module('app.services.su2_wall_pilot')
    points = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.]])
    triangles = np.array([[0, 1, 2], [0, 2, 3]])
    normals = np.tile((0., 0., 1.), (4, 1))
    grid, report = mod.layered_patch(points, triangles, normals, first_height_m=.01, layers=3)
    assert report['valid'] is True
    assert grid.n_cells == 18 and grid.n_points == 16
    assert np.array_equal(grid.points[:4], points)
    assert report['frontier']['intersection_scan_complete'] is True
    assert report['min_sicn'] >= 1e-6


def test_collapsing_normals_reject_pilot_without_exporting_a_solver_mesh():
    mod = importlib.import_module('app.services.su2_wall_pilot')
    points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    # Opposite offset directions twist the layer.
    normals = np.array([[0., 0., 1.], [0., 0., -1.], [0., 0., 1.]])
    _, report = mod.layered_patch(points, np.array([[0, 1, 2]]), normals, first_height_m=.01, layers=2)
    assert report['valid'] is False


def test_first_spacing_estimate_is_in_si_and_not_a_yplus_measurement():
    mod = importlib.import_module('app.services.su2_wall_pilot')
    report = mod.estimate_first_spacing(speed_mps=20., length_m=.9, density=1.2, viscosity=1.8e-5)
    assert report['reynolds_length'] == pytest.approx(1200000.)
    assert 1e-5 < report['first_height_m'] < 1e-4
    assert report['measured_yplus'] is None
