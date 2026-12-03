import bpy
from collections import defaultdict
from pathlib import Path

out=Path(__file__).resolve().parents[1] / 'protos' / 'meshes'
out.mkdir(parents=True,exist_ok=True)
mapping={'Корпус | белый матовый пластик':'body','Датчики | тёмный пластик':'dark','Стекло дисплея':'glass','Крепёж | металл':'metal','Фонарь | тёплый свет':'light','Линии стыков':'seam'}
vertices=defaultdict(list);faces=defaultdict(list)
deps=bpy.context.evaluated_depsgraph_get()
skip=('Колесо ','Ступица ','Ось колеса ','Протектор ','Задняя опора','Поворотная вилка','Студийный пол','Вспомогательная')
for obj in bpy.data.objects:
    if obj.type not in {'MESH','CURVE'} or obj.name.startswith(skip):continue
    # The front reference is projected separately; retain only the true shell
    # here to avoid doubling photographic and modelled front details.
    if obj.name != '01 Корпус закрытый':continue
    ob=obj.evaluated_get(deps)
    try: mesh=bpy.data.meshes.new_from_object(ob,depsgraph=deps)
    except RuntimeError:continue
    if not mesh: continue
    for poly in mesh.polygons:
        mat=mesh.materials[poly.material_index] if len(mesh.materials)>poly.material_index else None
        group=mapping.get(mat.name if mat else '')
        if not group:continue
        face=[]
        for i in reversed(poly.vertices):
            p=obj.matrix_world @ mesh.vertices[i].co
            # Blender front is -Y, Webots front is +X, Z is up.
            vertices[group].append((-p.y,-p.x,p.z));face.append(len(vertices[group]))
        faces[group].append(face)
    bpy.data.meshes.remove(mesh)
for group,verts in vertices.items():
    with (out/(group+'.obj')).open('w',encoding='ascii',newline='\n') as f:
        f.write('# NOVA concept mesh, metres, +X forward\n')
        for x,y,z in verts:f.write('v %.6f %.6f %.6f\n'%(x,y,z))
        for face in faces[group]:f.write('f '+' '.join(map(str,face))+'\n')
    print(group,len(verts),'vertices',len(faces[group]),'faces')
