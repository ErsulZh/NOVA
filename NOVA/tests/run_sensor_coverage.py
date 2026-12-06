"""Sensor coverage in Webots: what NOVA's six distance sensors see, and where they are blind.

NOVA stands still in the open living room. A test object (narrow pole, low box, tall box, chair) is put
on a 5 cm grid around it and the raw readings of all six sensors are recorded. The script then

1. checks the mounting of every sensor: the pole is placed on the sensor's nominal ray at 0.3 / 0.6 /
   1.0 m and the reading must equal that distance minus the pole radius (position, direction, range);
2. for every lateral offset at which an object would be hit by the robot driving straight ahead
   (or backwards), checks whether the stopping sensors see it before contact, and from how far;
3. draws a coverage map per object: NOVA_logs/sensor_coverage/<object>.png.

    $env:WEBOTS_HOME = "<Webots folder>"; python NOVA/tests/run_sensor_coverage.py [world.wbt]

Exit code 1 if a sensor is mounted differently from the description or an object in the driving
path is not seen in time.
"""
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'controllers' / 'nova_controller'))
import nova_layout as L      # noqa: E402

SENSORS = ['front', 'left', 'right', 'rear', 'low_left', 'low_right']
# Mounting as described in modeling/build_house_world.py: x, y, z (m), yaw (rad).
MOUNT = {'front': (.069, 0, .11, 0), 'low_left': (.069, .035, .055, .14), 'low_right': (.069, -.035, .055, -.14),
         'left': (.064, .06, .11, .45), 'right': (.064, -.06, .11, -.45), 'rear': (-.178, 0, .11, math.pi)}
STOP = ['front', 'low_left', 'low_right']                   # the controller stops / avoids on these
# Object footprints at sensor height (object frame = robot frame here): list of rectangles x0, x1, y0, y1.
SHAPES = {
    'TEST_POLE': [(-.02, .02, -.02, .02)],
    'LOW_OBSTACLE': [(-.11, .11, -.175, .175)],
    'OBSTACLE': [(-.175, .175, -.24, .24)],
    'TEST_CHAIR': [(cx - .015, cx + .015, cy - .015, cy + .015) for cx in (.18, -.18) for cy in (.18, -.18)],
}
NAMES = {'TEST_POLE': 'стойка Ø4 см', 'LOW_OBSTACLE': 'низкая коробка 7 см', 'OBSTACLE': 'высокая коробка 36 см', 'TEST_CHAIR': 'стул (ножки 3 см)'}
# Accepted blind spots of the default sonar:9:0.6 model (reported, not counted as problems): reversing
# straight back with a chair leg just inside the robot's track - the one rear cone passes between the legs.
KNOWN = {('TEST_CHAIR', 'backward', -.05), ('TEST_CHAIR', 'backward', .05)}
ROBOT = (-1.5, -1.3, 0.0)
XS = [round(-.8 + .05 * i, 2) for i in range(41)]          # -0.80 .. 1.20
YS = [round(-.6 + .05 * i, 2) for i in range(25)]          # -0.60 .. 0.60
X0, X1, Y0, Y1 = L.FOOTPRINT


def shape_at(name, px, py):
    return [(px + a, px + b, py + c, py + d) for a, b, c, d in SHAPES[name]]


def overlaps_robot(name, px, py, margin=.015):
    return any(a < X1 + margin and b > X0 - margin and c < Y1 + margin and d > Y0 - margin for a, b, c, d in shape_at(name, px, py))


def ray_points():
    """Pole positions on each sensor's nominal ray (mount check)."""
    pts = []
    for s, (sx, sy, _, a) in MOUNT.items():
        for d in (.3, .6, 1.0):
            pts.append((s, d, round(sx + (d + .02) * math.cos(a), 4), round(sy + (d + .02) * math.sin(a), 4)))
    return pts


def run(world):
    home = os.environ.get('WEBOTS_HOME', '')
    exe = os.environ.get('NOVA_WEBOTS_EXE') or str(Path(home) / 'msys64' / 'mingw64' / 'bin' / 'webots.exe')
    if not Path(exe).is_file() or not Path(world).is_file():
        raise SystemExit('Set WEBOTS_HOME (or NOVA_WEBOTS_EXE) and give an existing world.')
    objects = {name: [[50.0, 0.0]] + [[x, y] for x in XS for y in YS if not overlaps_robot(name, x, y)] for name in SHAPES}
    objects['TEST_POLE'] += [[px, py] for _, _, px, py in ray_points()]
    with tempfile.TemporaryDirectory(prefix='nova_sweep_') as temp:
        log = Path(temp) / 'sweep.jsonl'
        env = {k: v for k, v in os.environ.items() if not k.startswith('NOVA_TEST')}
        env.update({'NOVA_TEST': '1', 'PYTHONUTF8': '1', 'NOVA_TEST_HIDE_CAMERA': '1', 'NOVA_TEST_SCENARIO': 'battery',
                    'NOVA_TEST_SWEEP': json.dumps({'robot': list(ROBOT), 'objects': objects}), 'NOVA_TEST_SWEEP_LOG': str(log),
                    'NOVA_TEST_TIME': '100000'})
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        out = subprocess.run([exe, '--batch', '--mode=fast', '--no-rendering', '--stdout', '--stderr', '--port=%d' % port, world],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=3600)
        if not log.is_file():
            print(out.stdout.decode('utf-8', errors='replace')[-3000:]); raise SystemExit('no sweep data')
        rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
    data = {}
    for name, px, py, *values in rows:
        data.setdefault(name, {})[(round(px, 4), round(py, 4))] = dict(zip(SENSORS, values))
    return data


def analyse(data):
    problems, lines, summary = [], [], {}
    # 1. mounting check with the pole on each nominal ray
    lines.append('Установка датчиков (стойка на номинальном луче):')
    for s, d, px, py in ray_points():
        got = data['TEST_POLE'].get((px, py), {}).get(s)
        ok = got is not None and abs(got - d) < .015
        lines.append('  %-9s %.1f м -> %s %s' % (s, d, 'нет данных' if got is None else '%.3f' % got, 'OK' if ok else 'ОТЛИЧАЕТСЯ'))
        if not ok: problems.append('mount %s at %.1f m: %s' % (s, d, got))
    # 2. objects in the driving path
    for name in SHAPES:
        cells = data[name]; base = cells[(50.0, 0.0)]
        seen = lambda v, s: v[s] < base[s] - .03
        result = {'forward': [], 'backward': []}
        for y in YS:
            for direction in ('forward', 'backward'):
                in_path = [(x, v) for (x, yy), v in cells.items() if yy == y and abs(x) < 49 and
                           any(c < Y1 and d > Y0 for _, _, c, d in shape_at(name, x, yy)) and
                           (min(a for a, _, _, _ in shape_at(name, x, yy)) > X1 if direction == 'forward' else max(b for _, b, _, _ in shape_at(name, x, yy)) < X0)]
                if not in_path: continue
                sensors = STOP if direction == 'forward' else ['rear']
                gaps = [(min(a for a, _, _, _ in shape_at(name, x, y)) - X1) if direction == 'forward' else (X0 - max(b for _, b, _, _ in shape_at(name, x, y)))
                        for x, _ in in_path]
                detected = [g for g, (x, v) in zip(gaps, in_path) if any(seen(v, s) for s in sensors)]
                reach = max(detected) if detected else 0.0
                result[direction].append((y, reach))
                if reach < .25 and (name, direction, y) in KNOWN:
                    lines.append('   известное ограничение: %s %s y=%+.2f, видно за %.2f м' % (NAMES[name], direction, y, reach))
                elif reach < .25:      # the robot needs ~0.25 m of warning to brake from cruise speed
                    problems.append('%s %s y=%+.2f: seen only %.2f m before contact' % (name, direction, y, reach))
        summary[name] = result
        fwd = result['forward']; blind = [y for y, r in fwd if r < .25]
        lines.append('%s: вперёд — %d смещений на пути, видно заранее (≥0,25 м): %d; слепые смещения: %s' % (
            NAMES[name], len(fwd), len(fwd) - len(blind), ', '.join('%+.2f' % y for y in blind) or 'нет'))
        back = result['backward']; bblind = [y for y, r in back if r < .25]
        lines.append('   назад — %d смещений, слепые: %s' % (len(back), ', '.join('%+.2f' % y for y in bblind) or 'нет'))
    return problems, lines, summary


def draw(data, folder):
    folder.mkdir(parents=True, exist_ok=True)
    colours = {'front': (60, 170, 90), 'low_left': (60, 120, 230), 'low_right': (60, 120, 230), 'left': (240, 160, 40), 'right': (240, 160, 40), 'rear': (160, 90, 200)}
    k = 300; W = int((XS[-1] - XS[0] + .1) * k); H = int((YS[-1] - YS[0] + .1) * k)
    P = lambda x, y: ((x - XS[0] + .05) * k, (YS[-1] + .05 - y) * k)
    try: font = ImageFont.truetype('segoeuib.ttf', 16)
    except OSError: font = ImageFont.load_default()
    for name, cells in data.items():
        base = cells[(50.0, 0.0)]
        img = Image.new('RGB', (W, H + 60), 'white'); d = ImageDraw.Draw(img)
        for (x, y), v in cells.items():
            if abs(x) > 49 or (x, y) not in {(a, b) for a in XS for b in YS}: continue
            hit = [s for s in SENSORS if v[s] < base[s] - .03]
            c = (225, 225, 225) if not hit else colours[next((s for s in ('front', 'low_left', 'low_right', 'rear', 'left', 'right') if s in hit))]
            (cx, cy) = P(x, y); d.rectangle([cx - k * .022, cy - k * .022, cx + k * .022, cy + k * .022], fill=c)
        d.rectangle([*P(X0, Y1), *P(X1, Y0)], outline='black', width=2)                   # robot footprint
        d.line([*P(X1, Y1), *P(XS[-1], Y1)], fill=(200, 40, 40), width=1); d.line([*P(X1, Y0), *P(XS[-1], Y0)], fill=(200, 40, 40), width=1)
        for s, (sx, sy, _, a) in MOUNT.items():
            d.line([*P(sx, sy), *P(sx + .5 * math.cos(a), sy + .5 * math.sin(a))], fill=colours[s], width=2)
        d.text((8, H + 6), '%s · клетка = центр предмета · зелёный: передний, синий: нижние, оранжевый: боковые, фиолетовый: задний, серый: никто' % NAMES[name], fill='black', font=font)
        d.text((8, H + 30), 'чёрный контур — робот (смотрит вправо), красные линии — полоса пути шириной робота', fill='black', font=font)
        img.save(folder / ('%s.png' % name.lower()))


if __name__ == '__main__':
    world = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('NOVA_TEST_WORLD') or str(ROOT / 'worlds' / 'NOVA_home.wbt')
    data = run(world)
    problems, lines, summary = analyse(data)
    out = Path(os.environ.get('NOVA_COVERAGE_OUT') or ROOT / 'logs' / 'sensor_coverage').resolve()
    draw(data, out)
    (out / 'coverage.json').write_text(json.dumps({'summary': {k: v for k, v in summary.items()}, 'problems': problems}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('\n'.join(lines))
    print('\n%d problems; pictures in %s' % (len(problems), out))
    raise SystemExit(1 if problems else 0)
