"""Route trials in Webots: from corners of every room to every destination.

For each trip the controller records whether NOVA arrived, the time, the travelled length, physical
contacts of the robot with the scene (Webots contact points above the floor), the smallest gap between
the robot outline and walls / furniture, stuck events and re-planning. Results: a table on stdout and
NOVA/logs/route_trials.json (or the path given as the first argument).

    $env:WEBOTS_HOME = "<Webots folder>"; python NOVA/tests/run_route_trials.py
    NOVA_TRIALS_ONLY="dock,bedroom"  limits the destinations, NOVA_TRIALS_STARTS="living_start" the starts.

Exit code 1 if a trip did not arrive or touched the scene.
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
STARTS = {   # name: x, y, heading (deg) - corners and awkward headings in every room
    'living_start': (-1.5, -1.3, 0),
    'living_nw_corner': (-4.6, -0.35, 135),
    'bedroom_ne_corner': (0.15, 3.65, 45),
    'bedroom_by_bed': (-2.4, 2.0, -90),
    'bath_corner': (2.75, 0.35, -90),
    'toilet_corner': (4.65, 0.35, 0),
    'kitchen_by_window': (3.6, -3.6, -90),
    'on_dock': (-1.5, -3.6, 90),
}
TARGETS = ['bedroom', 'bath', 'toilet', 'living', 'kitchen', 'fridge', 'tv', 'table', 'dock']

home = os.environ.get('WEBOTS_HOME', '')
exe = os.environ.get('NOVA_WEBOTS_EXE') or str(Path(home) / 'msys64' / 'mingw64' / 'bin' / 'webots.exe')
world = os.environ.get('NOVA_TEST_WORLD') or str(ROOT / 'worlds' / 'NOVA_home.wbt')
if not Path(exe).is_file() or not Path(world).is_file():
    raise SystemExit('Set WEBOTS_HOME (or NOVA_WEBOTS_EXE) and, if necessary, NOVA_TEST_WORLD to existing paths.')
out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'logs' / 'route_trials.json').resolve()
only = [t for t in os.environ.get('NOVA_TRIALS_ONLY', '').split(',') if t]
starts = [s for s in os.environ.get('NOVA_TRIALS_STARTS', '').split(',') if s] or list(STARTS)

trips, names = [], []
for s in starts:
    x, y, deg = STARTS[s]
    for t in (only or TARGETS):
        if t == 'dock' and s == 'on_dock': continue
        trips.append([x, y, math.radians(deg), t]); names.append(s)

with tempfile.TemporaryDirectory(prefix='nova_trips_') as temp:
    log = Path(temp) / 'trips.jsonl'
    env = {k: v for k, v in os.environ.items() if not k.startswith('NOVA_TEST')}
    env.update({'NOVA_TEST': '1', 'PYTHONUTF8': '1', 'NOVA_TEST_HIDE_CAMERA': '1', 'NOVA_TEST_SCENARIO': 'room',
                'NOVA_TEST_TRIPS': json.dumps(trips), 'NOVA_TEST_TRIP_LOG': str(log), 'NOVA_TEST_TIME': '100000'})
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    run = subprocess.run([exe, '--batch', '--mode=fast', '--no-rendering', '--stdout', '--stderr', '--port=%d' % port, world],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=3600)
    results = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()] if log.is_file() else []

if len(results) != len(trips):
    print(run.stdout.decode('utf-8', errors='replace')[-4000:])
    raise SystemExit('only %d of %d trips finished' % (len(results), len(trips)))
for name, r in zip(names, results): r['start_name'] = name
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')

bad = 0
print('%-18s %-8s %-8s %6s %6s %5s %7s %6s %5s' % ('start', 'target', 'result', 'time', 'path', 'hits', 'clear', 'stuck', 'err'))
for r in results:
    ok = r['result'] == 'arrived' and r['contacts'] == 0
    bad += not ok
    print('%-18s %-8s %-8s %6.1f %6.2f %5d %7.3f %6d %5.2f %s' % (r['start_name'], r['target'], r['result'], r['time'], r['length'], r['contacts'],
                                                              r['min_clearance'], r['stuck'], r['goal_error'], '' if ok else '  <-- ' + str(r['min_clearance_at'])))
times = [r['time'] for r in results if r['result'] == 'arrived']
print('\n%d trips: %d arrived, %d with contacts, %d stuck events, mean time %.1f s; results in %s' % (
    len(results), sum(r['result'] == 'arrived' for r in results), sum(r['contacts'] > 0 for r in results),
    sum(r['stuck'] for r in results), sum(times) / max(1, len(times)), out))
# Pose estimates without the simulator (Stage 4): error against the Webots reference at arrival and the worst during the trip.
if results and 'est_final' in results[0]:
    print('drove on: %s pose' % results[0].get('nav_pose', 'reference'))
    for k, label in (('enc', 'encoders'), ('imu', 'encoders+IMU'), ('map', '+map matching')):
        fin = sorted(r['est_final'][k] for r in results); mx = max(r['est_max'][k] for r in results)
        print('  %-15s final error: median %.3f m, 90%% %.3f m, max %.3f m; worst during a trip %.3f m' % (
            label, fin[len(fin) // 2], fin[int(len(fin) * .9)], fin[-1], mx))
    rooms = {}
    for r in results: rooms.setdefault(r['target'], []).append(r['est_final']['map'])
    print('  +map matching, mean final error by target: ' + ', '.join('%s %.3f' % (t, sum(v) / len(v)) for t, v in sorted(rooms.items())))
raise SystemExit(1 if bad else 0)
