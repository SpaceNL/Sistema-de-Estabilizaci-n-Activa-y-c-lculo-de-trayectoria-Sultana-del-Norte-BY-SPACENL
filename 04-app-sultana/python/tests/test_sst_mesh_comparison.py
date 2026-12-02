"""A new point must neither invalidate proven IDs nor dilute convergence metrics."""
import importlib
import numpy as np
import pytest


def api(name):
    function=getattr(importlib.import_module('app.services.sst_trial_protocol'),name,None)
    assert callable(function),f'Missing {name}'
    return function


def test_diagnostic_interval_is_exactly_251_without_relaxing_acceptance_windows():
    assess=api('trial_history_comparability')
    rows=[{'Inner_Iter':i} for i in range(251)]
    assert assess(rows,rows,stage='diagnostic')['comparable']
    assert not assess(rows,rows)['comparable']
    assert not assess(rows,rows[:-1],stage='diagnostic')['comparable']
    assert not assess([{'Inner_Iter':i+1} for i in range(251)],rows,stage='diagnostic')['comparable']


def test_original_prefix_identity_is_exact_not_a_distance_weld():
    verify=api('retained_node_identity')
    source=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
    target=np.vstack((source,[.25,.25,.25]))
    assert verify(source,target)
    assert not verify(source,target[[1,0,2,3,4]])
    target[0,0]=1e-15
    assert not verify(source,target)
    assert not verify(source,source[:-1])


def test_global_metrics_include_new_node_even_when_native_rms_is_smaller():
    metrics=api('trial_residual_metrics')
    result=metrics(np.array([.1,.1,.1,.1,10.]),[0,4])
    assert result['squared_sum']==pytest.approx(100.04)
    assert result['maximum_abs']==10.
    assert result['region_squared_sum']==pytest.approx(100.01)
    control=metrics(np.array([4.,1.,1.,1.]),[0])
    classification=api('classify_mesh_diagnostic')(control,result,
        control_rms=.01,trial_rms=.001,control_diffusive=100.,trial_diffusive=1.,evidence_complete=True)
    assert classification['status']=='hypothesis-closed'
    assert classification['accepted'] is False


def test_local_diffusion_prediction_is_exact_and_never_promotes_acceptance():
    metrics=api('trial_residual_metrics')
    control=metrics(np.array([4.,1.,1.,1.]),[0])
    trial=metrics(np.full(5,.1),[0,4])
    assess=api('classify_mesh_diagnostic')
    result=assess(control,trial,control_rms=.01,trial_rms=.001,
        control_diffusive=100.,trial_diffusive=-10.,evidence_complete=True)
    assert result['status']=='requires-further-evidence'
    assert result['accepted'] is False
    result=assess(control,trial,control_rms=.01,trial_rms=.001,
        control_diffusive=100.,trial_diffusive=10.1,evidence_complete=True)
    assert result['status']=='hypothesis-closed'
    result=assess(control,trial,control_rms=.01,trial_rms=.001,
        control_diffusive=100.,trial_diffusive=1.,evidence_complete=False)
    assert result['status']=='inconclusive'


@pytest.mark.parametrize('region',[[5],[-1],[0,0],[],[0.5]])
def test_residual_region_invalid_ids_are_not_silently_cast_or_ignored(region):
    with pytest.raises(ValueError):
        api('trial_residual_metrics')(np.ones(5),region)
