"""Computed trajectories, mesh nodes and physical units, not decorative geometry."""
import numpy as np
import pyvista as pv
import pytest

from app.services.su2_live import StreamlineAdvection
from app.ui.cfd_viewport import CfdViewport, CFD_VISUAL_MODES


def test_tracers_are_staggered_and_travel_with_exported_speed():
    tracer = StreamlineAdvection([np.array([[0., 0., 0.], [1., 0., 0.]])],
        [np.array([[2., 0., 0.], [2., 0., 0.]])], particles_per_path=4)
    points, speeds = tracer.advance(0.)
    assert points[:, 0] == pytest.approx([0., .25, .5, .75])
    assert speeds == pytest.approx([2., 2., 2., 2.])
    assert tracer.advance(.125)[0][:, 0] == pytest.approx([.25, .5, .75, 0.])


def test_tracer_ignores_duplicate_vertices_without_losing_whole_path():
    tracer = StreamlineAdvection([np.array([[0., 0., 0.], [0., 0., 0.], [1., 0., 0.]])],
        [np.tile([2., 0., 0.], (3, 1))])
    assert tracer.advance(.25)[0] == pytest.approx(np.array([[.5, 0., 0.]]))


def test_clipping_keeps_a_continuous_polyline_and_flow_direction():
    from app.services.cfd_visualization import retain_streamlines
    lines = pv.PolyData(np.array([[2., 0., 0.], [0., 0., 0.], [-2., 0., 0.]]), lines=np.array([3, 0, 1, 2]))
    lines['U'] = np.tile([2., 0., 0.], (3, 1))
    lines['p'] = np.array([20., 0., -20.])
    clipped = retain_streamlines(lines, range(lines.n_cells), (-1., 1., -1., 1., -1., 1.))
    assert clipped.n_cells == 1
    assert clipped.points[:, 0] == pytest.approx([-1., 0., 1.])
    assert clipped['p'] == pytest.approx([-10., 0., 10.])


def test_air_node_cut_selects_original_nodes_not_slice_intersections():
    from app.services.cfd_visualization import air_node_cloud
    grid = pv.ImageData(dimensions=(4, 4, 4), spacing=(.1, .1, .1)).cast_to_unstructured_grid()
    original = grid.points.copy()
    nodes = air_node_cloud(grid, (-1., 1., -1., 1., -1., 1.), axis='y', offset=.1, half_width=.001)
    assert nodes.n_points == 16
    assert np.all(nodes.points[:, 1] == pytest.approx(.1))
    assert np.array_equal(nodes.points, grid.points[nodes['mesh_node_id']])
    assert np.array_equal(grid.points, original)
    assert air_node_cloud(grid, (-1., 1., -1., 1., -1., 1.), axis='y', offset=.155, half_width=.001).n_points == 0


def test_scalar_statistics_distinguish_extrema_from_clipped_colour_scale():
    from app.services.cfd_visualization import scalar_evidence
    info = scalar_evidence(np.array([-10., -1., 0., 1., 20.]), (-1., 1.))
    assert info['minimum'] == -10.
    assert info['maximum'] == 20.
    assert info['saturated_fraction'] == pytest.approx(.4)
    with pytest.raises(ValueError):
        scalar_evidence([1., np.nan], (0., 1.))


def test_wall_stress_visualization_has_pressure_units_not_integrated_newtons():
    assert CFD_VISUAL_MODES['friction'][1] == 'Pa'
    assert 'cortante' in CFD_VISUAL_MODES['friction'][0].lower()


def test_turbulence_intensity_is_unavailable_at_zero_velocity_not_regularized():
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._cfd_available_fields = {}; viewport._cfd_result = None
    field = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.]]))
    field['U'] = np.array([[0., 0., 0.], [2., 0., 0.]])
    field['k'] = np.array([.06, .06])
    viewport._discover_cfd_fields(field)
    intensity = field['turbulence_intensity_pct']
    assert np.isnan(intensity[0])
    assert intensity[1] == pytest.approx(10.)


def test_integrated_streamlines_have_absolute_length_steps():
    class Field:
        point_data = {'U': np.array([[-1., 0., 0.]])}
        def streamlines_from_source(self, source, **kwargs):
            assert kwargs['step_unit'] == 'l'
            assert kwargs['max_step_length'] <= .01
            return pv.PolyData()
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._pv = pv
    viewport._streamline_seed_cloud = lambda *a, **k: pv.PolyData(np.array([[0., 0., 0.]]))
    assert viewport._integrated_pathlines(Field(), 'velocity_mps', max_count=5) is None


def test_near_surface_seeds_stay_in_the_fluid_mesh_and_follow_actual_geometry():
    from app.services.cfd_visualization import surface_seed_cloud
    solid = pv.Sphere(radius=.04, center=(.3, .05, 0.))
    fluid = pv.ImageData(dimensions=(18, 18, 18), spacing=(.02, .02, .02), origin=(.13, -.12, -.17)).cast_to_unstructured_grid()
    fluid['U'] = np.tile([-1., 0., 0.], (fluid.n_points, 1))
    seeds = surface_seed_cloud(fluid, solid, (-1., 0., 0.), maximum=80)
    assert 20 <= seeds.n_points <= 80
    assert np.all(fluid.find_containing_cell(seeds.points) >= 0)
    radius = np.linalg.norm(seeds.points - [.3, .05, 0.], axis=1)
    assert np.min(radius) > .04
    assert np.max(radius) < .05


def test_native_su2_vorticity_and_q_are_not_silently_replaced(tmp_path):
    from app.services.su2_case import normalise_field
    field = pv.ImageData(dimensions=(3, 3, 3)).cast_to_unstructured_grid()
    field['Velocity'] = np.tile([1., 0., 0.], (field.n_points, 1))
    field['Pressure'] = np.full(field.n_points, 12.)
    field['Vorticity'] = np.tile([0., 0., 7.], (field.n_points, 1))
    field['Q_Criterion'] = np.full(field.n_points, 9.)
    field.save(tmp_path/'raw.vtu')
    normalise_field(tmp_path/'raw.vtu', tmp_path/'volume.vtu', dict(solver='INC_RANS',air_density_kg_m3=1.2))
    result = pv.read(tmp_path/'volume.vtu')
    assert result['vorticity'][:, 2] == pytest.approx(np.full(field.n_points, 7.))
    assert result['Q'] == pytest.approx(np.full(field.n_points, 9.))
    assert 'SU2' in str(result.field_data['vorticity_source'])


def test_negative_turbulent_energy_is_rejected_not_hidden_by_viewer(tmp_path):
    from app.services.su2_case import normalise_field
    field = pv.ImageData(dimensions=(2, 2, 2)).cast_to_unstructured_grid()
    field['Velocity'] = np.tile([1., 0., 0.], (field.n_points, 1))
    field['Pressure'] = np.full(field.n_points, 12.)
    field['Turb_Kin_Energy'] = np.full(field.n_points, -.01)
    field.save(tmp_path/'raw.vtu')
    with pytest.raises(ValueError, match='negativ'):
        normalise_field(tmp_path/'raw.vtu', tmp_path/'volume.vtu', dict(solver='INC_RANS',air_density_kg_m3=1.2))


def test_thirteen_display_quantities_match_hand_computed_values_and_units():
    from app.services.cfd_visualization import display_quantity_audit
    from types import SimpleNamespace
    field = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.]]))
    for name, values in dict(U=[[-2., 0., 0.], [-2., 0., 0.]], pressure_pa=[3., 5.],
            k=[.06, .06], Omega=[7., 8.], vorticity=[[0., 0., 2.], [0., 0., 3.]], Q=[-1., 4.],
            wallShearStress=[[3., 4., 0.], [0., 0., 0.]]).items(): field[name] = np.array(values)
    frame = SimpleNamespace(force_n=(-4., 2., 3.), moment_nm=(0., .3, .4), inlet_velocity_body_mps=(-2., 0., 0.))
    report = display_quantity_audit(field, field, frame)
    assert len(report) == 13
    for mode, value, unit in [('velocity', 2., 'm/s'), ('pressure', 5., 'Pa'), ('tke', .06, 'm²/s²'),
            ('omega', 8., '1/s'), ('q_criterion', 4., '1/s²'), ('vorticity', 3., '1/s'),
            ('turbulence', 10., '%'), ('drag', 4., 'N'), ('lift', 3., 'N'), ('side', 2., 'N'),
            ('friction', 5., 'Pa'), ('moment', .5, 'N·m')]:
        assert report[mode]['maximum'] == pytest.approx(value)
        assert report[mode]['unit'] == unit
    frame.force_n = None
    assert display_quantity_audit(field, field, frame)['drag']['available'] is False


def test_display_slice_is_bounded_and_does_not_move_original_nodes():
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._live_slice_axis = 'y'; viewport._live_slice_offset_m = 0.
    viewport._FLOW_VIEW_BOUNDS = (-.2, .2, -.2, .2, -.2, .2)
    field = pv.ImageData(dimensions=(5, 5, 5), spacing=(.5, .5, .5), origin=(-1., -1., -1.))
    field['k'] = np.ones(field.n_points)
    original = field.points.copy()
    target = viewport._bounded_scalar_slice(field)
    assert target.n_points
    assert np.max(np.abs(target.points)) <= .2000001
    assert np.array_equal(field.points, original)


def test_quantity_audit_does_not_invent_axes_for_zero_inlet():
    from app.services.cfd_visualization import display_quantity_audit
    field = pv.PolyData(np.array([[0., 0., 0.]]))
    report = display_quantity_audit(field, field, {'force_n': (1., 2., 3.), 'inlet_velocity_body_mps': (0., 0., 0.)})
    assert not report['drag']['available']


def test_q_uses_signed_diverging_scale_and_omega_log_scale():
    q = CfdViewport._scalar_display_style('q_criterion', (-500., 20.))
    assert q['clim'] == (-500., 500.)
    assert q['cmap'] == 'coolwarm'
    assert CfdViewport._scalar_display_style('omega', (10., 1e6))['log_scale']


def test_native_fields_cannot_bypass_invalid_geometry(tmp_path):
    from app.services.su2_case import normalise_field
    field = pv.ImageData(dimensions=(2, 2, 2)).cast_to_unstructured_grid()
    field['Velocity'] = np.tile([1., 0., 0.], (field.n_points, 1))
    field['Pressure'] = np.ones(field.n_points)
    field['Vorticity'] = np.zeros((field.n_points, 3))
    field['Q_Criterion'] = np.zeros(field.n_points)
    field.points[0, 0] = np.nan
    field.save(tmp_path/'invalid.vtu')
    with pytest.raises(ValueError, match='geometr|coorden'):
        normalise_field(tmp_path/'invalid.vtu', tmp_path/'volume.vtu', dict(solver='INC_RANS',air_density_kg_m3=1.2))
    assert not (tmp_path/'volume.vtu').exists()


def test_nonfinite_path_cannot_create_tracers():
    from app.services.cfd_visualization import retain_streamlines
    path = pv.PolyData(np.array([[0., 0., 0.], [np.nan, 0., 0.], [1., 0., 0.]]), lines=[3, 0, 1, 2])
    with pytest.raises(ValueError, match='finit'):
        retain_streamlines(path, [0], (-2., 2., -2., 2., -2., 2.))


def test_native_fields_cannot_bypass_zero_volume_cell(tmp_path):
    from app.services.su2_case import normalise_field
    field = pv.UnstructuredGrid([4, 0, 1, 2, 3], [pv.CellType.TETRA],
                               np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.]]))
    field['Velocity'] = np.tile([1., 0., 0.], (4, 1)); field['Pressure'] = np.ones(4)
    field['Vorticity'] = np.zeros((4, 3)); field['Q_Criterion'] = np.zeros(4)
    field.save(tmp_path/'zero.vtu')
    with pytest.raises(ValueError, match='degener|volumen'):
        normalise_field(tmp_path/'zero.vtu', tmp_path/'volume.vtu', dict(solver='INC_RANS', air_density_kg_m3=1.2))


def test_streamlines_do_not_require_optional_intensity_to_exist_at_a_wall():
    from app.services.cfd_visualization import retain_streamlines
    path = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]]), lines=[3, 0, 1, 2])
    path['U'] = np.tile([1., 0., 0.], (3, 1))
    path['turbulence_intensity_pct'] = np.array([np.nan, 1., 1.])
    result = retain_streamlines(path, [0], (-3., 3., -1., 1., -1., 1.))
    assert result.n_lines == 1
    assert np.isfinite(result['U']).all()
    assert 'turbulence_intensity_pct' not in result.point_data


def test_lateral_load_and_moment_glyphs_fit_local_vehicle_view():
    viewport = CfdViewport.__new__(CfdViewport)
    viewport._pv = pv; viewport._plotter = pv.Plotter(off_screen=True)
    viewport._force_names = []; viewport._force_actor_names = {}
    frame = dict(force_n=(-.03, .002, .001), moment_nm=(0., .001, 0.),
                 inlet_velocity_body_mps=(-4., 0., 0.), center_of_gravity_body_m=(0., 0., 0.))
    try:
        viewport._add_selected_force_vector(frame, 'lift')
        assert viewport._plotter.actors['su2-selected-lift'].bounds[5] <= .20
        viewport._add_su2_moment(frame)
        bounds = viewport._plotter.actors['cfd-moment'].bounds
        assert max(abs(bounds[4]), abs(bounds[5])) <= .20
    finally:
        viewport._plotter.close()


def test_velocity_colour_scale_covers_whole_exported_field_not_only_selected_paths():
    field = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]]))
    field['U'] = np.array([[0., 0., 0.], [2., 0., 0.], [8., 0., 0.]])
    assert CfdViewport._velocity_colour_range(field) == (0., 8.)
