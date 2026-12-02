"""Conforming swept annulus control: analytical cylinder, NOT the rocket CAD.

Radial/axial/angular blocks share nodes and one consistent six-tet split.
This avoids averaged-normal extrusion at a root, but does not solve root or
gap topology. It must never be substituted for the approved rocket volume.
"""
from hashlib import sha256
import math

import numpy as np


def cylinder_layer_pilot(*,radius_m,length_m,outer_radius_m,first_height_m,
                         normal_layers,growth,angular_segments,axial_segments,outer_rings):
    scalars=(radius_m,length_m,outer_radius_m,first_height_m,growth)
    if any(isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or v<=0 for v in scalars):
        raise ValueError('Piloto cilíndrico: dimensiones SI positivas y finitas requeridas')
    counts=(normal_layers,angular_segments,axial_segments,outer_rings)
    if (any(type(v) is not int for v in counts) or not 1<=normal_layers<=24
            or angular_segments<8 or axial_segments<1 or outer_rings<1 or not 1<=growth<=1.5):
        raise ValueError('Piloto cilíndrico: discretización inválida')
    layer_offsets=np.r_[0.,np.cumsum(first_height_m*growth**np.arange(normal_layers))]
    available=outer_radius_m-radius_m
    if available<=layer_offsets[-1]:
        raise ValueError('Piloto cilíndrico: el volumen exterior no contiene las capas')
    nr=normal_layers+outer_rings
    if nr*axial_segments*angular_segments*6>1_000_000:
        raise ValueError('Piloto cilíndrico: supera el perfil portátil de un millón de tetraedros')
    offsets=np.r_[layer_offsets,np.geomspace(layer_offsets[-1],available,outer_rings+1)[1:]]
    radii=radius_m+offsets
    theta=np.arange(angular_segments)*2*math.pi/angular_segments
    z=np.linspace(0.,length_m,axial_segments+1)
    rr,zz,tt=np.meshgrid(radii,z,theta,indexing='ij')
    points=np.column_stack((rr.ravel()*np.cos(tt.ravel()),rr.ravel()*np.sin(tt.ravel()),zz.ravel()))
    def node(r,a,t):
        return (r*(axial_segments+1)+a)*angular_segments+t%angular_segments
    r,a,t=np.meshgrid(np.arange(nr),np.arange(axial_segments),np.arange(angular_segments),indexing='ij')
    r,a,t=r.ravel(),a.ravel(),t.ravel()
    hexa=np.column_stack((node(r,a,t),node(r+1,a,t),node(r+1,a+1,t),node(r,a+1,t),
                          node(r,a,t+1),node(r+1,a,t+1),node(r+1,a+1,t+1),node(r,a+1,t+1)))
    split=np.array(((0,1,2,6),(0,2,3,6),(0,3,7,6),(0,7,4,6),(0,4,5,6),(0,5,1,6)))
    cells=hexa[:,split].reshape(-1,4)
    xyz=points[cells]
    volume=np.linalg.det(xyz[:,1:]-xyz[:,:1])/6
    if not np.isfinite(volume).all() or np.any(volume==0):
        raise ValueError('Piloto cilíndrico: tetraedro degenerado')
    # Orientation only; topology is prescribed and no node is relocated.
    inverted=np.flatnonzero(volume<0)
    cells[inverted,0],cells[inverted,1]=cells[inverted,1].copy(),cells[inverted,0].copy()
    import pyvista as pv
    from app.services.su2_diagnostics import _tetra_sicn
    from app.services.su2_surface_audit import audit_surface
    grid=pv.UnstructuredGrid(np.column_stack((np.full(len(cells),4),cells)).ravel(),
                             np.full(len(cells),pv.CellType.TETRA),points)
    quality=np.asarray(_tetra_sicn(grid))
    grid.cell_data['minSICN']=quality
    faces=np.sort(cells[:,[[0,1,2],[0,1,3],[0,2,3],[1,2,3]]].reshape(-1,3),axis=1)
    faces,multiplicity=np.unique(faces,axis=0,return_counts=True)
    boundary=faces[multiplicity==1]
    audit=audit_surface(points,boundary)
    vertex_radii=np.hypot(points[:,0],points[:,1])
    interface_r=radius_m+layer_offsets[-1]
    interface=np.all(np.isclose(vertex_radii[faces],interface_r,rtol=0,atol=1e-13*outer_radius_m),axis=1)
    conforming=(int(interface.sum())==2*angular_segments*axial_segments and np.all(multiplicity[interface]==2))
    valid=bool(conforming and np.all(multiplicity<=2) and np.isfinite(quality).all()
               and np.all(quality>=1e-6) and audit['valid'] and audit['intersection_scan_complete'])
    return grid,dict(valid=valid,diagnostic_only=True,full_rocket_volume_ready=False,
        physical_validation=False,geometry='Analytical faceted annular cylinder segment, not rocket STEP',
        first_radial_node_spacing_m=float(radii[1]-radii[0]),
        first_spacing_is_yplus_measurement=False,normal_layers=normal_layers,growth=growth,
        layer_total_thickness_m=float(layer_offsets[-1]),
        base_contour_sha256=sha256(points[:(axial_segments+1)*angular_segments].tobytes()).hexdigest(),
        faceted_cylinder_sagitta_m=radius_m*(1-math.cos(math.pi/angular_segments)),
        outer_interface_conforming=bool(conforming),interface_triangles=int(interface.sum()),
        min_sicn=float(quality.min()),tetrahedra=len(cells),nodes=len(points),
        tetrahedral_volume_m3=float(np.abs(volume).sum()),frontier=audit,
        limitations=['No canard roots, gaps or other-solid collision test in this analytical control',
                     'Positive tetrahedra and matched interface do not certify full rocket meshing',
                     'Linear base facets approximate the circle; node radii do not eliminate chord error'])
