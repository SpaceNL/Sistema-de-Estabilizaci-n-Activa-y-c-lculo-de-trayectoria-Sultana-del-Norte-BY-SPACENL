"""Netgen feasibility work must run outside a process that has loaded Gmsh."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from test_su2_step import cad_step


ROOT = Path(__file__).resolve().parents[2]
NETGEN_SITE = ROOT / "third_party/netgen_probe/Lib/site-packages"


def native_metadata(source):
    import gmsh
    from app.services.su2_step import load_step_geometry
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        return load_step_geometry(source, (0, 0, 0, 0))
    finally:
        gmsh.finalize()


def probe_domain(tmp_path, source):
    assert importlib.util.find_spec("app.services.su2_netgen_probe") is not None, "Missing isolated Netgen feasibility worker"
    if not NETGEN_SITE.is_dir():
        pytest.skip("Local optional Netgen feasibility environment not installed")
    metadata = native_metadata(source)
    meta = tmp_path / "cad_metadata.json"
    meta.write_text(json.dumps(metadata))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(NETGEN_SITE)+os.pathsep+str(ROOT / "python")
    result = subprocess.run([sys.executable, "-u", "-c", """
import json,sys
from pathlib import Path
from app.services.su2_netgen_probe import prepare_domain
assert 'gmsh' not in sys.modules, 'CAD kernels must not share a process'
domain, audit = prepare_domain(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), .02, .3)
print('RESULT '+json.dumps(audit))
""", str(source), str(meta)], env=env, cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout+result.stderr
    return json.loads(next(line[7:] for line in result.stdout.splitlines() if line.startswith("RESULT ")))


def test_netgen_domain_retains_mm_scale_bores_and_independent_wall_names(tmp_path, cad_step):
    result = probe_domain(tmp_path, cad_step)
    assert result["source_solids"] == 5
    assert result["cad_unit_to_m"] == .001
    assert result["source_bounds_m"][5]-result["source_bounds_m"][4] == pytest.approx(.6, abs=1e-6)
    assert set(result["boundary_face_counts"]) == {
        "rocket", "canard_1", "canard_2", "canard_3", "canard_4", "farfield"}
    assert result["boundary_face_counts"]["farfield"] == 6
    assert result["apertures_sealed"] is False
    assert result["unknown_boundary_faces"] == 0
    assert np.allclose(result["source_masses_before_mm3"], result["source_masses_after_mm3"], rtol=1e-7)


def test_netgen_original_retains_eight_solids_and_asymmetric_canard_root(tmp_path):
    result = probe_domain(tmp_path, ROOT / "data/models/cohete_con_canards.step")
    assert result["source_solids"] == 8
    assert result["source_sha256"] == "013ceaed162cedb11c41109f139563b94a8c377ffa857df33c347fd9cdb96bfe"
    centers = np.asarray(result["canard_centers_mm"])
    assert centers[1, 0] == pytest.approx(-5.35224378, abs=1e-4)
    # Netgen's boolean produced a reversed disconnected component. Do not hide
    # its magnitude with max(0, signed_difference) or certify it as valid air.
    assert result["isolated_air_volume_m3"] > 0
    assert "air_component_signed_volumes_m3" in result
    assert len(result["air_component_signed_volumes_m3"]) == 2
    assert result["negative_air_components"] == 1


def test_netgen_probe_retains_numeric_frontier_and_real_tetrahedra(tmp_path, cad_step):
    name = "app.services.su2_netgen_probe"
    module = __import__(name, fromlist=["generate_probe"])
    assert hasattr(module, "generate_probe"), "Missing staged surface/volume probe"
    if not NETGEN_SITE.is_dir():
        pytest.skip("Local optional Netgen feasibility environment not installed")
    metadata = native_metadata(cad_step)
    meta = tmp_path / "mesh_metadata.json"
    meta.write_text(json.dumps(metadata))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(NETGEN_SITE)+os.pathsep+str(ROOT / "python")
    result = subprocess.run([sys.executable, "-u", "-c", """
import json,sys
from pathlib import Path
from app.services.su2_netgen_probe import generate_probe
generate_probe(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]), .02, .3)
""", str(cad_step), str(meta), str(tmp_path)], env=env, cwd=ROOT,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout+result.stderr
    surface = np.load(tmp_path / "netgen_frontier.npz", allow_pickle=False)
    volume = np.load(tmp_path / "netgen_volume.npz", allow_pickle=False)
    assert len(surface["triangles"]) > 100 and len(volume["tetrahedra"]) > 100
    assert volume["tetrahedra"].min() >= 0
    assert volume["tetrahedra"].max() < len(volume["points_native"])
    names = set(volume["marker_names"].tolist())
    assert names == {"rocket", "canard_1", "canard_2", "canard_3", "canard_4", "farfield"}
    assert len(volume["triangles"]) == len(volume["marker_ids"])
    assert not (tmp_path / "mesh.su2").exists(), "Probe is not integration or CFD acceptance"
