"""Bounded laboratory cavity selection; does not repair CAD or accept CFD."""
from collections import deque
import numpy as np


def select_conforming_cavity(points,cells,*,wall_node,air_node,seed,
                             maximum_expansions=3,maximum_tetrahedra=1000):
    import pyvista as pv
    from app.services.su2_surface_audit import audit_surface
    points=np.asarray(points,dtype=float);cells=np.asarray(cells)
    seed=np.asarray(seed,dtype=float)
    if (points.ndim!=2 or points.shape[1]!=3 or not np.isfinite(points).all() or
        cells.ndim!=2 or cells.shape[1]!=4 or not len(cells)
        or not np.issubdtype(cells.dtype,np.integer) or cells.min()<0 or cells.max()>=len(points)
        or type(wall_node) is not int or type(air_node) is not int
        or not 0<=wall_node<len(points) or not 0<=air_node<len(points)
        or seed.shape!=(3,) or not np.isfinite(seed).all()
        or type(maximum_expansions) is not int or not 0<=maximum_expansions<=3
        or type(maximum_tetrahedra) is not int or not 1<=maximum_tetrahedra<=1000):
        raise ValueError('Invalid cavity, seed or bounded selection policy')
    cells=cells.astype(np.int64,copy=False)
    grid=pv.UnstructuredGrid(np.column_stack((np.full(len(cells),4),cells)).ravel(),
        np.full(len(cells),pv.CellType.TETRA),points)
    owner=int(grid.find_containing_cell(seed))
    if owner<0:
        raise ValueError('Normal seed is outside the original air mesh')
    faces=np.sort(cells[:,[[0,1,2],[0,1,3],[0,2,3],[1,2,3]]].reshape(-1,3),axis=1)
    _,inverse,count=np.unique(faces,axis=0,return_inverse=True,return_counts=True)
    if count.max()>2:
        raise ValueError('Original air mesh has nonmanifold tetra faces')
    order=np.argsort(inverse,kind='stable');offset=np.cumsum(count)-count
    a=order[offset[count==2]]//4;b=order[offset[count==2]+1]//4
    adjacency=[[] for _ in cells]
    for left,right in zip(a,b):
        adjacency[left].append(int(right));adjacency[right].append(int(left))
    wall=set(map(int,np.flatnonzero(np.any(cells==wall_node,axis=1))))
    fluid=set(map(int,np.flatnonzero(np.any(cells==air_node,axis=1))))
    if not wall or not fluid:
        raise ValueError('Registered node is not part of an air tetrahedron')
    def path_to(target):
        parents={node:None for node in sorted(wall)};pending=deque(sorted(wall))
        while pending:
            node=pending.popleft()
            if node in target:
                path=[node]
                while parents[path[-1]] is not None:
                    path.append(parents[path[-1]])
                return list(reversed(path))
            for other in sorted(adjacency[node]):
                if other not in parents:
                    parents[other]=node;pending.append(other)
        raise ValueError('No face-connected air corridor to the registered target')
    paths=dict(to_seed=path_to({owner}),to_fluid_star=path_to(fluid))
    selected=wall|fluid|set(paths['to_seed'])|set(paths['to_fluid_star'])
    steps=[]
    for expansion in range(maximum_expansions+1):
        if len(selected)>maximum_tetrahedra:
            raise ValueError(f'Cavity selection exceeds registered tetrahedron budget ({len(selected)})')
        current=cells[sorted(selected)]
        f=np.sort(current[:,[[0,1,2],[0,1,3],[0,2,3],[1,2,3]]].reshape(-1,3),axis=1)
        unique,owners=np.unique(f,axis=0,return_counts=True)
        boundary=unique[owners==1]
        audit=audit_surface(points,boundary)
        steps.append(dict(expansion=expansion,tetrahedra=len(selected),frontier=audit))
        if (not audit['intersection_scan_complete'] or audit['intersection_pairs'] or
                audit['open_edges'] or audit['degenerate_triangles']):
            raise ValueError('Cavity has an open, intersecting, degenerate or incompletely audited frontier')
        if audit['valid']:
            pending=set(selected);components=0
            while pending:
                components+=1;queue=[pending.pop()]
                while queue:
                    fresh=set(adjacency[queue.pop()])&pending
                    pending-=fresh;queue.extend(fresh)
            if components!=1:
                raise ValueError('Cavity is not a single face-connected region')
            surface=pv.PolyData(points,np.column_stack((np.full(len(boundary),3),boundary)).ravel())
            _,closest=surface.find_closest_cell(seed,return_closest_point=True)
            scale=float(np.linalg.norm(np.ptp(points[np.unique(current)],axis=0)))
            distance=float(np.linalg.norm(seed-closest))
            if owner not in selected or distance<=scale*1e-12:
                raise ValueError('Normal seed is not strictly interior to the selected cavity')
            mask=np.zeros(len(cells),bool);mask[sorted(selected)]=True
            return mask,dict(steps=steps,frontier=audit,paths=paths,seed_original_cell=owner,
                seed_strictly_inside=True,seed_boundary_distance_m=distance,
                face_connected_components=components,region_node_ids=np.unique(current).tolist(),
                selected_original_cell_ids=sorted(selected),diagnostic_only=True,
                solver_started=False,full_rocket_volume_ready=False,physical_validation=False)
        if expansion==maximum_expansions:
            break
        bad=audit['nonmanifold_vertex_nodes']
        expanded=selected|set(map(int,np.flatnonzero(np.any(np.isin(cells,bad),axis=1))))
        if not bad or expanded==selected:
            break
        selected=expanded
    raise ValueError('Cavity topology remains invalid within the registered expansion bound')
