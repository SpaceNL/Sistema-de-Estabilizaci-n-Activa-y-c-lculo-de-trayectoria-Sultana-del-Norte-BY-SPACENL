import importlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest


def api(name):
    assert importlib.util.find_spec('app.services.sst_trial_protocol'), 'Missing falsifiable trial protocol'
    return getattr(importlib.import_module('app.services.sst_trial_protocol'),name)


def test_trial_requires_one_change_and_a_falsifiable_claim():
    spec=dict(hypothesis='Shared relaxation freezes omega',evidence=['baseline.csv'],
        expected_effect='Update increases without balance deterioration',
        refutation='Omega worsens or error moves without regional improvement',
        metrics={'omega_rms':'native RMS','window':500},resource_estimate={'seconds':400,'solver_gb':2},
        initial_state='uniform cold')
    r=api('preregister_trial')({'CFL':2,'MAX_UPDATE':1},{'CFL':2,'MAX_UPDATE':2},spec)
    assert r['changed_variable']=='MAX_UPDATE'
    with pytest.raises(ValueError): api('preregister_trial')({'CFL':2,'MAX_UPDATE':1},{'CFL':3,'MAX_UPDATE':2},spec)
    with pytest.raises(ValueError): api('preregister_trial')({'CFL':2},{'CFL':3},{**spec,'refutation':''})
    with pytest.raises(ValueError): api('preregister_trial')({'CFL':2},{'CFL':3},{**spec,'resource_estimate':{'seconds':2000,'solver_gb':2}})


def test_failed_execution_does_not_refute_physics_and_moving_residual_does_not_pass():
    evaluate=api('classify_trial')
    assert evaluate(completed=False,mesh_valid=True,baseline_rms=.01,trial_rms=.02,
        dominant_moved=False,regional_improved=False)['status']=='inconclusive'
    assert evaluate(completed=True,mesh_valid=True,baseline_rms=.01,trial_rms=.02,
        dominant_moved=False,regional_improved=False)['status']=='hypothesis-closed'
    assert evaluate(completed=True,mesh_valid=True,baseline_rms=.01,trial_rms=.01,
        dominant_moved=True,regional_improved=False)['status']=='hypothesis-closed'


def test_instrumentation_equivalence_counts_ulps_and_rejects_nonfinite():
    a=np.array([1.,-1.,0.],dtype=np.float32)
    b=a.copy(); b[0]=np.nextafter(b[0],np.float32(2))
    assert api('compare_exported_fields')(a,b)['within_two_ulp']
    for _ in range(2): b[0]=np.nextafter(b[0],np.float32(2))
    assert not api('compare_exported_fields')(a,b)['within_two_ulp']
    with pytest.raises(ValueError): api('compare_exported_fields')(a,np.array([1.,np.nan,0.],dtype=np.float32))


def test_terminal_trial_comparison_rejects_500_against_1500_iterations():
    # A shorter run must not be classified as a failed physical hypothesis
    # merely because its early residual exceeds the control's later value.
    assess = getattr(importlib.import_module('app.services.sst_trial_protocol'),
                     'trial_history_comparability', None)
    assert callable(assess), 'Missing terminal-window comparability gate'
    control = [{'Inner_Iter': i} for i in range(1500)]
    short = [{'Inner_Iter': i} for i in range(500)]
    assert assess(control, short)['comparable'] is False


def test_trial_comparison_requires_matching_contiguous_terminal_windows():
    assess = getattr(importlib.import_module('app.services.sst_trial_protocol'),
                     'trial_history_comparability', None)
    assert callable(assess), 'Missing terminal-window comparability gate'
    control = [{'Inner_Iter': i} for i in range(1500)]
    same = [{'Inner_Iter': i} for i in range(1500)]
    assert assess(control, same)['comparable'] is True
    shifted = [{'Inner_Iter': i+500} for i in range(1500)]
    assert assess(control, shifted)['comparable'] is False
    sparse = [{'Inner_Iter': i*2} for i in range(1500)]
    assert assess(control, sparse)['comparable'] is False
    reset = [{'Inner_Iter': i % 500} for i in range(1500)]
    assert assess(control, reset)['comparable'] is False
    missing = [{} for _ in range(1500)]
    assert assess(control, missing)['comparable'] is False


def test_invalid_instrumentation_cannot_close_a_trial_even_if_omega_worsens():
    result = api('classify_trial')(completed=True, mesh_valid=True,
        baseline_rms=.01, trial_rms=.02, dominant_moved=True,
        regional_improved=False, instrumentation_valid=False)
    assert result['status'] == 'inconclusive'
    assert result['accepted'] is False


def test_report_cli_stops_inconclusive_before_reading_fields_for_short_trial(tmp_path):
    baseline, trial, output = (tmp_path/name for name in ('control','short','report'))
    for folder, count in ((baseline,1500),(trial,500)):
        folder.mkdir()
        (folder/'history.csv').write_text('Inner_Iter,rms[w]\n'+
            ''.join(f'{i},-3\n' for i in range(count)), encoding='utf-8')
    equivalence = tmp_path/'equivalence.json'
    equivalence.write_text(json.dumps({'local_causal_interpretation_enabled':True}),encoding='utf-8')
    root = Path(__file__).resolve().parents[2]
    completed = subprocess.run([sys.executable,str(root/'tools/report_sst_trial.py'),
        '--baseline',str(baseline),'--trial',str(trial),'--output',str(output),
        '--equivalence',str(equivalence)],cwd=root,capture_output=True,text=True,timeout=60)
    assert completed.returncode == 0, completed.stderr
    report = json.loads((output/'comparison.json').read_text())
    assert report['classification']['status'] == 'inconclusive'
    assert report['classification']['accepted'] is False
    assert report['history_comparability']['comparable'] is False


def test_report_cli_does_not_reuse_fixed_node_ids_after_remeshing(tmp_path):
    baseline, trial, output = (tmp_path/name for name in ('control','remeshed','report'))
    for folder, content in ((baseline,'mesh control'),(trial,'different mesh')):
        folder.mkdir()
        (folder/'history.csv').write_text('Inner_Iter,rms[w]\n'+
            ''.join(f'{i},-3\n' for i in range(1500)),encoding='utf-8')
        (folder/'mesh.su2').write_text(content,encoding='ascii')
    equivalence=tmp_path/'equivalence.json'
    equivalence.write_text(json.dumps({'local_causal_interpretation_enabled':True}),encoding='utf-8')
    root=Path(__file__).resolve().parents[2]
    completed=subprocess.run([sys.executable,str(root/'tools/report_sst_trial.py'),
        '--baseline',str(baseline),'--trial',str(trial),'--output',str(output),
        '--equivalence',str(equivalence)],cwd=root,capture_output=True,text=True,timeout=60)
    assert completed.returncode==0,completed.stderr
    report=json.loads((output/'comparison.json').read_text())
    assert report['classification']['status']=='inconclusive'
    assert report['fixed_node_mapping_compatible'] is False
