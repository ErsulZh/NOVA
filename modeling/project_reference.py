"""Create a UV-projected visual surface from the supplied front reference.

The existing reference image is used unchanged. Geometry follows the evaluated
Blender shell. This is a visual aid, not a source of manufacturing dimensions.
"""
import bpy
from pathlib import Path

root=Path(__file__).resolve().parents[1]
reference=root/'protos'/'textures'/'nova_front_reference.png'
textures=root/'protos'/'textures';textures.mkdir(parents=True,exist_ok=True)
if not reference.is_file():raise FileNotFoundError(reference)
body=bpy.data.objects['01 Корпус закрытый'];deps=bpy.context.evaluated_depsgraph_get();evaluated=body.evaluated_get(deps)
mesh=bpy.data.meshes.new_from_object(evaluated,depsgraph=deps);mesh.calc_loop_triangles()
verts=[];uv=[];faces=[]
for tri in mesh.loop_triangles:
    normal=tri.normal
    if normal.y>=-.45:continue
    points=[body.matrix_world@mesh.vertices[i].co for i in tri.vertices]
    if sum(p.y for p in points)/3>-.02:continue
    idx=[]
    for p in reversed(points):
        # Small front offset prevents coincident surfaces; coordinate mapping from the reference photograph.
        verts.append((-p.y+.00065,-p.x,p.z))
        u=(570.0-p.x*(730.0/.2))/1086.0
        v=1.-(1350.0-(p.z-.020)*(1180.0/.296))/1448.0
        uv.append((u,v));idx.append(len(verts))
    faces.append(idx)
out=root/'protos'/'meshes'/'front_reference.obj'
with out.open('w',encoding='ascii',newline='\n') as f:
    f.write('# Reference-projected face, visual only; coordinates in metres\n')
    for x,y,z in verts:f.write('v %.6f %.6f %.6f\n'%(x,y,z))
    for u,v in uv:f.write('vt %.7f %.7f\n'%(u,v))
    for face in faces:f.write('f '+' '.join('%d/%d'%(i,i) for i in face)+'\n')
print('Projected front:',len(faces),'triangles',out)
