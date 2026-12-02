"""Read-only numerical evidence. These reports do not accept or heal a case."""
from pathlib import Path
from hashlib import sha256
import json
import re
import numpy as np


def local_residual_capture_config(text: str) -> str:
    """Add native evidence to a cold run without changing numerical controls."""
    from app.services.su2_sufficiency import parse_config
    config = parse_config(text)
    if config.get('RESTART_SOL', 'NO') != 'NO':
        raise ValueError('Local residual capture requires a cold run, not a restart')
    # MAX_RES would add -inf=log10(0) for initially zero transverse residuals.
    # The omega-only native field provides the needed MAX without poisoning a
    # strict history reader with unrelated zero-equation logarithms.
    additions = {'HISTORY_OUTPUT': ('MAX_DISSIPATION', 'LINSOL', 'CFL_NUMBER'),
                 'VOLUME_OUTPUT': ('RESIDUAL',)}
    for key, extra in additions.items():
        values = [v.strip() for v in config.get(key, '').strip('()').split(',') if v.strip()]
        values.extend(v for v in extra if v not in values)
        line = f'{key}= ({", ".join(values)})'
        if key in config:
            text = re.sub(rf'^\s*{key}\s*=.*$', line, text, flags=re.M)
        else:
            text += '\n' + line + '\n'
    if 'RESTART_SOL' not in config:
        text += '\nRESTART_SOL= NO\n'
    return text


def omega_rejection_readout(local: dict, *, native_rms: float, native_max: float) -> dict:
    """Explain a native rejection without confusing clipping or field peaks with proof."""
    residual=local.get('omega')
    if not residual or not all(np.isfinite(v) and v>=0 for v in (native_rms,native_max)):
        raise ValueError('Missing finite native/local omega evidence')
    if not (np.isclose(residual['exported_node_rms'],native_rms,rtol=1e-6,atol=1e-14)
            and np.isclose(residual['max_abs_residual'],native_max,rtol=1e-6,atol=1e-14)):
        raise ValueError('Exported and native omega residuals do not correspond')
    associated=sum(n['squared_residual_share'] for n in residual['dominant_nodes']
        if ((n.get('k') is not None and n['k']<=1.001e-10)
            or (n.get('omega') is not None and n['omega']<=1.001e-4)))
    isolated=[n for n in residual['dominant_nodes']
        if local.get('fluid_stencils',{}).get(str(n.get('point_id')),{}).get('fluid_component_nodes')==1]
    return dict(diagnostic_only=True,rejection_equation='omega' if native_rms>1e-6 else None,
                criterion=1e-6,native_rms=native_rms,native_max=native_max,
                native_exported_correspondence=True,
                sst_floor_squared_residual_share_at_least=float(associated),
                isolated_fluid_stencil_point_ids=[n['point_id'] for n in isolated],
                isolated_fluid_stencil_squared_residual_share_at_least=float(sum(n['squared_residual_share'] for n in isolated)),
                floor_association_is_not_causal_proof=True,numerical_correction_proven=False)


def refine_interior_tetra_stars(points, tetrahedra, boundary_triangles, point_ids):
    """Subdivide selected tetra interiors, retaining every original point and face.

    Four children replace each selected tetra by inserting its centroid. Every
    original face remains one unchanged face, so no hanging faces are introduced.
    Quality and complete frontier audits are still mandatory after this operation.
    """
    points=np.asarray(points,dtype=float); cells=np.asarray(tetrahedra,dtype=np.int64)
    boundary=np.asarray(boundary_triangles,dtype=np.int64)
    selected=np.asarray(point_ids,dtype=np.int64)
    if (points.ndim!=2 or points.shape[1]!=3 or cells.ndim!=2 or cells.shape[1]!=4
            or not np.isfinite(points).all() or not len(selected)
            or np.any(selected<0) or np.any(selected>=len(points))
            or np.intersect1d(selected,np.unique(boundary)).size):
        raise ValueError('Refinement requires valid interior point IDs')
    chosen=np.any(np.isin(cells,selected),axis=1)
    if not chosen.any(): raise ValueError('No tetrahedra incident to interior point IDs')
    refined=[]; added=[]
    for cell in cells[chosen]:
        index=len(points)+len(added); added.append(points[cell].mean(axis=0))
        for vertex in range(4):
            child=cell.copy(); child[vertex]=index; refined.append(child)
    new_points=np.vstack((points,added))
    new_cells=np.vstack((cells[~chosen],refined))
    return new_points,new_cells,dict(diagnostic_only=True,kind='tetra-centroid-1-to-4',
        selected_interior_point_ids=selected.tolist(),subdivided_tetrahedra=int(chosen.sum()),
        added_interior_points=len(added),all_original_points_exactly_retained=True,
        all_original_tetra_faces_exactly_retained=True)


def fluid_stencil_report(tetrahedra, wall_triangles, point_ids) -> dict:
    """Connectivity of unknowns after excluding Dirichlet viscous wall nodes."""
    cells=np.asarray(tetrahedra,dtype=np.int64)
    walls=set(np.unique(np.asarray(wall_triangles,dtype=np.int64)).tolist())
    adjacency={}
    for a,b in np.unique(np.sort(cells[:,[[0,1],[0,2],[0,3],[1,2],[1,3],[2,3]]].reshape(-1,2),axis=1),axis=0):
        a,b=int(a),int(b)
        adjacency.setdefault(a,set()).add(b); adjacency.setdefault(b,set()).add(a)
    component={}; sizes={}; result={}
    for requested in point_ids:
        index=int(requested)
        if index in walls: raise ValueError('Fluid stencil requires an interior/fluid point')
        if index not in adjacency: raise ValueError('Fluid stencil point is absent from tetrahedra')
        if index not in component:
            reached={index}; pending=[index]
            while pending:
                current=pending.pop()
                for neighbor in adjacency[current]-walls-reached:
                    reached.add(neighbor); pending.append(neighbor)
            for node in reached: component[node]=index
            sizes[index]=len(reached)
        neighbors=adjacency[index]
        result[str(index)]=dict(fluid_edge_neighbors=len(neighbors-walls),
            wall_edge_neighbors=len(neighbors & walls),fluid_component_nodes=sizes[component[index]],
            all_edge_neighbors_are_wall=not bool(neighbors-walls),
            interpretation='Mesh edge graph of fluid unknowns; association, not a complete discrete operator proof')
    return result


def connect_interior_fluid_stencils(points, tetrahedra, boundary_triangles, wall_triangles, point_ids):
    """Connect isolated fluid stencils by conformally splitting interior face corridors.

    A selected interior face gets ONE shared centroid; both owner tetrahedra fan
    from their own interior centroid to the same three face triangles. Unsplit
    faces stay intact, including every external named boundary triangle.
    """
    from collections import deque
    points=np.asarray(points,dtype=float); cells=np.asarray(tetrahedra,dtype=np.int64)
    walls=set(np.unique(np.asarray(wall_triangles,dtype=np.int64)).tolist())
    boundary={tuple(sorted(map(int,f))) for f in boundary_triangles}
    targets=set(map(int,point_ids))
    if not targets or targets & walls: raise ValueError('Corridors require interior target nodes')
    adjacency={}; owners={}; cell_faces=[]
    face_indices=((0,1,2),(0,1,3),(0,2,3),(1,2,3))
    for i,cell in enumerate(cells):
        for a in cell:
            adjacency.setdefault(int(a),set()).update(int(b) for b in cell if b!=a)
        faces=[tuple(sorted(int(cell[j]) for j in face)) for face in face_indices]
        cell_faces.append(faces)
        for face in faces: owners.setdefault(face,[]).append(i)
    if any(len(value)>2 for value in owners.values()): raise ValueError('Nonmanifold input tetrahedra')
    unseen=set(adjacency)-walls; components=[]
    while unseen:
        seed=min(unseen); reached={seed}; pending=[seed]; unseen.remove(seed)
        while pending:
            current=pending.pop()
            for neighbor in adjacency[current] & unseen:
                unseen.remove(neighbor); reached.add(neighbor); pending.append(neighbor)
        components.append(reached)
    candidates=[c for c in components if not c & targets]
    if not candidates: raise ValueError('No independent main fluid component')
    main=max(candidates,key=lambda c:(len(c),-min(c)))
    selected_faces=set(); corridors=[]
    for target in sorted(targets):
        starts=np.flatnonzero(np.any(cells==target,axis=1)).tolist()
        if not starts: raise ValueError('Interior target absent from mesh')
        previous={i:None for i in starts}; queue=deque(starts); finish=None
        while queue:
            current=queue.popleft()
            if main.intersection(map(int,cells[current])):
                finish=current; break
            for face in sorted(cell_faces[current]):
                pair=owners[face]
                if len(pair)!=2 or face in boundary: continue
                neighbor=pair[0] if pair[1]==current else pair[1]
                if neighbor not in previous:
                    previous[neighbor]=(current,face); queue.append(neighbor)
        if finish is None: raise ValueError('No conformal interior face corridor to main fluid mesh')
        path=[]
        while previous[finish] is not None:
            parent,face=previous[finish]; path.append(face); selected_faces.add(face); finish=parent
        corridors.append(dict(target=target,interior_faces=[list(f) for f in reversed(path)]))
    if not selected_faces: raise ValueError('No interior face refinement required')
    affected=sorted({i for face in selected_faces for i in owners[face]})
    added=[]; face_nodes={}
    for face in sorted(selected_faces):
        face_nodes[face]=len(points)+len(added); added.append(points[list(face)].mean(axis=0))
    new_cells=[]
    for index in affected:
        center=len(points)+len(added); added.append(points[cells[index]].mean(axis=0))
        for face in cell_faces[index]:
            triangles=([face] if face not in face_nodes else
                       [(face[0],face[1],face_nodes[face]),(face[1],face[2],face_nodes[face]),
                        (face[2],face[0],face_nodes[face])])
            for triangle in triangles:
                child=[center,*triangle]
                xyz=np.array([points[v] if v<len(points) else added[v-len(points)] for v in child])
                determinant=float(np.linalg.det(xyz[1:]-xyz[0]))
                if determinant==0 or not np.isfinite(determinant): raise ValueError('Degenerate corridor child tetrahedron')
                if determinant<0: child[1],child[2]=child[2],child[1]
                new_cells.append(child)
    keep=np.ones(len(cells),dtype=bool); keep[affected]=False
    refined=np.vstack((cells[keep],np.asarray(new_cells,dtype=np.int64)))
    refined_points=np.vstack((points,added))
    # Independently check graph reachability to an ORIGINAL node in the main
    # component; the number of newly added neighbors alone is not sufficient.
    edges={}
    for cell in refined:
        for a in cell:
            if int(a) not in walls:
                edges.setdefault(int(a),set()).update(int(b) for b in cell if b!=a and int(b) not in walls)
    for target in targets:
        reached={target}; pending=[target]
        while pending:
            current=pending.pop()
            for neighbor in edges[current]-reached: reached.add(neighbor); pending.append(neighbor)
        if not reached & main: raise ValueError('Corridor did not connect target to original main fluid component')
    return refined_points,refined,dict(diagnostic_only=True,kind='shared-interior-face-corridor',
        target_nodes=sorted(targets),corridors=corridors,split_interior_faces=[list(f) for f in sorted(selected_faces)],
        shared_face_nodes=len(face_nodes),subdivided_tetrahedra=len(affected),added_interior_points=len(added),
        all_original_points_exactly_retained=True,all_external_faces_exactly_retained=True,
        connected_to_original_main_fluid_component=True,original_main_fluid_component_nodes=len(main))


def _tetra_sicn(mesh):
    """Historical previews lack quality arrays; recompute, without moving nodes."""
    if 'minSICN' in mesh.cell_data: return np.asarray(mesh.cell_data['minSICN'])
    import gmsh
    import pyvista as pv
    if not np.all(mesh.celltypes == pv.CellType.TETRA):
        raise ValueError('Diagnóstico: malla no tetraédrica')
    if gmsh.isInitialized(): raise RuntimeError('Diagnóstico requiere una sesión Gmsh independiente')
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal',0)
        gmsh.option.setNumber('General.NumThreads',1)
        gmsh.model.add('quality evidence'); gmsh.model.addDiscreteEntity(3,1)
        gmsh.model.mesh.addNodes(3,1,np.arange(1,mesh.n_points+1),mesh.points.ravel())
        gmsh.model.mesh.addElementsByType(1,4,np.arange(1,mesh.n_cells+1),mesh.cells.reshape(-1,5)[:,1:].ravel()+1)
        return gmsh.model.mesh.getElementQualities(np.arange(1,mesh.n_cells+1),'minSICN')
    finally: gmsh.finalize()


def _read_exported_mesh(path: Path):
    """Strict reader for the global linear 3D SU2 meshes exported by Gmsh."""
    lines=iter(line.strip() for line in path.read_text(encoding='utf-8').splitlines()
               if line.strip() and not line.lstrip().startswith('%'))
    points=tetrahedra=None; triangles=[]; labels=[]; names=[]; dimension=None
    def entry(line):
        key,value=line.split('=',1)
        return key.strip(),value.strip()
    for line in lines:
        key,value=entry(line)
        if key=='NDIME': dimension=int(value)
        elif key=='NELEM':
            tetrahedra=[]
            for _ in range(int(value)):
                row=[int(v) for v in next(lines).split()]
                if row[0]!=10 or len(row) not in (5,6): raise ValueError('Diagnóstico: elemento SU2 no tetraédrico lineal')
                tetrahedra.append(row[1:5])
        elif key=='NPOIN':
            count=int(value.split()[0]); rows={}
            for _ in range(count):
                row=next(lines).split()
                if len(row)!=4: raise ValueError('Diagnóstico: nodo SU2 inválido')
                index=int(row[3])
                if index in rows: raise ValueError('Diagnóstico: índice SU2 duplicado')
                rows[index]=[float(v) for v in row[:3]]
            if set(rows)!=set(range(count)): raise ValueError('Diagnóstico: índices SU2 incompletos')
            points=np.asarray([rows[i] for i in range(count)],dtype=float)
        elif key=='NMARK':
            for _ in range(int(value)):
                tag,name=entry(next(lines)); count_key,count=entry(next(lines))
                if tag!='MARKER_TAG' or count_key!='MARKER_ELEMS' or name in names:
                    raise ValueError('Diagnóstico: marcador SU2 ausente o duplicado')
                names.append(name)
                for _ in range(int(count)):
                    row=[int(v) for v in next(lines).split()]
                    if row[0]!=5 or len(row) not in (4,5): raise ValueError('Diagnóstico: frontera SU2 no triangular')
                    triangles.append(row[1:4]); labels.append(name)
        else: raise ValueError(f'Diagnóstico: sección SU2 no admitida {key}')
    if dimension!=3 or points is None or tetrahedra is None or not triangles:
        raise ValueError('Diagnóstico: malla SU2 incompleta')
    cells=np.asarray(tetrahedra,dtype=np.int64).reshape(-1,4)
    triangles=np.asarray(triangles,dtype=np.int64).reshape(-1,3)
    if (not np.isfinite(points).all() or np.any(cells<0) or np.any(cells>=len(points))
            or np.any(triangles<0) or np.any(triangles>=len(points))):
        raise ValueError('Diagnóstico: coordenadas o conectividad SU2 inválidas')
    return points,cells,triangles,np.asarray(labels),names


def _serialized_frontier_signature(points, triangles, labels):
    from app.services.su2_step import mesh_fingerprint
    used,inverse=np.unique(triangles,return_inverse=True)
    # Gmsh's inspected SU2 files use 16 significant digits. Match ONLY that
    # output serialization; no tolerance welding, rounding repair or node edit.
    serialized=np.array([[float(format(v,'.16g')) for v in row] for row in np.asarray(points)[used]])
    names=sorted(set(str(v) for v in labels)); index={name:i for i,name in enumerate(names)}
    digest=mesh_fingerprint(serialized,np.empty((0,4),dtype=np.int64),inverse.reshape(-1,3),
                            [index[str(v)] for v in labels])
    return sha256((json.dumps(names)+digest).encode()).hexdigest()


def audit_exported_mesh(path: Path, *, retained_path: Path | None = None, z_mid: float | None = None,
                        expected_markers=('rocket','canard_1','canard_2','canard_3','canard_4','farfield')) -> dict:
    """Audit the actual reused solver input, not historical acceptance flags."""
    import pyvista as pv
    from app.services.su2_step import verify_volume_frontier
    from app.services.su2_surface_audit import audit_surface
    points,cells,triangles,labels,names=_read_exported_mesh(path)
    if set(names)!=set(expected_markers): raise ValueError('Diagnóstico: identidades de marcadores SU2 incompatibles')
    topology=verify_volume_frontier(cells,triangles)
    surface=audit_surface(points,triangles,np.full(len(triangles),-1,dtype=np.int64))
    mesh=pv.UnstructuredGrid(np.column_stack((np.full(len(cells),4),cells)).ravel(),
                             np.full(len(cells),pv.CellType.TETRA,dtype=np.uint8),points)
    quality=_tetra_sicn(mesh)
    quality_valid=bool(len(quality)) and bool(np.isfinite(quality).all()) and float(np.min(quality))>=1e-6
    retained_match=None
    if retained_path and retained_path.is_file():
        if z_mid is None or not np.isfinite(z_mid): raise ValueError('Diagnóstico: falta transformación CAD de la frontera retenida')
        with np.load(retained_path,allow_pickle=False) as old:
            original=old['points_m']
            body=np.column_stack((original[:,2]-z_mid,original[:,1],-original[:,0]))
            retained_match=(_serialized_frontier_signature(body,old['triangles'],old['marker_names'][old['marker_ids']])
                            == _serialized_frontier_signature(points,triangles,labels))
    return dict(valid=bool(topology['valid'] and surface['valid'] and quality_valid and retained_match is not False),
                mesh_sha256=sha256(path.read_bytes()).hexdigest(),markers=names,
                volume_frontier=topology,surface=surface,min_sicn=float(np.min(quality)) if len(quality) else None,
                quality_valid=quality_valid,retained_frontier_match=retained_match,
                retained_comparison='coordinates/connectivity/named markers at Gmsh SU2 16-digit output precision; no mesh edits',
                coordinate_frame='body SI; CAD face IDs unavailable in SU2 format')


def local_residual_report(volume_path: Path, surface_path: Path | None, *, count: int = 12,
                          mesh_path: Path | None = None) -> dict:
    import pyvista as pv
    field = pv.read(volume_path)
    if isinstance(field, pv.MultiBlock): field=field.combine()
    for data in (field.point_data,field.cell_data):
        for name,values in data.items():
            if np.issubdtype(np.asarray(values).dtype,np.number) and not np.isfinite(values).all():
                raise ValueError(f'Diagnóstico: campo {name} no finito')
    report=dict(volume=str(volume_path),coordinate_frame='body SI, +X nose',diagnostic_only=True,
                omega=None,k_residual=None,field_minima={})
    for name in ('Omega','Turb_Kin_Energy'):
        if name in field.point_data: report['field_minima'][name]=float(np.min(field[name]))
    residual_name=next((n for n in ('Residual_Omega','Residual_omega') if n in field.point_data),None)
    if 'Omega' in field.point_data:
        index=int(np.argmax(field['Omega']))
        report['omega_field_maximum']=dict(point_id=index,value=float(field['Omega'][index]),
            coordinates_body_m=field.points[index].tolist(),
            equation_residual=float(field[residual_name][index]) if residual_name else None)
    if residual_name:
        values=np.asarray(field[residual_name],dtype=np.float64)
        maximum=float(np.max(np.abs(values)))
        weights=(values/maximum)**2 if maximum else np.zeros_like(values)
        total=float(weights.sum())
        ids=np.argsort(np.abs(values))[::-1][:count]
        surface=pv.read(surface_path) if surface_path and surface_path.is_file() else None
        closest=surface.find_closest_cell(field.points[ids],return_closest_point=True)[1] if surface else None
        mesh=pv.read(mesh_path) if mesh_path and mesh_path.is_file() else None
        qualities=_tetra_sicn(mesh) if mesh is not None else None
        if qualities is not None:
            if not np.isfinite(qualities).all(): raise ValueError('Diagnóstico: calidad no finita')
            report['mesh_quality_metric']='Gmsh minSICN'
        dominant=[]
        for position, index in enumerate(ids):
            node=dict(point_id=int(index),coordinates_body_m=field.points[index].tolist(),residual=float(values[index]),
                      squared_residual_share=float(weights[index]/total) if total else 0.,
                      wall_distance_m=float(np.linalg.norm(field.points[index]-closest[position])) if closest is not None else None)
            for key, name in (('omega','Omega'),('k','Turb_Kin_Energy')):
                node[key]=float(field[name][index]) if name in field.point_data else None
            if mesh is not None:
                mesh_index=mesh.find_closest_point(field.points[index])
                distance=float(np.linalg.norm(mesh.points[mesh_index]-field.points[index]))
                node['mesh_point_distance_m']=distance
                # VTK solver files can round coordinates. Do not attribute a
                # distant unrelated tetrahedron to a residual node.
                incident=mesh.point_cell_ids(mesh_index) if distance <= 1e-8 else []
                node['incident_tetrahedra']=len(incident)
                node['incident_min_sicn']=float(np.min(qualities[incident])) if len(incident) else None
            dominant.append(node)
        report['omega']=dict(max_abs_residual=maximum,dominant_nodes=dominant,
                             exported_node_rms=maximum*float(np.sqrt(np.mean(weights))),
                             captured_squared_residual_share=sum(n['squared_residual_share'] for n in dominant))
    name=next((n for n in ('Residual_TKE','Residual_k') if n in field.point_data),None)
    if name: report['k_residual']=dict(max_abs_residual=float(np.max(np.abs(field[name]))))
    return report
