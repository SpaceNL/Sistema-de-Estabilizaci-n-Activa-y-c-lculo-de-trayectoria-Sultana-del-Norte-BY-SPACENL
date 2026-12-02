"""Guarded linear SU2 export preserving existing double coordinates/identities."""
from pathlib import Path
import numpy as np


def write_su2_mesh(path,points,cells,triangles,labels,marker_names):
    points=np.asarray(points,dtype=float);cells=np.asarray(cells);triangles=np.asarray(triangles)
    labels=np.asarray(labels);names=list(marker_names)
    if (points.ndim!=2 or points.shape[1]!=3 or not len(points) or not np.isfinite(points).all()
        or cells.ndim!=2 or cells.shape[1]!=4 or not len(cells)
        or triangles.ndim!=2 or triangles.shape[1]!=3 or not len(triangles)
        or not np.issubdtype(cells.dtype,np.integer) or not np.issubdtype(triangles.dtype,np.integer)
        or cells.min()<0 or cells.max()>=len(points) or triangles.min()<0 or triangles.max()>=len(points)
        or labels.shape!=(len(triangles),) or not names or len(set(names))!=len(names)
        or any(not isinstance(name,str) or not name or any(c in name for c in '\n\r=') for name in names)
        or set(labels)!=set(names)):
        raise ValueError('Invalid linear SU2 mesh or named frontier')
    with Path(path).open('x',encoding='utf-8',newline='\n') as stream:
        stream.write(f'NDIME= 3\nNELEM= {len(cells)}\n')
        for i,row in enumerate(cells):
            stream.write('10 '+' '.join(map(str,row))+f' {i}\n')
        stream.write(f'NPOIN= {len(points)}\n')
        for i,row in enumerate(points):
            stream.write(' '.join(format(v,'.17g') for v in row)+f' {i}\n')
        stream.write(f'NMARK= {len(names)}\n')
        for name in names:
            group=triangles[labels==name]
            stream.write(f'MARKER_TAG= {name}\nMARKER_ELEMS= {len(group)}\n')
            for row in group:
                stream.write('5 '+' '.join(map(str,row))+'\n')
