"""Real retained mesh regression: connected selection, not a larger blind star."""
from hashlib import sha256
import importlib
from pathlib import Path
import numpy as np
import pytest
from app.services.su2_diagnostics import _read_exported_mesh


@pytest.fixture(scope='module')
def retained():
    path=Path(__file__).resolve().parents[2]/'out/sst-next-20261020/refined-observation-on-251/mesh.su2'
    if not path.is_file():
        pytest.skip("Archived retained-mesh fixture is unavailable in this checkout")
    assert sha256(path.read_bytes()).hexdigest()=='6e7728a10e882b1b048d972d88806132998d2e17c053e5b5143abaed4a1ede51'
    points,cells,*_=_read_exported_mesh(path)
    return points,cells,np.array([.07469801401958409,-.0007992287186405994,-.025477467171116135])


def select():
    module=importlib.util.find_spec('app.services.su2_local_cavity')
    assert module is not None,'Missing bounded connected cavity selector'
    return importlib.import_module('app.services.su2_local_cavity').select_conforming_cavity


def test_retained_region_closes_111_254_277_without_editing_coordinates(retained):
    p,c,seed=retained
    digest=sha256(p.tobytes()+c.tobytes()).hexdigest()
    mask,report=select()(p,c,wall_node=7814,air_node=41742,seed=seed)
    assert [row['tetrahedra'] for row in report['steps']]==[111,254,277]
    assert int(mask.sum())==277
    assert report['frontier']['triangles']==202
    assert report['frontier']['valid'] and report['frontier']['intersection_scan_complete']
    assert report['face_connected_components']==1
    assert report['seed_original_cell']==121312
    assert report['seed_strictly_inside']
    assert sha256(p.tobytes()+c.tobytes()).hexdigest()==digest


@pytest.mark.parametrize('limits',[dict(maximum_expansions=0),dict(maximum_tetrahedra=100)])
def test_resource_or_topology_failure_never_silently_expands_further(retained,limits):
    p,c,seed=retained
    with pytest.raises(ValueError):
        select()(p,c,wall_node=7814,air_node=41742,seed=seed,**limits)


def test_outside_air_seed_is_not_replaced_by_another_point(retained):
    p,c,_=retained
    with pytest.raises(ValueError,match='seed'):
        select()(p,c,wall_node=7814,air_node=41742,seed=np.array([100.,100,100]))


@pytest.mark.parametrize('cells',[
    [[.9,1,2,3]],[[0.,1.,2.,3.]],[[True,True,True,True]],
    [[0,1,2,2**64]],np.array([[0,1,2,2**64-1]],dtype=np.uint64),
])
def test_invalid_connectivity_is_never_coerced_to_original_node_ids(cells):
    points=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
    with pytest.raises(ValueError):
        select()(points,cells,wall_node=0,air_node=1,seed=np.array([.2,.2,.2]))
