from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _vector(value: Any) -> list[float]:
    return [float(item) for item in value]


def _telemetry_rows(result: Any) -> list[dict[str, Any]]:
    rows = []
    for sample in result.samples:
        row = {
            "time_s": sample.time_s, "latitude_deg": sample.latitude_deg, "longitude_deg": sample.longitude_deg,
            "altitude_msl_m": sample.altitude_msl_m, "altitude_agl_m": sample.altitude_agl_m, "mach": sample.mach,
            "dynamic_pressure_pa": sample.dynamic_pressure_pa, "surface_temperature_k": sample.surface_temperature_k,
            "air_temperature_k": sample.air_temperature_k, "air_pressure_pa": sample.air_pressure_pa,
            "air_relative_humidity": sample.air_relative_humidity, "air_density_kg_m3": sample.air_density_kg_m3,
            "estimated_altitude_agl_m": sample.estimated_altitude_agl_m,
            "airspeed_mps": sample.airspeed_mps, "thrust_n": sample.thrust_n, "mass_kg": sample.mass_kg,
            "drag_force_n": sample.drag_force_n, "rain_impact_force_n": sample.rain_impact_force_n,
            "canard_lift_n": sample.canard_lift_n, "static_margin_calibers": sample.static_margin_calibers,
            "friction_heat_proxy": sample.friction_heat_proxy, "parachute_deployed": sample.parachute_deployed,
            "cg_m": sample.cg_m, "on_rail": sample.on_rail, "parachute_cds_m2": sample.parachute_cds_m2,
            "barometer_altitude_agl_m": sample.barometer_altitude_agl_m, "gps_altitude_agl_m": sample.gps_altitude_agl_m,
        }
        for prefix, values in (("position_enu_m", sample.position_enu_m), ("velocity_enu_mps", sample.velocity_enu_mps),
                               ("euler_rad", sample.euler_rad), ("omega_body_rad_s", sample.omega_body_rad_s),
                               ("canard_rad", sample.canard_deflection_rad), ("pid", sample.pid_output),
                               ("wind_enu_mps", sample.wind_enu_mps), ("relative_velocity_enu_mps", sample.relative_velocity_enu_mps),
                               ("controller_error_rad", sample.controller_error_rad), ("inertia_kg_m2", sample.inertia_kg_m2),
                               ("imu_acceleration_body_mps2", sample.imu_acceleration_body_mps2)):
            row.update({f"{prefix}_{index}": value for index, value in enumerate(_vector(values))})
        rows.append(row)
    return rows


def _write_telemetry(rows: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0]) if rows else ["time_s"]
        )
        writer.writeheader()
        writer.writerows(rows)


def _write_optional_parquet(
    rows: list[dict[str, Any]], path: Path
) -> Path | None:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq

        pq.write_table(pa.Table.from_pylist(rows), path)
        return path
    except ImportError:
        return None


def export_result(result: Any, output_directory: str | Path, manifest: dict[str, Any]) -> dict[str, Path]:
    """Persist transparent, tool-friendly artifacts; Parquet is optional."""
    directory = Path(output_directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    csv_path, manifest_path = directory / f"telemetry_{stamp}.csv", directory / f"manifest_{stamp}.json"
    rows = _telemetry_rows(result)
    _write_telemetry(rows, csv_path)
    saved_manifest = {**manifest, "classification": result.classification, "events": list(result.events), "exported_utc": stamp}
    manifest_path.write_text(json.dumps(saved_manifest, indent=2), encoding="utf-8")
    outputs = {"csv": csv_path, "manifest": manifest_path}
    parquet_path = _write_optional_parquet(
        rows, directory / f"telemetry_{stamp}.parquet"
    )
    if parquet_path is not None:
        outputs["parquet"] = parquet_path
    return outputs


def export_comparison(
    bundle: Any,
    output_directory: str | Path,
    manifest: dict[str, Any],
) -> dict[str, Path]:
    """Export both Sultana results and their deltas without ORK flightdata."""
    if bundle.with_canards is None or bundle.without_canards is None:
        raise ValueError("La exportación comparativa requiere ambas variantes")
    directory = Path(output_directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with_rows = _telemetry_rows(bundle.with_canards)
    without_rows = _telemetry_rows(bundle.without_canards)
    with_path = directory / f"telemetry_with_canards_{stamp}.csv"
    without_path = directory / f"telemetry_without_canards_{stamp}.csv"
    comparison_path = directory / f"comparison_{stamp}.csv"
    manifest_path = directory / f"manifest_{stamp}.json"
    _write_telemetry(with_rows, with_path)
    _write_telemetry(without_rows, without_path)
    metric_rows = [
        {
            "key": metric.key,
            "label": metric.label,
            "unit": metric.unit,
            "with_canards": metric.with_canards,
            "without_canards": metric.without_canards,
            "difference_with_minus_without": metric.difference,
            "relative_percent": metric.relative_percent,
        }
        for metric in bundle.metrics
    ]
    with comparison_path.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = [
            "key",
            "label",
            "unit",
            "with_canards",
            "without_canards",
            "difference_with_minus_without",
            "relative_percent",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(metric_rows)
    sanitized = dict(manifest)
    openrocket_import = sanitized.get("openrocket_import")
    if isinstance(openrocket_import, dict):
        openrocket_import = dict(openrocket_import)
        openrocket_import.pop("reference_metrics", None)
        sanitized["openrocket_import"] = openrocket_import
    saved_manifest = {
        **sanitized,
        "flightdata_policy": "ignored",
        "flightdata_used": False,
        "variants": ["with_canards", "without_canards"],
        "common_inputs": bundle.common_inputs,
        "metric_comparison": metric_rows,
        "classifications": {
            "with_canards": bundle.with_canards.classification,
            "without_canards": bundle.without_canards.classification,
        },
        "events": {
            "with_canards": list(bundle.with_canards.events),
            "without_canards": list(bundle.without_canards.events),
        },
        "exported_utc": stamp,
    }
    manifest_path.write_text(
        json.dumps(saved_manifest, indent=2), encoding="utf-8"
    )
    outputs = {
        "with_canards_csv": with_path,
        "without_canards_csv": without_path,
        "comparison_csv": comparison_path,
        "manifest": manifest_path,
    }
    for key, rows in (
        ("with_canards_parquet", with_rows),
        ("without_canards_parquet", without_rows),
    ):
        path = _write_optional_parquet(
            rows, directory / f"telemetry_{key.removesuffix('_parquet')}_{stamp}.parquet"
        )
        if path is not None:
            outputs[key] = path
    return outputs
