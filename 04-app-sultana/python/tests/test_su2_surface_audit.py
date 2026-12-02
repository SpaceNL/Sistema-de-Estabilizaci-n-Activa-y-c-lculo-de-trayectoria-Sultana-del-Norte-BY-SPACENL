"""A retained CFD frontier must distinguish defects from legal shared edges."""
import importlib
import importlib.util

import numpy as np
import pytest


# Retained frontier: CAD faces 680/681, triangles 5227/5233. The only
# intersection is node 3829; the former normalized-plane calculation moves
# that contact 4.6e-12 m away and incorrectly reports a proper crossing.
ROCKET_VERTEX_CONTACT = np.array([
    [0.05207042900388062, 0.0005286677543094979, 0.2351800367891551],
    [0.03978603625486392, 0.0005730453025285145, 0.2499874729969922],
    [0.05204515670629689, 0.0004765563519410383, 0.2353110159764697],
    [0.027537547014238002, 0.000676120589379, 0.26460593438838],
    [0.027519800831939327, 0.0006466662426652882, 0.26470042809095123],
])


def audit(points, triangles, faces=None):
    name = "app.services.su2_surface_audit"
    assert importlib.util.find_spec(name) is not None, "Missing pre-volume surface diagnostic"
    return importlib.import_module(name).audit_surface(
        np.asarray(points, dtype=float), np.asarray(triangles, dtype=np.int64),
        face_ids=faces,
    )


def test_closed_tetrahedron_frontier_has_no_false_shared_edge_intersections():
    result = audit([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
                   [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
    assert result["valid"]
    assert result["open_edges"] == 0
    assert result["nonmanifold_edges"] == 0
    assert result["intersection_pairs"] == []
    assert result["intersection_scan_complete"]


def test_missing_triangle_reports_three_open_edges():
    result = audit([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
                   [[0, 2, 1], [0, 1, 3], [1, 2, 3]])
    assert not result["valid"]
    assert result["open_edges"] == 3


def test_degenerate_triangle_reports_its_cad_face_without_crashing():
    result = audit([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]], [1613])
    assert not result["valid"]
    assert result["degenerate_triangles"] == 1
    assert result["degenerate_face_ids"] == [1613]


def test_crossing_triangles_identify_both_cad_faces():
    result = audit([[-1, -1, 0], [1, -1, 0], [0, 1, 0],
                    [0, 0, -1], [0, 0, 1], [.5, 0, 0]],
                   [[0, 1, 2], [3, 4, 5]], [77, 88])
    assert not result["valid"]
    assert result["intersection_pairs"] == [[0, 1]]
    assert result["intersection_face_pairs"] == [[77, 88]]


def test_coplanar_overlap_is_not_hidden_by_a_shared_edge():
    result = audit([[0, 0, 0], [1, 0, 0], [0, 1, 0], [.2, .5, 0]],
                   [[0, 1, 2], [0, 1, 3]])
    assert result["intersection_pairs"] == [[0, 1]]


def test_coplanar_adjacent_triangles_may_share_an_edge():
    result = audit([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, -1, 0]],
                   [[0, 1, 2], [0, 1, 3]])
    assert result["intersection_pairs"] == []


def test_coincident_triangles_with_separate_nodes_are_reported():
    result = audit([[0, 0, 0], [1, 0, 0], [0, 1, 0],
                    [0, 0, 0], [1, 0, 0], [0, 1, 0]],
                   [[0, 1, 2], [3, 4, 5]])
    assert result["intersection_pairs"] == [[0, 1]]


def test_small_rocket_inside_large_farfield_keeps_candidate_search_local():
    import pyvista as pv
    tiny = pv.Sphere(radius=1e-5, theta_resolution=12, phi_resolution=12)
    outer = pv.Box(bounds=(-3, 3, -3, 3, -3, 3)).triangulate()
    surface = tiny.merge(outer, merge_points=False)
    result = audit(surface.points, surface.faces.reshape(-1, 4)[:, 1:])
    assert "broad_phase_candidate_count" in result, "Missing bounded diagnostic search metric"
    assert result["broad_phase_candidate_count"] < 50*surface.n_cells
    assert result["valid"] and result["intersection_scan_complete"]


def test_reused_locator_list_cannot_duplicate_an_intersection_pair():
    result = audit([[-2, -2, 0], [2, -2, 0], [-2, 2, 0],
                    [.2, .2, 0], [.8, .2, 0], [.2, .8, 0],
                    [.4, .4, -1], [.4, .4, 1], [.7, .4, 0]],
                   [[0, 1, 2], [3, 4, 5], [6, 7, 8]])
    assert result["intersection_pairs"] == [[1, 2]]


@pytest.mark.parametrize("scale,shift", [(1., 0.), (1e-3, 0.), (1e3, 0.), (1., 100.)])
def test_real_rocket_shared_vertex_is_not_a_crossing(scale, shift):
    result = audit(ROCKET_VERTEX_CONTACT*scale+shift, [[0, 1, 2], [3, 4, 1]], [680, 681])
    assert result["intersection_pairs"] == []
    assert result["intersection_scan_complete"]


@pytest.mark.parametrize("scale", [1e-6, 1., 1e3])
def test_true_crossing_is_not_hidden_by_one_shared_vertex(scale):
    points = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0],
                       [1, .5, -1], [1, .5, 1]])*scale
    assert audit(points, [[0, 1, 2], [0, 3, 4]])["intersection_pairs"] == [[0, 1]]


def test_nearly_coplanar_true_crossing_is_not_treated_as_parallel():
    points = [[-1, -1, 0], [1, -1, 0], [0, 1, 0],
              [-.5, -.5, -1e-13], [.5, -.5, 1e-13], [0, .5, 0]]
    assert audit(points, [[0, 1, 2], [3, 4, 5]])["intersection_pairs"] == [[0, 1]]


def test_nonshared_segment_in_triangle_plane_still_crosses():
    points = [[0, 0, 0], [2, 0, 0], [0, 2, 0],
              [.2, .2, 0], [.8, .2, 0], [.5, .2, 1]]
    assert audit(points, [[0, 1, 2], [3, 4, 5]])["intersection_pairs"] == [[0, 1]]


def test_coplanar_contact_with_duplicate_node_ids_is_nonconforming():
    points = [[0, 0, 0], [1, 0, 0], [0, 1, 0],
              [0, 0, 0], [1, 0, 0], [1, -1, 0]]
    assert audit(points, [[0, 1, 2], [3, 4, 5]])["intersection_pairs"] == [[0, 1]]


def test_capped_crossing_scan_cannot_be_accepted():
    from app.services.su2_surface_audit import audit_surface
    points = np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0],
                       [0, 0, -1], [0, 0, 1], [.5, 0, 0]])
    result = audit_surface(points, np.array([[0, 1, 2], [3, 4, 5]]), intersection_limit=1)
    assert not result["valid"] and not result["intersection_scan_complete"]


def test_partial_underflow_cannot_certify_the_wrong_orientation():
    from app.services.su2_surface_audit import _orient_sign, _UncertainOrientation
    # Exact determinant is positive (~9e-201), but one double product loses
    # 1e-400 before multiplication by 1e200. A certified negative is wrong.
    try:
        sign = _orient_sign(np.array([1e-200, 1., 0.]),
                            np.array([0., 1e-200, -1e-201]),
                            np.array([1., 0., 1e200]), np.zeros(3))
    except _UncertainOrientation:
        return  # Correctly defer an uncertifiable sign to the exact branch.
    assert sign == 1
