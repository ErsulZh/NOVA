"""Stage 6 study: how well the camera detector (nova_detect.PersonDetector, OpenCV HOG) finds the resident.

NOVA stands in the living room facing west; the resident is placed at known distances and angles in front of it,
facing the robot or sideways; then the same views without the person (false detections). Every frame is saved with
the detections drawn. Run from the project root with WEBOTS_HOME set:
    python NOVA/tests/run_person_detection.py
Result: NOVA/logs/person_detection/ (frames, results.json) and a table on stdout.
"""
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROBOT = (-.8, -1.55, math.pi)
DISTANCES = (1., 1.5, 2., 2.5, 3.)
ANGLES = (-15., 0., 15.)

home = os.environ.get('WEBOTS_HOME', '')
exe = os.environ.get('NOVA_WEBOTS_EXE') or str(Path(home) / 'msys64' / 'mingw64' / 'bin' / 'webots.exe')
world = os.environ.get('NOVA_TEST_WORLD') or str(ROOT / 'worlds' / 'NOVA_home.wbt')
if not Path(exe).is_file() or not Path(world).is_file():
    raise SystemExit('Set WEBOTS_HOME (or NOVA_WEBOTS_EXE) and, if necessary, NOVA_TEST_WORLD to existing paths.')
out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'logs' / 'person_detection').resolve()
out.mkdir(parents=True, exist_ok=True)

cases = []
for d in DISTANCES:
    for a in ANGLES:
        rx, ry, ryaw = ROBOT; h = ryaw + math.radians(a)
        px, py = rx + d * math.cos(h), ry + d * math.sin(h)
        towards = math.atan2(ry - py, rx - px)
        cases.append({'d': d, 'a': a, 'facing': 'front', 'person': [px, py, towards]})
        cases.append({'d': d, 'a': a, 'facing': 'side', 'person': [px, py, towards + math.pi / 2]})
for a in ANGLES:
    cases.append({'d': None, 'a': a, 'facing': None, 'person': None, 'robot_yaw': ROBOT[2] + math.radians(a)})

with tempfile.TemporaryDirectory(prefix='nova_detect_') as temp:
    log = Path(temp) / 'detect.jsonl'
    env = {k: v for k, v in os.environ.items() if not k.startswith('NOVA_TEST')}
    env.update({'NOVA_TEST': '1', 'PYTHONUTF8': '1', 'NOVA_TEST_SCENARIO': 'room', 'NOVA_TEST_TIME': '100000',
                'NOVA_TEST_DETECT': json.dumps({'robot': ROBOT, 'cases': cases}), 'NOVA_TEST_DETECT_LOG': str(log),
                'NOVA_TEST_DETECT_DIR': str(out)})
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    run = subprocess.run([exe, '--batch', '--mode=fast', '--stdout', '--stderr', '--port=%d' % port, world],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
    results = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()] if log.is_file() else []

if len(results) != len(cases):
    print(run.stdout.decode('utf-8', errors='replace')[-3000:])
    raise SystemExit('only %d of %d frames' % (len(results), len(cases)))
(out / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')

print('%-6s %-6s %-6s %-6s %-8s %s' % ('dist', 'angle', 'face', 'found', 'bearing', 'error'))
hits = {}
for r in results:
    if r['person'] is None: continue
    found = r['found']; key = (r['d'], r['facing'])
    hits.setdefault(key, []).append(found)
    print('%-6.1f %-6.0f %-6s %-6s %-8s %s' % (r['d'], r['a'], r['facing'], 'yes' if found else 'no',
          '%.1f°' % r['bearing_deg'] if found else '', '%.1f°' % r['bearing_err_deg'] if found else ''))
false = sum(len(r['boxes']) for r in results if r['person'] is None)
total = [f for v in hits.values() for f in v]
print('\nfound %d of %d frames with the person; %d false detections on %d frames without; frames in %s' % (
    sum(total), len(total), false, sum(r['person'] is None for r in results), out))
for (d, facing), v in sorted(hits.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    print('  %.1f m %-5s %d/%d' % (d, facing, sum(v), len(v)))
