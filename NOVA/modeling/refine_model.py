"""Refine the existing NOVA Blender model and export its visible meshes for Webots."""
import bpy, math, runpy
from pathlib import Path
from mathutils import Vector

project=Path(__file__).resolve().parents[1]
blend=project/'modeling'/'NOVA_base.blend'
bpy.ops.wm.open_mainfile(filepath=str(blend))
white=bpy.data.materials['Корпус | белый матовый пластик']
seam=bpy.data.materials['Линии стыков']
dark=bpy.data.materials['Датчики | тёмный пластик']
glass=bpy.data.materials['Стекло дисплея']
steel=bpy.data.materials['Крепёж | металл']
front_rings=[(.020,.075,.078),(.025,.091,.083),(.055,.098,.088),(.095,.099,.091),(.150,.100,.093),(.205,.100,.093),(.240,.098,.092),(.260,.094,.089),(.275,.088,.083),(.290,.075,.075),(.302,.057,.061),(.311,.036,.043),(.316,.008,.012)]
def surface(z,x=0):
    for (a,xa,ya),(b,xb,yb) in zip(front_rings,front_rings[1:]):
        if a<=z<=b:
            t=(z-a)/(b-a);rx=xa+(xb-xa)*t;ry=ya+(yb-ya)*t;n=2/.53
            return -ry*max(.02,1-min(.98,abs(x)/rx)**n)**(1/n)
    return -.09
def curve(name,pts,r=.00022,material=seam):
    c=bpy.data.curves.new(name,'CURVE');c.dimensions='3D';c.resolution_u=20;c.bevel_depth=r;c.bevel_resolution=3
    sp=c.splines.new('BEZIER');sp.bezier_points.add(len(pts)-1)
    for b,(x,z) in zip(sp.bezier_points,pts): b.co=(x,surface(z,x)-.0008,z);b.handle_left_type='AUTO';b.handle_right_type='AUTO'
    o=bpy.data.objects.new(name,c);bpy.context.collection.objects.link(o);o.data.materials.append(material)
def disk(name,x,z,radius,depth,material,y=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=radius,depth=depth,location=(x,surface(z,x)-.0015 if y is None else y,z),rotation=(math.pi/2,0,0))
    o=bpy.context.object;o.name=name;o.data.materials.append(material)
    for p in o.data.polygons:p.use_smooth=True
    return o
# Replace the rectangular camera shelf with a contoured inset inspired by the original sketch.
for name in ('04 Панель камеры','05 Камера обод','06 Объектив','07 Блик объектива'):
    o=bpy.data.objects.get(name)
    if o:bpy.data.objects.remove(o,do_unlink=True)
points=[(-.027,.310),(-.022,.307),(-.019,.298),(-.016,.289),(-.012,.286),(.012,.286),(.016,.289),(.019,.298),(.022,.307),(.027,.310)]
verts=[(x,surface(z,x)-.0006,z) for x,z in points]
m=bpy.data.meshes.new('Вставка камеры форма');m.from_pydata(verts,[],[tuple(range(len(verts)))]);m.update()
o=bpy.data.objects.new('04 Обтекаемая вставка камеры',m);bpy.context.collection.objects.link(o);o.data.materials.append(white)
curve('Контур вставки камеры',points,.00026)
disk('Камера металлический обод',0,.296,.0070,.0014,steel)
disk('Камера чёрный корпус',0,.296,.0058,.0018,dark,y=surface(.296)-.0037)
disk('Камера линза',0,.296,.0039,.0013,glass,y=surface(.296)-.0050)
disk('Камера отражение',-.0011,.297,.0008,.0008,white,y=surface(.296)-.0060)
# Thin continuous moulding around the face and flush lower panels.
for obj in list(bpy.data.objects):
    if obj.name.startswith(('Лицевая граница верхней оболочки','Профиль боковой вставки')):
        bpy.data.objects.remove(obj,do_unlink=True)
curve('Верхний контур передней панели',[(-.088,.226),(-.085,.208),(-.068,.194),(-.045,.188),(0,.187),(.045,.188),(.068,.194),(.085,.208),(.088,.226)],.00024)
for side in (-1,1):
    curve('Фасад боковой контур %s'%side,[(side*.088,.205),(side*.084,.200),(side*.075,.192),(side*.063,.182),(side*.058,.171),(side*.058,.144)],.00025)
    curve('Кромка нижней крышки %s'%side,[(side*.028,.030),(side*.030,.073),(side*.037,.077),(side*.070,.077),(side*.075,.071),(side*.075,.030)],.00023)
    for x in (side*.034,side*.070):disk('Головка винта декоративная',x,.034,.0011,.0005,steel)
# Add visible individual sensors on the diagonal strip, rather than blank plastic.
for i in range(5):
    x=.052+i*.0075;z=.202+i*.0038
    disk('Окно датчика %02d'%i,x,z,.0013,.0008,glass,y=-.094)
dest=project/'modeling'/'NOVA_detailed.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(dest))
runpy.run_path(str(project/'modeling'/'export_webots.py'),run_name='__main__')
print('Detailed editable model saved:',dest)
