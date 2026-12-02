"""A smaller integral residual from smaller cells is not improved convergence."""
import numpy as np
import pytest
from app.services import sst_trial_protocol as api


def test_median_dual_volume_of_unit_tetrahedron_is_one_twenty_fourth():
    p=np.array([[0.,0,0],[1.,0,0],[0,1.,0],[0,0,1.]])
    v=api.median_dual_volumes(p,np.array([[0,1,2,3]]))
    np.testing.assert_allclose(v,np.full(4,1/24),rtol=0,atol=1e-15)


def test_split_cells_do_not_dilute_residual_density():
    a=api.residual_density_metrics([1.,1.],[.5,.5],[0,1])
    b=api.residual_density_metrics([.5]*4,[.25]*4,[0,1,2,3])
    assert a['density_l2']==b['density_l2']==2.
    assert a['density_max']==b['density_max']==2.
    assert b['raw_rms']<a['raw_rms']


def test_weighted_density_norm_and_region_are_not_node_count_weighted():
    # Densities2 and4, volumes1 and3: weighted square mean=(4+48)/4=13.
    m=api.residual_density_metrics([2.,12.],[1.,3.],[1])
    assert m['density_l2']==pytest.approx(np.sqrt(13))
    assert m['region_density_l2']==4.
    assert m['density_max']==4.


@pytest.mark.parametrize('res,vol,region',[
    ([1],[0],[0]),([1],[float('nan')],[0]),([float('inf')],[1],[0]),
    ([1,2],[1],[0]),([1],[1],[.5]),([1],[1],[0,0]),([1],[1],[]),
])
def test_invalid_density_input_is_rejected(res,vol,region):
    with pytest.raises(ValueError):api.residual_density_metrics(res,vol,region)


def case(residual=1.,volume=.5,diffusive=100.,point=(.1,.2,.3)):
    return dict(metrics=api.residual_density_metrics([residual]*2,[volume]*2,[0,1]),
        anchor_m=list(point),anchor_diffusive=diffusive,anchor_dual_volume=volume,
        first_iteration=0,last_iteration=250,solver_sha256='a'*64,config_sha256='b'*64,
        step_sha256='c'*64,mesh_sha256='d'*64,cold_start=True,threads=2,evidence_complete=True)


def test_remesh_can_improve_at_same_physical_anchor_without_retaining_ids():
    a=case();b=case(residual=.1,volume=.25,diffusive=1.)
    b['mesh_sha256']='e'*64
    r=api.compare_cad_remesh(a,b,anchor_m=[.1,.2,.3])
    assert r['status']=='requires-further-evidence'
    assert all(r['checks'].values()) and r['accepted'] is False


def test_smaller_raw_residual_and_diffusion_do_not_hide_same_density():
    a=case();b=case(residual=.5,volume=.25,diffusive=50.)
    r=api.compare_cad_remesh(a,b,anchor_m=[.1,.2,.3])
    assert r['status']=='hypothesis-closed' and not r['accepted']


@pytest.mark.parametrize('change',[
    {'anchor_m':[.1,.2,.30001]}, {'last_iteration':249}, {'evidence_complete':False},
    {'config_sha256':'e'*64}, {'cold_start':False}, {'threads':1},
    {'anchor_dual_volume':0.}, {'solver_sha256':'invalid'},
])
def test_unverified_or_mismatched_remesh_diagnostic_is_inconclusive(change):
    a=case();b=case(residual=.1,volume=.25,diffusive=1.);b.update(change)
    r=api.compare_cad_remesh(a,b,anchor_m=[.1,.2,.3])
    assert r['status']=='inconclusive' and not r['accepted']
