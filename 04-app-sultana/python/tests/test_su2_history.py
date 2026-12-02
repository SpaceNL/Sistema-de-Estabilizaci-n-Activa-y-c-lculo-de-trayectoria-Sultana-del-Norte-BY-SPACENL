"""Distinguish optional log-zero maxima from invalid CFD solution data."""
from hashlib import sha256
import json

import pytest
from app.services import su2_case
from test_su2_services import converged_fixture_case


@pytest.mark.parametrize('column',['max[P]','max[U]','max[V]','max[W]'])
def test_optional_log_zero_omits_only_the_cell_and_preserves_csv_rows(tmp_path,column):
    path=tmp_path/'history.csv'
    path.write_text(f'Inner_Iter,rms[w],{column}\n0,-4,-inf\n1,-7,-8\n',encoding='utf-8')
    original=sha256(path.read_bytes()).hexdigest()
    rows=su2_case._history(tmp_path)
    assert rows==[{'Inner_Iter':0.,'rms[w]':-4.},{'Inner_Iter':1.,'rms[w]':-7.,column:-8.}]
    assert sha256(path.read_bytes()).hexdigest()==original


def test_history_metadata_preserves_log_zero_meaning_without_nonfinite_json(tmp_path):
    (tmp_path/'history.csv').write_text('Inner_Iter,max[V],rms[w]\n0,-inf,-4\n',encoding='utf-8')
    read=getattr(su2_case,'_history_data',None)
    assert callable(read),'Missing history metadata reader'
    rows,notes=read(tmp_path)
    assert rows==[{'Inner_Iter':0.,'rms[w]':-4.}]
    assert notes==[dict(row_index=0,column='max[V]',raw_log_value='-inf',linear_value=0.,kind='optional_log_zero')]
    json.dumps(notes,allow_nan=False)


@pytest.mark.parametrize('column,value',[
    ('max[V]','nan'),('max[V]','inf'),
    ('rms[w]','nan'),('rms[w]','inf'),('rms[w]','-inf'),
    ('CFx','nan'),('CFx','inf'),('CFx','-inf'),
    ('CMx','nan'),('CMx','inf'),('CMx','-inf'),
    ('unknown','nan'),('unknown','inf'),('unknown','-inf')])
def test_special_maximum_does_not_relax_other_nonfinite_checks(tmp_path,column,value):
    (tmp_path/'history.csv').write_text(f'Inner_Iter,{column}\n0,{value}\n',encoding='utf-8')
    with pytest.raises(ValueError,match='no finitos'):
        su2_case._history(tmp_path)


@pytest.mark.parametrize('omega,accepted',[('-7',True),('-3',False)])
def test_result_records_log_zero_without_promoting_unconverged_omega(tmp_path,omega,accepted):
    case=converged_fixture_case(tmp_path)
    path=case/'history.csv'
    text=path.read_text().replace('-7,-7,-7,-7,-7,-7',f'-7,-7,-7,-7,-7,{omega}')
    lines=text.splitlines()
    path.write_text(lines[0]+',"max[V]"\n'+'\n'.join(line+',-inf' for line in lines[1:])+'\n')
    original=sha256(path.read_bytes()).hexdigest()
    result=su2_case.parse_result(case)
    assert result.converged is accepted
    diagnostic=json.loads((case/'convergence_diagnostics.json').read_text())
    assert len(diagnostic['history_log_zero_diagnostics'])==10
    assert diagnostic['history_rows']==10
    assert diagnostic['residuals']['rms[w]']['passed'] is accepted
    assert sha256(path.read_bytes()).hexdigest()==original
