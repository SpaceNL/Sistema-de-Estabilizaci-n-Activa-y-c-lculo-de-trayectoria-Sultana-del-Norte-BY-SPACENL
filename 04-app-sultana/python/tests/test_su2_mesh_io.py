from hashlib import sha256
import importlib
import numpy as np
import pytest
from app.services.su2_diagnostics import _read_exported_mesh


def writer():
    spec=importlib.util.find_spec('app.services.su2_mesh_io')
    assert spec is not None,'Missing lossless guarded SU2 export'
    return importlib.import_module('app.services.su2_mesh_io').write_su2_mesh


def arrays():
    return (np.array([[.12345678912345678,-0.,0],[1.234567891234567,0,0],[0,1,0],[0,0,1]]),
        np.array([[0,1,2,3]]),np.array([[0,1,2],[0,1,3],[0,2,3],[1,2,3]]),
        np.array(['rocket']*4),['rocket'])


def test_su2_export_roundtrips_original_double_coordinates_and_labels(tmp_path):
    p,c,t,l,names=arrays();path=tmp_path/'malla exacta.su2'
    writer()(path,p,c,t,l,names)
    observed=_read_exported_mesh(path)
    for expected,actual in zip((p,c,t,l),observed[:4]):
        np.testing.assert_array_equal(actual,expected)
    assert observed[4]==names
    assert np.signbit(observed[0][0,1])


def test_existing_mesh_is_never_overwritten(tmp_path):
    path=tmp_path/'mesh.su2';path.write_bytes(b'original user mesh')
    before=sha256(path.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        writer()(path,*arrays())
    assert sha256(path.read_bytes()).hexdigest()==before


@pytest.mark.parametrize('problem',['nan','index','marker'])
def test_invalid_export_does_not_create_solver_input(tmp_path,problem):
    p,c,t,l,names=arrays()
    if problem=='nan':p[0,0]=np.nan
    if problem=='index':c[0,0]=99
    if problem=='marker':l[0]='other'
    path=tmp_path/'mesh.su2'
    with pytest.raises(ValueError):writer()(path,p,c,t,l,names)
    assert not path.exists()
