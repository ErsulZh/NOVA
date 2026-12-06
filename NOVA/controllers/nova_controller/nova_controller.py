"""NOVA V1 Webots controller. All physical and environmental values are illustrative.

Robot hardware (sensors, encoders, IMU, camera, CSV telemetry, scenarios) is the original Webots version.
Ported from the HTML version: the five-room house tour, return to the charging station and charging,
the smart home (doors, curtains, windows, air conditioner, robot vacuum), camera presets and the NOVA voice AI.
New: voice navigation to rooms, camera vision through Gemini ("what do you see?"), an animated face on the
screen, an automatic gas-leak response, and fridge recipes with a shopping list.
"""
import csv
import json
import math
import os
import time
from datetime import datetime
from pathlib import Path

from controller import Supervisor, Keyboard

import nova_layout as L
from nova_face import Face
from nova_house import SmartHome
from nova_kitchen import Kitchen
from nova_motion import MotionLimiter, valid_distance
from nova_clock import SimulationClock
from nova_planner import GridPlanner
from nova_recovery import Recovery
from nova_resident import Resident, ACTIVITIES
try:
    from nova_ai import png_from_bgra
except Exception:  # the AI module is optional
    png_from_bgra = None

robot = Supervisor(); step = int(robot.getBasicTimeStep()); test = os.environ.get('NOVA_TEST') == '1'
left = robot.getDevice('left motor'); right = robot.getDevice('right motor')
for m in (left, right):
    m.setPosition(float('inf')); m.setVelocity(0)
encoders = [robot.getDevice('left encoder'), robot.getDevice('right encoder')]
front = robot.getDevice('front distance'); left_sensor = robot.getDevice('left distance'); right_sensor = robot.getDevice('right distance'); rear_sensor = robot.getDevice('rear distance')
low_sensors = [robot.getDevice('front low left'), robot.getDevice('front low right')]
imu = robot.getDevice('imu'); gyro = robot.getDevice('gyro'); accel = robot.getDevice('accelerometer'); gps = robot.getDevice('ground truth gps')
light_sensor = robot.getDevice('light sensor'); camera = robot.getDevice('front camera'); led = robot.getDevice('headlights')
for d in encoders + low_sensors + [front, left_sensor, right_sensor, rear_sensor, imu, gyro, accel, gps, light_sensor]:
    d.enable(step)
camera_on = not (test and os.environ.get('NOVA_TEST_HIDE_CAMERA') == '1')
if camera_on:
    camera.enable(4 * step)
led.set(1)
try:
    face = Face(robot.getDevice('face display'))
except Exception:
    face = Face(None)
keyboard = robot.getKeyboard(); keyboard.enable(step)
self_node = robot.getSelf(); nodes = {name: robot.getFromDef(name) for name in ('OBSTACLE', 'LOW_OBSTACLE', 'PASSAGE_LEFT', 'PASSAGE_RIGHT', 'PERSON')}
house = SmartHome(robot)
resident = Resident(robot)
sim_clock = SimulationClock()
recovery = Recovery()
planner = GridPlanner(radius=.19)
escape_route = []
human_event = None
human_min_distance = None
kitchen = Kitchen()
LOGS = Path(__file__).resolve().parents[2] / 'logs'

dashboard = None
if not test or os.environ.get('NOVA_TEST_GUI') == '1':
    try:
        from nova_dashboard import Dashboard
        dashboard = Dashboard()
        dashboard.set_map(L.WALLS, L.FURNITURE, L.DOCK_STATION)
        dashboard.set_targets([(key, L.TARGET_NAMES[key]) for key in L.TARGETS if key != 'stove'])
    except Exception as exc:
        print('NOVA: control panel unavailable:', exc, flush=True)
ai = None
if not test or os.environ.get('NOVA_TEST_AI') == '1':
    try:
        from nova_ai import NovaAI
        ai = NovaAI()
        if dashboard: dashboard.set_mics(ai.microphones)
        if ai.ready and not test and os.environ.get('NOVA_MIC_AUTOSTART', '0') == '1': ai.start_listening()
    except Exception as exc:
        print('NOVA: voice AI unavailable:', exc, flush=True)

mode = 'auto' if test else 'manual'; emergency = False; fault = False; lights = True; battery = 100.0; gas = 25.; scenario = 'room'
turn_remaining = 0.0; turn_direction = 1; docking = False; dock_phase = 'route'; dock_route = None; charging = False; tour_idx = 0
nav_route = None; nav_target = None; nav_yaw = None; pending = []; look_question = ''
gas_phase = None
manual = (0., 0.); manual_until = 0.; last_time = 0.; last_state = None; last_ui = 0.; last_encoder = None
odom_x = odom_y = odom_heading = 0.; path = [L.START]; world_path = [L.START]; actual_speed = 0.; view = 'robot'
stuck_ref = (L.START[0], L.START[1], 0.); last_room = None
wheel_radius = .05; track = .23; last_trace = -1; test_scenario = os.environ.get('NOVA_TEST_SCENARIO', ''); record_file = None; record_writer = None; next_record = 0.
CHARGE_RATE = .5  # percent / simulation second; deliberately accelerated for demonstrations
PARK = {'OBSTACLE': (0., 0., -3.), 'LOW_OBSTACLE': (4., 0., -3.), 'PASSAGE_LEFT': (1., 0., -3.), 'PASSAGE_RIGHT': (2., 0., -3.), 'PERSON': (3., 0., -3.)}
motion_guard = MotionLimiter()
try:
    test_actions = sorted(json.loads(os.environ.get('NOVA_TEST_ACTIONS', '[]'))) if test else []
except (ValueError, TypeError):
    test_actions = []


def log(message):
    print('NOVA:', message, flush=True)
    if dashboard and dashboard.alive:
        dashboard.event('%05.1f s  %s' % (robot.getTime(), message))


def say(text):
    """Speak with the Windows voice (works even without a Gemini key)."""
    if ai: ai.speak(text)


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def pose():
    """Ground-truth position and heading from the supervisor (the HTML version also navigates on true pose)."""
    p = self_node.getPosition(); m = self_node.getOrientation()
    return p[0], p[1], math.atan2(m[3], m[0])


def where_text():
    x, y, _ = pose()
    text = L.ROOM_NAMES[L.room_of(x, y)]
    if nav_target and not nav_route:
        text += ', рядом: ' + L.TARGET_NAMES.get(nav_target, nav_target)
    return text


def ai_context():
    state = 'заряжается' if charging else 'едет: ' + L.TARGET_NAMES.get(nav_target, '') if nav_route else mode
    return 'NOVA находится: %s; заряд %.0f%%; режим: %s. %s' % (where_text(), battery, state, kitchen.context())


if ai: ai.context_provider = ai_context


def toggle_recording():
    global record_file, record_writer, next_record
    if record_file:
        record_file.close(); record_file = None; record_writer = None; log('Запись телеметрии остановлена'); return
    LOGS.mkdir(parents=True, exist_ok=True)
    file_path = LOGS / ('NOVA_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.csv')
    try:
        record_file = file_path.open('w', encoding='utf-8-sig', newline='', buffering=1); record_writer = csv.writer(record_file, delimiter=';')
        record_writer.writerow(['sim_time_s', 'scenario', 'state', 'battery_pct', 'gas_simulated_units', 'front_m', 'left_m', 'right_m', 'rear_m',
                                'left_encoder_rad', 'right_encoder_rad', 'encoder_speed_m_s', 'odom_x_m', 'odom_y_m', 'gps_x_m', 'gps_y_m',
                                'roll_rad', 'pitch_rad', 'yaw_rad', 'sensor_fault'])
        next_record = 0.; log('Запись телеметрии: ' + file_path.name)
    except OSError as exc:
        record_file = None; record_writer = None; log('Не удалось создать файл записи: ' + str(exc))


def camera_png():
    if not camera_on:
        return None
    image = camera.getImage()
    if not image:
        return None
    return png_from_bgra(image, camera.getWidth(), camera.getHeight()) if png_from_bgra else None


def save_photo(prefix):
    png = camera_png()
    if not png:
        return None
    LOGS.mkdir(parents=True, exist_ok=True)
    file_path = LOGS / ('%s_%s.png' % (prefix, datetime.now().strftime('%Y%m%d_%H%M%S')))
    file_path.write_bytes(png)
    return file_path, png


def place(name, position):
    node = nodes.get(name)
    if node:
        node.getField('translation').setSFVec3f(list(position))


def cancel_nav():
    global nav_route, nav_target, nav_yaw, pending
    nav_route = None; nav_target = None; nav_yaw = None; pending = []


def setup_scenario(name):
    global scenario, mode, emergency, fault, battery, gas, turn_remaining, manual, manual_until, last_encoder, odom_x, odom_y, odom_heading
    global path, world_path, last_state, docking, charging, tour_idx, stuck_ref, gas_phase, escape_route
    # Scenario changes must not silently release an active emergency stop.
    scenario = name; mode = 'manual'; fault = False; battery = 100.; gas = 25.; turn_remaining = 0.
    manual = (0., 0.); manual_until = 0.; docking = False; charging = False; tour_idx = 0; gas_phase = None
    cancel_nav(); house.set_stove(False); led.set(1 if lights else 0)
    left.setVelocity(0); right.setVelocity(0)
    motion_guard.reset()
    recovery.reset(); escape_route = []
    sx, sy = L.START
    self_node.getField('translation').setSFVec3f([sx, sy, .002]); self_node.getField('rotation').setSFRotation([0., 0., 1., L.START_YAW]); self_node.resetPhysics()
    for key, position in PARK.items():
        place(key, position)
    if name == 'box':
        place('OBSTACLE', (sx + .9, sy, .18))
    elif name == 'low_box':
        place('LOW_OBSTACLE', (sx + .8, sy, .035))
    elif name == 'rear_box':
        place('OBSTACLE', (sx - .56, sy, .18))
    elif name == 'corridor':
        place('PASSAGE_LEFT', (sx + .95, sy + .39, .22)); place('PASSAGE_RIGHT', (sx + .95, sy - .39, .22))
    elif name == 'battery':
        battery = 12.
    elif name == 'fault':
        fault = True
    elif name == 'gas':
        gas = 180.; gas_phase = 'alarm'; house.set_stove(True)
    last_encoder = None; odom_x = odom_y = odom_heading = 0.; path = [L.START]; world_path = [L.START]; last_state = None; stuck_ref = (sx, sy, robot.getTime())
    labels = {'room': 'Дом · свободное исследование', 'box': 'Препятствие впереди', 'low_box': 'Низкая коробка', 'rear_box': 'Препятствие сзади', 'corridor': 'Узкий проход 60 см', 'person': 'Движущийся человек',
              'battery': 'Низкий заряд — включите автопоездку, NOVA поедет на станцию', 'fault': 'Имитирован отказ переднего датчика',
              'gas': 'Учебная утечка газа на кухне: NOVA реагирует сама'}
    log('Сценарий: ' + labels.get(name, name))


def dock_route_from(x, y):
    """Safe way to the station: through doorways and the free corridor, like the voice navigation."""
    if L.room_of(x, y) == 'living' and x > -2.3:       # open part of the living room: straight to the station
        return [L.DOCK_APPROACH]
    return L.route_to(x, y, 'living') + [L.DOCK_APPROACH]


def start_docking(reason):
    global mode, docking, dock_phase, turn_remaining, dock_route, escape_route
    cancel_nav(); mode = 'auto'; docking = True; dock_phase = 'route'; turn_remaining = 0.
    recovery.reset(); escape_route = []
    x, y, _ = pose(); dock_route = dock_route_from(x, y)
    log(reason)


def start_nav(target, then=None):
    """Drive to a named place; `then` are actions to run on arrival (e.g. look)."""
    global mode, nav_route, nav_target, nav_yaw, pending, docking, turn_remaining, tour_idx, escape_route
    if target not in L.TARGETS:
        log('Не знаю, где это: ' + target); return False
    if emergency or fault or charging or (gas >= 100 and gas_phase != 'going'):
        log('Сейчас не могу поехать: ' + ('аварийная остановка' if emergency else 'отказ датчика' if fault else 'идёт зарядка' if charging else 'сигнал газа'))
        return False
    x, y, _ = pose()
    nav_route = L.route_to(x, y, target); nav_target = target; nav_yaw = L.TARGETS[target][2]
    recovery.reset(); escape_route = []
    pending = list(then or []); mode = 'auto'; docking = False; turn_remaining = 0.
    log('Еду: ' + L.TARGET_NAMES[target]); return True


def do_look(question=''):
    if not ai or not ai.ready:
        log('Камера: ИИ недоступен (нет ключа Gemini)'); return
    shot = save_photo('look')
    if not shot:
        log('Камера ещё не готова'); return
    log('Смотрю камерой: ' + (question or 'что впереди'))
    ai.ask_image(shot[1], question, where_text())


def handle(action):
    """Commands from the keyboard, the control panel and the voice AI."""
    global mode, emergency, manual, manual_until, turn_remaining, lights, docking, view, speed_scale, escape_route
    if action.startswith('scenario:'):
        setup_scenario(action.split(':', 1)[1]); return
    if action.startswith('human:'):
        command = action.split(':', 1)[1]
        if command == 'on': message = resident.add()
        elif command == 'off':
            message = resident.remove()
            if view == 'human':
                view = 'robot'; x, y, yaw = pose(); house.set_view('robot', (x, y), yaw)
        elif command == 'daily': message = resident.daily()
        else: message = resident.choose(command)
        log(message); return
    if action.startswith('simrate:'):
        raw = action.split(':', 1)[1]
        if raw not in ('1', '2', '4', '8', 'max'): return
        rate = None if raw == 'max' else float(raw)
        sim_clock.set(rate, robot.getTime())
        robot.simulationSetMode(Supervisor.SIMULATION_MODE_REAL_TIME if rate == 1 else Supervisor.SIMULATION_MODE_FAST)
        log('Время симуляции: ' + ('максимум' if rate is None else '%g×' % rate)); return
    if action.startswith('smart:'):
        message = house.toggle(action.split(':', 1)[1])
        if message: log(message)
        return
    if action.startswith('view:'):
        requested_view = action.split(':', 1)[1]
        if requested_view == 'human' and not resident.enabled:
            log('Сначала добавьте человека'); return
        view = requested_view; x, y, yaw = pose(); house.set_view(view, (x, y), yaw, (resident.x, resident.y) if resident.enabled else None, resident.yaw)
        log('Камера: ' + {'robot': 'за роботом', 'face': 'лицо робота (спереди)', 'house': 'весь дом', 'human': 'человек'}.get(view, view)); return
    if action in ('speed_up', 'speed_down'):
        action = 'speed:%.2f' % (speed_scale + (.2 if action == 'speed_up' else -.2))
        if dashboard and dashboard.alive: dashboard.set_speed(max(.4, min(1.4, float(action[6:]))))
    if action.startswith('speed:'):
        try: speed_scale = max(.4, min(1.4, float(action[6:])))
        except ValueError: return
        log('Скорость: %d %% (%.2f м/с)' % (round(speed_scale * 100), CRUISE * speed_scale * 0.05)); return
    if action.startswith('goto:'):
        start_nav(action[5:]); return
    if action == 'look':
        do_look(); return
    if action.startswith('kitchen:'):
        handle_kitchen(action[8:]); return
    if action.startswith('ai:text:'):
        if ai: ai.ask_text(action[8:])
        return
    if action in ('ai:listen', 'ai:mic'):
        if ai: ai.toggle_listening()
        return
    if action.startswith('ai:mic_device:'):
        if ai: ai.set_device(int(action.rsplit(':', 1)[1]))
        return
    if action == 'estop':
        emergency = True; mode = 'manual'; docking = False; cancel_nav(); manual = (0., 0.); manual_until = 0.; recovery.reset(); escape_route = []; log('Аварийная остановка')
    elif action == 'release':
        emergency = False; mode = 'manual'; manual = (0., 0.); manual_until = 0.; log('Остановка снята, моторы остаются выключенными')
    elif action == 'manual':
        mode = 'manual'; docking = False; cancel_nav(); manual = (0., 0.); manual_until = 0.; recovery.reset(); escape_route = []; log('Ручной режим')
    elif action in ('auto', 'go_dock'):
        if emergency: log('Сначала снимите аварийную остановку')
        elif fault: log('Авторежим недоступен: отказ датчика')
        elif gas >= 100: log('Автопоездка недоступна: учебный сигнал газа')
        elif charging: log('Идёт зарядка, дождитесь 100 %')
        elif action == 'go_dock': start_docking('Еду на зарядную станцию')
        elif battery < 15: start_docking('Низкий заряд: еду на зарядную станцию')
        else: cancel_nav(); mode = 'auto'; docking = False; turn_remaining = 0.; recovery.reset(); escape_route = []; log('Автопоездка включена' + (' · обход дома' if scenario == 'room' else ''))
    elif action in ('lights', 'lights_on', 'lights_off'):
        lights = (not lights) if action == 'lights' else action == 'lights_on'
        led.set(1 if lights else 0); log('Фонари ' + ('включены' if lights else 'выключены'))
    elif action == 'record':
        toggle_recording()


def handle_kitchen(command):
    if command == 'recipe':
        if ai: ai.ask_text('Предложи один рецепт из продуктов, которые сейчас есть в холодильнике. Недостающее добавь в список покупок.')
    elif command == 'shopping':
        if ai: ai.ask_text('Посмотри, что есть в холодильнике, и составь список покупок на 2–3 дня для простых блюд. Добавь продукты через shop_add.')
    else:
        message = kitchen.apply(command)
        if message: log(message)


def run_ai_actions(actions, question=''):
    """Run AI actions in order; a goto_* action postpones the rest until NOVA arrives."""
    global look_question
    robot_actions = {'auto_start': 'auto', 'auto_stop': 'manual', 'go_dock': 'go_dock', 'estop': 'estop', 'lights_on': 'lights_on',
                     'lights_off': 'lights_off', 'view_robot': 'view:robot', 'view_house': 'view:house', 'view_face': 'view:face',
                     'faster': 'speed_up', 'slower': 'speed_down'}
    actions = [a for a in actions if isinstance(a, str)]
    for i, a in enumerate(actions):
        if a.startswith('goto_'):
            look_question = question
            start_nav(a[5:], actions[i + 1:]); return
        if a == 'look':
            do_look(question or look_question)
        elif a.startswith(('shop_', 'fridge_')):
            message = kitchen.apply(a)
            if message: log(message)
        elif a in robot_actions:
            if a == 'auto_start' and mode == 'auto': continue
            handle(robot_actions[a])
        else:
            message = house.apply(a)
            if message: log(message)


detour_until = 0.
# Wheel speeds in rad/s (wheel radius 0.05 m): CRUISE 6.5 rad/s = 0.33 m/s, scaled by the speed slider.
CRUISE = 6.5
speed_scale = 1.0
front_now = 2.0


def manual_speeds():
    """Wheel speeds for the arrow keys and the hold buttons of the control panel."""
    v = CRUISE * speed_scale; turn = 2.2 + 1.3 * speed_scale
    return {'forward': (v, v), 'back': (-.65 * v, -.65 * v), 'left': (-turn, turn), 'right': (turn, -turn)}


def avoid(dt, l, r, duration=.6):
    """Back off while turning towards the freer side, then drive straight a little to get around it."""
    global turn_remaining, turn_direction, detour_until
    if turn_remaining <= 0:
        turn_direction = 1 if l > r else -1; turn_remaining = duration
    turn_remaining -= dt
    if turn_remaining <= 0:
        detour_until = robot.getTime() + 1.0
    return -1. - 2. * turn_direction, -1. + 2. * turn_direction


def detour(f, l, r):
    """Straight run after an avoidance turn; None when finished or blocked."""
    global detour_until
    if robot.getTime() >= detour_until:
        return None
    if f < .3:
        detour_until = 0.; return None
    bias = (.22 - l) * 8 if l < .22 else -(.22 - r) * 8 if r < .22 else 0.
    v = 4. * min(1., speed_scale)
    return v - bias, v + bias


def steer(target, x, y, yaw, l, r):
    """Differential-drive steering towards a point; side sensors push away from walls."""
    dx, dy = target[0] - x, target[1] - y
    dist = math.hypot(dx, dy); diff = wrap(math.atan2(dy, dx) - yaw)
    turn = max(-2.5, min(2.5, diff * 3.))
    cruise = CRUISE * speed_scale
    fwd = cruise if abs(diff) < .25 else min(cruise, 3.) if abs(diff) < .8 else 0.
    if dist < .5: fwd = min(fwd, 1.5 + dist * 5.)          # slow down before a waypoint
    if front_now < .7: fwd = min(fwd, 1.5 + front_now * 4.)  # and in front of obstacles
    if fwd > 0:
        if l < .22: turn -= (.22 - l) * 8
        if r < .22: turn += (.22 - r) * 8
    return fwd - turn, fwd + turn, dist


def spin_to(yaw_target, yaw):
    diff = wrap(yaw_target - yaw)
    spin = max(-3., min(3., diff * 4.)); spin = math.copysign(max(abs(spin), .6), spin)
    return -spin, spin, abs(diff) < .04


def dock_step(dt, x, y, yaw, f, l, r):
    """Route to the station like the HTML version, then turn and reverse onto the charging pad."""
    global dock_phase, charging, docking, mode, dock_route
    if dock_phase == 'route':
        if not dock_route:
            dock_route = dock_route_from(x, y)
        target = dock_route[0]; last = len(dock_route) == 1
        near_goal = math.hypot(x - L.DOCK_APPROACH[0], y - L.DOCK_APPROACH[1]) < .6
        vl, vr, dist = steer(target, x, y, yaw, l, r)
        spinning = abs(vl + vr) < .1        # turning in place is safe even next to a chair
        if turn_remaining > 0 or (f < .25 and not near_goal and not spinning):
            vl, vr = avoid(dt, l, r); return vl, vr, 'Препятствие на пути к станции: объезжаю'
        side = None if spinning else detour(f, l, r)
        if side and not near_goal:
            return side[0], side[1], 'Препятствие на пути к станции: объезжаю'
        if dist < (.1 if last else .2):
            dock_route.pop(0)
            if last: dock_phase = 'align'
        return vl, vr, 'Возвращаюсь на зарядную станцию'
    if dock_phase == 'align':
        vl, vr, ok = spin_to(L.DOCK_YAW, yaw)
        if ok: dock_phase = 'reverse'
        return vl, vr, 'Разворачиваюсь к станции'
    # reverse onto the pad, correcting the sideways error
    ex = x - L.DOCK[0]
    diff = wrap(L.DOCK_YAW - max(-.3, min(.3, 2. * ex)) - yaw)
    if y <= L.DOCK[1] + .01:
        charging = True; docking = False; mode = 'manual'; log('Робот на станции: идёт зарядка')
        return 0., 0., 'Зарядка'
    return -1.6 - diff * 3., -1.6 + diff * 3., 'Заезжаю на станцию задним ходом'


def nav_step(dt, x, y, yaw, f, l, r):
    """Follow the planned route; returns wheel speeds, message and whether the target was reached."""
    global nav_route
    name = L.TARGET_NAMES.get(nav_target, nav_target)
    if nav_route:
        target = nav_route[0]; last = len(nav_route) == 1
        near_goal = last and math.hypot(target[0] - x, target[1] - y) < .45
        vl, vr, dist = steer(target, x, y, yaw, l, r)
        spinning = abs(vl + vr) < .1        # turning in place is safe even next to a chair
        if turn_remaining > 0 or (f < .25 and not near_goal and not spinning):
            vl, vr = avoid(dt, l, r); return vl, vr, 'Объезжаю препятствие по пути: ' + name, False
        side = None if spinning else detour(f, l, r)
        if side and not near_goal:
            return side[0], side[1], 'Объезжаю препятствие по пути: ' + name, False
        if dist < (.12 if last else .2):
            nav_route.pop(0)
        return vl, vr, 'Еду: %s' % name, False
    if nav_yaw is not None:
        vl, vr, ok = spin_to(nav_yaw, yaw)
        if not ok: return vl, vr, 'Поворачиваюсь: ' + name, False
    return 0., 0., 'Приехала: ' + name, True


def tour_step(dt, x, y, yaw, f, l, r):
    global tour_idx, last_room
    target = L.TOUR[tour_idx]
    vl, vr, dist = steer(target, x, y, yaw, l, r)
    spinning = abs(vl + vr) < .1
    if turn_remaining > 0 or (f < .25 and not spinning):
        vl, vr = avoid(dt, l, r); return vl, vr, 'Обнаружено препятствие: отъезжаю и поворачиваю'
    side = None if spinning else detour(f, l, r)
    if side:
        return side[0], side[1], 'Объезжаю препятствие'
    if dist < .2:
        tour_idx = (tour_idx + 1) % len(L.TOUR)
    room = L.room_of(x, y)
    if room != last_room:
        last_room = room; log('Обход дома: ' + L.ROOM_NAMES[room])
    return vl, vr, 'Обход дома: точка %d из %d (%s)' % (tour_idx + 1, len(L.TOUR), L.ROOM_NAMES[room])


def gas_response(dt):
    """Automatic reaction to the simulated gas leak: alarm, ventilation, stove off, inspection photo."""
    global gas_phase, gas
    if gas_phase == 'alarm':
        log('ТРЕВОГА: учебная утечка газа на кухне (%.0f усл. ед.)' % gas)
        for message in (house.apply('windows_open'), house.apply('curtains_open'), house.set_stove(False), house.apply('ac_off')):
            if message: log(message)
        say('Внимание! Обнаружена утечка газа на кухне. Открываю окна и выключаю плиту. Пожалуйста, покиньте дом.')
        gas_phase = 'going'
        if not start_nav('stove'):
            gas_phase = 'venting'
    if gas_phase == 'going' and nav_target != 'stove':
        gas_phase = 'venting'                          # the trip was cancelled (e.g. emergency stop)
    if gas_phase in ('going', 'venting') and house.windows:
        gas = max(25., gas - dt * 3.5)               # ventilation through the open windows
    if gas_phase == 'venting' and gas < 100:
        gas_phase = 'done'; log('Учебный сигнал газа ниже порога: это имитация, не измерение'); say('Учебный сигнал газа уменьшился. Это только симуляция.')
        if face: face.happy(robot.getTime(), 3)


def gas_arrived():
    global gas_phase
    shot = save_photo('gas')
    if shot: log('Фото места утечки сохранено: logs/' + shot[0].name)
    say('Я у плиты. Плита выключена, окна открыты, фото сохранено. Жду, пока помещение проветрится.')
    gas_phase = 'venting' if gas >= 100 else 'done'
    if gas_phase == 'done': log('Учебный сигнал газа ниже порога: это имитация, не измерение')


def arrived():
    global mode, pending, nav_target
    target = nav_target; then = pending
    mode = 'manual'
    nav_target_saved = target
    cancel_nav(); nav_target = nav_target_saved   # remember where we are for "look"
    log('Приехала: ' + L.TARGET_NAMES.get(target, target))
    if face: face.happy(robot.getTime())
    if target == 'stove' and gas_phase == 'going':
        gas_arrived()
    elif then:
        run_ai_actions(then, look_question)


if test_scenario:
    setup_scenario(test_scenario)
    mode = 'manual' if os.environ.get('NOVA_TEST_HOLD') else ('auto' if test_scenario not in ('battery', 'fault', 'gas') or os.environ.get('NOVA_TEST_AUTO') == '1' else 'manual')
    if os.environ.get('NOVA_TEST_GOTO'):
        then = (['look'] if os.environ.get('NOVA_TEST_LOOK') == '1' else []) + [a for a in os.environ.get('NOVA_TEST_THEN', '').split(',') if a]
        start_nav(os.environ['NOVA_TEST_GOTO'], then or None)
if test and os.environ.get('NOVA_TEST_HUMAN_POS'):
    try:
        hx, hy = (float(v) for v in os.environ['NOVA_TEST_HUMAN_POS'].split(','))
        resident.choose('living'); resident.x, resident.y = hx, hy; resident.route = []; resident.phase = 'activity'
    except (TypeError, ValueError):
        print('NOVA: invalid NOVA_TEST_HUMAN_POS', flush=True)
if test and os.environ.get('NOVA_TEST_VIEW'):
    handle('view:' + os.environ['NOVA_TEST_VIEW'])
if test and os.environ.get('NOVA_TEST_RECORD') == '1':
    toggle_recording()
log('Стрелки — движение; A — авто; M — ручной; D — на станцию; V — камеры; F — лицо робота; L — посмотреть; пробел — стоп; R — снять стоп.')

while robot.step(step) != -1:
    now = robot.getTime(); dt = max(0., now - last_time); last_time = now
    # Test-only: emulate a temporarily pinned robot without altering the world file.
    if test and os.environ.get('NOVA_TEST_PIN_SECONDS') and .5 < now < float(os.environ['NOVA_TEST_PIN_SECONDS']):
        self_node.getField('translation').setSFVec3f([L.START[0], L.START[1], .002])
        self_node.getField('rotation').setSFRotation([0, 0, 1, L.START_YAW]); self_node.resetPhysics()
    if dashboard and dashboard.alive and time.monotonic() - last_ui > .07:
        dashboard.pump(); last_ui = time.monotonic()
    actions = []
    if dashboard:
        while dashboard.queue: actions.append(dashboard.queue.popleft())
    while test_actions and now >= float(test_actions[0][0]):
        actions.append(str(test_actions.pop(0)[1]))
    k = keyboard.getKey()
    while k != -1:
        if k in (ord('A'), ord('a')): actions.append('auto')
        elif k in (ord('M'), ord('m')): actions.append('manual')
        elif k in (ord('D'), ord('d')): actions.append('go_dock')
        elif k in (ord('V'), ord('v')): actions.append({'robot': 'view:face', 'face': 'view:house'}.get(view, 'view:robot'))
        elif k in (ord('F'), ord('f')): actions.append('view:face')
        elif k in (ord('L'), ord('l')): actions.append('look')
        elif k == 32: actions.append('estop')
        elif k in (ord('R'), ord('r')): actions.append('release')
        elif k in (Keyboard.UP, Keyboard.DOWN, Keyboard.LEFT, Keyboard.RIGHT):
            mapping = manual_speeds(); key_names = {Keyboard.UP: 'forward', Keyboard.DOWN: 'back', Keyboard.LEFT: 'left', Keyboard.RIGHT: 'right'}
            if not emergency and not fault and not charging and battery >= 15 and gas < 100:
                mode = 'manual'; docking = False; cancel_nav(); manual = mapping[key_names[k]]; manual_until = now + .22
        k = keyboard.getKey()
    for action in actions:
        handle(action)
    if ai:
        while ai.results:
            item = ai.results.popleft()
            if item[0] == 'reply':
                reply, ai_actions, extras = item[1], item[2], item[3] if len(item) > 3 else {}
                if dashboard and dashboard.alive: dashboard.ai_text(reply)
                log(('NOVA видит: ' if extras.get('vision') else 'NOVA: ') + reply)
                if extras.get('recipe'):
                    text = kitchen.set_recipe(extras['recipe'])
                    if text: log('Рецепт: ' + text.splitlines()[0])
                run_ai_actions(ai_actions, extras.get('look_question', ''))
                say(reply); face.happy(now)
            else:
                if dashboard and dashboard.alive: dashboard.ai_text(item[1])
                if item[0] == 'error': log(item[1])
    if scenario == 'person':
        place('PERSON', (L.START[0] + .9, L.START[1] + .75 * math.sin(now * 1.0), 0.))
    if dashboard and dashboard.alive and dashboard.held and not emergency and not fault and not charging and battery >= 15 and gas < 100:
        mapping = manual_speeds()
        mode = 'manual'; docking = False; cancel_nav(); manual = mapping[dashboard.held]; manual_until = now + .22
    test_hold = os.environ.get('NOVA_TEST_HOLD', '') if test else ''
    if test_hold in manual_speeds() and mode == 'manual' and not emergency and not fault and not charging:
        manual = manual_speeds()[test_hold]; manual_until = now + .22
    if gas_phase in ('alarm', 'going', 'venting'):
        gas_response(dt)
    house.set_gas_cloud(max(0., min(1., (gas - 25.) / 155.)))
    if gas >= 100:
        led.set(1 if int(now * 3) % 2 else 0)        # flashing headlights as an alarm
    elif gas_phase == 'done':
        led.set(1 if lights else 0); gas_phase = None
    x, y, yaw = pose()
    if (x - world_path[-1][0]) ** 2 + (y - world_path[-1][1]) ** 2 > .0004:
        world_path.append((x, y))
        if len(world_path) > 1500: world_path = world_path[-1500:]
    resident.update(dt, now, (x, y))
    resident_xy = (resident.x, resident.y) if resident.enabled else None
    if resident_xy:
        d = math.hypot(x - resident.x, y - resident.y)
        human_min_distance = d if human_min_distance is None else min(human_min_distance, d)
        event = (resident.activity, resident.phase)
        if event != human_event:
            human_event = event
            if resident.phase in ('activity', 'blocked'): log('Человек: ' + resident.status)
    else:
        human_event = None; human_min_distance = None
    house.update(dt, (x, y), resident_xy)
    # Read real simulated Webots devices; the vacuum is lower than the sensors, so its known position is fused in.
    readings = [front.getValue(), left_sensor.getValue(), right_sensor.getValue(), rear_sensor.getValue()] + [sensor.getValue() for sensor in low_sensors]
    if test and os.environ.get('NOVA_TEST_INVALID_SENSOR') == '1' and now > .5:
        readings[0] = float('nan')
    if not all(valid_distance(value) for value in readings):
        if not fault: log('Некорректные показания датчика расстояния: движение остановлено')
        fault = True
    f, l, r, rear, low_l, low_r = [max(0., min(2., value)) if valid_distance(value) else 0. for value in readings]
    raw_front = f
    f = min(f, low_l, low_r, house.vacuum_ahead(x, y, yaw), resident.distance_ahead(x, y, yaw))
    front_now = f
    house.face_view_step(dt, (x, y), yaw)
    house.human_view_step(resident_xy, resident.yaw)
    reached = False
    if emergency: vl = vr = 0.; state = 'EMERGENCY'; message = 'Моторы выключены. Снимите остановку вручную.'
    elif fault: vl = vr = 0.; state = 'FAULT'; message = 'Имитирован отказ переднего датчика. Движение запрещено.'
    elif gas >= 100 and gas_phase == 'going' and nav_target == 'stove' and mode == 'auto':
        vl, vr, message, reached = nav_step(dt, x, y, yaw, f, l, r); state = 'GAS'; message = 'Утечка газа: ' + message
    elif gas >= 100: vl = vr = 0.; state = 'GAS'; mode = 'manual'; message = 'Учебный сигнал газа: окна открыты, идёт проветривание.'
    elif charging:
        vl = vr = 0.; state = 'CHARGING'; message = 'Ускоренная имитация зарядки: %.0f %%' % battery
        battery = min(100., battery + dt * CHARGE_RATE)
        if battery >= 100.: charging = False; log('Зарядка завершена (100 %)')
    elif mode == 'auto' and (docking or battery < 15):
        if not docking: start_docking('Низкий заряд: возвращаюсь на станцию')
        vl, vr, message = dock_step(dt, x, y, yaw, f, l, r); state = 'CHARGING' if charging else 'DOCKING'
    elif battery < 15: vl = vr = 0.; state = 'LOW'; mode = 'manual'; message = 'Низкий заряд: включите автопоездку или нажмите «На станцию».'
    elif mode == 'auto' and nav_route is not None:
        vl, vr, message, reached = nav_step(dt, x, y, yaw, f, l, r); state = 'GOTO'
    elif mode == 'auto' and scenario == 'room':
        vl, vr, message = tour_step(dt, x, y, yaw, f, l, r); state = 'TOUR'
    elif mode == 'auto':
        if turn_remaining > 0:
            turn_remaining -= dt; vl = -2.5 * turn_direction; vr = 2.5 * turn_direction; state = 'AVOIDING'; message = 'Обнаружено препятствие: разворот к свободной стороне.'
        elif f < .38 or l < .2 or r < .2:
            turn_direction = 1 if l > r else -1; turn_remaining = 1.2 if f < .38 else .5; vl = -2.5 * turn_direction; vr = 2.5 * turn_direction; state = 'AVOIDING'; message = 'Обнаружено препятствие: разворот к свободной стороне.'
        else: vl = vr = min(CRUISE * speed_scale, 1.5 + f * 5.); state = 'AUTO'; message = 'Автопоездка: контроль пространства впереди.'
    else:
        vl, vr = manual if now < manual_until else (0., 0.)
        if vl > 0 and vr > 0 and f < .6:      # brake smoothly before an obstacle at the higher speed
            cap = max(0., (f - .18) * 12.); vl = min(vl, cap); vr = min(vr, cap)
        if f < .2 and manual[0] > 0 and manual[1] > 0 and now < manual_until:
            vl = vr = 0.; state = 'BLOCKED'; message = 'Препятствие впереди. Движение вперёд остановлено.'
        else: state = 'MANUAL'; message = 'Удерживайте кнопки или используйте стрелки.'
    if reached:
        vl = vr = 0.; arrived()
    vl = max(-9.5, min(9.5, vl)); vr = max(-9.5, min(9.5, vr))
    # If there is no progress for several seconds, reverse/turn and try a
    # collision-inflated grid route to the active waypoint. Stop after retries.
    active = mode == 'auto' and (state in ('TOUR', 'AUTO', 'GOTO', 'GAS', 'AVOIDING') or (state == 'DOCKING' and dock_phase == 'route'))
    goal = (nav_route[0] if nav_route else L.TOUR[tour_idx] if scenario == 'room' and state == 'TOUR'
            else dock_route[0] if docking and dock_phase == 'route' and dock_route else None)
    if active and not reached:
        if escape_route and recovery.phase == 'idle':
            target = escape_route[0]
            if math.hypot(target[0] - x, target[1] - y) < .16:
                escape_route.pop(0)
            if escape_route:
                vl, vr, _ = steer(escape_route[0], x, y, yaw, l, r)
                if f < .25 and (vl + vr) > 0: vl, vr = avoid(dt, l, r)
                message = 'Объезжаю препятствие по новой траектории'
        saved_phase = recovery.phase
        recovery_cmd = recovery.update(now, x, y, vl, vr, f, l, r, rear, goal)
        if recovery.replan and goal:
            extra = [(resident.x, resident.y, .24)] if resident.enabled else []
            escape_route = planner.plan((x, y), goal, extra)
            log('Новый путь вокруг препятствия построен' if escape_route else 'Путь вокруг препятствия не найден')
        if recovery_cmd:
            vl, vr, message = recovery_cmd; state = 'RECOVERY'
            if saved_phase == 'idle' and recovery.phase != 'idle': log(message)
    elif state not in ('RECOVERY',):
        recovery.reset(); escape_route = []
    hard_stop = state in ('EMERGENCY', 'FAULT', 'LOW', 'CHARGING') or reached or (state == 'GAS' and gas_phase != 'going')
    hard_stop = hard_stop or (state == 'MANUAL' and now >= manual_until)
    vl, vr, limit = motion_guard.step(vl, vr, dt, f, rear, stop=hard_stop,
                                      docking_reverse=state == 'DOCKING' and dock_phase == 'reverse')
    if limit == 'front': message = 'Снижаю скорость: препятствие впереди.'
    elif limit == 'rear': message = 'Снижаю скорость: препятствие сзади.'
    if state == 'MANUAL' and limit in ('front', 'rear') and abs(vl + vr) < .025:
        state = 'BLOCKED'
    left.setVelocity(vl); right.setVelocity(vr)
    battery = max(0., battery - dt * (abs(vl) + abs(vr)) * .001)
    # Face on the screen
    talking = bool(ai and ai._speech and ai._speech.poll() is None)
    expression = ('alert' if gas >= 100 or emergency else 'sleepy' if charging else 'sad' if fault or battery < 15 else
                  'thinking' if ai and ai.busy else 'surprised' if f < .25 and (vl + vr) > 0 else 'normal')
    face.update(now, expression, (vr - vl) / 5., talking)
    values = [e.getValue() for e in encoders]
    if last_encoder is not None and dt > 0:
        left_distance = (values[0] - last_encoder[0]) * wheel_radius; right_distance = (values[1] - last_encoder[1]) * wheel_radius
        travel = (left_distance + right_distance) / 2; rotation = (right_distance - left_distance) / track
        odom_x += travel * math.cos(odom_heading + rotation / 2); odom_y += travel * math.sin(odom_heading + rotation / 2); odom_heading += rotation; actual_speed = travel / dt
        # odometry is relative to the start pose; drawn in house coordinates
        c, s = math.cos(L.START_YAW), math.sin(L.START_YAW); wx = L.START[0] + c * odom_x - s * odom_y; wy = L.START[1] + s * odom_x + c * odom_y
        if (wx - path[-1][0]) ** 2 + (wy - path[-1][1]) ** 2 > .0004: path.append((wx, wy))
        if len(path) > 1500: path = path[-1500:]
    last_encoder = values
    if record_writer and now >= next_record:
        try:
            position = gps.getValues(); attitude = imu.getRollPitchYaw()
            record_writer.writerow([round(now, 3), scenario, state, round(battery, 2), round(gas, 1), round(f, 3), round(l, 3), round(r, 3), round(rear, 3), round(values[0], 3), round(values[1], 3),
                                    round(actual_speed, 3), round(odom_x, 3), round(odom_y, 3), round(position[0], 3), round(position[1], 3), *[round(v, 4) for v in attitude], int(fault)])
            next_record = now + .2
        except (OSError, ValueError) as exc:
            log('Ошибка записи телеметрии: ' + str(exc)); record_file.close(); record_file = None; record_writer = None
    if state != last_state:
        last_state = state
        log({'AUTO': 'Автопоездка', 'TOUR': 'Обход дома', 'GOTO': 'Еду к цели', 'AVOIDING': 'Препятствие: выбираю направление обхода',
             'MANUAL': 'Готов к ручному управлению', 'BLOCKED': 'Препятствие: движение остановлено', 'LOW': 'Низкий заряд: моторы остановлены',
             'DOCKING': 'Еду на зарядную станцию', 'CHARGING': 'Зарядка', 'GAS': 'Учебный сигнал газа', 'FAULT': 'Отказ датчика: моторы остановлены',
             'EMERGENCY': 'Аварийная остановка', 'RECOVERY': 'Восстановление движения'}[state])
    if dashboard and dashboard.alive and now % 0.2 < step / 1000:
        roll, pitch, gyaw = imu.getRollPitchYaw(); position = gps.getValues(); lux = light_sensor.getValue()
        names = {'AUTO': 'АВТОПОЕЗДКА', 'TOUR': 'ОБХОД ДОМА', 'GOTO': 'ЕДУ К ЦЕЛИ', 'AVOIDING': 'ОБХОД ПРЕПЯТСТВИЯ', 'MANUAL': 'РУЧНОЙ РЕЖИМ',
                 'BLOCKED': 'ПРЕПЯТСТВИЕ', 'LOW': 'НИЗКИЙ ЗАРЯД', 'DOCKING': 'ВОЗВРАТ НА СТАНЦИЮ', 'CHARGING': 'ЗАРЯДКА', 'GAS': 'УТЕЧКА ГАЗА · ИМИТАЦИЯ',
                 'FAULT': 'ОТКАЗ ДАТЧИКА', 'EMERGENCY': 'АВАРИЙНАЯ ОСТАНОВКА', 'RECOVERY': 'ПОИСК ВЫХОДА'}
        shown_human = resident_xy
        if shown_human is None and scenario == 'person' and nodes.get('PERSON'):
            p = nodes['PERSON'].getPosition(); shown_human = (p[0], p[1])
        requested = 'максимум' if sim_clock.rate is None else '%g×' % sim_clock.rate
        dash = {'status': names[state], 'message': message, 'front': 'ОТКАЗ' if fault else '%.2f м' % f, 'left': '%.2f м' % l, 'right': '%.2f м' % r, 'rear': '%.2f м' % rear,
                'front_m': f, 'speed': '%+.2f м/с' % actual_speed, 'battery': '%.1f %%' % battery, 'battery_pct': battery,
                'imu': '%.1f° / %.1f° / %.1f°' % tuple(math.degrees(a) for a in (roll, pitch, gyaw)), 'enc': '%.1f / %.1f рад' % tuple(values),
                'odom': '%.2f, %.2f м' % (odom_x, odom_y), 'gps': '%.2f, %.2f м' % (position[0], position[1]), 'room': L.ROOM_NAMES[L.room_of(x, y)],
                'light': '%.0f усл. ед.' % lux, 'gas': '%.0f усл. ед.' % gas, 'camera': '320 × 240 · Webots', 'path': world_path, 'odom_path': path, 'pose': (x, y, yaw),
                'route': list(escape_route or nav_route or (dock_route if docking and dock_phase == 'route' else None) or []), 'vacuum': (house.vac['x'], house.vac['y']) if house.vac else None, 'human': shown_human,
                'human_status': resident.status, 'sim_rate_text': 'Задано: %s; фактически: %.1f× (зависит от компьютера)' % (requested, sim_clock.actual), 'recording': bool(record_file),
                'smart': house.state(), 'ai_ready': bool(ai and ai.ready), 'ai_listening': bool(ai and ai.listening), 'ai_level': ai.level if ai else 0.,
                'fridge': kitchen.fridge, 'shopping': kitchen.shopping, 'recipe': kitchen.recipe}
        dashboard.update(dash)
    if test and int(now // 5) > last_trace:
        last_trace = int(now // 5); pos = self_node.getPosition(); rot = self_node.getOrientation()
        print('TRACE t=%.1f pos=(%.3f,%.3f,%.3f) tilt=%.3f front=%.3f raw=%.3f low=(%.3f,%.3f) rear=%.3f wheels=(%.3f,%.3f) state=%s gas=%.0f human=%s' % (now, *pos, rot[6], f, raw_front, low_l, low_r, rear, vl, vr, state, gas, resident.phase), flush=True)
    if test and os.environ.get('NOVA_TEST_FACEVIEW') and house and house.view and now > float(os.environ.get('NOVA_TEST_TIME', '7')) - 1:
        pos = self_node.getPosition(); rot = self_node.getOrientation(); yaw = math.atan2(rot[3], rot[0])
        eye = (pos[0] + 0.55 * math.cos(yaw), pos[1] + 0.55 * math.sin(yaw), 0.32)   # in front of NOVA, looking at its face
        house.view.getField('follow').setSFString('')
        house.view.getField('position').setSFVec3f(list(eye))
        house.view.getField('orientation').setSFRotation(L.look_at(eye, (pos[0], pos[1], 0.24)))
    if test and os.environ.get('NOVA_TEST_HUMAN_VIEW') and resident.enabled and house.view and now > float(os.environ.get('NOVA_TEST_TIME', '7')) - 1:
        if not house.human_view: house.set_view('human', (x, y), yaw, resident_xy, resident.yaw)
        house.human_view_step(resident_xy, resident.yaw)
    if test and now > float(os.environ.get('NOVA_TEST_TIME', '7')) and not (ai and (ai.busy or ai.results)):
        result_path = os.environ.get('NOVA_TEST_RESULT_PATH')
        if result_path:
            result = {'scenario': scenario, 'position': list(self_node.getPosition()), 'encoders': values,
                      'front': f, 'rear': rear, 'wheels': [vl, vr], 'state': state, 'battery': battery,
                      'gas': gas, 'time': now, 'human_enabled': resident.enabled, 'human_activity': resident.activity,
                      'human_phase': resident.phase, 'human_position': [resident.x, resident.y], 'human_sit': resident.sit,
                      'human_min_distance': human_min_distance,
                      'clock_requested': sim_clock.rate, 'clock_actual': sim_clock.actual,
                      'map_path_last': world_path[-1], 'odom_path_last': path[-1], 'room': L.room_of(x, y),
                      'recovery_phase': recovery.phase, 'recovery_attempts': recovery.attempts}
            Path(result_path).write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
        if resident.enabled:
            print('NOVA_HUMAN activity=%s phase=%s position=(%.3f,%.3f) sit=%.2f status=%s' % (resident.activity, resident.phase, resident.x, resident.y, resident.sit, resident.status), flush=True)
        print('NOVA_TEST scenario=%s position=%s encoders=%s front=%.3f rear=%.3f wheels=(%.3f,%.3f) state=%s battery=%.1f gas=%.0f' % (scenario, self_node.getPosition(), values, f, rear, vl, vr, state, battery, gas), flush=True)
        image = os.environ.get('NOVA_TEST_IMAGE')
        if image: robot.exportImage(image, 100)
        if record_file: record_file.close()
        if dashboard and dashboard.alive: dashboard.close()
        time.sleep(.1)  # allow Webots to drain the controller's final test output
        robot.simulationQuit(0)
        break
    sim_clock.tick(now)
if record_file: record_file.close()
if ai: ai.close()
