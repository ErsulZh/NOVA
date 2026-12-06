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
from nova_resident import Resident, ACTIVITIES, SOFA_SEAT
from nova_journal import classify, JournalFile
from nova_odometry import PoseEstimate
from nova_localize import MapMatcher
from nova_detect import PersonDetector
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
self_node = robot.getSelf(); nodes = {name: robot.getFromDef(name) for name in ('OBSTACLE', 'LOW_OBSTACLE', 'PASSAGE_LEFT', 'PASSAGE_RIGHT', 'PERSON', 'TEST_POLE', 'TEST_CHAIR')}
house = SmartHome(robot)
resident = Resident(robot)
sim_clock = SimulationClock()
recovery = Recovery()
planner = GridPlanner(radius=round(L.FOOTPRINT_RADIUS + .02, 3), rects=L.DOOR_LEAVES)   # real swept radius 0.214 m + 2 cm margin; open door leaves
escape_route = []
blocked_marks = []        # (x, y, radius, time) spots where NOVA got stuck; forgotten after BLOCK_MEMORY seconds
BLOCK_MEMORY = 120.
no_path_reason = ''       # shown while NOVA waits after giving up a task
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
stuck_ref = (L.START[0], L.START[1], 0.); last_room = None; last_xy = L.START
odom_world = (L.START[0], L.START[1], L.START_YAW)
estimate = PoseEstimate(.05, .23, 'imu'); estimate.reset(L.START[0], L.START[1], L.START_YAW)   # encoders + IMU heading
est_enc = PoseEstimate(.05, .23, 'encoders'); est_enc.reset(L.START[0], L.START[1], L.START_YAW)  # encoders only
est_map = PoseEstimate(.05, .23, 'imu'); est_map.reset(L.START[0], L.START[1], L.START_YAW)      # + map matching
matcher = MapMatcher(); next_match = 0.
est_path = [L.START]; map_path = [L.START]
# NOVA_NAV_POSE=estimate: drive on the encoders+IMU+map estimate instead of the Webots supervisor pose (study mode).
NAV_ON_ESTIMATE = os.environ.get('NOVA_NAV_POSE') == 'estimate'


IMU_DRIFT = math.radians(float(os.environ.get('NOVA_IMU_DRIFT_DEG_MIN', '0'))) / 60   # study: gyro drift, degrees per minute


def reset_estimates(x, y, yaw):
    for e in (estimate, est_enc, est_map): e.reset(x, y, yaw)
    est_path[:] = [(x, y)]; map_path[:] = [(x, y)]
wheel_radius = .05; track = .23; last_trace = -1; test_scenario = os.environ.get('NOVA_TEST_SCENARIO', ''); record_file = None; record_writer = None; next_record = 0.
CHARGE_RATE = .5  # percent / simulation second; deliberately accelerated for demonstrations
PARK = {'OBSTACLE': (0., 0., -3.), 'LOW_OBSTACLE': (4., 0., -3.), 'PASSAGE_LEFT': (1., 0., -3.), 'PASSAGE_RIGHT': (2., 0., -3.), 'PERSON': (3., 0., -3.),
        'TEST_POLE': (5., 0., -3.), 'TEST_CHAIR': (6., 0., -3.)}
OBJECT_Z = {'OBSTACLE': .18, 'LOW_OBSTACLE': .035, 'TEST_POLE': 0., 'TEST_CHAIR': 0., 'PASSAGE_LEFT': .22, 'PASSAGE_RIGHT': .22}
motion_guard = MotionLimiter()
try:
    test_actions = sorted(json.loads(os.environ.get('NOVA_TEST_ACTIONS', '[]'))) if test else []
except (ValueError, TypeError):
    test_actions = []


trip = None   # test-only route trial in progress (see NOVA_TEST_TRIPS)
paused = False            # 'pause': the whole virtual world stops (robot, person, vacuum, doors, battery, gas)
world_t = 0.              # simulation time that does not advance during a pause
stop_reason = ''          # last reason the robot stopped (shown on the main screen)
sensor_seen = {}          # name -> (value, time and position when it last changed): stale data detection
STALE_MOVE = .15          # m the robot may move (Webots reference) before an unchanged reading counts as stale
SENSOR_NAMES = ['front', 'left', 'right', 'rear', 'low_left', 'low_right']
SENSOR_LABELS = {'front': 'передний', 'left': 'левый', 'right': 'правый', 'rear': 'задний', 'low_left': 'нижний левый', 'low_right': 'нижний правый'}
SENSOR_YAW = {'front': 0., 'left': .45, 'right': -.45, 'rear': math.pi, 'low_left': .14, 'low_right': -.14}   # as mounted (build_house_world.py)
SENSOR_XY = {'front': (.069, 0.), 'left': (.064, .06), 'right': (.064, -.06), 'rear': (-.178, 0.), 'low_left': (.069, .035), 'low_right': (.069, -.035)}
journal = None if test else JournalFile(LOGS)


def log(message, kind=None):
    kind = kind or classify(message)
    print('NOVA:', message, flush=True)
    if trip is not None: trip['events'].append([round(robot.getTime() - trip['t0'], 2), message])
    if journal: journal.write(robot.getTime(), kind, message)
    if dashboard and dashboard.alive:
        dashboard.event('%05.1f s  %s' % (robot.getTime(), message), kind)


def say(text):
    """Speak with the Windows voice (works even without a Gemini key)."""
    if ai: ai.speak(text)


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def pose():
    """Ground-truth position and heading from the supervisor (the HTML version also navigates on true pose)."""
    p = self_node.getPosition(); m = self_node.getOrientation()
    return p[0], p[1], math.atan2(m[3], m[0])


def nav_pose():
    """Pose used for driving: the Webots supervisor pose, or (NOVA_NAV_POSE=estimate) the robot's own estimate."""
    if NAV_ON_ESTIMATE: return est_map.x, est_map.y, est_map.yaw
    return pose()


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
    global nav_route, nav_target, nav_yaw, pending, unwedge
    nav_route = None; nav_target = None; nav_yaw = None; pending = []; unwedge = None


def setup_scenario(name):
    global scenario, mode, emergency, fault, battery, gas, turn_remaining, manual, manual_until, last_encoder, odom_x, odom_y, odom_heading
    global path, world_path, last_state, docking, charging, tour_idx, stuck_ref, gas_phase, escape_route, no_path_reason, stop_reason, odom_world
    global scenario_t0, wait_since
    stop_reason = ''; sensor_seen.clear(); known_obstacles.clear(); timed_objects.clear(); scenario_t0 = world_t; wait_since = None
    # Scenario changes must not silently release an active emergency stop.
    scenario = name; mode = 'manual'; fault = False; battery = 100.; gas = 25.; turn_remaining = 0.
    manual = (0., 0.); manual_until = 0.; docking = False; charging = False; tour_idx = 0; gas_phase = None
    cancel_nav(); house.reset_defaults(); led.set(1 if lights else 0)   # undo what the previous scenario did to the home
    blocked_marks.clear(); no_path_reason = ''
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
    elif name == 'blocked_door':
        place('PASSAGE_LEFT', (-0.03, -0.25, .22))       # 0.9 m panel across the 0.94 m bedroom doorway
    elif name in ('partial_block', 'known_block'):
        # A box on the living-room corridor line; the room is open below it, so a way around exists.
        place('OBSTACLE', (-0.4, -0.95, .18))
        if name == 'known_block': known_obstacles.append((-0.4, -0.95, .33, 'коробка в гостиной'))
    elif name == 'appearing_box':
        # Temporary obstacle unknown to the map: appears on the way 3 s after the start, removed after 25 s.
        timed_objects.append(['OBSTACLE', (-0.4, -0.95, .18), 3., 25., False])
    elif name == 'chair_in_path':
        place('TEST_CHAIR', (-0.4, -1.0, 0.))
    elif name == 'battery':
        battery = 12.
    elif name == 'fault':
        fault = True
    elif name == 'gas':
        gas = 180.; gas_phase = 'alarm'; house.set_stove(True)
    last_encoder = None; odom_x = odom_y = odom_heading = 0.; path = [L.START]; world_path = [L.START]; last_state = None; stuck_ref = (sx, sy, robot.getTime())
    reset_estimates(sx, sy, L.START_YAW); odom_world = (sx, sy, L.START_YAW)
    labels = {'partial_block': 'Коробка в гостиной, обход есть (на карте её нет)', 'known_block': 'Коробка в гостиной — постоянное препятствие, известно карте',
              'appearing_box': 'Временное препятствие: появится через 3 с, уберут через 25 с', 'chair_in_path': 'Стул в гостиной на пути',
              'room': 'Дом · свободное исследование', 'box': 'Препятствие впереди', 'low_box': 'Низкая коробка', 'rear_box': 'Препятствие сзади', 'corridor': 'Узкий проход 60 см', 'blocked_door': 'Дверь в спальню перекрыта','person': 'Движущийся человек',
              'battery': 'Низкий заряд — включите автопоездку, NOVA поедет на станцию', 'fault': 'Имитирован отказ переднего датчика',
              'gas': 'Учебная утечка газа на кухне: NOVA реагирует сама'}
    log('Сценарий: ' + labels.get(name, name))
    if name == 'blocked_door' and not test:
        start_nav('bedroom')   # show the bounded retries and the stop with a reason
    if name in ('partial_block', 'known_block', 'appearing_box', 'chair_in_path') and not test:
        start_nav('kitchen')   # show waiting, going around, or the planned detour


def remember_blockage(x, y, yaw, f):
    """Mark the spot in front of a stuck robot as a temporary obstacle for the planner (not SLAM: a 0.18 m disc)."""
    if f > .6:
        return
    d = .069 + f + .12                                    # front sensor offset + reading + into the obstacle
    bx, by = x + d * math.cos(yaw), y + d * math.sin(yaw)
    if resident.enabled and math.hypot(bx - resident.x, by - resident.y) < .8:
        return                                            # the person is planned around separately and moves away
    blocked_marks.append((bx, by, .18, robot.getTime())); del blocked_marks[:-8]
    log('Запомнила препятствие: %.2f, %.2f м' % (bx, by))


def give_up(reason):
    """No way to the goal: skip an unreachable tour point, otherwise cancel the task and stop with the reason."""
    global mode, docking, escape_route, no_path_reason, tour_idx
    if scenario == 'room' and nav_route is None and not docking:
        tour_idx = (tour_idx + 1) % len(L.TOUR); recovery.reset(); escape_route = []
        log('Точка обхода недоступна (%s): перехожу к следующей' % reason)
        return 0., 0., 'Пропускаю недоступную точку обхода'
    what = 'зарядная станция' if docking else L.TARGET_NAMES.get(nav_target, nav_target or 'цель')
    no_path_reason = 'Не могу доехать: %s — %s. Остановилась, жду новую команду.' % (what, reason)
    cancel_nav(); docking = False; mode = 'manual'; recovery.reset(); escape_route = []
    log(no_path_reason); say('Не могу проехать: путь перекрыт. Я остановилась.')
    return 0., 0., no_path_reason


def dock_route_from(x, y):
    """Safe way to the station: through doorways and the free corridor, like the voice navigation."""
    if L.room_of(x, y) == 'living' and x > -2.3:       # open part of the living room: straight to the station
        return [L.DOCK_APPROACH]
    return L.route_to(x, y, 'living') + [L.DOCK_APPROACH]


def start_docking(reason):
    global mode, docking, dock_phase, turn_remaining, dock_route, escape_route, no_path_reason
    cancel_nav(); mode = 'auto'; docking = True; dock_phase = 'route'; turn_remaining = 0.; no_path_reason = ''
    recovery.reset(); escape_route = []
    x, y, _ = nav_pose(); dock_route = dock_route_from(x, y)
    log(reason)


def start_nav(target, then=None):
    """Drive to a named place; `then` are actions to run on arrival (e.g. look)."""
    global mode, nav_route, nav_target, nav_yaw, pending, docking, turn_remaining, tour_idx, escape_route, no_path_reason
    no_path_reason = ''
    if target not in L.TARGETS:
        log('Не знаю, где это: ' + target); return False
    if emergency or fault or charging or (gas >= 100 and gas_phase != 'going'):
        log('Сейчас не могу поехать: ' + ('аварийная остановка' if emergency else 'отказ датчика' if fault else 'идёт зарядка' if charging else 'сигнал газа'))
        return False
    x, y, _ = nav_pose()
    nav_route = avoid_known(L.route_to(x, y, target), x, y); nav_target = target; nav_yaw = L.TARGETS[target][2]
    recovery.reset(); escape_route = []
    pending = list(then or []); mode = 'auto'; docking = False; turn_remaining = 0.
    log('Еду: ' + L.TARGET_NAMES[target]); return True


def start_points(points):
    """Drive to a point chosen on the map, through optional intermediate points (each leg planned on the grid)."""
    global mode, nav_route, nav_target, nav_yaw, pending, docking, turn_remaining, escape_route, no_path_reason
    no_path_reason = ''
    if emergency or fault or charging or gas >= 100:
        log('Сейчас не могу поехать: ' + ('аварийная остановка' if emergency else 'отказ датчика' if fault else 'идёт зарядка' if charging else 'сигнал газа'))
        return False
    extra = plan_extra()
    x, y, _ = nav_pose(); route = []; here = (x, y)
    for px, py in points:
        cell = planner.nearest((px, py), extra)
        goal = planner.world(cell) if cell else None
        if goal is None or math.hypot(goal[0] - px, goal[1] - py) > .3:
            log('Точка занята или недоступна: %.2f, %.2f м (слишком близко к стене или мебели)' % (px, py)); return False
        leg = planner.plan(here, goal, extra)
        if not leg:
            log('Нет пути к точке %.2f, %.2f м' % (px, py)); return False
        route += leg; here = goal
    L.TARGET_NAMES['point'] = 'точка %.1f, %.1f м' % tuple(points[-1]) + (' (через %d промежут.)' % (len(points) - 1) if len(points) > 1 else '')
    cancel_nav(); nav_route = route; nav_target = 'point'; nav_yaw = None
    recovery.reset(); escape_route = []; pending = []; mode = 'auto'; docking = False; turn_remaining = 0.
    log('Еду: ' + L.TARGET_NAMES['point']); return True


def task_text():
    """What NOVA is doing now, for the main screen and the journal."""
    if charging: return 'зарядка'
    if docking: return 'на зарядную станцию'
    if nav_route is not None and nav_target: return 'поездка: ' + L.TARGET_NAMES.get(nav_target, nav_target)
    if mode == 'auto' and scenario == 'room': return 'обход дома'
    if mode == 'auto': return 'автопоездка'
    return 'нет'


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
    global mode, emergency, manual, manual_until, turn_remaining, lights, docking, view, speed_scale, escape_route, path, world_path, no_path_reason, paused
    if action in ('estop', 'manual', 'auto', 'go_dock'): no_path_reason = ''
    if action in ('estop', 'manual', 'cancel') and (nav_route is not None or docking):
        log('Задача отменена: ' + task_text())
    if action in ('pause', 'resume', 'pause_toggle'):
        want = not paused if action == 'pause_toggle' else action == 'pause'
        if want != paused:
            paused = want; recovery.reset()
            log('Пауза: весь виртуальный мир остановлен, задача сохранена' if paused else 'Продолжаю: ' + task_text())
        return
    if action == 'cancel':
        mode = 'manual'; docking = False; cancel_nav(); manual = (0., 0.); manual_until = 0.; recovery.reset(); escape_route = []; return
    if action.startswith('goto_xy:'):
        # 'goto_xy:x,y' or 'goto_xy:x1,y1;x2,y2' (intermediate points first), chosen on the panel map
        try: points = [tuple(float(v) for v in p.split(',')) for p in action[8:].split(';') if p]
        except ValueError: return
        if points and all(len(p) == 2 for p in points): start_points(points)
        return
    if action == 'clear_path':
        # Clears only the drawn traces; the robot, the person, the odometry estimate and the task keep running.
        x, y, _ = pose(); world_path = [(x, y)]; path = [path[-1]]; log('Траектория на карте очищена'); return
    if action.startswith('scenario:'):
        setup_scenario(action.split(':', 1)[1]); return
    if action == 'reset':
        # Full reset: robot, objects, home devices, person, speed and camera. An emergency stop stays latched.
        setup_scenario('room'); resident.remove(); speed_scale = 1.0; view = 'robot'; paused = False
        if dashboard and dashboard.alive: dashboard.set_speed(1.0)
        x, y, yaw = L.START[0], L.START[1], L.START_YAW; house.set_view('robot', (x, y), yaw)
        log('Полный сброс: робот на старте, дом в исходном состоянии, человек убран, скорость 100 %'
            + ('. Аварийная остановка остаётся — снимите её вручную' if emergency else '')); return
    if action.startswith('drive:'):
        # Same as holding an arrow key for a moment; refused in the same situations.
        direction = action[6:]
        if direction in manual_speeds() and not emergency and not fault and not charging and battery >= 15 and gas < 100:
            mode = 'manual'; docking = False; cancel_nav(); manual = manual_speeds()[direction]; manual_until = robot.getTime() + .22
        elif direction in manual_speeds():
            log('Ручное движение запрещено: ' + ('аварийная остановка' if emergency else 'отказ датчика' if fault else 'идёт зарядка' if charging
                                                 else 'низкий заряд' if battery < 15 else 'сигнал газа'))
        return
    if action in ('detect:on', 'detect:off'):
        global detector, detect_live, detect_text, detect_seen
        if action == 'detect:on' and not camera_on: log('Обнаружение камерой недоступно: камера выключена'); return
        if detector is None: detector = PersonDetector()
        if not detector.ready: log('Обнаружение камерой недоступно: нет OpenCV'); return
        detect_live = action == 'detect:on'; detect_seen = False; detect_text = 'включено' if detect_live else 'выключено'
        log('Обнаружение человека камерой (OpenCV HOG, исследование): ' + ('включено' if detect_live else 'выключено')); return
    if action.startswith('human:'):
        command = action.split(':', 1)[1]
        if command == 'on': message = resident.add()
        elif command == 'off':
            message = resident.remove()
            if view == 'human':
                view = 'robot'; x, y, yaw = pose(); house.set_view('robot', (x, y), yaw)
        elif command == 'daily': message = resident.daily()
        elif command.startswith('day:'):              # human:day:bed,bath,cook[@0.5]  own sequence, duration scale
            seq, _, scale = command[4:].partition('@')
            try: message = resident.daily([k for k in seq.split(',') if k], float(scale) if scale else None)
            except ValueError: message = 'Неверный масштаб длительности'
        elif command in ('day_pause', 'day_resume'): message = resident.pause_day(command == 'day_pause')
        elif command.startswith('speed:'):
            try: message = resident.set_speed(float(command[6:]))
            except ValueError: message = 'Неверная скорость человека'
        elif command in ('surprises:on', 'surprises:off'): message = resident.set_surprises(command.endswith('on'))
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
front_now = 2.0; rear_now = 2.0; unwedge = None
person_gap = 9.; person_slow = False   # gap between NOVA and the person (training mode: the simulator's coordinates)
wait_since = None          # when NOVA stopped in front of something that may move away
WAIT_OBSTACLE = 2.0        # s to wait for an unknown obstacle before going around it
WAIT_PERSON = 6.0          # s to wait for the person to step aside before planning around them
known_obstacles = []       # (x, y, radius, label): permanent obstacles the scenario puts on the map
timed_objects = []         # [name, position, appear_at, remove_at, shown]: temporary obstacles (unknown to the map)
scenario_t0 = 0.           # world time when the scenario started


def plan_extra():
    """Everything the grid planner must avoid besides walls, furniture and door leaves."""
    return ([(resident.x, resident.y, .24)] if resident.enabled else []) + [(bx, by, br) for bx, by, br, _ in blocked_marks] \
        + [(kx, ky, kr) for kx, ky, kr, _ in known_obstacles]


def segment_gap(a, b, p):
    """Distance from point p to segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]; n = dx * dx + dy * dy
    k = 0. if n == 0 else max(0., min(1., ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(a[0] + k * dx - p[0], a[1] + k * dy - p[1])


def avoid_known(route, x, y):
    """Named routes follow fixed corridors; if a leg crosses a permanent obstacle, plan around it instead."""
    pts = [(x, y)] + list(route)
    for a, b in zip(pts, pts[1:]):
        for kx, ky, kr, label in known_obstacles:
            if segment_gap(a, b, (kx, ky)) < kr + planner.radius:
                detour_route = planner.plan((x, y), route[-1], plan_extra())
                if detour_route:
                    log('Маршрут в обход известного препятствия: ' + label)
                    return detour_route
                return route
    return route


def blocked_wait(f, x, y, yaw, near_goal, spinning, goal=None):
    """Stop and wait a little when something is right in front: a person usually steps aside, a dropped object may
    be picked up. Returns wheel speeds and a message while waiting, None to go on (avoid / replan as before)."""
    global wait_since, escape_route
    now = robot.getTime()
    person = resident.enabled and resident.distance_ahead(x, y, yaw) <= f + .02
    if f > .45 or (near_goal and not person) or spinning:     # a person is waited for even right at the goal
        wait_since = None; return None
    if f >= .3: return None
    sx, sy = x + .069 * math.cos(yaw), y + .069 * math.sin(yaw)
    if not person and L.ray_hit(sx, sy, yaw, rects=L.COLLIDERS + L.DOOR_LEAVES) <= f + .08:
        return None                                   # it is a wall or furniture of the map: nothing to wait for
    if escape_route and wait_since is not None and now - wait_since > WAIT_PERSON:
        return None                                   # already going around it
    limit = WAIT_PERSON if person else WAIT_OBSTACLE
    if wait_since is None:
        wait_since = now; log('Жду: впереди %s (до %.0f с)' % ('человек' if person else 'препятствие', limit))
    if now - wait_since < limit:
        return 0., 0., 'Жду, пока освободится путь: впереди %s' % ('человек' if person else 'препятствие')
    if now - wait_since < limit + step / 1000 * 1.5:     # once, right after the wait
        goal = goal or (nav_route[-1] if nav_route else (dock_route[-1] if docking and dock_route else None))
        if not person: remember_blockage(x, y, yaw, f)
        if goal:
            escape_route = planner.plan((x, y), goal, plan_extra())
            log(('Человек стоит в проходе: ' if person else 'Препятствие не уходит: ') + ('еду другим путём' if escape_route else 'другого пути нет' if not person else 'другого пути нет, жду дальше'))
        wait_since = now - WAIT_PERSON - 1.                # do not wait again for the same thing
        if goal and not person and not escape_route:
            return give_up('проход перекрыт, обхода нет')
    return None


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
    if person_gap < 1.: fwd = min(fwd, 1.5 + max(0., person_gap - .25) * 6.)   # near the person (simulator coordinates)
    if fwd == 0. or unwedge:
        move = unwedge_step(x, y, yaw)
        if move: return move[0], move[1], dist             # first get away from the wall, then turn
    if fwd > 0:
        if l < .22: turn -= (.22 - l) * 8
        if r < .22: turn += (.22 - r) * 8
    return fwd - turn, fwd + turn, dist


def unwedge_step(x, y, yaw):
    """Turning in place sweeps the rear corners through a 0.214 m circle. Near a wall that would hit it, so
    first turn only as far as is contact-free, drive a short straight piece, then let steering turn freely.
    Returns wheel speeds, or None when turning in place is safe (or no manoeuvre was found)."""
    global unwedge
    if unwedge is None:
        plan = L.unwedge_plan(x, y, yaw)
        if not plan: return None
        unwedge = {'heading': plan[0], 'dist': plan[1], 'from': None}
        log('Тесно для разворота: поворачиваю на %+.0f° и отъезжаю на %.0f см' % (math.degrees(wrap(plan[0] - yaw)), plan[1] * 100))
    if unwedge['from'] is None:
        vl, vr, ok = spin_to(unwedge['heading'], yaw)
        if not ok: return vl, vr
        unwedge['from'] = (x, y)
    d = unwedge['dist']; moved = math.hypot(x - unwedge['from'][0], y - unwedge['from'][1])
    blocked = front_now < .2 if d > 0 else rear_now < .15
    if moved >= abs(d) or blocked:
        if test: log('Манёвр завершён: %s, зазор для разворота %.3f м' % ('датчик' if blocked else 'отъехала', L.spin_clearance(x, y)))
        unwedge = None; return None
    v = math.copysign(1.6, d); return v, v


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
        spinning = abs(vl + vr) < .1 or unwedge is not None        # turning in place is safe even next to a chair
        wait = None if turn_remaining > 0 else blocked_wait(f, x, y, yaw, near_goal, spinning)
        if wait: return wait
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
        spinning = abs(vl + vr) < .1 or unwedge is not None        # turning in place is safe even next to a chair
        wait = None if turn_remaining > 0 else blocked_wait(f, x, y, yaw, near_goal, spinning)
        if wait: return wait[0], wait[1], wait[2], False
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
    spinning = abs(vl + vr) < .1 or unwedge is not None
    wait = None if turn_remaining > 0 else blocked_wait(f, x, y, yaw, False, spinning, target)
    if wait: return wait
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
snap_poses = json.loads(os.environ.get('NOVA_TEST_SNAP', '[]')) if test and os.environ.get('NOVA_TEST_SNAP_DIR') else []
snap_index = 0; snap_t0 = None
SNAP_EYE = (0.0, 0.0, 26.0); SNAP_FOV = 0.66  # straight down, image up = +Y like the panel map
if snap_poses and house.view:
    house.view.getField('follow').setSFString('')
    house.view.getField('position').setSFVec3f(list(SNAP_EYE))
    house.view.getField('orientation').setSFRotation(L.look_at(SNAP_EYE, (0.0, 0.001, 0.0)))
    house.view.getField('fieldOfView').setSFFloat(SNAP_FOV)
probes = sorted(json.loads(os.environ.get('NOVA_TEST_PROBES', '[]'))) if test else []
sweep = None
if test and os.environ.get('NOVA_TEST_SWEEP') and os.environ.get('NOVA_TEST_SWEEP_LOG'):
    spec = json.loads(os.environ['NOVA_TEST_SWEEP'])
    sweep = {'robot': spec['robot'], 'wait': 0, 'queue': [[name, px, py] for name, pts in spec['objects'].items() for px, py in pts]}
trips = json.loads(os.environ.get('NOVA_TEST_TRIPS', '[]')) if test and os.environ.get('NOVA_TEST_TRIP_LOG') else []
trip_index = 0; TRIP_TIMEOUT = float(os.environ.get('NOVA_TEST_TRIP_TIMEOUT', '90'))
# Camera person detection (Stage 6 study): live on the 'detect:on' command, or a test grid of person placements.
detector = None; detect_live = False; next_detect = 0.; detect_text = 'выключено'; detect_seen = False
detect_spec = json.loads(os.environ['NOVA_TEST_DETECT']) if test and os.environ.get('NOVA_TEST_DETECT_LOG') else None
detect_index = 0; detect_t0 = None
if trips:
    try: self_node.enableContactPointsTracking(step, True)
    except AttributeError: pass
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
        elif k in (ord('P'), ord('p')): actions.append('pause_toggle')
        elif k in (Keyboard.UP, Keyboard.DOWN, Keyboard.LEFT, Keyboard.RIGHT):
            mapping = manual_speeds(); key_names = {Keyboard.UP: 'forward', Keyboard.DOWN: 'back', Keyboard.LEFT: 'left', Keyboard.RIGHT: 'right'}
            if not emergency and not fault and not charging and battery >= 15 and gas < 100:
                mode = 'manual'; docking = False; cancel_nav(); manual = mapping[key_names[k]]; manual_until = now + .22
        k = keyboard.getKey()
    for action in actions:
        handle(action)
    if paused: dt = 0.            # nothing in the virtual world advances: person, vacuum, doors, battery, gas, timers
    world_t += dt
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
    for item in timed_objects:       # temporary obstacles of the scenario: appear and disappear on schedule
        name, position, t_on, t_off, shown = item; age = world_t - scenario_t0
        if not shown and t_on <= age < t_off:
            place(name, position); item[4] = True; log('Сценарий: появилось временное препятствие (%.1f, %.1f м)' % position[:2])
        elif shown and age >= t_off:
            place(name, PARK[name]); item[4] = False; item[2] = float('inf'); log('Сценарий: временное препятствие убрано')
    if scenario == 'person':
        place('PERSON', (L.START[0] + .9, L.START[1] + .75 * math.sin(world_t * 1.0), 0.))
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
    gx, gy, gyaw = pose()                        # Webots reference (map trace, tests, error of the estimates)
    x, y, yaw = nav_pose()                       # what the controller drives on
    if blocked_marks and now - blocked_marks[0][3] > BLOCK_MEMORY: blocked_marks.pop(0)
    if (gx - world_path[-1][0]) ** 2 + (gy - world_path[-1][1]) ** 2 > .0004:
        world_path.append((gx, gy))
        if len(world_path) > 1500: world_path = world_path[-1500:]
    resident.update(dt, now, (gx, gy))
    resident_xy = (resident.x, resident.y) if resident.enabled else None
    if resident.note: log('Человек: ' + resident.note); resident.note = None
    person_gap = math.hypot(gx - resident.x, gy - resident.y) - .43 if resident.enabled and resident.phase != 'hidden' else 9.
    if (person_gap < .9) != person_slow:
        person_slow = person_gap < .9
        if person_slow and mode == 'auto': log('Рядом человек: снижаю скорость (учебный режим, координаты человека из симулятора)')
    if resident_xy:
        d = math.hypot(gx - resident.x, gy - resident.y)
        human_min_distance = d if human_min_distance is None else min(human_min_distance, d)
        event = (resident.activity, resident.phase)
        if event != human_event:
            human_event = event
            if resident.phase in ('activity', 'blocked'): log('Человек: ' + resident.status)
    else:
        human_event = None; human_min_distance = None
    house.update(dt, (gx, gy), resident_xy)
    # Read real simulated Webots devices; the vacuum is lower than the sensors, so its known position is fused in.
    readings = [front.getValue(), left_sensor.getValue(), right_sensor.getValue(), rear_sensor.getValue()] + [sensor.getValue() for sensor in low_sensors]
    if test and os.environ.get('NOVA_TEST_INVALID_SENSOR') == '1' and now > .5:
        readings[0] = float('nan')
    freeze = os.environ.get('NOVA_TEST_FREEZE_SENSOR', '') if test else ''   # test: a sensor that stops updating
    if math.hypot(gx - last_xy[0], gy - last_xy[1]) > .2: sensor_seen.clear()   # teleported (scenario / test), not driven
    last_xy = (gx, gy)
    for i, name in enumerate(SENSOR_NAMES):
        if name == freeze and now > 1. and name in sensor_seen: readings[i] = sensor_seen[name][0]
        value = readings[i]; old = sensor_seen.get(name); px, py = gx, gy
        if old is None or value != old[0]: sensor_seen[name] = (value, now, px, py)
        # Stale: a reading that has not changed at all although the robot has moved 15 cm since (a real reading
        # always changes; "nothing in range" = 2 m is legitimately constant and is not checked).
        elif value < 1.99 and now - old[1] > 1. and math.hypot(px - old[2], py - old[3]) > STALE_MOVE and not fault:
            log('Показания датчика «%s» не обновляются: робот проехал %.2f м, значение то же' % (SENSOR_LABELS[name], math.hypot(px - old[2], py - old[3])))
            fault = True; stop_reason = 'устаревшие данные датчика: ' + SENSOR_LABELS[name]
    if not all(valid_distance(value) for value in readings):
        if not fault: log('Некорректные показания датчика расстояния: движение остановлено')
        fault = True
    f, l, r, rear, low_l, low_r = [max(0., min(2., value)) if valid_distance(value) else 0. for value in readings]
    raw_front = f
    f = min(f, low_l, low_r, house.vacuum_ahead(gx, gy, gyaw), resident.distance_ahead(gx, gy, gyaw))
    front_now = f; rear_now = rear
    house.face_view_step(dt, (gx, gy), gyaw)
    house.human_view_step(resident_xy, resident.yaw)
    reached = False
    if emergency: vl = vr = 0.; state = 'EMERGENCY'; message = 'Моторы выключены. Снимите остановку вручную.'
    elif fault: vl = vr = 0.; state = 'FAULT'; message = ('Устаревшие данные датчика. Движение запрещено до сброса.' if stop_reason.startswith('устаревшие')
                                                           else 'Отказ датчика расстояния. Движение запрещено.')
    elif paused: vl = vr = 0.; state = 'PAUSED'; message = 'Пауза: мир остановлен. Задача: %s. Нажмите «Продолжить».' % task_text()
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
        if now < manual_until: no_path_reason = ''
        if f < .2 and manual[0] > 0 and manual[1] > 0 and now < manual_until:
            vl = vr = 0.; state = 'BLOCKED'; message = 'Препятствие впереди. Движение вперёд остановлено.'
        elif no_path_reason: state = 'NOPATH'; message = no_path_reason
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
        recovery_cmd = recovery.update(now, x, y, vl, vr, f, l, r, rear, goal, yaw)
        if saved_phase == 'idle' and recovery.phase in ('reverse', 'turn'):
            remember_blockage(x, y, yaw, f)
        if recovery.replan and goal:
            escape_route = planner.plan((x, y), goal, plan_extra())
            if escape_route: log('Новый путь вокруг препятствия построен')
            else: recovery_cmd = give_up('обхода нет: проход перекрыт')
        if recovery.phase == 'failed':
            recovery_cmd = give_up('после %d попыток проехать не удалось' % recovery.attempts)
        if recovery_cmd:
            vl, vr, message = recovery_cmd; state = 'RECOVERY' if mode == 'auto' else 'NOPATH'
            if saved_phase == 'idle' and recovery.phase != 'idle': log(message)
    elif state not in ('RECOVERY',):
        recovery.reset(); escape_route = []
    hard_stop = state in ('EMERGENCY', 'FAULT', 'LOW', 'CHARGING', 'NOPATH', 'PAUSED') or reached or (state == 'GAS' and gas_phase != 'going')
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
        odom_world = (wx, wy, wrap(L.START_YAW + odom_heading))
    last_encoder = values
    imu_yaw = imu.getRollPitchYaw()[2] + IMU_DRIFT * world_t          # optional simulated gyro drift (Webots IMU is ideal)
    estimate.update(values, imu_yaw); est_enc.update(values); est_map.update(values, imu_yaw)
    if now >= next_match and abs(vl - vr) < 2.:     # not while spinning: sensor readings lag the turn            # map matching twice a second, on the raw readings of the six sensors
        next_match = now + .5
        corrected = matcher.correct((est_map.x, est_map.y, est_map.yaw), {'front': raw_front, 'left': l, 'right': r, 'rear': rear, 'low_left': low_l, 'low_right': low_r})
        est_map.set_pose(*corrected)
    if (estimate.x - est_path[-1][0]) ** 2 + (estimate.y - est_path[-1][1]) ** 2 > .0004:
        est_path.append((estimate.x, estimate.y)); del est_path[:-1500]
    if (est_map.x - map_path[-1][0]) ** 2 + (est_map.y - map_path[-1][1]) ** 2 > .0004:
        map_path.append((est_map.x, est_map.y)); del map_path[:-1500]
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
        if state in ('BLOCKED', 'EMERGENCY', 'FAULT', 'LOW', 'NOPATH', 'GAS', 'PAUSED', 'RECOVERY') and not stop_reason.startswith('устаревшие'):
            stop_reason = '%s (%.0f с)' % (message, now)
        log({'AUTO': 'Автопоездка', 'TOUR': 'Обход дома', 'GOTO': 'Еду к цели', 'AVOIDING': 'Препятствие: выбираю направление обхода',
             'MANUAL': 'Готов к ручному управлению', 'BLOCKED': 'Препятствие: движение остановлено', 'LOW': 'Низкий заряд: моторы остановлены',
             'DOCKING': 'Еду на зарядную станцию', 'CHARGING': 'Зарядка', 'GAS': 'Учебный сигнал газа', 'FAULT': 'Отказ датчика: моторы остановлены',
             'EMERGENCY': 'Аварийная остановка', 'RECOVERY': 'Восстановление движения', 'NOPATH': 'Нет пути: задача отменена, жду команду',
             'PAUSED': 'Пауза'}[state])
    if dashboard and dashboard.alive and now % 0.2 < step / 1000:
        roll, pitch, imu_yaw = imu.getRollPitchYaw(); position = gps.getValues(); lux = light_sensor.getValue()
        names = {'AUTO': 'АВТОПОЕЗДКА', 'TOUR': 'ОБХОД ДОМА', 'GOTO': 'ЕДУ К ЦЕЛИ', 'AVOIDING': 'ОБХОД ПРЕПЯТСТВИЯ', 'MANUAL': 'РУЧНОЙ РЕЖИМ',
                 'BLOCKED': 'ПРЕПЯТСТВИЕ', 'LOW': 'НИЗКИЙ ЗАРЯД', 'DOCKING': 'ВОЗВРАТ НА СТАНЦИЮ', 'CHARGING': 'ЗАРЯДКА', 'GAS': 'УТЕЧКА ГАЗА · ИМИТАЦИЯ',
                 'FAULT': 'ОТКАЗ ДАТЧИКА', 'EMERGENCY': 'АВАРИЙНАЯ ОСТАНОВКА', 'RECOVERY': 'ПОИСК ВЫХОДА', 'NOPATH': 'НЕТ ПУТИ', 'PAUSED': 'ПАУЗА'}
        shown_human = resident_xy
        if shown_human is None and scenario == 'person' and nodes.get('PERSON'):
            p = nodes['PERSON'].getPosition(); shown_human = (p[0], p[1])
        requested = 'максимум' if sim_clock.rate is None else '%g×' % sim_clock.rate
        raw = {'front': raw_front, 'left': l, 'right': r, 'rear': rear, 'low_left': low_l, 'low_right': low_r}
        near_name = min(raw, key=raw.get); near_value = raw[near_name]
        if f < near_value - .01: near_name, near_value = 'virtual', f      # vacuum / person known to the simulator
        odom_err = math.hypot(gx - odom_world[0], gy - odom_world[1]); est_err, est_yaw_err = estimate.error(gx, gy, gyaw)
        sensors_text = ('ОТКАЗ — ' + (stop_reason if stop_reason.startswith('устаревшие') else 'некорректное значение')) if fault else 'все 6 в норме'
        dash = {'status': names[state], 'message': message, 'front': 'ОТКАЗ' if fault else '%.2f м' % f, 'left': '%.2f м' % l, 'right': '%.2f м' % r, 'rear': '%.2f м' % rear,
                'front_m': f, 'speed': '%+.2f м/с' % actual_speed, 'battery': '%.1f %%' % battery, 'battery_pct': battery,
                'imu': '%.1f° / %.1f° / %.1f°' % tuple(math.degrees(a) for a in (roll, pitch, imu_yaw)), 'enc': '%.1f / %.1f рад' % tuple(values),
                'odom': '%.2f, %.2f м' % (odom_x, odom_y), 'gps': '%.2f, %.2f м' % (position[0], position[1]), 'room': L.ROOM_NAMES[L.room_of(gx, gy)],
                'light': '%.0f усл. ед.' % lux, 'gas': '%.0f усл. ед.' % gas, 'camera': '320 × 240 · Webots', 'path': world_path, 'odom_path': path, 'pose': (gx, gy, gyaw),
                'route': list(escape_route or nav_route or (dock_route if docking and dock_phase == 'route' else None) or []), 'vacuum': (house.vac['x'], house.vac['y']) if house.vac else None, 'human': shown_human,
                'blocked': [(bx, by, br) for bx, by, br, _ in blocked_marks],
                'sum_mode': ('ПАУЗА · ' if paused else '') + ('аварийная остановка' if emergency else 'авто' if mode == 'auto' else 'ручной'),
                'sum_task': task_text(), 'sum_speed': '%.2f м/с · задано %d %%' % (abs(actual_speed), round(speed_scale * 100)),
                'sum_near': ('%.2f м · %s' % (near_value, 'человек/пылесос (симулятор)' if near_name == 'virtual' else SENSOR_LABELS[near_name])) if near_value < 1.99 else 'нет ближе 2 м',
                'low': '%.2f / %.2f м' % (low_l, low_r), 'sum_sensors': sensors_text, 'sum_stop': stop_reason or '—', 'paused': paused,
                'sensors': [(SENSOR_XY[k], SENSOR_YAW[k], raw[k]) for k in SENSOR_NAMES],
                'odom_err': '%.2f м (энкодеры) · %.2f м / %.1f° (+IMU) · %.2f м (+карта)' % (est_enc.error(gx, gy, gyaw)[0], est_err, math.degrees(est_yaw_err), est_map.error(gx, gy, gyaw)[0]), 'map_path': map_path,
                'est_path': est_path, 'doors': house.door_states(), 'vac_dock': L.VAC_DOCK, 'known': [(kx, ky, kr) for kx, ky, kr, _ in known_obstacles],
                'goal': (nav_route[-1] if nav_route else L.DOCK if docking else None),
                'human_status': resident.status + (' · NOVA знает его координаты из симулятора (учебный режим)' if resident.enabled else ''), 'detect': detect_text, 'sim_rate_text': 'Задано: %s; фактически: %.1f× (зависит от компьютера)' % (requested, sim_clock.actual), 'recording': bool(record_file),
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
        if not house.human_view: house.set_view('human', (gx, gy), gyaw, resident_xy, resident.yaw)
        house.human_view_step(resident_xy, resident.yaw)
    if sweep is not None and sweep['queue']:
        # Test-only sensor coverage: NOVA stands still, a test object is moved over a grid around it.
        name, px, py = sweep['queue'][0]
        rx, ry, ryaw = sweep['robot']
        if sweep['wait'] == 0:
            self_node.getField('translation').setSFVec3f([rx, ry, .002]); self_node.getField('rotation').setSFRotation([0, 0, 1, ryaw]); self_node.resetPhysics()
            c, s = math.cos(ryaw), math.sin(ryaw)
            place(name, (rx + c * px - s * py, ry + s * px + c * py, OBJECT_Z[name]))
        sweep['wait'] += 1
        if sweep['wait'] > 2:                         # sensors have been updated twice with the object in place
            values = [front.getValue(), left_sensor.getValue(), right_sensor.getValue(), rear_sensor.getValue()] + [d.getValue() for d in low_sensors]
            with open(os.environ['NOVA_TEST_SWEEP_LOG'], 'a', encoding='utf-8') as fh:
                fh.write(json.dumps([name, px, py] + [round(v, 4) for v in values]) + '\n')
            sweep['queue'].pop(0); sweep['wait'] = 0
            if not sweep['queue'] or sweep['queue'][0][0] != name: place(name, PARK[name])
            if not sweep['queue']: os.environ['NOVA_TEST_TIME'] = '0'
    while probes and now >= probes[0]:
        # Test-only snapshot of the controller state at a given time (checked by run_webots_smoke.py).
        probes.pop(0)
        print('NOVA_PROBE ' + json.dumps({
            't': round(now, 2), 'state': state, 'mode': mode, 'nav': nav_target if nav_route is not None else None, 'docking': docking,
            'wheels': [round(vl, 3), round(vr, 3)], 'pos': [round(gx, 3), round(gy, 3)], 'yaw': round(math.degrees(gyaw), 1),
            'emergency': emergency, 'battery': round(battery, 1), 'gas': round(gas), 'gas_phase': gas_phase,
            'home': dict(house.state(), stove=house.stove), 'vacuum_xy': [round(house.vac['x'], 2), round(house.vac['y'], 2)] if house.vac else None,
            'human': resident.enabled, 'speed_scale': speed_scale, 'view': view, 'marks': len(blocked_marks), 'path_len': len(world_path),
            'paused': paused, 'fault': fault, 'task': task_text(), 'stop_reason': stop_reason, 'world_t': round(world_t, 2),
            'sim_rate': sim_clock.rate, 'sim_actual': round(sim_clock.actual, 2), 'human_xy': [round(resident.x, 3), round(resident.y, 3)],
            'human_phase': resident.phase, 'odom_err': round(math.hypot(gx - odom_world[0], gy - odom_world[1]), 3),
            'est_err': round(estimate.error(gx, gy, gyaw)[0], 3), 'enc_err': round(est_enc.error(gx, gy, gyaw)[0], 3), 'map_err': round(est_map.error(gx, gy, gyaw)[0], 3), 'est_yaw_err': round(math.degrees(estimate.error(gx, gy, gyaw)[1]), 2),
            'goal': [round(v, 2) for v in nav_route[-1]] if nav_route else None,
            'objects': {k: [round(v, 2) for v in n.getPosition()] for k, n in nodes.items() if n}}, ensure_ascii=False), flush=True)
    if trips and trip_index < len(trips):
        # Test-only route trial: start pose -> named target (or 'dock'); record arrival, time, collisions, clearance.
        sx, sy, syaw, target = trips[trip_index][:4]
        if trip is None:
            self_node.getField('translation').setSFVec3f([sx, sy, .002])
            self_node.getField('rotation').setSFRotation([0, 0, 1, syaw]); self_node.resetPhysics()
            cancel_nav(); mode = 'manual'; docking = False; charging = False; battery = 100.; recovery.reset(); escape_route = []
            turn_remaining = 0.; detour_until = 0.; manual = (0., 0.); motion_guard.reset(); blocked_marks.clear(); no_path_reason = ''
            reset_estimates(sx, sy, syaw)
            trip = {'t0': now, 'phase': 'settle', 'events': [], 'contacts': 0, 'contact_time': 0., 'min_clear': 9., 'min_clear_at': None,
                    'length': 0., 'last': None}
        elif trip['phase'] == 'settle' and now - trip['t0'] > .3:
            trip['phase'] = 'run'; trip['t0'] = now; trip['last'] = (gx, gy); reset_estimates(gx, gy, gyaw); trip['est_max'] = [0., 0., 0.]
            if target == 'dock': start_docking('Еду на зарядную станцию')
            else: start_nav(target)
        elif trip['phase'] == 'run':
            elapsed = now - trip['t0']
            trip['length'] += math.hypot(gx - trip['last'][0], gy - trip['last'][1]); trip['last'] = (gx, gy)
            for k, e in enumerate((est_enc, estimate, est_map)): trip['est_max'][k] = max(trip['est_max'][k], e.error(gx, gy, gyaw)[0])
            clear = L.footprint_clearance(gx, gy, gyaw)
            if clear < trip['min_clear']: trip['min_clear'] = clear; trip['min_clear_at'] = [round(gx, 2), round(gy, 2), round(math.degrees(gyaw))]
            try: touching = [c for c in self_node.getContactPoints(True) if c.getPoint()[2] > .03]
            except AttributeError: touching = []
            if touching:
                trip['contact_time'] += dt
                if not trip.get('touching'): trip['contacts'] += 1
            trip['touching'] = bool(touching)
            done = None
            if no_path_reason: done = 'no_path'
            elif target == 'dock' and charging: done = 'arrived'
            elif target != 'dock' and nav_route is None and mode == 'manual': done = 'arrived'
            elif recovery.phase == 'failed': done = 'failed'
            elif elapsed > TRIP_TIMEOUT: done = 'timeout'
            if done:
                goal = L.DOCK if target == 'dock' else L.TARGETS[target][1][-1]
                result = {'start': [sx, sy, round(math.degrees(syaw))], 'target': target, 'result': done, 'time': round(elapsed, 1),
                          'length': round(trip['length'], 2), 'final': [round(gx, 3), round(gy, 3), round(math.degrees(gyaw))],
                          'goal_error': round(math.hypot(gx - goal[0], gy - goal[1]), 3), 'contacts': trip['contacts'],
                          'contact_time': round(trip['contact_time'], 2), 'min_clearance': round(trip['min_clear'], 3),
                          'min_clearance_at': trip['min_clear_at'],
                          'stuck': sum('Застрял' in m for _, m in trip['events']), 'replans': sum('Новый путь' in m for _, m in trip['events']),
                          'est_final': {n: round(e.error(gx, gy, gyaw)[0], 3) for n, e in (('enc', est_enc), ('imu', estimate), ('map', est_map))},
                          'est_max': dict(zip(('enc', 'imu', 'map'), (round(v, 3) for v in trip['est_max']))), 'nav_pose': 'estimate' if NAV_ON_ESTIMATE else 'reference',
                          'events': trip['events'][-25:]}
                with open(os.environ['NOVA_TEST_TRIP_LOG'], 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(result, ensure_ascii=False) + '\n')
                trip = None; trip_index += 1
                if trip_index >= len(trips): os.environ['NOVA_TEST_TIME'] = '0'
    if snap_poses and snap_index < len(snap_poses):
        # Test-only visual map check: put the robot at each pose, then save a straight-down Webots frame
        # and the data the control-panel map is drawn from (tests/run_map_visual_check.py composes them).
        if snap_t0 is None:
            px, py, pyaw = (float(v) for v in snap_poses[snap_index][:3])
            self_node.getField('translation').setSFVec3f([px, py, .002])
            self_node.getField('rotation').setSFRotation([0, 0, 1, pyaw]); self_node.resetPhysics()
            manual = (0., 0.); snap_t0 = now; reset_estimates(px, py, pyaw)
            extra = snap_poses[snap_index][4] if len(snap_poses[snap_index]) > 4 else {}
            if extra.get('human'):                    # the person walking to / doing an activity
                resident.choose(extra['human'])
                if extra.get('sit'):
                    resident.x, resident.y = SOFA_SEAT; resident.sit = 1.; resident.route = []; resident.phase = 'activity'
                elif extra.get('human_at'):
                    resident.x, resident.y = extra['human_at']; resident.sit = 0.; resident.pending = None; resident._plan(extra['human'])
            if extra.get('vac') and house.vac:
                house.vac['x'], house.vac['y'] = extra['vac']
        elif now - snap_t0 > .6:
            world_path = [(gx, gy)]
            name = os.path.join(os.environ['NOVA_TEST_SNAP_DIR'], '%02d' % snap_index)
            robot.exportImage(name + '_webots.jpg', 92)
            Path(name + '_map.json').write_text(json.dumps({
                'label': snap_poses[snap_index][3] if len(snap_poses[snap_index]) > 3 else '', 'requested': snap_poses[snap_index][:3],
                'pose': [gx, gy, gyaw], 'room': L.room_of(gx, gy), 'human': list(resident_xy) if resident_xy else None,
                'human_phase': resident.phase, 'human_sit': resident.sit, 'human_node': list(resident.node.getPosition()) if resident.node else None,
                'vacuum_node': list(house.vac['t'].getSFVec3f()) if house.vac else None, 'doors': house.door_states(),
                'vacuum': [house.vac['x'], house.vac['y']] if house.vac else None, 'path': world_path,
                'view': {'eye': SNAP_EYE, 'fov': SNAP_FOV}}, ensure_ascii=False), encoding='utf-8')
            snap_index += 1; snap_t0 = None
    if detect_live and camera_on and now >= next_detect:
        next_detect = now + .5; raw_img = camera.getImage()
        boxes = detector.detect_bgra(raw_img, camera.getWidth(), camera.getHeight()) if raw_img else []
        detect_text = ('человек: %d (уверенность %.2f, направление %+.0f°)' % (len(boxes), boxes[0][4], math.degrees(detector.bearing(boxes[0], camera.getWidth())))) if boxes else 'человек не найден'
        if bool(boxes) != detect_seen:
            detect_seen = bool(boxes); log('Камера: ' + ('вижу человека — ' + detect_text if boxes else 'человек пропал из кадра'))
    if detect_spec and detect_index < len(detect_spec['cases']):
        # Test-only: put NOVA and the person at known places, then run the detector on the camera frame.
        case = detect_spec['cases'][detect_index]; rx, ry, ryaw = detect_spec['robot']; ryaw = case.get('robot_yaw', ryaw)
        if detect_t0 is None:
            self_node.getField('translation').setSFVec3f([rx, ry, .002]); self_node.getField('rotation').setSFRotation([0, 0, 1, ryaw]); self_node.resetPhysics()
            cancel_nav(); mode = 'manual'; manual = (0., 0.); detect_t0 = now
            if case['person']:
                if not resident.enabled: resident.add()
                resident.x, resident.y, resident.yaw = case['person']; resident.route = []; resident.phase = 'blocked'; resident.sit = 0.
            elif resident.enabled: resident.remove()
            if detector is None: detector = PersonDetector()
        elif now - detect_t0 > .8:
            raw_img = camera.getImage(); w_img, h_img = camera.getWidth(), camera.getHeight()
            boxes = detector.detect_bgra(raw_img, w_img, h_img)
            expect = wrap(math.atan2(case['person'][1] - ry, case['person'][0] - rx) - ryaw) if case['person'] else None
            near = [b for b in boxes if expect is not None and abs(detector.bearing(b, w_img) - expect) < math.radians(10)]
            name = os.path.join(os.environ['NOVA_TEST_DETECT_DIR'], 'detect_%02d.png' % detect_index)
            if detector.ready:
                import cv2; import numpy as np
                img = np.frombuffer(raw_img, np.uint8).reshape(h_img, w_img, 4)[:, :, :3].copy()
                for b in boxes: cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[0] + b[2]), int(b[1] + b[3])), (0, 200, 0) if b in near else (0, 0, 255), 1)
                cv2.imwrite(name, img)
            out = dict(case, boxes=[[round(v, 2) for v in b] for b in boxes], found=bool(near), ready=detector.ready,
                       bearing_deg=round(math.degrees(detector.bearing(near[0], w_img)), 1) if near else None,
                       bearing_err_deg=round(math.degrees(detector.bearing(near[0], w_img) - expect), 1) if near else None, image=name)
            with open(os.environ['NOVA_TEST_DETECT_LOG'], 'a', encoding='utf-8') as fh: fh.write(json.dumps(out, ensure_ascii=False) + '\n')
            detect_index += 1; detect_t0 = None
            if detect_index >= len(detect_spec['cases']): os.environ['NOVA_TEST_TIME'] = '0'
    if test and now > float(os.environ.get('NOVA_TEST_TIME', '7')) and not (ai and (ai.busy or ai.results)):
        result_path = os.environ.get('NOVA_TEST_RESULT_PATH')
        if result_path:
            result = {'scenario': scenario, 'position': list(self_node.getPosition()), 'encoders': values,
                      'front': f, 'rear': rear, 'wheels': [vl, vr], 'state': state, 'battery': battery,
                      'gas': gas, 'time': now, 'human_enabled': resident.enabled, 'human_activity': resident.activity,
                      'human_phase': resident.phase, 'human_position': [resident.x, resident.y], 'human_sit': resident.sit,
                      'human_min_distance': human_min_distance,
                      'clock_requested': sim_clock.rate, 'clock_actual': sim_clock.actual,
                      'map_path_last': world_path[-1], 'odom_path_last': path[-1], 'room': L.room_of(gx, gy),
                      'map_path_len': len(world_path), 'odom_path_len': len(path), 'start': list(L.START),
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
