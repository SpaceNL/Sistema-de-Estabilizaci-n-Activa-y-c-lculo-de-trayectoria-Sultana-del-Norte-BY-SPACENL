"""SU2 case configuration, dimensional results and static snapshot execution."""
from __future__ import annotations

import csv
from dataclasses import asdict, fields, replace
from hashlib import sha256
import json
import math
import re
from pathlib import Path
import shutil
import sys
import threading
import time
import zipfile

from app.services.cfd_contract import (CfdCaseRequest, CfdResult, CfdFrame, CfdRunFailure,
                             _validate_request, _force_stability_ratio, _vector_magnitude,
                             moist_air_density, recovery_force_from_cds)
from app.services.cfd_geometry import CAD_MODEL_STEP, NACA_MODEL_STL, prepare_snapshot_surface


def inlet(request: CfdCaseRequest) -> tuple[float, float, float]:
    if request.inlet_velocity_schedule:
        return tuple(float(v) for v in request.inlet_velocity_schedule[0][1:4])
    a, b = math.radians(request.alpha_deg), math.radians(request.beta_deg)
    return (request.speed_mps * math.cos(a) * math.cos(b),
            request.speed_mps * math.sin(b), request.speed_mps * math.sin(a) * math.cos(b))


def su2_config(request: CfdCaseRequest, *, wall_markers: tuple[str, ...] = ("rocket",)) -> str:
    velocity = inlet(request)
    speed = _vector_magnitude(velocity)
    density = moist_air_density(request.temperature_k, request.pressure_pa, request.humidity_ratio)
    mach = speed / math.sqrt(1.4 * request.pressure_pa / density)
    compressible = mach >= 0.3
    walls = ", ".join(wall_markers)
    entries = {
        "SOLVER": "RANS" if compressible else "INC_RANS", "KIND_TURB_MODEL": "SST",
        "MATH_PROBLEM": "DIRECT", "SYSTEM_MEASUREMENTS": "SI", "TIME_DOMAIN": "NO",
        "MESH_FILENAME": "mesh.su2", "MESH_FORMAT": "SU2", "ITER": str(request.sst_warmup_iterations or request.solver_iterations),
        "MARKER_HEATFLUX": "(" + ", ".join(f"{m}, 0.0" for m in wall_markers) + ")",
        "MARKER_FAR": "(farfield)", "MARKER_MONITORING": f"({walls})",
        "MARKER_PLOTTING": f"({walls})", "REF_AREA": f"{request.ref_area_m2:.12g}",
        "REF_LENGTH": f"{request.ref_length_m:.12g}",
        **{f"REF_ORIGIN_MOMENT_{axis}": f"{value:.12g}" for axis, value in zip("XYZ", request.center_of_gravity_body_m)},
        "FREESTREAM_TURBULENCEINTENSITY": f"{max(.001, min(1., request.turbulence_intensity_mps / max(speed, .001))):.12g}",
        "FREESTREAM_TURB2LAMVISCRATIO": "10", "VISCOSITY_MODEL": "CONSTANT_VISCOSITY",
        "MU_CONSTANT": f"{1.716e-5 * (request.temperature_k / 273.15)**1.5 * (273.15 + 110.4) / (request.temperature_k + 110.4):.12g}",
        "CFL_NUMBER": "2", "CFL_ADAPT": "NO", "MGLEVEL": "0",
        "CONV_NUM_METHOD_FLOW": "ROE" if compressible else "FDS",
        "MUSCL_FLOW": "YES" if request.flow_order == 2 else "NO", "SLOPE_LIMITER_FLOW": "VENKATAKRISHNAN",
        "LINEAR_SOLVER": "FGMRES", "LINEAR_SOLVER_PREC": "ILU",
        "LINEAR_SOLVER_ITER": "20", "LINEAR_SOLVER_ERROR": "1e-6",
        "CONV_FIELD": "(RMS_DENSITY, RMS_MOMENTUM-X, RMS_MOMENTUM-Y, RMS_MOMENTUM-Z, RMS_ENERGY, RMS_TKE, RMS_DISSIPATION)" if compressible else "(RMS_PRESSURE, RMS_VELOCITY-X, RMS_VELOCITY-Y, RMS_VELOCITY-Z, RMS_TKE, RMS_DISSIPATION)",
        "CONV_RESIDUAL_MINVAL": "-6", "CONV_STARTITER": "20",
        "HISTORY_OUTPUT": "(ITER, RMS_RES, AERO_COEFF)", "TABULAR_FORMAT": "CSV",
        "WRT_FORCES_BREAKDOWN": "YES", "BREAKDOWN_FILENAME": "forces_breakdown.dat",
        "SCREEN_OUTPUT": "(INNER_ITER, RMS_DENSITY, DRAG, LIFT)" if compressible else "(INNER_ITER, RMS_PRESSURE, DRAG, LIFT)",
        "SCREEN_WRT_FREQ_INNER": "10", "HISTORY_WRT_FREQ_INNER": "1",
        "CONV_FILENAME": "history", "VOLUME_FILENAME": "flow", "SURFACE_FILENAME": "surface",
        "OUTPUT_FILES": "(PARAVIEW, SURFACE_PARAVIEW)", "OUTPUT_WRT_FREQ": str(request.solver_iterations),
        "VOLUME_OUTPUT": "(COORDINATES, SOLUTION, PRIMITIVE, VORTEX_IDENTIFICATION)",
        # INC uses its velocity tuple for the boundary, but AOA/SIDESLIP still
        # define the reported aerodynamic coefficient basis (not implicit +X).
        "AOA": f"{math.degrees(math.atan2(velocity[2], velocity[0])):.12g}",
        "SIDESLIP_ANGLE": f"{math.degrees(math.atan2(velocity[1], math.hypot(velocity[0], velocity[2]))):.12g}",
    }
    if compressible:
        entries.update(MACH_NUMBER=f"{mach:.12g}", AOA=f"{math.degrees(math.atan2(velocity[2], velocity[0])):.12g}",
                       SIDESLIP_ANGLE=f"{math.degrees(math.atan2(velocity[1], math.hypot(velocity[0], velocity[2]))):.12g}",
                       FREESTREAM_OPTION="DENSITY_FS", INIT_OPTION="TD_CONDITIONS", FREESTREAM_DENSITY=f"{density:.12g}",
                       FREESTREAM_PRESSURE=f"{request.pressure_pa:.12g}", REF_DIMENSIONALIZATION="DIMENSIONAL")
    else:
        entries.update(INC_DENSITY_MODEL="CONSTANT", INC_ENERGY_EQUATION="NO", INC_NONDIM="DIMENSIONAL",
                       INC_DENSITY_INIT=f"{density:.12g}", INC_TEMPERATURE_INIT=f"{request.temperature_k:.12g}",
                       INC_VELOCITY_INIT="(" + ", ".join(f"{v:.12g}" for v in velocity) + ")")
    if request.sst_warmup_iterations:
        entries.update(OUTPUT_FILES='(RESTART, PARAVIEW, SURFACE_PARAVIEW)', RESTART_FILENAME='restart.dat')
    if request.turbulence_order == 2:
        entries['MUSCL_TURB'] = 'YES'
    if request.live_preview:
        entries.update(OUTPUT_WRT_FREQ=str(request.live_write_interval),
                       WRT_VOLUME_OVERWRITE='NO', WRT_SURFACE_OVERWRITE='NO')
    return "% Sultana static RANS snapshot, SI; rain is metadata.\n" + "\n".join(f"{k}= {v}" for k, v in entries.items()) + "\n"


def prepare_case(root: Path, request: CfdCaseRequest, rocket_stl: Path | None = None) -> Path:
    _validate_request(request)
    source = rocket_stl or (Path(request.rocket_stl_path).expanduser() if request.rocket_stl_path.strip() else root / "data/models" / CAD_MODEL_STEP)
    if not request.rocket_stl_path and rocket_stl is None and not source.is_file():
        from app.runtime import application_root
        source = application_root() / "data/models" / CAD_MODEL_STEP
    if source.suffix.lower() not in (".stl", ".step", ".stp") or not source.is_file():
        raise ValueError(f"La geometría CFD debe ser un STEP o STL existente: {source}")
    name = "".join(c if c.isalnum() or c in "-_" else "-" for c in request.case_name).strip("-") or "case"
    case_root = root / "out/cfd"
    try:
        case_root.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise ValueError(f'La carpeta no permite escritura; mueve el EXE a una carpeta de usuario: {root}') from exc
    case = case_root / name
    suffix = 2
    while case.exists():
        case = case_root / f"{name}-{suffix}"
        suffix += 1
    try:
        case.mkdir()
    except PermissionError as exc:
        raise ValueError(f'No hay permiso de escritura para crear el caso: {case}') from exc
    target = case / "geometry/rocket.stl"
    walls = ("rocket",)
    if source.suffix.lower() in (".step", ".stp"):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target.with_name("source.step"))
        from app.services.su2_step import step_hinge_metadata
        sealed = step_hinge_metadata(source)
        if sealed:
            shutil.copy2(source.with_suffix(".hinges.json"), target.with_name("source.hinges.json"))
        walls = ("rocket", "canard_1", "canard_2", "canard_3", "canard_4")
        geom = {"source": str(source), "format": "step",
                "source_sha256": sha256(source.read_bytes()).hexdigest(),
                "coordinate_transform": "STEP units -> metres; (z-z_mid, y, -x)",
                "wall_markers": list(walls), "apertures_sealed": bool(sealed)}
        if sealed:
            geom["modeling_assumption"] = sealed["modeling_assumption"]
    elif source.name == NACA_MODEL_STL:
        geometry = prepare_snapshot_surface(source, target, request.canard_deg)
        geom = {"source": str(source), "body_length_m": geometry.length_m,
                "components_closed": geometry.component_count, "canards": geometry.canard_count,
                "sha256": geometry.geometry_hash, "coordinate_transform": "mm/+Z -> m/+X"}
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        geom = {"source": str(source), "sha256": sha256(target.read_bytes()).hexdigest(),
                "custom_baked_angles": True, "coordinate_transform": "none; metres/+X required"}
    velocity = inlet(request)
    audit = asdict(request)
    density = moist_air_density(request.temperature_k, request.pressure_pa, request.humidity_ratio)
    audit.update(backend="SU2", solver="RANS" if _vector_magnitude(velocity) / math.sqrt(1.4 * request.pressure_pa / density) >= .3 else "INC_RANS",
                 execution_scope="snapshot" if request.mode == "snapshot" else "steady",
                 air_density_kg_m3=density, inlet_velocity_body_mps=velocity,
                 pressure_units="Pa gauge after normalization", geometry=geom,
                 application_root=str(root.resolve()), rain_resolved=False, canard_motion_resolved=False)
    (case / "laboratory.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    (case / "config.cfg").write_text(su2_config(request, wall_markers=walls), encoding="utf-8")
    return case


def _history(case: Path) -> list[dict[str, float]]:
    return _history_data(case)[0]


def _history_data(case: Path) -> tuple[list[dict[str, float]], list[dict]]:
    """Keep optional log10(0) maxima out of numerical rows, not out of evidence.

    SU28.5 writes these four flow maxima with log10(GetRes_Max). This exception
    does not cover RMS equations, coefficients, unknown columns or VTK arrays.
    """
    path = case / "history.csv"
    if not path.is_file():
        return [], []
    log_maxima = {'max[P]', 'max[U]', 'max[V]', 'max[W]'}
    notes = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = []
        for index, raw in enumerate(csv.DictReader(stream, skipinitialspace=True)):
            try:
                row = {key.strip().strip('"'): float(value) for key, value in raw.items() if key is not None}
            except (TypeError, ValueError):
                raise ValueError("SU2: history.csv incompleto o no numérico")
            for key, value in tuple(row.items()):
                if math.isfinite(value):
                    continue
                if key in log_maxima and value == -math.inf:
                    notes.append(dict(row_index=index, column=key, raw_log_value='-inf',
                                      linear_value=0., kind='optional_log_zero'))
                    del row[key]
                else:
                    raise ValueError("SU2: resultados o residuos no finitos")
            rows.append(row)
        return rows, notes


def prepare_sst_restart(case: Path, request: CfdCaseRequest) -> None:
    """Explicit first-order warmup; release shared SST limiter only after stable flow.

    The default SST second-order path never enters here. All stages remain under
    one run_case deadline. Warmup config/history/fields are retained as evidence.
    """
    _validate_request(request)
    rows = _history(case)
    rho = moist_air_density(request.temperature_k, request.pressure_pa, request.humidity_ratio)
    compressible = _vector_magnitude(inlet(request)) / math.sqrt(1.4 * request.pressure_pa / rho) >= .3
    keys = ('rms[Rho]', 'rms[RhoU]', 'rms[RhoV]', 'rms[RhoW]', 'rms[RhoE]') if compressible else ('rms[P]', 'rms[U]', 'rms[V]', 'rms[W]')
    if not rows or any(key not in rows[-1] or rows[-1][key] > -6 for key in keys):
        raise ValueError('SST: flujo no estabilizado; no se libera el limitador acoplado')
    restart = case / 'restart.dat'
    if not restart.is_file(): raise ValueError('SST: falta reinicio del calentamiento')
    evidence = case / 'warmup'; evidence.mkdir(exist_ok=False)
    for name in ('config.cfg', 'history.csv', 'flow.vtu', 'surface.vtu', 'forces_breakdown.dat'):
        if (case / name).is_file(): shutil.copy2(case / name, evidence / name)
    shutil.copy2(restart, case / 'input_restart.dat')
    config = (case / 'config.cfg').read_text(encoding='utf-8')
    config = re.sub(r'^ITER= .*$', f'ITER= {request.solver_iterations - request.sst_warmup_iterations}', config, flags=re.M)
    config += ('\n% Explicit first-order SST continuation; flow RMS <= 1e-6 at warmup end.\n'
               'RESTART_SOL= YES\nSOLUTION_FILENAME= input_restart.dat\nDISCARD_INFILES= YES\n'
               'EXT_ITER_OFFSET= 0\nMAX_UPDATE_SST= 1e10\n')
    (case / 'config.cfg').write_text(config, encoding='utf-8')


def _residual_keys(compressible: bool, turbulence_model: str) -> tuple[str, ...]:
    turbulence = {"SST": ("rms[k]", "rms[w]"), "SA": ("rms[nu]",)}.get(turbulence_model)
    if turbulence is None:
        return ()
    flow = ("rms[Rho]", "rms[RhoU]", "rms[RhoV]", "rms[RhoW]", "rms[RhoE]") if compressible else ("rms[P]", "rms[U]", "rms[V]", "rms[W]")
    return flow + turbulence


def residual_ratio(row: dict[str, float], compressible: bool, turbulence_model: str = "SST") -> float | None:
    keys = _residual_keys(compressible, turbulence_model)
    if not keys or any(k not in row for k in keys):
        return None
    return 10. ** min(300., max(row[k] for k in keys) + 6.)


def force_components(path: Path, q_area: float, total_force) -> tuple[tuple | None, tuple | None]:
    """Read SU2 8.x global components, not per-marker rows or percentages.

    Check agreement at breakdown text precision before exposing components.
    Older runs without the file remain unavailable, not guessed as zero.
    """
    if not path.is_file():
        return None, None
    text = path.read_text(encoding='utf-8').split('Surface name:', 1)[0]
    pressure, viscous = [], []
    for i, axis in enumerate('xyz'):
        match = re.search(rf'^Total CF{axis}:\s*(\S+)\s*\| Pressure\s*\([^)]*\):\s*(\S+)\s*\| Friction\s*\([^)]*\):\s*(\S+)', text, re.M)
        if match is None:
            raise ValueError('SU2: desglose de fuerzas incompleto')
        values = [float(v) for v in match.groups()]
        if not all(math.isfinite(v) for v in values):
            raise ValueError('SU2: desglose de fuerzas no finito')
        total, p, v = (value * q_area for value in values)
        if not math.isclose(total, total_force[i], rel_tol=2e-4, abs_tol=1e-5):
            raise ValueError('SU2: desglose no corresponde al historial final')
        pressure.append(p); viscous.append(v)
    return tuple(pressure), tuple(viscous)


def normalise_field(source: Path, target: Path, audit: dict) -> tuple[str, ...]:
    import numpy as np
    import pyvista as pv
    field = pv.read(source)
    if isinstance(field, pv.MultiBlock):
        field = field.combine()
    if field.n_points == 0 or field.n_cells == 0:
        raise ValueError("SU2 exportó un campo vacío")
    if not np.isfinite(field.points).all():
        raise ValueError('SU2: coordenadas de geometría no finitas')
    raw_grid = field.cast_to_unstructured_grid()
    connectivity, offsets = np.asarray(raw_grid.cell_connectivity), np.asarray(raw_grid.offset)
    if (len(offsets) != raw_grid.n_cells+1 or offsets[0] != 0 or offsets[-1] != len(connectivity)
            or np.any(np.diff(offsets) <= 0) or np.any(connectivity < 0)
            or np.any(connectivity >= raw_grid.n_points)):
        raise ValueError('SU2: conectividad de geometría inválida')
    sizes = raw_grid.compute_cell_sizes(length=False, area=True, volume=True)
    measures = np.maximum(np.asarray(sizes['Area']), np.asarray(sizes['Volume']))
    if not np.isfinite(measures).all() or np.any(measures <= 0):
        raise ValueError('SU2: geometría degenerada; área/volumen no positivos')
    for name, values in field.cell_data.items():
        values = np.asarray(values)
        if np.issubdtype(values.dtype, np.number) and not np.isfinite(values).all():
            raise ValueError(f'SU2: campo de celda {name} no finito')
    if field.cell_data:
        field = field.cell_data_to_point_data()
    arrays = field.point_data
    if "Velocity" in arrays:
        arrays["U"] = arrays["Velocity"]
    elif all(k in arrays for k in ("Velocity_x", "Velocity_y", "Velocity_z")):
        arrays["U"] = np.column_stack([arrays[k] for k in ("Velocity_x", "Velocity_y", "Velocity_z")])
    elif all(k in arrays for k in ("Momentum_x", "Momentum_y", "Momentum_z")) and "Density" in arrays:
        arrays["U"] = np.column_stack([arrays[k] for k in ("Momentum_x", "Momentum_y", "Momentum_z")]) / np.asarray(arrays["Density"])[:, None]
    elif "Momentum" in arrays and "Density" in arrays:
        arrays["U"] = np.asarray(arrays["Momentum"]) / np.asarray(arrays["Density"])[:, None]
    if "Pressure" in arrays:
        reference = audit["pressure_pa"] if audit["solver"] == "RANS" else 0.
        arrays["pressure_pa"] = np.asarray(arrays["Pressure"]) - reference
        arrays["p"] = arrays["pressure_pa"] / audit["air_density_kg_m3"]
    if "Turb_Kin_Energy" in arrays:
        arrays["k"] = arrays["Turb_Kin_Energy"]
    skin = tuple(f'Skin_Friction_Coefficient_{axis}' for axis in 'xyz')
    skin_values = (np.asarray(arrays['Skin_Friction_Coefficient']) if 'Skin_Friction_Coefficient' in arrays
                   else np.column_stack([arrays[key] for key in skin]) if all(key in arrays for key in skin) else None)
    if skin_values is not None and 'inlet_velocity_body_mps' in audit:
        q = .5 * audit['air_density_kg_m3'] * sum(v * v for v in audit['inlet_velocity_body_mps'])
        arrays['wallShearStress'] = skin_values * q
    if "U" not in arrays or "pressure_pa" not in arrays:
        raise ValueError(f"SU2: faltan velocidad/presión en {source.name}: {list(arrays)}")
    # A finite velocity/pressure pair cannot validate a diverged SST solution.
    # Inspect every numeric array, including turbulence and diagnostic fields.
    def require_finite_arrays():
        for name, values in field.point_data.items():
            values = np.asarray(values)
            if np.issubdtype(values.dtype, np.number) and not np.isfinite(values).all():
                raise ValueError(f"SU2: campo {name} no finito en {source.name}")
    require_finite_arrays()
    for key in ('Turb_Kin_Energy', 'k', 'Omega'):
        if key in arrays and np.any(np.asarray(arrays[key]) < 0):
            raise ValueError(f'SU2: campo {key} negativo en {source.name}')
    if target.name == "volume.vtu":
        native_vorticity = 'Vorticity' in field.point_data
        native_q = 'Q_Criterion' in field.point_data
        if not (native_vorticity and native_q):
            field = field.compute_derivative(scalars='U', vorticity=not native_vorticity, qcriterion=not native_q)
        if native_vorticity: field.point_data['vorticity'] = field.point_data['Vorticity']
        if native_q: field.point_data['Q'] = field.point_data['Q_Criterion']
        elif 'qcriterion' in field.point_data: field.point_data['Q'] = field.point_data['qcriterion']
        field.field_data['vorticity_source'] = ['SU2 Vorticity' if native_vorticity else 'VTK curl(U), derivado']
        field.field_data['q_source'] = ['SU2 Q_Criterion' if native_q else 'VTK Q(U), derivado']
        require_finite_arrays()
    target.parent.mkdir(parents=True, exist_ok=True)
    field.save(target)
    return tuple(field.point_data.keys())


def parse_result(case_dir: Path, *, execution_backend: str | None = None) -> CfdResult:
    audit_path = case_dir / "laboratory.json"
    if not audit_path.is_file():
        raise ValueError("No es un caso SU2; los casos históricos no se convierten automáticamente")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("backend") != "SU2":
        raise ValueError("El resultado no procede de SU2")
    rows, history_log_zero_diagnostics = _history_data(case_dir)
    required = ("CFx", "CFy", "CFz", "CMx", "CMy", "CMz")
    if not rows or any(k not in rows[-1] for k in required):
        raise ValueError("SU2: faltan coeficientes de fuerzas/momentos en history.csv")
    rho = float(audit["air_density_kg_m3"])
    velocity = tuple(audit["inlet_velocity_body_mps"])
    q_area = .5 * rho * sum(v*v for v in velocity) * float(audit["ref_area_m2"])
    force = tuple(rows[-1][k] * q_area for k in required[:3])
    moment = tuple(rows[-1][k] * q_area * float(audit["ref_length_m"]) for k in required[3:])
    pressure_force, viscous_force = force_components(case_dir / 'forces_breakdown.dat', q_area, force)
    series = {float(i): (tuple(row[k] * q_area for k in required[:3]), None, None) for i, row in enumerate(rows)}
    stability = _force_stability_ratio(series)
    options = {}
    config_path = case_dir / "config.cfg"
    if config_path.is_file():
        for line in config_path.read_text(encoding="utf-8").splitlines():
            line = line.split("%", 1)[0]
            if "=" in line:
                key, value = line.split("=", 1)
                options[key.strip()] = value.strip().upper()
    turbulence_model = options.get("KIND_TURB_MODEL", "SST")
    residual = residual_ratio(rows[-1], audit["solver"] == "RANS", turbulence_model)
    residuals = {}
    failures = []
    for key in _residual_keys(audit["solver"] == "RANS", turbulence_model):
        log_value = rows[-1].get(key)
        # Keep the same log10 <= -6 gate; the exponent is diagnostic only.
        value = 10. ** min(300., log_value) if log_value is not None else None
        passed = log_value is not None and log_value <= -6.
        residuals[key] = dict(required=True, log10=log_value, value=value, passed=passed)
        if not passed:
            failures.append(f"{key}={value:.3e}" if value is not None else f"{key}=no disponible")
    residual_reason = 'residuos no convergidos'
    if failures:
        iteration = rows[-1].get('Inner_Iter')
        iteration_label = f'; iteración {iteration:g}' if iteration is not None else ''
        residual_reason += f" ({', '.join(failures)}; criterio <= 1e-06{iteration_label})"
    raw_volume, raw_surface = case_dir / "flow.vtu", case_dir / "surface.vtu"
    vtk, surface = case_dir / "VTK/volume.vtu", case_dir / "VTK/surface.vtu"
    fields = normalise_field(raw_volume, vtk, audit) if raw_volume.is_file() else ()
    if raw_surface.is_file():
        normalise_field(raw_surface, surface, audit)
    import numpy as np
    import pyvista as pv
    pressure = float(np.mean(pv.read(vtk)["pressure_pa"])) if fields else 0.
    mesh = json.loads((case_dir / "mesh_audit.json").read_text()) if (case_dir / "mesh_audit.json").is_file() else {}
    execution = json.loads((case_dir / "execution.json").read_text()) if (case_dir / "execution.json").is_file() else {}
    checks = (("malla no validada", mesh.get("valid") is True and float(mesh.get("min_sicn", 0)) >= 1e-6),
              ("solver no terminó correctamente", execution.get("status") == "completed" and execution.get("solver_returncode") == 0),
              ("sin campos válidos", bool(fields)),
              ("modelo de turbulencia no compatible", turbulence_model in ("SST", "SA")),
              ("falta campo de turbulencia SA", turbulence_model != "SA" or "Nu_Tilde" in fields),
              ("fuerzas no estabilizadas", stability is not None and stability <= .02),
              (residual_reason, residual is not None and residual <= 1.))
    if audit["geometry"].get("format") == "step":
        frontier_path = case_dir / "surface_frontier_audit.json"
        frontier = json.loads(frontier_path.read_text()) if frontier_path.is_file() else {}
        checks += (("frontera STEP no validada", frontier.get("valid") is True
                    and frontier.get("intersection_scan_complete") is True),)
    converged = all(ok for _, ok in checks)
    reason = "; ".join(label for label, ok in checks if not ok) or "Convergencia numérica; falta estudio de independencia de malla"
    (case_dir / 'convergence_diagnostics.json').write_text(json.dumps(dict(
        schema_version=1, accepted=converged, physical_validation=False,
        residual_criterion=1e-6, residuals=residuals,
        last_iteration=rows[-1].get('Inner_Iter'), history_rows=len(rows),
        history_log_zero_diagnostics=history_log_zero_diagnostics,
        requested_iterations=audit.get('solver_iterations'),
        solver_status=execution.get('status'), solver_returncode=execution.get('solver_returncode'),
        force_stability_ratio=stability, rejection_reasons=[label for label, ok in checks if not ok],
    ), indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    recovery = recovery_force_from_cds(velocity, rho, float(audit["recovery_cds_m2"]))
    cg = tuple(audit["center_of_gravity_body_m"])
    frame = CfdFrame(float(audit.get("snapshot_source_time_s") or 0.), tuple(audit["canard_deg"]), vtk if fields else None,
                     surface if surface.is_file() else None, force, moment, pressure_force, viscous_force,
                     inlet_velocity_body_mps=velocity, recovery_force_n=recovery, center_of_gravity_body_m=cg)
    result = CfdResult(case_dir, force, moment, pressure, case_dir / "run.log",
                      vtk if fields else None, execution_backend=execution_backend or audit.get('execution_backend') or ("CPU paralelo" if audit["cores"] > 1 else "CPU"),
                      execution_scope=audit["execution_scope"],
                      note=f"Snapshot RANS {turbulence_model} de {'primer' if options.get('MUSCL_FLOW') == 'NO' else 'segundo'} orden; movimiento temporal sólo en reproducción 6-DoF.",
                      available_fields=fields, air_density_kg_m3=rho, frames=(frame,),
                      status=execution.get("status", "incomplete"), converged=converged,
                      wall_time_s=execution.get("wall_time_s", 0.), geometry_hash=audit["geometry"]["sha256"],
                      snapshot_source_time_s=audit.get("snapshot_source_time_s"), snapshot_reason=audit["snapshot_reason"],
                      inlet_velocity_body_mps=velocity, recovery_force_n=recovery, center_of_gravity_body_m=cg,
                      convergence_reason=reason, force_stability_ratio=stability, residual_ratio=residual,
                      pressure_force_n=pressure_force, viscous_force_n=viscous_force,
                      coefficients={key: rows[-1][key] for key in ('CD', 'CL', 'CSF', *required) if key in rows[-1]},
                      mesh_audit=mesh)
    (case_dir / "cfd_frames.json").write_text(json.dumps([dict(time_s=frame.time_s, canard_deg=frame.canard_deg, force_n=force, moment_nm=moment, vtk_path=str(frame.vtk_path), surface_vtk_path=str(frame.surface_vtk_path))], indent=2))
    return result


def export_result_bundle(result: CfdResult, destination: Path) -> Path:
    if not result.is_su2 or not result.converged:
        raise ValueError("Sólo se exportan resultados SU2 con convergencia numérica verificada")
    destination = destination.with_suffix(".zip")
    if destination.resolve().is_relative_to(result.case_dir.resolve()):
        raise ValueError("Guarda el ZIP fuera del caso")
    (result.case_dir / "result_summary.json").write_text(json.dumps(asdict(result), default=str, indent=2, ensure_ascii=False), encoding="utf-8")
    (result.case_dir / "GUIA_DE_ANALISIS.md").write_text(
        f"# Caso SU2\n\n{result.note}\nFuerzas N, momentos N·m sobre CG, presión manométrica Pa.\n"
        "Originales flow.vtu/surface.vtu; normalizados VTK/. config.cfg; mesh.su2; history.csv; run.log.\n"
        "Lluvia no resuelta. Recuperación q·CdS: carga 6-DoF separada, no superficie CFD.\n"
        "Convergencia numérica no demuestra exactitud física: realizar refinamiento, sensibilidad de fronteras y comparación experimental.\n",
        encoding="utf-8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in result.case_dir.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(result.case_dir).as_posix())
    return destination


def cfd_phase_from_log_line(line: str, current: str = "preparación") -> str:
    return line.split("CFD_PHASE:", 1)[1].strip() if "CFD_PHASE:" in line else current


def cfd_failure_detail(returncode: int, phase: str, last_line: str) -> str:
    return f"SU2/mallador terminó con código {returncode}; revisa geometría, malla y configuración. {last_line[:240]}"


def postprocess_command(case, action):
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--su2-postprocess', action, str(case.resolve())]
    return [sys.executable, '-u', '-m', 'app.services.su2_case', action, str(case)]


def supervise_postprocess(case, action, log, progress, cancel, deadline, memory_gb):
    from app.services.su2_runtime import supervise
    supervise(postprocess_command(case, action), case, f'posproceso {action}', log,
              progress, cancel, deadline, memory_gb)


def _result_from_json(data):
    data = dict(data)
    for key in ('case_dir', 'log_path', 'vtk_path'):
        if data.get(key) is not None:
            data[key] = Path(data[key])
    for key in ('force_n', 'moment_nm', 'available_fields', 'inlet_velocity_body_mps',
                'recovery_force_n', 'center_of_gravity_body_m', 'pressure_force_n', 'viscous_force_n'):
        if data.get(key) is not None:
            data[key] = tuple(data[key])
    frames = []
    for row in data.get('frames', []):
        row = dict(row)
        for key in ('vtk_path', 'surface_vtk_path'):
            if row.get(key) is not None: row[key] = Path(row[key])
        for key in ('canard_deg', 'force_n', 'moment_nm', 'pressure_force_n', 'viscous_force_n',
                    'inlet_velocity_body_mps', 'recovery_force_n', 'center_of_gravity_body_m'):
            if row.get(key) is not None: row[key] = tuple(row[key])
        frames.append(CfdFrame(**row))
    data['frames'] = tuple(frames)
    return CfdResult(**data)


def run_case(case_dir: Path, request: CfdCaseRequest, progress, cancel: threading.Event, *, snapshot_ready=None, started_at=None) -> CfdResult:
    from app.services import su2_runtime
    _validate_request(request)
    log_path = case_dir / "run.log"
    audit = json.loads((case_dir / "laboratory.json").read_text(encoding="utf-8"))
    started = time.monotonic() if started_at is None else float(started_at)
    if not math.isfinite(started) or started > time.monotonic():
        raise ValueError('Inicio de presupuesto CFD inválido')
    deadline = started + request.wall_time_limit_s
    try:
        runtime = su2_runtime.find_runtime(Path(audit["application_root"]))
        if runtime is None:
            raise CfdRunFailure("preparación", "SU2 no encontrado; ejecuta scripts/install_su2_wsl.sh o configura SU2_RUN", log_path)
        audit['execution_backend'] = ('CPU/OpenMP' if runtime.parallelism == 'openmp' else 'CPU/MPI')
        audit['effective_parallelism'] = dict(method=runtime.parallelism,
            processes=1 if runtime.parallelism == 'openmp' else request.cores,
            threads=request.cores if runtime.parallelism == 'openmp' else 1)
        audit['runtime'] = asdict(runtime)
        (case_dir/'laboratory.json').write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding='utf-8')
        with log_path.open("w", encoding="utf-8") as log:
            log.write("SU2 CFD: preparación de caso\n"); log.flush()
            if _vector_magnitude(inlet(request)) < .001:
                raise CfdRunFailure("preparación", "Velocidad relativa casi nula: no se inventan cargas ni normalización aerodinámica", log_path)
            try:
                mesh_phase = "mallado CAD STEP" if audit["geometry"].get("format") == "step" else "mallado TetGen"
                phases = ((mesh_phase, su2_runtime.mesh_command(case_dir)),
                          ("solver SU2", su2_runtime.solver_command(runtime, case_dir, request.cores, request.memory_gb)))
            except ValueError as exc:
                raise CfdRunFailure("preparación", str(exc), log_path) from exc
            for phase, command in phases:
                progress(f"CFD_PHASE: {phase}")
                def solve(stage):
                    from app.services.su2_live import LiveSnapshotMonitor
                    monitor = LiveSnapshotMonitor(case_dir, stage=stage, started=started,
                        callback=snapshot_ready, cancel=cancel, deadline=deadline) if request.live_preview else None
                    if monitor:
                        monitor.start()
                    try:
                        su2_runtime.supervise(command, case_dir, phase, log, progress, cancel, deadline, request.memory_gb, runtime)
                        if monitor:
                            # Final process exit proves no writer remains; the same
                            # finite-field checks still apply under the reader lock.
                            final = monitor.poll(final=True)
                            if final is not None and snapshot_ready is not None:
                                snapshot_ready(final)
                    finally:
                        if monitor:
                            monitor.stop()
                if phase == 'solver SU2':
                    solve('warmup' if request.sst_warmup_iterations else 'main')
                else:
                    su2_runtime.supervise(command, case_dir, phase, log, progress, cancel, deadline, request.memory_gb)
                if phase == 'solver SU2' and request.sst_warmup_iterations:
                    progress('CFD_PHASE: solver SU2 · continuación SST explícita de primer orden')
                    supervise_postprocess(case_dir, 'warmup', log, progress, cancel, deadline, request.memory_gb)
                    solve('main')
        execution = {"status": "completed", "solver_returncode": 0, "wall_time_s": time.monotonic() - started, "runtime": asdict(runtime)}
        (case_dir / "execution.json").write_text(json.dumps(execution, indent=2))
        with log_path.open('a', encoding='utf-8') as log:
            supervise_postprocess(case_dir, 'finalize', log, progress, cancel, deadline, request.memory_gb)
        result = _result_from_json(json.loads((case_dir/'postprocessed_result.json').read_text(encoding='utf-8')))
        result = replace(result, wall_time_s=time.monotonic()-started)
        execution['wall_time_s'] = result.wall_time_s
        (case_dir/'execution.json').write_text(json.dumps(execution, indent=2))
        if not result.converged:
            raise CfdRunFailure("convergencia", result.convergence_reason, log_path)
        return result
    except Exception as exc:
        with log_path.open("a", encoding="utf-8") as log:
            log.write("\nCFD_ERROR: " + str(exc) + "\n")
        if isinstance(exc, CfdRunFailure) and exc.phase == 'convergencia':
            # Numerical rejection must not erase the successful solver exit.
            failure = {**execution, 'acceptance_status': 'rejected'}
        else:
            failure = {'status': getattr(exc, 'status', 'failed')}
        failure.update(wall_time_s=time.monotonic() - started, detail=str(exc))
        (case_dir / "execution.json").write_text(json.dumps(failure, indent=2))
        raise


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Cancellable SU2 finalization worker')
    parser.add_argument('action', choices=('warmup', 'finalize'))
    parser.add_argument('case', type=Path)
    args = parser.parse_args(argv)
    case = args.case.resolve()
    audit = json.loads((case/'laboratory.json').read_text(encoding='utf-8'))
    if audit.get('live_preview'):
        from app.services.su2_live import retain_final_aliases
        retain_final_aliases(case)
    if args.action == 'warmup':
        request = CfdCaseRequest(**{f.name: audit[f.name] for f in fields(CfdCaseRequest) if f.name in audit})
        prepare_sst_restart(case, request)
        if request.live_preview:
            for path in (*case.glob('flow_*.vtu'), *case.glob('surface_*.vtu')):
                shutil.move(str(path), str(case/'warmup'/path.name))
    else:
        result = parse_result(case)
        (case/'postprocessed_result.json').write_text(json.dumps(asdict(result), default=str, allow_nan=False), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
