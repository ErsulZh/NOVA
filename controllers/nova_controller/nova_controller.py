"""NOVA V1 Webots controller. All physical and environmental values are illustrative."""
import csv
import math
import os
import time
from datetime import datetime
from pathlib import Path
from controller import Supervisor, Keyboard

robot=Supervisor(); step=int(robot.getBasicTimeStep()); test=os.environ.get('NOVA_TEST')=='1'
left=robot.getDevice('left motor');right=robot.getDevice('right motor')
for m in (left,right):m.setPosition(float('inf'));m.setVelocity(0)
encoders=[robot.getDevice('left encoder'),robot.getDevice('right encoder')]
front=robot.getDevice('front distance');left_sensor=robot.getDevice('left distance');right_sensor=robot.getDevice('right distance')
imu=robot.getDevice('imu');gyro=robot.getDevice('gyro');accel=robot.getDevice('accelerometer');gps=robot.getDevice('ground truth gps');light_sensor=robot.getDevice('light sensor');camera=robot.getDevice('front camera');led=robot.getDevice('headlights')
for d in encoders+[front,left_sensor,right_sensor,imu,gyro,accel,gps,light_sensor]:d.enable(step)
if not (test and os.environ.get('NOVA_TEST_HIDE_CAMERA')=='1'):camera.enable(4*step)
led.set(1)
keyboard=robot.getKeyboard();keyboard.enable(step)
self_node=robot.getSelf();nodes={name:robot.getFromDef(name) for name in ('OBSTACLE','PASSAGE_LEFT','PASSAGE_RIGHT','PERSON')}
dashboard=None
if not test or os.environ.get('NOVA_TEST_GUI')=='1':
    try:
        from nova_dashboard import Dashboard
        dashboard=Dashboard()
    except Exception as exc:
        print('NOVA: control panel unavailable:',exc,flush=True)

mode='auto' if test else 'manual';emergency=False;fault=False;lights=True;battery=100.0;gas=25.;scenario='room';turn_remaining=0.0;turn_direction=1
manual=(0.,0.);manual_until=0.;last_time=0.;last_state=None;last_ui=0.;last_encoder=None;odom_x=odom_y=odom_heading=0.;path=[(0.,0.)];actual_speed=0.
wheel_radius=.05;track=.23;last_trace=-1;test_scenario=os.environ.get('NOVA_TEST_SCENARIO','');record_file=None;record_writer=None;next_record=0.

def log(message):
    print('NOVA:',message,flush=True)
    if dashboard and dashboard.alive:dashboard.event('%05.1f s  %s'%(robot.getTime(),message))

def toggle_recording():
    global record_file,record_writer,next_record
    if record_file:
        record_file.close();record_file=None;record_writer=None;log('Запись телеметрии остановлена');return
    directory=Path(__file__).resolve().parents[2]/'logs';directory.mkdir(parents=True,exist_ok=True)
    path=directory/('NOVA_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.csv')
    try:
        record_file=path.open('w',encoding='utf-8-sig',newline='',buffering=1);record_writer=csv.writer(record_file,delimiter=';')
        record_writer.writerow(['sim_time_s','scenario','state','battery_pct','gas_simulated_units','front_m','left_m','right_m','left_encoder_rad','right_encoder_rad','encoder_speed_m_s','odom_x_m','odom_y_m','gps_x_m','gps_y_m','roll_rad','pitch_rad','yaw_rad','sensor_fault'])
        next_record=0.;log('Запись телеметрии: '+path.name)
    except OSError as exc:record_file=None;record_writer=None;log('Не удалось создать файл записи: '+str(exc))

def place(name,position):
    node=nodes.get(name)
    if node:node.getField('translation').setSFVec3f(list(position))

def setup_scenario(name):
    global scenario,mode,emergency,fault,battery,gas,turn_remaining,manual,manual_until,last_encoder,odom_x,odom_y,odom_heading,path,last_state
    scenario=name;mode='manual';emergency=False;fault=False;battery=100.;gas=25.;turn_remaining=0.;manual=(0.,0.);manual_until=0.
    left.setVelocity(0);right.setVelocity(0)
    self_node.getField('translation').setSFVec3f([0.,0.,.002]);self_node.getField('rotation').setSFRotation([0.,0.,1.,0.]);self_node.resetPhysics()
    place('OBSTACLE',(.9,0,.18));place('PASSAGE_LEFT',(8.,8.,.22));place('PASSAGE_RIGHT',(8.,9.,.22));place('PERSON',(8.,10.,0.))
    if name=='room':place('OBSTACLE',(.9,.8,.18))
    elif name=='corridor':
        place('OBSTACLE',(1.6,1.5,.18));place('PASSAGE_LEFT',(.95,.39,.22));place('PASSAGE_RIGHT',(.95,-.39,.22))
    elif name=='person':place('OBSTACLE',(1.6,1.5,.18));place('PERSON',(.9,-.8,0.))
    elif name=='battery':battery=12.
    elif name=='fault':fault=True
    elif name=='gas':gas=180.
    last_encoder=None;odom_x=odom_y=odom_heading=0.;path=[(0.,0.)];last_state=None
    labels={'room':'Комната','box':'Препятствие впереди','corridor':'Узкий проход 60 см','person':'Движущийся человек','battery':'Низкий заряд','fault':'Имитирован отказ переднего датчика','gas':'Учебная имитация сигнала газа'}
    log('Сценарий: '+labels.get(name,name))

if test_scenario:setup_scenario(test_scenario);mode='auto' if test_scenario not in ('battery','fault','gas') else 'manual'
if test and os.environ.get('NOVA_TEST_RECORD')=='1':toggle_recording()
log('Стрелки — движение; A — авто; M — ручной; пробел — стоп; R — снять стоп.')

while robot.step(step)!=-1:
    now=robot.getTime();dt=max(0.,now-last_time);last_time=now
    if dashboard and dashboard.alive and time.monotonic()-last_ui>.07:
        dashboard.pump();last_ui=time.monotonic()
    actions=[]
    if dashboard:
        while dashboard.queue:actions.append(dashboard.queue.popleft())
    k=keyboard.getKey()
    while k!=-1:
        if k in (ord('A'),ord('a')):actions.append('auto')
        elif k in (ord('M'),ord('m')):actions.append('manual')
        elif k==32:actions.append('estop')
        elif k in (ord('R'),ord('r')):actions.append('release')
        elif k in (Keyboard.UP,Keyboard.DOWN,Keyboard.LEFT,Keyboard.RIGHT):
            mapping={Keyboard.UP:(3.5,3.5),Keyboard.DOWN:(-3.,-3.),Keyboard.LEFT:(-2.5,2.5),Keyboard.RIGHT:(2.5,-2.5)}
            if not emergency and not fault and battery>=15 and gas<100:mode='manual';manual=mapping[k];manual_until=now+.22
        k=keyboard.getKey()
    for action in actions:
        if action.startswith('scenario:'):setup_scenario(action.split(':',1)[1]);continue
        if action=='estop':emergency=True;mode='manual';manual=(0.,0.);manual_until=0.;log('Аварийная остановка')
        elif action=='release':emergency=False;mode='manual';manual=(0.,0.);manual_until=0.;log('Остановка снята, моторы остаются выключенными')
        elif action=='manual':mode='manual';manual=(0.,0.);manual_until=0.;log('Ручной режим')
        elif action=='auto':
            if emergency:log('Сначала снимите аварийную остановку')
            elif fault:log('Авторежим недоступен: отказ датчика')
            elif gas>=100:log('Автопоездка недоступна: учебный сигнал газа')
            elif battery<15:log('Автопоездка недоступна: низкий заряд')
            else:mode='auto';turn_remaining=0.;log('Автопоездка включена')
        elif action=='lights':lights=not lights;led.set(1 if lights else 0);log('Фонари '+('включены' if lights else 'выключены'))
        elif action=='record':toggle_recording()
    if scenario=='person':place('PERSON',(.9,.75*math.sin(now*1.0),0.))
    if dashboard and dashboard.alive and dashboard.held and not emergency and not fault and battery>=15 and gas<100:
        mapping={'forward':(3.5,3.5),'back':(-3.,-3.),'left':(-2.5,2.5),'right':(2.5,-2.5)}
        mode='manual';manual=mapping[dashboard.held];manual_until=now+.22
    # Read real simulated Webots devices, not a hand-written 2D ray intersection.
    f,l,r=front.getValue(),left_sensor.getValue(),right_sensor.getValue()
    f=max(0.,min(2.,f));l=max(0.,min(2.,l));r=max(0.,min(2.,r))
    if emergency:vl=vr=0.;state='EMERGENCY';message='Моторы выключены. Снимите остановку вручную.'
    elif fault:vl=vr=0.;state='FAULT';message='Имитирован отказ переднего датчика. Движение запрещено.'
    elif gas>=100:vl=vr=0.;state='GAS';mode='manual';message='Учебный сигнал газа. Моторы остановлены.'
    elif battery<15:vl=vr=0.;state='LOW';mode='manual';message='Учебная имитация низкого заряда. Моторы остановлены.'
    elif mode=='auto':
        if turn_remaining>0:
            turn_remaining-=dt;vl=-2.5*turn_direction;vr=2.5*turn_direction;state='AVOIDING';message='Обнаружено препятствие: разворот к свободной стороне.'
        elif f<.35:
            turn_direction=1 if l>r else -1;turn_remaining=1.2;vl=-2.5*turn_direction;vr=2.5*turn_direction;state='AVOIDING';message='Обнаружено препятствие: разворот к свободной стороне.'
        else:vl=vr=3.5;state='AUTO';message='Автопоездка: контроль пространства впереди.'
    else:
        vl,vr=manual if now<manual_until else (0.,0.)
        if f<.18 and vl>0 and vr>0:vl=vr=0.;state='BLOCKED';message='Препятствие впереди. Движение вперёд остановлено.'
        else:state='MANUAL';message='Удерживайте кнопки или используйте стрелки.'
    left.setVelocity(vl);right.setVelocity(vr)
    battery=max(0.,battery-dt*(abs(vl)+abs(vr))*.001)
    values=[e.getValue() for e in encoders]
    if last_encoder is not None and dt>0:
        left_distance=(values[0]-last_encoder[0])*wheel_radius;right_distance=(values[1]-last_encoder[1])*wheel_radius
        travel=(left_distance+right_distance)/2;rotation=(right_distance-left_distance)/track
        odom_x+=travel*math.cos(odom_heading+rotation/2);odom_y+=travel*math.sin(odom_heading+rotation/2);odom_heading+=rotation;actual_speed=travel/dt
        if not path or (odom_x-path[-1][0])**2+(odom_y-path[-1][1])**2>.0004:path.append((odom_x,odom_y))
        if len(path)>800:path=path[-800:]
    last_encoder=values
    if record_writer and now>=next_record:
        try:
            position=gps.getValues();attitude=imu.getRollPitchYaw()
            record_writer.writerow([round(now,3),scenario,state,round(battery,2),gas,round(f,3),round(l,3),round(r,3),round(values[0],3),round(values[1],3),round(actual_speed,3),round(odom_x,3),round(odom_y,3),round(position[0],3),round(position[1],3),*[round(v,4) for v in attitude],int(fault)])
            next_record=now+.2
        except (OSError,ValueError) as exc:
            log('Ошибка записи телеметрии: '+str(exc));record_file.close();record_file=None;record_writer=None
    if state!=last_state:
        last_state=state;log({'AUTO':'Автопоездка','AVOIDING':'Препятствие: выбираю направление обхода','MANUAL':'Готов к ручному управлению','BLOCKED':'Препятствие: движение вперёд остановлено','LOW':'Низкий заряд: моторы остановлены','GAS':'Учебный сигнал газа: моторы остановлены','FAULT':'Отказ датчика: моторы остановлены','EMERGENCY':'Аварийная остановка'}[state])
    if dashboard and dashboard.alive and now%0.2<step/1000:
        roll,pitch,yaw=imu.getRollPitchYaw();position=gps.getValues();lux=light_sensor.getValue()
        names={'AUTO':'АВТОПОЕЗДКА','AVOIDING':'ОБХОД ПРЕПЯТСТВИЯ','MANUAL':'РУЧНОЙ РЕЖИМ','BLOCKED':'ПРЕПЯТСТВИЕ','LOW':'НИЗКИЙ ЗАРЯД','GAS':'СИГНАЛ ГАЗА · ИМИТАЦИЯ','FAULT':'ОТКАЗ ДАТЧИКА','EMERGENCY':'АВАРИЙНАЯ ОСТАНОВКА'}
        dash={'status':names[state],'message':message,'front':'ОТКАЗ' if fault else '%.2f м'%f,'left':'%.2f м'%l,'right':'%.2f м'%r,'speed':'%+.2f м/с'%actual_speed,'battery':'%.1f %%'%battery,'imu':'%.1f° / %.1f° / %.1f°'%tuple(math.degrees(a) for a in (roll,pitch,yaw)),'enc':'%.1f / %.1f рад'%tuple(values),'odom':'%.2f, %.2f м'%(odom_x,odom_y),'gps':'%.2f, %.2f м'%(position[0],position[1]),'light':'%.0f усл. ед.'%lux,'gas':'%.0f усл. ед.'%gas,'camera':'320 × 240 · Webots','path':path,'recording':bool(record_file)}
        dashboard.update(dash)
    if test and int(now//5)>last_trace:
        last_trace=int(now//5);pos=self_node.getPosition();rot=self_node.getOrientation();print('TRACE t=%.1f pos=(%.3f,%.3f,%.3f) tilt=%.3f front=%.3f state=%s'%(now,*pos,rot[6],f,state),flush=True)
    if test and now>float(os.environ.get('NOVA_TEST_TIME','7')):
        print('NOVA_TEST scenario=%s position=%s encoders=%s front=%.3f state=%s battery=%.1f'%(scenario,self_node.getPosition(),values,f,state,battery),flush=True)
        image=os.environ.get('NOVA_TEST_IMAGE')
        if image:robot.exportImage(image,100)
        if record_file:record_file.close()
        if dashboard and dashboard.alive:dashboard.close()
        robot.simulationQuit(0)
if record_file:record_file.close()
