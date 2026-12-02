"""Flight-independent experiments. Configuration has no solver/CAD side effects."""
from __future__ import annotations
import csv
from dataclasses import asdict, fields, replace
import json
import math
from hashlib import sha256
from pathlib import Path, PurePosixPath
import sys
from app.services.cfd_contract import CfdCaseRequest, _validate_request

SWEEP_FIELDS = {'speed_mps': 'Velocidad (m/s)', 'alpha_deg': 'α (°)', 'beta_deg': 'β (°)',
                **{f'C{i}': f'C{i} (°)' for i in range(1, 5)}}


def manual_inlet(speed: float, alpha: float, beta: float) -> tuple[float, float, float]:
    """+X nose, +Y right, +Z up. Positive α sends incoming air upward.

    Manual cases explicitly prescribe incoming air (-X at zero incidence),
    without changing the legacy request's implicit vector convention.
    """
    a, b = math.radians(alpha), math.radians(beta)
    return (-speed * math.cos(a) * math.cos(b), -speed * math.sin(b), speed * math.sin(a) * math.cos(b))


def validate_case(request: CfdCaseRequest, angle_limit: float = 15.) -> None:
    if not isinstance(request.case_name, str) or not isinstance(request.rocket_stl_path, str):
        raise ValueError('Nombre y ruta de geometría deben ser texto')
    try:
        _validate_request(request)
        outside = any(abs(v) > angle_limit for v in request.canard_deg)
    except (TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('Configuración CFD con tipos inválidos') from exc
    if not math.isfinite(angle_limit) or not 0 < angle_limit <= 15:
        raise ValueError('Límite de canards inválido (máximo físico ±15°)')
    if outside:
        raise ValueError(f'Canards fuera del límite ±{angle_limit:g}°')
    if not request.case_name.strip():
        raise ValueError('El caso necesita un nombre')


def copy_to_manual(request: CfdCaseRequest) -> CfdCaseRequest:
    """Preserve a sampled flow vector and its conditions, now editable manually."""
    validate_case(request)
    vector = request.inlet_velocity_schedule[0][1:] if request.inlet_velocity_schedule else manual_inlet(request.speed_mps, request.alpha_deg, request.beta_deg)
    x, y, z = vector
    speed = math.sqrt(x*x + y*y + z*z)
    return replace(request, case_name=request.case_name + '-manual', mode='steady', execution_scope='steady',
                   speed_mps=speed, alpha_deg=math.degrees(math.atan2(z, -x)),
                   beta_deg=math.degrees(math.atan2(-y, math.hypot(x, z))),
                   inlet_velocity_schedule=((0., *vector),), canard_schedule=(), speed_schedule=())


def sweep_cases(base: CfdCaseRequest, variable: str, values, *, angle_limit: float = 15.) -> tuple[CfdCaseRequest, ...]:
    if base.mode != 'steady' or variable not in SWEEP_FIELDS:
        raise ValueError('Barrido: sólo una variable manual; el vector del vuelo es autoritativo')
    values = tuple(float(v) for v in values)
    if not values or len(values) > 100:
        raise ValueError('El barrido requiere entre 1 y 100 casos')
    cases = []
    for i, value in enumerate(values, 1):
        changes = {'case_name': f'{base.case_name}-{variable}-{i}'}
        if variable.startswith('C'):
            angles = list(base.canard_deg); angles[int(variable[1:]) - 1] = value
            changes['canard_deg'] = tuple(angles)
        else:
            changes[variable] = value
        case = replace(base, **changes)
        case = replace(case, inlet_velocity_schedule=((0., *manual_inlet(case.speed_mps, case.alpha_deg, case.beta_deg)),))
        validate_case(case, angle_limit)
        cases.append(case)
    return tuple(cases)


def save_cases(path: Path, cases, *, selected=None) -> None:
    cases = tuple(cases)
    for case in cases:
        validate_case(case)
    selected = tuple(selected) if selected is not None else (True,) * len(cases)
    if len(selected) != len(cases) or any(type(v) is not bool for v in selected):
        raise ValueError('Selección de casos inválida')
    data = {'schema': 'sultana.cfd-cases', 'version': 1, 'cases': [asdict(r) for r in cases], 'selected': selected}
    # Optional v1 metadata: bind only actual bundled assets, never guess by
    # basename or replace a user's external CAD. The original path remains
    # provenance; the binding survives a new onefile extraction directory.
    if getattr(sys, 'frozen', False):
        from app.runtime import application_root
        root = application_root().resolve()
        bindings = []
        for index, case in enumerate(cases):
            if not case.rocket_stl_path:
                continue
            asset = Path(case.rocket_stl_path).expanduser().resolve()
            if asset.is_file() and asset.is_relative_to(root/'data/models'):
                bindings.append(dict(case_index=index, path=asset.relative_to(root).as_posix(),
                                     sha256=sha256(asset.read_bytes()).hexdigest()))
        if bindings:
            data['bundled_geometry'] = bindings
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def load_cases(path: Path) -> tuple[tuple[CfdCaseRequest, ...], tuple[bool, ...]]:
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('schema') != 'sultana.cfd-cases' or type(data.get('version')) is not int or data.get('version') != 1:
        raise ValueError('Formato de experimentos CFD no compatible')
    if not isinstance(data.get('cases'), list): raise ValueError('Se requiere una lista de casos')
    bindings = data.get('bundled_geometry', [])
    if not isinstance(bindings, list):
        raise ValueError('Referencia de geometría integrada inválida')
    resolved = {}
    for binding in bindings:
        if not isinstance(binding, dict) or set(binding) != {'case_index', 'path', 'sha256'}:
            raise ValueError('Referencia de geometría integrada inválida')
        index, relative, digest = binding['case_index'], binding['path'], binding['sha256']
        if (type(index) is not int or not 0 <= index < len(data['cases']) or index in resolved
                or not isinstance(relative, str) or '\\' in relative):
            raise ValueError('Referencia de geometría integrada inválida')
        relative = PurePosixPath(relative)
        if relative.is_absolute() or relative.parts[:2] != ('data', 'models') or '..' in relative.parts:
            raise ValueError('Ruta de geometría integrada inválida')
        from app.runtime import application_root
        model_root = (application_root()/'data/models').resolve()
        asset = (application_root()/Path(*relative.parts)).resolve()
        if not asset.is_relative_to(model_root) or not asset.is_file():
            raise ValueError('Geometría integrada ausente; restaura el paquete original')
        if not isinstance(digest, str) or sha256(asset.read_bytes()).hexdigest() != digest:
            raise ValueError('SHA256 de geometría integrada distinto; no se sustituirá el diseño')
        resolved[index] = str(asset)
    cases = []
    allowed = {f.name for f in fields(CfdCaseRequest)}
    for index, row in enumerate(data['cases']):
        if not isinstance(row, dict): raise ValueError('Cada caso debe ser un objeto JSON')
        if set(row) - allowed:
            raise ValueError('Configuración contiene campos desconocidos')
        row = dict(row)
        if index in resolved:
            row['rocket_stl_path'] = resolved[index]
        try:
            for key in ('canard_deg', 'wind_enu_mps', 'center_of_gravity_body_m'):
                if key in row: row[key] = tuple(row[key])
            for key in ('canard_schedule', 'speed_schedule', 'inlet_velocity_schedule'):
                if key in row: row[key] = tuple(tuple(v) for v in row[key])
            case = CfdCaseRequest(**row)
        except TypeError as exc:
            raise ValueError('Caso incompleto o con tipos inválidos') from exc
        validate_case(case); cases.append(case)
    if 'selected' in data and not isinstance(data['selected'], list): raise ValueError('Selección inválida')
    selected = tuple(data.get('selected', [True] * len(cases)))
    if len(selected) != len(cases) or any(type(v) is not bool for v in selected):
        raise ValueError('Selección de casos inválida')
    return tuple(cases), selected


def comparison_rows(results) -> tuple[dict, ...]:
    rows = []
    for r in results:
        if not r.is_su2 or not r.converged:
            continue
        row = {'caso': r.case_dir.name, 'tiempo_s': r.wall_time_s, 'residuo_ratio': r.residual_ratio,
               'variacion_fuerzas': r.force_stability_ratio, 'directorio': str(r.case_dir)}
        for prefix, values in (('F_N', r.force_n), ('M_Nm', r.moment_nm),
                               ('F_presion_N', r.pressure_force_n), ('F_viscosa_N', r.viscous_force_n)):
            row.update({f'{prefix}_{axis}': values[i] if values is not None else 'no disponible' for i, axis in enumerate('xyz')})
        row.update({key: r.coefficients.get(key, 'no disponible') for key in ('CD', 'CL', 'CSF', 'CFx', 'CFy', 'CFz', 'CMx', 'CMy', 'CMz')})
        rows.append(row)
    return tuple(rows)


def export_comparison(path: Path, results) -> None:
    rows = comparison_rows(results)
    if not rows:
        raise ValueError('No hay casos aceptados para comparar')
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
