import importlib.util
from pathlib import Path


def test_benchmark_cannot_pass_from_failed_partial_or_unstable_execution():
    path=Path(__file__).resolve().parents[2]/'tools/verify_sst_flatplate.py'
    spec=importlib.util.spec_from_file_location('flatplate_gate',path)
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    gate=module.benchmark_execution_gate
    row={'rms[Rho]':-8.,'rms[RhoU]':-8.,'rms[RhoV]':-8.,'rms[RhoE]':-8.,'rms[k]':-8.,'rms[w]':-8.,'CD':.0028}
    rows=[{**row,'Inner_Iter':i} for i in range(6000)]
    assert gate({'status':'completed','returncode':0},rows,6000,True)['passed']
    assert not gate({'status':'inconclusive'},rows,6000,True)['passed']
    assert not gate({'status':'completed','returncode':0},rows[-1:],6000,True)['passed']
    assert not gate({'status':'completed','returncode':0},rows,6000,False)['passed']
    for r in rows[-500:]: r['CD']*=1.1
    assert not gate({'status':'completed','returncode':0},rows,6000,True)['passed']


def test_flatplate_boundary_pressures_follow_same_reynolds_freestream_as_solver():
    import math
    path=Path(__file__).resolve().parents[2]/'tools/verify_sst_flatplate.py'
    spec=importlib.util.spec_from_file_location('flatplate_inputs',path)
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    r=module.consistent_boundary_conditions()
    p=r['static_pressure_pa']; total=r['total_pressure_pa']
    assert math.isclose(total/p,1.008**3.5,rel_tol=1e-12)
    assert 114400<p<114500
    assert math.isclose(r['density_kg_m3']*r['speed_mps']/r['viscosity_pa_s'],5e6,rel_tol=1e-12)
