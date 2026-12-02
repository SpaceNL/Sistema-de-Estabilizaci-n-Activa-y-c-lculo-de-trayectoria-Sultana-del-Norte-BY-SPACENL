"""Catch false certainty from incomplete windows, compound trials or missing fluxes."""
import importlib
import numpy as np
import pytest


def api(name):
    function = getattr(importlib.import_module('app.services.su2_sufficiency'), name, None)
    assert callable(function), f'Missing diagnostic: {name}'
    return function


def test_window_indicator_includes_trend_and_quantiles_without_confidence_claim():
    rows = [{'CFx': float(i)} for i in range(1000)]
    q = api('history_diagnostics')(rows)['quantities']['CFx']
    assert q['last_window'].get('p05') == pytest.approx(524.95)
    assert q['last_window']['p95'] == pytest.approx(974.05)
    assert q['last_window']['linear_trend_over_window_abs'] == pytest.approx(500.)
    assert q['drift_abs'] == pytest.approx(500.)
    assert q['iteration_indicator_abs'] == pytest.approx(500.)
    assert q['indicator_is_confidence_interval'] is False


def test_sparse_or_reset_iteration_windows_are_inconclusive():
    rows = [{'Inner_Iter': i * 2, 'CFx': 1.} for i in range(1000)]
    assert api('history_diagnostics')(rows)['quantities']['CFx']['iteration_indicator_abs'] is None
    rows = [{'Inner_Iter': i % 500, 'CFx': 1.} for i in range(1000)]
    assert api('history_diagnostics')(rows)['quantities']['CFx']['iteration_indicator_abs'] is None
    assert api('history_diagnostics')([{'CFx': 1.}]*999)['quantities']['CFx']['iteration_indicator_abs'] is None


def test_scheme_change_inside_final_windows_is_inconclusive():
    rows=[{'Inner_Iter':i,'CFx':1.} for i in range(1000)]
    report=api('history_diagnostics')(rows,scheme_ids=['first']*750+['second']*250)
    assert report['quantities']['CFx']['iteration_indicator_abs'] is None


def test_discrete_mass_balance_requires_fluxes_and_uses_both_normalizations():
    r = api('mass_balance_diagnostics')([-1., 1.02], density=2., speed=3., area=4., force_budget=.9)
    assert r['net_mass_flux_kg_s'] == pytest.approx(.02)
    assert r['throughflow_normalized'] == pytest.approx(.02 / 1.01)
    assert r['body_scale_normalized'] == pytest.approx(.02 / 24.)
    assert r['momentum_scale_n'] == pytest.approx(.06)
    assert r['budget_check'] is True
    assert r['is_force_error_bound'] is False
    assert api('mass_balance_diagnostics')(None, density=2., speed=3., area=4., force_budget=.9)['budget_check'] is None
    assert api('mass_balance_diagnostics')([0.,0.], density=2., speed=3., area=4., force_budget=.9)['budget_check'] is None
    with pytest.raises(ValueError):
        api('mass_balance_diagnostics')([np.nan], density=2., speed=3., area=4., force_budget=.9)


def test_comparison_budget_is_allocation_not_measured_uncertainty():
    r = api('comparison_budget')(drag_reference_n=.0283900783, length_m=.902)
    assert r['per_design_n'] == pytest.approx(.00035487597875)
    assert r['per_source_n'] == pytest.approx(.00007097519575)
    assert r['regression_force_n'] == pytest.approx(.0000035487597875)
    assert r['regression_moment_nm'] == pytest.approx(.000003200981328325)
    assert r['measured_uncertainty_n'] is None
