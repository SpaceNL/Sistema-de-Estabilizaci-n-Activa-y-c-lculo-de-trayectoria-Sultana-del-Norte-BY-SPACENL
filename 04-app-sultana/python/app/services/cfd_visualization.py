"""Read-only geometry/field operations for the CFD viewer (SI coordinates)."""
import numpy as np


def scalar_evidence(values, colour_range):
    values = np.asarray(values, dtype=float).reshape(-1)
    low, high = map(float, colour_range)
    if not len(values) or not np.isfinite(values).all() or not np.isfinite([low, high]).all() or high <= low:
        raise ValueError('Campo o escala no finitos/vacíos')
    return dict(minimum=float(values.min()), maximum=float(values.max()),
                saturated_fraction=float(np.mean((values < low) | (values > high))),
                colour_minimum=low, colour_maximum=high)


def display_quantity_audit(field, surface, frame):
    """Independent dimensional readout; availability never implies acceptance."""
    def value(name): return frame.get(name) if isinstance(frame, dict) else getattr(frame, name, None)
    result = {}
    def record(mode, values, unit, source):
        if values is None:
            result[mode] = dict(available=False, unit=unit, source=source)
            return
        values = np.asarray(values, dtype=float)
        if values.ndim == 2: values = np.linalg.norm(values, axis=1)
        finite = np.isfinite(values)
        result[mode] = dict(available=bool(np.any(finite)), unit=unit, source=source,
                           undefined_nodes=int(np.count_nonzero(~finite)))
        if np.any(finite): result[mode].update(minimum=float(values[finite].min()), maximum=float(values[finite].max()))
    def array(grid, name): return grid[name] if grid is not None and name in grid.point_data else None
    velocity, k = array(field, 'U'), array(field, 'k')
    record('velocity', velocity, 'm/s', 'SU2 U')
    record('pressure', array(surface, 'pressure_pa'), 'Pa', 'SU2 gauge wall pressure')
    record('pressure_streamlines', array(surface, 'pressure_pa'), 'Pa', 'SU2 pressure + U streamlines')
    record('vorticity', array(field, 'vorticity'), '1/s', str(field.field_data.get('vorticity_source', 'exported vorticity')))
    record('tke', k, 'm²/s²', 'SU2 k')
    record('omega', array(field, 'Omega'), '1/s', 'SU2 Omega')
    record('q_criterion', array(field, 'Q'), '1/s²', str(field.field_data.get('q_source', 'exported Q')))
    intensity = None
    if velocity is not None and k is not None:
        if np.any(np.asarray(k) < 0): raise ValueError('k negativo')
        speed = np.linalg.norm(velocity, axis=1)
        intensity = np.full_like(speed, np.nan)
        np.divide(100.*np.sqrt(2.*np.asarray(k)/3.), speed, out=intensity, where=speed > 1e-8)
    record('turbulence', intensity, '%', '100 sqrt(2k/3) / |U|; undefined at rest')
    record('friction', array(surface, 'wallShearStress'), 'Pa', 'wall stress Cf * q_inf, not integrated N')
    force, inlet = value('force_n'), value('inlet_velocity_body_mps')
    inlet = None if inlet is None else np.asarray(inlet, dtype=float).copy()
    if (force is None or inlet is None or not np.isfinite(inlet).all()
            or np.linalg.norm(inlet) <= 1e-12):
        for mode in ('drag', 'lift', 'side'): record(mode, None, 'N', 'integrated SU2 load unavailable')
    else:
        drag = inlet / np.linalg.norm(inlet)
        up = np.array([0., 0., 1.])
        lift = up-up.dot(drag)*drag
        if np.linalg.norm(lift) < 1e-8:
            up = np.array([0., 1., 0.]); lift = up-up.dot(drag)*drag
        lift /= np.linalg.norm(lift)
        side = np.cross(drag, lift)
        for mode, axis in [('drag', drag), ('lift', lift), ('side', side)]:
            record(mode, [np.dot(force, axis)], 'N', 'signed integrated projection relative to inlet')
    moment = value('moment_nm')
    record('moment', None if moment is None else np.asarray(moment)[None, :], 'N·m', 'SU2 integrated moment about configured reference origin')
    return result


def air_node_cloud(field, bounds, *, axis=None, offset=0., half_width=.002):
    """Select ORIGINAL volume nodes, never fabricate points at slice intersections."""
    import pyvista as pv
    points = np.asarray(field.points)
    limits = np.asarray(bounds, dtype=float).reshape(3, 2)
    mask = np.isfinite(points).all(axis=1) & np.all((points >= limits[:, 0]) & (points <= limits[:, 1]), axis=1)
    if axis is not None:
        if axis not in 'xyz' or not np.isfinite([offset, half_width]).all() or half_width <= 0:
            raise ValueError('Corte de nodos inválido')
        mask &= np.abs(points[:, 'xyz'.index(axis)] - offset) <= half_width
    ids = np.flatnonzero(mask)
    cloud = pv.PolyData(points[ids].copy())
    cloud['mesh_node_id'] = ids
    return cloud


def surface_seed_cloud(field, surface, direction, *, maximum=160):
    """Offset samples from the actual wall; retain only seeds inside fluid cells."""
    import pyvista as pv
    if surface is None or not surface.n_points:
        return pv.PolyData()
    wall = surface.extract_surface(algorithm='dataset_surface').triangulate().compute_normals(
        point_normals=True, cell_normals=False, auto_orient_normals=True, consistent_normals=True,
        split_vertices=False, inplace=False)
    points, normals = np.asarray(wall.points), np.asarray(wall['Normals'])
    direction = np.asarray(direction, dtype=float)
    direction /= max(np.linalg.norm(direction), 1e-12)
    # Spatial bins prevent the highly tessellated hinge from monopolizing seeds.
    centre = np.asarray(wall.center)
    axis = points @ direction
    radial = points - centre - np.outer((points-centre) @ direction, direction)
    helper = np.eye(3)[np.argmin(np.abs(direction))]
    u = np.cross(direction, helper); u /= np.linalg.norm(u)
    v = np.cross(direction, u)
    angle = np.arctan2(radial @ v, radial @ u)
    axial_bin = np.minimum(15, ((axis-axis.min())/max(np.ptp(axis), 1e-12)*16).astype(int))
    angular_bin = np.minimum(19, ((angle+np.pi)/(2*np.pi)*20).astype(int))
    _, ids = np.unique(axial_bin*20+angular_bin, return_index=True)
    ids = ids[np.linspace(0, len(ids)-1, min(len(ids), maximum), dtype=int)]
    span = np.sort(np.asarray(wall.bounds).reshape(3, 2)[:, 1]-np.asarray(wall.bounds).reshape(3, 2)[:, 0])[-2]
    spacing = np.clip(span*.01, .0003, .002)
    candidates = points[ids] + normals[ids] * (spacing*(1.+(np.arange(len(ids)) % 3)*.5))[:, None]
    finite = np.isfinite(candidates).all(axis=1)
    candidates = candidates[finite]
    if len(candidates):
        candidates = candidates[np.asarray(field.find_containing_cell(candidates)) >= 0]
    return pv.PolyData(candidates)


def _clip_segment(a, b, limits):
    t0, t1 = 0., 1.
    delta = b-a
    for j in range(3):
        if abs(delta[j]) < 1e-18:
            if not limits[j, 0] <= a[j] <= limits[j, 1]: return None
        else:
            # Sorting the quotients handles negative segment directions.
            first, last = sorted(((limits[j, 0]-a[j])/delta[j], (limits[j, 1]-a[j])/delta[j]))
            t0, t1 = max(t0, first), min(t1, last)
            if t1 <= t0: return None
    return t0, t1


def retain_streamlines(lines, selected, bounds, *, vector_name='U'):
    """Clip existing integrated segments, preserving continuous path connectivity."""
    import pyvista as pv
    limits = np.asarray(bounds, dtype=float).reshape(3, 2)
    arrays = {k: np.asarray(v) for k, v in lines.point_data.items()
              if np.issubdtype(np.asarray(v).dtype, np.number)}
    if (not np.isfinite(lines.points).all() or not np.isfinite(limits).all()
            or (vector_name in arrays and not np.isfinite(arrays[vector_name]).all())):
        raise ValueError('Trayectorias o campos no finitos')
    # Optional derived intensity is undefined at rest; it must not hide U paths.
    arrays = {key: values for key, values in arrays.items() if np.isfinite(values).all()}
    paths = []
    for index in selected:
        ids = lines.get_cell(int(index)).point_ids
        points = np.asarray(lines.points)[ids]
        current, attributes = [], {k: [] for k in arrays}
        def finish():
            if len(current) >= 2:
                p = np.asarray(current)
                a = {k: np.asarray(val) for k, val in attributes.items()}
                if vector_name in a and np.sum(np.diff(p, axis=0) * (a[vector_name][:-1]+a[vector_name][1:])/2) < 0:
                    p = p[::-1]; a = {k: v[::-1] for k, v in a.items()}
                paths.append((p, a))
        for i in range(len(points)-1):
            clipped = _clip_segment(points[i], points[i+1], limits)
            if clipped is None:
                finish(); current = []; attributes = {k: [] for k in arrays}; continue
            for t in clipped:
                p = points[i] + t*(points[i+1]-points[i])
                if current and np.linalg.norm(p-current[-1]) <= 1e-12: continue
                current.append(p)
                for k, values in arrays.items():
                    attributes[k].append(values[ids[i]] + t*(values[ids[i+1]]-values[ids[i]]))
            if clipped[1] < 1:
                finish(); current = []; attributes = {k: [] for k in arrays}
        finish()
    if not paths: return pv.PolyData()
    points = np.concatenate([p for p, _ in paths])
    cells, offset = [], 0
    for p, _ in paths:
        cells.extend([len(p), *range(offset, offset+len(p))]); offset += len(p)
    output = pv.PolyData(points, lines=np.asarray(cells))
    for k in arrays: output[k] = np.concatenate([a[k] for _, a in paths])
    output.field_data['trajectory_count'] = np.array([len(paths)], dtype=np.int32)
    return output
