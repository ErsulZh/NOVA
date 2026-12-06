"""Export the editable NOVA Blender assembly as material-separated Webots meshes.

Run: blender -b modeling/NOVA_3D_assembly.blend --python modeling/export_assembly_webots.py
Blender: front=-Y, left=+X, axle=(0,-.055,0); Webots: front=+X, left=+Y, up=+Z.
The display is a real Webots device, so its Blender glass is intentionally omitted.
"""
import bpy
from pathlib import Path
from collections import defaultdict

OUTPUT = Path(__file__).resolve().parents[1] / 'protos' / 'meshes' / 'assembly'
OUTPUT.mkdir(parents=True, exist_ok=True)
MATERIALS = {
    'A01': 'shell', 'A02': 'panel', 'A03': 'seam',
    'B01': 'rubber', 'B02': 'tread', 'B03': 'dark',
    'C01': 'screen', 'C02': 'lens', 'C03': 'lenscoat', 'C04': 'lamp',
    'D01': 'steel', 'D02': 'aluminum',
}
BODY_COLLECTIONS = ('01  НАРУЖНЫЙ КОРПУС', '02  ПАНЕЛЬ И ДАТЧИКИ')
WHEEL_PARTS = ('шина', 'печатный диск', 'боковой кант', 'диск внешний', 'обод ступицы', 'колпачок', 'шевронный протектор')
deps = bpy.context.evaluated_depsgraph_get()
groups = defaultdict(lambda: {'vertices': [], 'faces': []})

def emit(obj, prefix, side=0):
    evaluated = obj.evaluated_get(deps)
    try:
        mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=deps)
    except RuntimeError:
        return
    if mesh is None:
        return
    # Keep each object's vertices only in the material group that uses them.
    maps = defaultdict(dict)
    for polygon in mesh.polygons:
        material = mesh.materials[polygon.material_index] if len(mesh.materials) > polygon.material_index else None
        group = MATERIALS.get(material.name[:3] if material else '', 'dark')
        bucket = groups[prefix + '_' + group]
        index_map = maps[group]
        indices = []
        for index in polygon.vertices:  # conversion is a proper 90 degree rotation
            if index not in index_map:
                p = obj.matrix_world @ mesh.vertices[index].co
                if side:
                    p = (-(p.y + .055), p.x - side * .115, p.z - .050)
                else:
                    p = (-(p.y + .055), p.x, p.z)
                bucket['vertices'].append(p)
                index_map[index] = len(bucket['vertices'])
            indices.append(index_map[index])
        if len(indices) >= 3:
            bucket['faces'].append(indices)
    bpy.data.meshes.remove(mesh)

for name in BODY_COLLECTIONS:
    for obj in bpy.data.collections[name].objects:
        if obj.type not in {'MESH', 'CURVE'} or obj.name.startswith('OLED | стекло дисплея'):
            continue
        emit(obj, 'body')

for side, label, webots_label in ((1, 'R', 'l'), (-1, 'L', 'r')):
    prefix = 'Колесо ' + label + ' | '
    for obj in bpy.data.collections['03  КОЛЕСА И РЕМЕННЫЙ ПРИВОД'].objects:
        if obj.type == 'MESH' and obj.name.startswith(prefix) and any(part in obj.name for part in WHEEL_PARTS):
            emit(obj, 'wheel_' + webots_label, side)

for name, bucket in sorted(groups.items()):
    with (OUTPUT / (name + '.obj')).open('w', encoding='ascii', newline='\n') as f:
        f.write('# NOVA Blender geometry; metres; Webots FLU coordinates\n')
        for p in bucket['vertices']:
            f.write('v %.7f %.7f %.7f\n' % tuple(p))
        for face in bucket['faces']:
            f.write('f ' + ' '.join(map(str, face)) + '\n')
    print(name, len(bucket['vertices']), 'vertices', len(bucket['faces']), 'faces', flush=True)
