"""The CFD envelope must be filled, not merely capped over an internal void."""
from pathlib import Path
import gmsh
import pytest
from app.services.su2_step import load_step_geometry


@pytest.fixture(scope='module')
def filled_model():
    root=Path(__file__).resolve().parents[2]
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal',0)
        model=load_step_geometry(root/'data/models/cohete_cfd_cerrado.step',(0,0,0,0))
        yield model
    finally:
        gmsh.finalize()


def test_cfd_model_has_no_inner_shells_or_free_internal_surfaces(filled_model):
    solids=filled_model['solids']
    assert len(solids)==5
    assert len(filled_model['canard_tags'])==4
    faces=set()
    for _,tag in solids:
        loops,shells=gmsh.model.occ.getSurfaceLoops(tag)
        assert len(loops)==1, f'CFD component {tag} still contains {len(loops)-1} internal cavities'
        faces.update(map(int,shells[0]))
    assert faces=={t for _,t in gmsh.model.getEntities(2)}, 'Orphan internal faces remain'


def test_nose_interior_is_material_while_external_air_stays_air(filled_model):
    fixed=next(tag for _,tag in filled_model['solids'] if tag not in filled_model['canard_tags'])
    for point in ([0,0,.119],[0,0,.5],[0,0,.85],[0,0,.90],[0,0,.95],[0,0,.99]):
        assert gmsh.model.isInside(3,fixed,point)==1, f'Unfilled interior at {point}'
    for point in ([0,0,.10],[0,0,1.03],[.03,0,.5]):
        assert gmsh.model.isInside(3,fixed,point)==0
