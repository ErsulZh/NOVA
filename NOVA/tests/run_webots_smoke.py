"""Run deterministic, offline Webots integration checks (no Gemini/microphone)."""
import json
import math
import os
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

home = os.environ.get('WEBOTS_HOME', '')
exe = os.environ.get('NOVA_WEBOTS_EXE') or str(Path(home) / 'msys64' / 'mingw64' / 'bin' / 'webots.exe')
world = os.environ.get('NOVA_TEST_WORLD') or str(Path(__file__).resolve().parents[1] / 'worlds' / 'NOVA_home.wbt')
if not Path(exe).is_file() or not Path(world).is_file():
    raise SystemExit('Set WEBOTS_HOME (or NOVA_WEBOTS_EXE) and, if necessary, NOVA_TEST_WORLD to existing paths.')

base = {k: v for k, v in os.environ.items() if not k.startswith('NOVA_TEST')}
base.update({'NOVA_TEST': '1', 'PYTHONUTF8': '1', 'NOVA_TEST_HIDE_CAMERA': '1'})
cases = [
    ('forward obstacle', {'NOVA_TEST_SCENARIO': 'box', 'NOVA_TEST_TIME': '10'}, ['Препятствие: выбираю направление', 'NOVA_TEST scenario=box']),
    ('low obstacle', {'NOVA_TEST_SCENARIO': 'low_box', 'NOVA_TEST_TIME': '8'}, ['Препятствие: выбираю направление']),
    ('narrow passage', {'NOVA_TEST_SCENARIO': 'corridor', 'NOVA_TEST_TIME': '10'}, ['NOVA_TEST scenario=corridor']),
    ('moving obstacle', {'NOVA_TEST_SCENARIO': 'person', 'NOVA_TEST_TIME': '12'}, ['Препятствие: выбираю направление', 'NOVA_TEST scenario=person']),
    ('rear obstacle', {'NOVA_TEST_SCENARIO': 'rear_box', 'NOVA_TEST_HOLD': 'back', 'NOVA_TEST_TIME': '8'}, ['NOVA_TEST scenario=rear_box']),
    ('invalid distance', {'NOVA_TEST_SCENARIO': 'box', 'NOVA_TEST_INVALID_SENSOR': '1', 'NOVA_TEST_TIME': '4'}, ['state=FAULT', 'wheels=(0.000,0.000)']),
    ('emergency latch', {'NOVA_TEST_SCENARIO': 'box', 'NOVA_TEST_ACTIONS': '[[1,"estop"],[2,"scenario:room"]]', 'NOVA_TEST_TIME': '5'}, ['state=EMERGENCY', 'wheels=(0.000,0.000)']),
    ('emergency release', {'NOVA_TEST_SCENARIO': 'box', 'NOVA_TEST_ACTIONS': '[[1,"estop"],[2,"release"]]', 'NOVA_TEST_TIME': '5'}, ['Остановка снята', 'state=MANUAL', 'wheels=(0.000,0.000)']),
    ('return to dock', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_AUTO': '1', 'NOVA_TEST_TIME': '30'}, ['Робот на станции', 'state=CHARGING']),
    ('house tour', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_TIME': '110'}, ['Обход дома: спальня', 'Обход дома: ванная', 'Обход дома: туалет', 'Обход дома: кухня']),
    ('stuck recovery', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_PIN_SECONDS': '7', 'NOVA_TEST_TIME': '25'}, ['Застрял: отъезжаю назад']),
    ('resident sofa', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:sofa"]]', 'NOVA_TEST_TIME': '12'}, ['Отдыхает на диване']),
    ('resident daily routine', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"]]', 'NOVA_TEST_TIME': '180'}, ['Заправляет кровать', 'Умывается в ванной', 'Готовит у плиты', 'Отдыхает на диване']),
    ('resident obstacle', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HUMAN_POS': '-0.9,-1.3', 'NOVA_TEST_TIME': '15'}, ['Стоит в гостиной']),
    ('simulation 4x', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"simrate:4"]]', 'NOVA_TEST_TIME': '10'}, ['Время симуляции: 4×']),
    ('blocked doorway', {'NOVA_TEST_SCENARIO': 'blocked_door', 'NOVA_TEST_GOTO': 'bedroom', 'NOVA_TEST_TIME': '80'}, ['Запомнила препятствие', 'Не могу доехать: спальня', 'state=NOPATH', 'wheels=(0.000,0.000)']),
    ('clear trace', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_ACTIONS': '[[9.5,"clear_path"]]', 'NOVA_TEST_TIME': '10'}, ['Траектория на карте очищена']),
    ('manual forward', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HOLD': 'forward', 'NOVA_TEST_PROBES': '[0.3,2]', 'NOVA_TEST_TIME': '2.2'}, []),
    ('manual back', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HOLD': 'back', 'NOVA_TEST_PROBES': '[0.3,2]', 'NOVA_TEST_TIME': '2.2'}, []),
    ('manual left', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HOLD': 'left', 'NOVA_TEST_PROBES': '[0.3,2]', 'NOVA_TEST_TIME': '2.2'}, []),
    ('manual right', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HOLD': 'right', 'NOVA_TEST_PROBES': '[0.3,2]', 'NOVA_TEST_TIME': '2.2'}, []),
    ('mode switching', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_TIME': '16.5',
                        'NOVA_TEST_ACTIONS': '[[1,"manual"],[2.5,"goto:kitchen"],[4.5,"drive:left"],[5.5,"auto"],[7.5,"go_dock"],[9.5,"estop"],'
                                             '[10.5,"auto"],[12,"drive:forward"],[12.5,"release"],[14.5,"auto"]]',
                        'NOVA_TEST_PROBES': '[2,4,5,7,9,10,11.5,12.1,14,16]'},
     ['Сначала снимите аварийную остановку', 'Ручное движение запрещено: аварийная остановка']),
    ('full reset after gas', {'NOVA_TEST_SCENARIO': 'gas', 'NOVA_TEST_TIME': '7.5', 'NOVA_TEST_HIDE_CAMERA': '0',
                              'NOVA_TEST_ACTIONS': '[[0.5,"human:on"],[0.5,"smart:vacuum"],[0.5,"speed:1.4"],[0.6,"view:house"],[6,"reset"]]',
                              'NOVA_TEST_PROBES': '[5.5,7]'}, ['Полный сброс']),
    ('scenario switch keeps person', {'NOVA_TEST_SCENARIO': 'box', 'NOVA_TEST_TIME': '4.5',
                                      'NOVA_TEST_ACTIONS': '[[0.5,"human:on"],[3,"scenario:corridor"]]', 'NOVA_TEST_PROBES': '[2.5,4]'}, []),
    ('reset keeps emergency', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_TIME': '3.5',
                               'NOVA_TEST_ACTIONS': '[[1,"estop"],[2,"reset"]]', 'NOVA_TEST_PROBES': '[3]'},
     ['Аварийная остановка остаётся', 'state=EMERGENCY', 'wheels=(0.000,0.000)']),
    # Stage 2: pause, simulation speed, journal; Stage 3: stale data; Stage 4: map point, intermediate points, cancel.
    ('pause freezes world', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_TIME': '11',
                             'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"],[0.3,"smart:vacuum"],[4,"pause"],[8,"resume"]]', 'NOVA_TEST_PROBES': '[4.5,7.5,10.5]'},
     ['Пауза: весь виртуальный мир остановлен', 'Продолжаю: обход дома']),
    ('simulation 1x', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"],[0.2,"simrate:1"]]', 'NOVA_TEST_PROBES': '[6]', 'NOVA_TEST_TIME': '6.2'}, []),
    ('simulation 2x', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"],[0.2,"simrate:2"]]', 'NOVA_TEST_PROBES': '[6]', 'NOVA_TEST_TIME': '6.2'}, []),
    ('simulation 8x', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"],[0.2,"simrate:8"]]', 'NOVA_TEST_PROBES': '[6,30]', 'NOVA_TEST_TIME': '30.2'}, []),
    ('simulation max', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:daily"],[0.2,"simrate:max"]]', 'NOVA_TEST_PROBES': '[6,60]', 'NOVA_TEST_TIME': '60.2'}, []),
    ('stale sensor', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_FREEZE_SENSOR': 'rear', 'NOVA_TEST_TIME': '8', 'NOVA_TEST_PROBES': '[7.5]'},
     ['не обновляются', 'state=FAULT', 'wheels=(0.000,0.000)']),
    ('goto map point', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_ACTIONS': '[[0.5,"manual"],[1,"goto_xy:-2.6,1.9"]]', 'NOVA_TEST_TIME': '40', 'NOVA_TEST_PROBES': '[3]'},
     ['Еду: точка -2.6, 1.9 м', 'Приехала: точка']),
    ('goto via points', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_ACTIONS': '[[0.5,"manual"],[1,"goto_xy:0.0,-1.05;-0.3,-2.5"]]', 'NOVA_TEST_TIME': '30', 'NOVA_TEST_PROBES': '[3]'},
     ['через 1 промежут.', 'Приехала: точка']),
    ('goto point in furniture', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_ACTIONS': '[[0.5,"manual"],[1,"goto_xy:-3.35,-2.43"]]', 'NOVA_TEST_TIME': '2'},
     ['Точка занята или недоступна', 'state=MANUAL']),
    ('cancel task', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_ACTIONS': '[[0.5,"manual"],[1,"goto:kitchen"],[3,"cancel"]]', 'NOVA_TEST_TIME': '4', 'NOVA_TEST_PROBES': '[2.5,3.8]'},
     ['Задача отменена: поездка: кухня', 'state=MANUAL', 'wheels=(0.000,0.000)']),
    # Stage 3 / 6: waiting, going around when a way exists, permanent vs temporary obstacles, person in the passage.
    ('bypass unknown box', {'NOVA_TEST_SCENARIO': 'partial_block', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '70'},
     ['Жду: впереди препятствие', 'Приехала: кухня']),
    ('known obstacle route', {'NOVA_TEST_SCENARIO': 'known_block', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '45'},
     ['Маршрут в обход известного препятствия', 'Приехала: кухня']),
    ('temporary obstacle', {'NOVA_TEST_SCENARIO': 'appearing_box', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '70'},
     ['появилось временное препятствие', 'Приехала: кухня', 'временное препятствие убрано']),
    ('chair in path', {'NOVA_TEST_SCENARIO': 'chair_in_path', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '70'}, ['Приехала: кухня']),
    ('person in passage', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HUMAN_POS': '-0.4,-0.95', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '70'},
     ['Жду: впереди человек', 'Человек стоит в проходе', 'Приехала: кухня']),
    # Stage 5-6: the person's behaviour and NOVA's reaction (the person's position comes from the simulator: training mode).
    ('human speed and own day', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:speed:1.4"],[0.3,"human:day:fridge,table@0.3"]]', 'NOVA_TEST_TIME': '45'},
     ['Скорость человека: 140 %', 'Человек: Берёт продукты из холодильника', 'Человек: Накрывает стол']),
    ('human surprises', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_ACTIONS': '[[0.2,"human:surprises:on"],[0.3,"human:daily"]]', 'NOVA_TEST_TIME': '70'},
     ['Неожиданные остановки и смена планов: включены']),
    ('person slowdown', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HUMAN_POS': '-0.4,-0.55', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '60'},
     ['Рядом человек: снижаю скорость', 'Приехала: кухня']),
    ('person head-on', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HUMAN_POS': '2.6,-1.3', 'NOVA_TEST_ACTIONS': '[[1,"human:sofa"]]', 'NOVA_TEST_GOTO': 'kitchen', 'NOVA_TEST_TIME': '70'},
     ['Приехала: кухня']),
    ('person blocked by robot', {'NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_HUMAN_POS': '0.6,-1.3', 'NOVA_TEST_ACTIONS': '[[1,"human:sofa"]]', 'NOVA_TEST_TIME': '60'},
     ['Человек: Отдыхает на диване']),
    ('person at station', {'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_HUMAN_POS': '-1.5,-3.0', 'NOVA_TEST_ACTIONS': '[[0.5,"go_dock"],[16,"human:sofa"]]', 'NOVA_TEST_TIME': '60'},
     ['Жду: впереди человек', 'Робот на станции: идёт зарядка']),
    ('simulated gas scenario', {'NOVA_TEST_SCENARIO': 'gas', 'NOVA_TEST_TIME': '40', 'NOVA_TEST_HIDE_CAMERA': '0'}, ['Фото места утечки сохранено', 'Учебный сигнал газа ниже порога']),
]

HUMAN_AT_6 = []   # (case, person position, world time) at 6 s for each simulation speed: must not depend on the speed
def near(a, b, tol): return math.dist(a, b) <= tol
def stopped(p): return max(map(abs, p['wheels'])) < .05
START = (-1.5, -1.3)


def check_probes(label, p):
    """Expectations at NOVA_TEST_PROBES times; returns the list of failed expectations."""
    bad = []
    def want(ok, text):
        if not ok: bad.append(text)
    if label.startswith('manual ') and len(p) == 2:
        a, b = p
        dx = b['pos'][0] - a['pos'][0]; dyaw = b['yaw'] - a['yaw']; move = math.dist(a['pos'], b['pos'])
        if label == 'manual forward': want(dx > .3 and abs(dyaw) < 5, 'forward: dx=%.2f dyaw=%.1f' % (dx, dyaw))
        if label == 'manual back': want(dx < -.15 and abs(dyaw) < 5, 'back: dx=%.2f dyaw=%.1f' % (dx, dyaw))
        if label == 'manual left': want(dyaw > 30 and move < .05, 'left: dyaw=%.1f move=%.3f' % (dyaw, move))
        if label == 'manual right': want(dyaw < -30 and move < .05, 'right: dyaw=%.1f move=%.3f' % (dyaw, move))
        want(all(q['state'] == 'MANUAL' and q['mode'] == 'manual' for q in p), 'manual state')
    elif label == 'mode switching' and len(p) == 10:
        want(p[0]['state'] == 'MANUAL' and stopped(p[0]) and p[0]['nav'] is None, 'manual stops the tour')
        want(p[1]['state'] == 'GOTO' and p[1]['nav'] == 'kitchen', 'goto starts')
        want(p[2]['mode'] == 'manual' and p[2]['nav'] is None and stopped(p[2]), 'arrow key cancels goto and stops')
        want(p[3]['state'] == 'TOUR', 'auto resumes tour')
        want(p[4]['state'] == 'DOCKING' and p[4]['docking'], 'go_dock')
        want(p[5]['state'] == 'EMERGENCY' and stopped(p[5]) and not p[5]['docking'], 'estop stops and cancels docking')
        want(p[6]['state'] == 'EMERGENCY' and stopped(p[6]), 'auto refused during estop')
        want(p[7]['state'] == 'EMERGENCY' and stopped(p[7]), 'arrow refused during estop')
        want(p[8]['state'] == 'MANUAL' and stopped(p[8]) and not p[8]['docking'] and p[8]['nav'] is None, 'release does not resume motion')
        want(p[9]['state'] == 'TOUR', 'auto after release')
    elif label == 'full reset after gas' and len(p) == 2:
        a, b = p
        want(a['home']['windows'] and not a['home']['ac'] and a['human'] and a['home']['vacuum'] and a['speed_scale'] == 1.4 and a['view'] == 'house',
             'before reset: gas response and user changes visible')
        want(near(b['pos'], START, .03) and b['gas'] == 25 and b['gas_phase'] is None and b['nav'] is None and b['state'] == 'MANUAL', 'robot and gas reset')
        h = b['home']
        want(h['ac'] and h['curtains'] and not h['windows'] and not h['doors'] and not h['vacuum'] and not h['stove'], 'home defaults: %s' % h)
        want(b['vacuum_xy'] is not None and near(b['vacuum_xy'], (1.05, -3.72), .02), 'vacuum on its base')
        want(not b['human'] and b['speed_scale'] == 1.0 and b['view'] == 'robot' and b['marks'] == 0 and b['path_len'] < 20, 'person, speed, camera, marks, trace')
    elif label == 'scenario switch keeps person' and len(p) == 2:
        a, b = p
        want(a['objects']['OBSTACLE'][2] > 0 and a['human'], 'box placed, person added')
        want(b['objects']['OBSTACLE'][2] < -1 and b['objects']['PASSAGE_LEFT'][2] > 0 and b['objects']['PASSAGE_RIGHT'][2] > 0, 'old objects parked, new placed')
        want(b['human'] and near(b['pos'], START, .03) and b['state'] == 'MANUAL', 'person kept, robot at start, manual')
    elif label == 'reset keeps emergency' and len(p) == 1:
        want(p[0]['emergency'] and p[0]['state'] == 'EMERGENCY' and stopped(p[0]) and near(p[0]['pos'], START, .03), 'estop latched after reset')
    elif label == 'pause freezes world' and len(p) == 3:
        a, b, c = p
        want(a['state'] == 'PAUSED' and b['state'] == 'PAUSED' and stopped(a) and stopped(b), 'paused and stopped')
        want(near(a['pos'], b['pos'], .005) and near(a['human_xy'], b['human_xy'], .001) and near(a['vacuum_xy'], b['vacuum_xy'], .001)
             and a['world_t'] == b['world_t'] and a['battery'] == b['battery'], 'robot, person, vacuum, battery and world time frozen: %s / %s' % (a, b))
        want(c['state'] == 'TOUR' and not c['paused'] and math.dist(c['pos'], b['pos']) > .1 and not near(c['human_xy'], b['human_xy'], .05),
             'after resume the tour and the person continue')
    elif label.startswith('simulation ') and label != 'simulation 4x' and len(p) >= 1:
        rate = {'simulation 1x': 1, 'simulation 2x': 2, 'simulation 8x': 8, 'simulation max': None}[label]
        want(p[0]['sim_rate'] == rate, 'requested rate %s, got %s' % (rate, p[0]['sim_rate']))
        actual = p[-1]['sim_actual']      # measured once per wall-clock second: probe late enough
        ok = actual > 8 if rate is None else .8 * rate <= actual <= 1.15 * rate
        want(ok, 'measured %.2f× for requested %s (machine may be too slow for high rates)' % (actual, rate))
        HUMAN_AT_6.append((label, p[0]['human_xy'], p[0]['world_t']))
        print('%s: requested %s, measured %.2f×' % (label, 'max' if rate is None else '%g×' % rate, actual), flush=True)
    elif label == 'stale sensor' and len(p) == 1:
        want(p[0]['fault'] and p[0]['stop_reason'].startswith('устаревшие'), 'stale data reason: %s' % p[0]['stop_reason'])
    elif label in ('goto map point', 'goto via points') and len(p) == 1:
        want(p[0]['state'] == 'GOTO' and p[0]['nav'] == 'point', 'goto point started')
    elif label == 'cancel task' and len(p) == 2:
        want(p[0]['state'] == 'GOTO' and p[1]['state'] == 'MANUAL' and p[1]['nav'] is None and stopped(p[1]), 'cancel stops the trip')
    elif label in ('manual forward', 'manual back', 'manual left', 'manual right', 'mode switching', 'full reset after gas',
                   'scenario switch keeps person', 'reset keeps emergency', 'pause freezes world', 'simulation 1x', 'simulation 2x',
                   'simulation 8x', 'simulation max', 'stale sensor', 'goto map point', 'goto via points', 'cancel task'):
        bad.append('expected probes missing: %d' % len(p))
    return bad


only = [s.strip() for s in os.environ.get('NOVA_SMOKE_ONLY', '').split(',') if s.strip()]
if only:  # e.g. NOVA_SMOKE_ONLY="clear trace,return to dock"
    cases = [case for case in cases if case[0] in only]

failures = []
with tempfile.TemporaryDirectory(prefix='nova_tests_') as temp:
  for index, (label, settings, required) in enumerate(cases):
    env = dict(base, **settings)
    result_file = Path(temp) / ('result_%d.json' % index)
    env['NOVA_TEST_RESULT_PATH'] = str(result_file)
    try:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        run = subprocess.run([exe, '--batch', '--mode=fast', '--no-rendering', '--stdout', '--stderr', '--port=%d' % port, world],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        output = run.stdout.decode('utf-8', errors='replace')
        result = json.loads(result_file.read_text(encoding='utf-8')) if result_file.is_file() else None
        final = ('NOVA_TEST scenario=%s position=%s front=%.3f rear=%.3f wheels=(%.3f,%.3f) state=%s' %
                 (result['scenario'], result['position'], result['front'], result['rear'], *result['wheels'], result['state'])) if result else ''
        combined = output + '\n' + final
        missing = [text for text in required if text not in (final if text.startswith(('state=', 'wheels=')) else combined)]
        if label == 'narrow passage' and result:
            if result['position'][0] < .1:
                missing.append('robot did not pass the narrow passage')
        if label == 'rear obstacle' and result:
            if result['rear'] < .115 or max(map(abs, result['wheels'])) > .03:
                missing.append('rear obstacle clearance / near-zero wheel targets')
        if label == 'low obstacle':
            # The 7 cm box: the low sensors must see it at the start. With cone sensors (sonar:9:0.6) the upper
            # front cone may see it too, which is fine; the single-ray model only sees it with the low pair.
            match = re.search(r'raw=([0-9.]+) low=\(([0-9.]+),([0-9.]+)\)', output)
            if not match or min(float(match.group(2)), float(match.group(3))) > .8:
                missing.append('low sensors did not detect the low box')
        if label == 'known obstacle route' and ('Жду:' in output or 'Запомнила препятствие' in output):
            missing.append('the known obstacle should be avoided by planning, not by bumping into it')
        if label in ('bypass unknown box', 'temporary obstacle', 'chair in path', 'person in passage') and 'Не могу доехать' in output:
            missing.append('gave up although a way around exists')
        if label == 'human surprises' and 'Человек: Остановился посреди пути' not in output and 'Человек: Передумал' not in output:
            missing.append('no unexpected stop or change of plan in 70 s')
        if label in ('person slowdown', 'person head-on', 'person at station') and 'Не могу доехать' in output:
            missing.append('gave up because of the person')
        if label in ('person in passage', 'person slowdown', 'person head-on', 'person blocked by robot', 'person at station') and result \
                and (result['human_min_distance'] is None or result['human_min_distance'] < .32):
            missing.append('came too close to the person: %s' % (result and result['human_min_distance']))
        if label == 'stuck recovery' and result and math.hypot(result['position'][0] + 1.5, result['position'][1] + 1.3) < 1:
            missing.append('robot did not leave after synthetic blockage was released')
        if label == 'resident sofa' and result and not (result['human_phase'] == 'activity' and result['human_activity'] == 'sofa' and result['human_sit'] > .95):
            missing.append('resident did not sit on sofa')
        if label == 'resident obstacle' and result and (result['human_min_distance'] is None or result['human_min_distance'] < .32):
            missing.append('resident collision clearance')
        if label == 'simulation 4x' and result and not (result['clock_requested'] == 4 and 0 < result['clock_actual'] < 4.5):
            missing.append('4x clock request or measured speed invalid')
        probes = [json.loads(line[len('NOVA_PROBE '):]) for line in output.splitlines() if line.startswith('NOVA_PROBE ')]
        missing += check_probes(label, probes)
        if label == 'clear trace' and result and (result['map_path_len'] > 40 or result['odom_path_len'] > 40 or math.dist(result['position'][:2], result['start'][:2]) < .3):
            missing.append('trace not cleared, or the robot was reset instead')
        if result and math.dist(result['map_path_last'][:2], result['position'][:2]) > .025:
            missing.append('map trace does not track simulation position')
        if run.returncode != 0 or not final or missing:
            failures.append(label)
            print('FAIL', label, 'exit=', run.returncode, 'missing=', missing, '\n', output, flush=True)
        else:
            print('PASS', label, final, flush=True)
            if os.environ.get('NOVA_SMOKE_VERBOSE') == '1':
                print('\n'.join(line for line in output.splitlines() if line.startswith('NOVA:')), flush=True)
    except subprocess.TimeoutExpired:
        failures.append(label)
        print('FAIL', label, 'timed out', flush=True)

if len(HUMAN_AT_6) > 1:
    # The whole virtual world runs on simulation time: at 6 s the person is at the same place at any speed.
    spread = max(math.dist(a[1], b[1]) for a in HUMAN_AT_6 for b in HUMAN_AT_6)
    print('person at 6 s for %s: spread %.3f m' % (', '.join(c for c, _, _ in HUMAN_AT_6), spread), flush=True)
    if spread > .03: failures.append('world speed consistency')
if failures:
    print('Failed:', ', '.join(failures), file=sys.stderr)
    raise SystemExit(1)
