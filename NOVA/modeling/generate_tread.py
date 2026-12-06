"""Build reusable wheel tread geometry in metres, cylinder axis Z."""
from math import sin, cos, pi
from pathlib import Path

dest = Path(__file__).resolve().parents[1] / 'protos' / 'meshes' / 'wheel_tread.obj'
vertices=[]; faces=[]
for i in range(44):
    for j in (-1,0,1):
        angle=2*pi*(i+(0.48 if j==0 else 0))/44
        tangent=(-sin(angle),cos(angle)); radial=(cos(angle),sin(angle))
        center=(radial[0]*.0498,radial[1]*.0498,j*.0085)
        # Axial and circumferential contact blocks, slightly helical.
        corners=[]
        for zsign in (-1,1):
            for rs in (-1,1):
                for ts in (-1,1):
                    dz=zsign*.0032; dr=rs*.0011; dt=ts*.0024+zsign*.00065
                    corners.append((center[0]+radial[0]*dr+tangent[0]*dt,
                                    center[1]+radial[1]*dr+tangent[1]*dt,center[2]+dz))
        start=len(vertices);vertices.extend(corners)
        for face in [(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]:
            faces.append(tuple(start+x+1 for x in face))
with dest.open('w',encoding='ascii',newline='\n') as f:
    f.write('# NOVA tyre tread, visual only, metres\n')
    for x,y,z in vertices:f.write('v %.6f %.6f %.6f\n'%(x,y,z))
    for face in faces:f.write('f '+' '.join(map(str,face))+'\n')
print('Created',dest,len(vertices),'vertices')
