"""Visual check: does the control-panel map match the Webots scene?

Runs Webots with rendering, puts NOVA at known poses (rooms, doorways, different headings) and for
each pose saves a sheet with three pictures side by side:
  1. the straight-down Webots frame;
  2. the same frame with the map geometry (walls, furniture, robot marker and heading, person H,
     vacuum) projected onto it in red - everything red must sit on the real objects;
  3. the panel map drawn by the real Dashboard._draw_map code from the same data,
and below them a zoom around the robot from frame 1 and from the panel map.

    $env:WEBOTS_HOME = "<Webots folder>"; python NOVA/tests/run_map_visual_check.py [output folder]

The Python controllers fail on Cyrillic paths in Webots; set NOVA_TEST_WORLD to the world opened
through an ASCII junction if the project lives in such a folder (Start_NOVA.bat does the same).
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
import nova_layout as L                       # noqa: E402
from nova_dashboard import Dashboard          # noqa: E402

HUMAN = (-2.6, -0.45)
POSES = [
    (-1.5, -1.3, 0.0, 'гостиная, старт, курс 0°'),
    (-2.2, -2.0, math.pi / 2, 'гостиная, курс 90°'),
    (0.0, -1.05, math.pi, 'коридор, курс 180°'),
    (0.0, 0.0, math.pi / 2, 'дверь спальни'),
    (-1.5, 1.4, -math.pi / 2, 'спальня, курс -90°'),
    (1.75, 0.0, math.pi / 2, 'дверь ванной'),
    (1.75, 1.4, math.pi / 4, 'ванная, курс 45°'),
    (3.95, 0.0, -math.pi / 2, 'дверь туалета, курс -90°'),
    (3.95, 1.3, 3 * math.pi / 4, 'туалет, курс 135°'),
    (0.5, -1.5, 0.0, 'арка гостиная-кухня'),
    (3.6, -1.6, -math.pi / 2, 'кухня, курс -90°'),
    (3.45, -3.4, 0.0, 'у холодильника'),
    (-1.5, -3.6, math.pi / 2, 'на зарядной станции'),
    # The person walking, sitting, and the vacuum in different rooms (robot parked at the start).
    (-1.5, -1.3, 0.0, 'человек идёт в спальню, пылесос в гостиной', {'human': 'bed', 'human_at': [0.0, -1.0], 'vac': [-1.0, -2.3]}),
    (-1.5, -1.3, 0.0, 'человек идёт на кухню, пылесос в кухне', {'human': 'cook', 'human_at': [1.4, -1.3], 'vac': [1.6, -2.6]}),
    (-1.5, -1.3, 0.0, 'человек сидит на диване, пылесос у арки', {'human': 'sofa', 'sit': 1, 'vac': [0.4, -1.6]}),
    (-1.5, -1.3, 0.0, 'человек в ванной, пылесос на базе', {'human': 'bath', 'human_at': [1.75, 1.2], 'vac': [1.05, -3.72]}),
]

home = os.environ.get('WEBOTS_HOME', '')
exe = os.environ.get('NOVA_WEBOTS_EXE') or str(Path(home) / 'msys64' / 'mingw64' / 'bin' / 'webots.exe')
world = os.environ.get('NOVA_TEST_WORLD') or str(ROOT / 'worlds' / 'NOVA_home.wbt')
if not Path(exe).is_file() or not Path(world).is_file():
    raise SystemExit('Set WEBOTS_HOME (or NOVA_WEBOTS_EXE) and, if necessary, NOVA_TEST_WORLD to existing paths.')
out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'logs' / 'map_check').resolve()
out.mkdir(parents=True, exist_ok=True)


def font(size):
    for name in ('segoeuib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf'):
        try: return ImageFont.truetype(name, size)
        except OSError: pass
    return ImageFont.load_default()


class PilCanvas:
    """The subset of tkinter.Canvas that Dashboard._draw_map uses, drawn with Pillow."""
    def __init__(self, w, h, zoom):
        self.w, self.h, self.k = w, h, zoom
        self.image = Image.new('RGB', (w * zoom, h * zoom), '#f3f7f3'); self.draw = ImageDraw.Draw(self.image)
    def delete(self, *args): pass
    def winfo_width(self): return self.w
    def winfo_height(self): return self.h
    def _p(self, pts): return [v * self.k for v in pts]
    def create_rectangle(self, x0, y0, x1, y1, fill='', outline='', width=1):
        box = self._p((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
        self.draw.rectangle(box, fill=fill or None, outline=outline or None, width=width * self.k if outline else 0)
    def create_oval(self, x0, y0, x1, y1, fill='', outline='', width=1):
        self.draw.ellipse(self._p((x0, y0, x1, y1)), fill=fill or None, outline=outline or None, width=width * self.k if outline else 0)
    def create_text(self, x, y, text='', fill='black', font=None):
        size = (font[1] if font else 8) * self.k * 1.25
        self.draw.text(tuple(self._p((x, y))), text, fill=fill, font=globals()['font'](int(size)), anchor='mm')
    def create_line(self, *pts, fill='black', width=1, dash=None, arrow=None):
        p = self._p(pts); self.draw.line(p, fill=fill, width=width * self.k)
        if arrow == 'last' and len(p) >= 4:
            (x0, y0), (x1, y1) = p[-4:-2], p[-2:]; a = math.atan2(y1 - y0, x1 - x0); r = 5 * self.k
            self.draw.polygon([(x1, y1), (x1 - r * math.cos(a - .5), y1 - r * math.sin(a - .5)), (x1 - r * math.cos(a + .5), y1 - r * math.sin(a + .5))], fill=fill)


def panel_map(data, w=400, h=270, zoom=3):
    """Exactly the drawing code of the control panel (400 x 270 canvas), rendered 3x larger."""
    panel = Dashboard.__new__(Dashboard)
    panel.canvas = PilCanvas(w, h, zoom); panel.map = (L.WALLS, L.FURNITURE, L.DOCK_STATION)
    panel.show_odom = type('V', (), {'get': lambda self: False})()
    t = {'pose': tuple(data['pose']), 'human': data['human'], 'vacuum': data['vacuum'], 'path': [tuple(p) for p in data['path']],
         'doors': data.get('doors') or [], 'vac_dock': L.VAC_DOCK}
    panel._draw_map(t)
    s = min((w - 12) / 10.2, (h - 12) / 8.2) * zoom
    to_px = lambda x, y: (w * zoom / 2 + x * s, h * zoom / 2 - y * s)
    return panel.canvas.image, to_px, s


def overlay(frame, data):
    """Project the layout geometry (floor level) onto the straight-down Webots frame."""
    img = frame.copy(); d = ImageDraw.Draw(img); W, H = img.size
    eye, fov = data['view']['eye'], data['view']['fov']
    k = lambda z: (W / 2) / ((eye[2] - z) * math.tan(fov / 2))      # Webots fieldOfView is horizontal
    P = lambda x, y, z=0.: (W / 2 + (x - eye[0]) * k(z), H / 2 - (y - eye[1]) * k(z))
    red = (230, 30, 30)
    for cx, cy, sx, sy, height in L.WALLS:
        d.rectangle([*P(cx - sx / 2, cy + sy / 2, height), *P(cx + sx / 2, cy - sy / 2, height)], outline=red, width=1)
    for cx, cy, sx, sy in L.FURNITURE:
        d.rectangle([*P(cx - sx / 2, cy + sy / 2, .4), *P(cx + sx / 2, cy - sy / 2, .4)], outline=(240, 140, 0), width=1)
    x, y, yaw = data['pose']; rx, ry = P(x, y, .25); r = .17 * k(.25)
    d.ellipse([rx - r, ry - r, rx + r, ry + r], outline=red, width=2)
    d.line([rx, ry, rx + 2.2 * r * math.cos(yaw), ry - 2.2 * r * math.sin(yaw)], fill=red, width=3)
    if data['human']:
        hx, hy = P(*data['human'], 1.0); d.line([hx - 9, hy, hx + 9, hy], fill=red, width=2); d.line([hx, hy - 9, hx, hy + 9], fill=red, width=2)
    if data['vacuum']:
        vx, vy = P(*data['vacuum'], .05); d.ellipse([vx - 5, vy - 5, vx + 5, vy + 5], outline=(30, 120, 255), width=2)
    return img, P, k


def sheet(index, frame_path, data):
    frame = Image.open(frame_path).convert('RGB')
    over, P, k = overlay(frame, data)
    pmap, to_px, s = panel_map(data)
    H = 520
    fit = lambda im: im.resize((round(im.width * H / im.height), H), Image.LANCZOS)
    top = [fit(frame), fit(over), fit(pmap)]
    x, y, _ = data['pose']; half = 1.2                     # 2.4 m square around the robot
    cx, cy = P(x, y, .25); c = half * k(.25)
    zoom_frame = frame.crop((int(cx - c), int(cy - c), int(cx + c), int(cy + c))).resize((360, 360), Image.LANCZOS)
    mx, my = to_px(x, y); m = half * s
    zoom_map = pmap.crop((int(mx - m), int(my - m), int(mx + m), int(my + m))).resize((360, 360), Image.LANCZOS)
    width = sum(i.width for i in top) + 40
    result = Image.new('RGB', (width, H + 360 + 90), 'white'); d = ImageDraw.Draw(result)
    d.text((10, 8), '%02d  %s   pose=(%.2f, %.2f, %.0f°)  комната=%s' % (index, data['label'], x, y, math.degrees(data['pose'][2]), L.ROOM_NAMES[data['room']]), fill='black', font=font(20))
    px = 10
    for im, caption in zip(top, ('Webots сверху', 'Webots + геометрия карты (красное)', 'Карта пульта (_draw_map)')):
        result.paste(im, (px, 40)); d.text((px, 40 + H + 4), caption, fill='#333', font=font(14)); px += im.width + 10
    result.paste(zoom_frame, (10, H + 70)); result.paste(zoom_map, (380, H + 70))
    d.text((750, H + 80), 'Слева: Webots вокруг робота (2,4 × 2,4 м)\nСправа: та же область на карте пульта\nСтрелка R на карте = курс робота в Webots', fill='#333', font=font(14))
    target = out / ('%02d_compare.png' % index); result.save(target); return target


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='nova_map_') as temp:
        env = {k: v for k, v in os.environ.items() if not k.startswith('NOVA_TEST')}
        env.update({'NOVA_TEST': '1', 'PYTHONUTF8': '1', 'NOVA_TEST_HIDE_CAMERA': '1','NOVA_TEST_SCENARIO': 'battery', 'NOVA_TEST_HUMAN_POS': '%g,%g' % HUMAN,
                    'NOVA_TEST_ACTIONS': '[[0.05,"smart:vacuum"]]', 'NOVA_TEST_SNAP': json.dumps(POSES, ensure_ascii=False),
                    'NOVA_TEST_SNAP_DIR': temp, 'NOVA_TEST_TIME': str(round(.75 * len(POSES) + 2, 1))})
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        run = subprocess.run([exe, '--batch', '--mode=fast', '--stdout', '--stderr', '--port=%d' % port, world],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        made = []; checks = []
        for i in range(len(POSES)):
            frame, data = Path(temp) / ('%02d_webots.jpg' % i), Path(temp) / ('%02d_map.json' % i)
            if not frame.is_file() or not data.is_file():
                print(run.stdout.decode('utf-8', errors='replace')[-3000:]); raise SystemExit('snapshot %d missing' % i)
            info = json.loads(data.read_text(encoding='utf-8'))
            error = math.dist(info['pose'][:2], info['requested'][:2])
            if error > .03: print('WARNING pose %d drifted %.3f m after teleport' % (i, error))
            # The map markers must sit on the scene objects: person and vacuum, map value vs Webots node.
            for what, mark, node in (('человек', info.get('human'), info.get('human_node')), ('пылесос', info.get('vacuum'), info.get('vacuum_node'))):
                if mark and node:
                    gap = math.dist(mark, node[:2]); checks.append(gap)
                    print('%02d %-8s карта (%.2f, %.2f)  сцена (%.2f, %.2f)  расхождение %.3f м%s' % (
                        i, what, *mark, *node[:2], gap, '  фаза=%s сидит=%.2f' % (info['human_phase'], info['human_sit']) if what == 'человек' else ''))
            made.append(sheet(i, frame, info))
    print('Saved %d sheets to %s; worst marker gap %.3f m over %d checks' % (len(made), out, max(checks or [0]), len(checks)))
    if checks and max(checks) > .05: raise SystemExit('map marker does not sit on the scene object')
