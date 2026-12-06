"""Smart-home devices of the NOVA house, driven through the Webots Supervisor API.

Ported from the HTML version: smart doors that open when NOVA comes close, curtains, windows,
an air conditioner, a robot vacuum with its own station, and camera presets.
Every device is optional: if the world has no matching DEF node, the device is skipped.
"""
import math

import nova_layout as L

GREEN, RED = (0.36, 0.65, 0.47), (0.86, 0.50, 0.44)
GREEN_GLOW, RED_GLOW = (0.29, 0.62, 0.41), (0.71, 0.35, 0.29)


def _wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def _ray_rect(px, py, dx, dy, rect, maxd):
    """Distance along a 2D ray to an axis-aligned rectangle (maxd when it is missed)."""
    x0, x1, y0, y1 = rect; tmin, tmax = 0.0, maxd
    for p, d, lo, hi in ((px, dx, x0, x1), (py, dy, y0, y1)):
        if abs(d) < 1e-9:
            if p < lo or p > hi: return maxd
        else:
            a, b = (lo - p) / d, (hi - p) / d
            if a > b: a, b = b, a
            tmin, tmax = max(tmin, a), min(tmax, b)
            if tmin > tmax: return maxd
    return tmin


def _shape_appearance(node, index):
    """Appearance of the Shape inside children[index] (a Pose) of node."""
    try:
        holder = node.getField('children').getMFNode(index)
        shape = holder.getField('children').getMFNode(0)
        return shape.getField('appearance').getSFNode()
    except Exception:
        return None


def _set_color(appearance, base, emissive):
    if appearance:
        appearance.getField('baseColor').setSFColor(list(base))
        appearance.getField('emissiveColor').setSFColor(list(emissive))


class SmartHome:
    def __init__(self, sv):
        self.sv = sv
        self.view = sv.getFromDef('VIEW')
        self.face_view = None
        self.human_view = False
        self.initial_fov = self.view.getField('fieldOfView').getSFFloat() if self.view else .785
        self.ac = True
        self.doors_all_open = False
        self.curtains = True
        self.windows = False
        self.vacuum = False
        self.doors = []
        for i, (hx, w, key) in enumerate(L.DOORS):
            node = sv.getFromDef('DOOR%d' % i)
            if node:
                self.doors.append({'rot': node.getField('rotation'), 'led': _shape_appearance(node, 2), 'key': key,
                                   'center': (hx + w / 2, 0.0), 'angle': 0.0, 'manual': False, 'open': None})
        self.wins = []
        for i, (_, _, w, _, key) in enumerate(L.WINDOWS):
            node = sv.getFromDef('WIN%d' % i)
            if node:
                kids = node.getField('children')
                self.wins.append({'sash': kids.getMFNode(2).getField('rotation'), 'cl': kids.getMFNode(4).getField('translation'),
                                  'cr': kids.getMFNode(5).getField('translation'), 'w': w, 'key': key,
                                  'sash_angle': 0.0, 'cl_x': -w * 0.56, 'cr_x': w * 0.56, 'curtain_open': True, 'open': False})
        led = sv.getFromDef('AC_LED')
        self.ac_led = _shape_appearance(led, 0) if led else None
        vac = sv.getFromDef('VACUUM')
        self.vac = None
        if vac:
            self.vac = {'t': vac.getField('translation'), 'r': vac.getField('rotation'), 'led': _shape_appearance(vac, 2),
                        'x': L.VAC_DOCK[0], 'y': L.VAC_DOCK[1], 'heading': math.pi / 2, 'idx': 0}
        stove = sv.getFromDef('STOVE_FLAME')
        self.burners = [_shape_appearance(stove, i) for i in (0, 1)] if stove else []
        self.stove = False
        cloud = sv.getFromDef('GAS_CLOUD')
        radius = None
        if cloud:   # Webots forbids scaling a Sphere: grow the sphere radius instead
            shape = cloud.getField('children').getMFNode(0)
            geometry = shape.getField('geometry').getSFNode() if shape else None
            radius = geometry.getField('radius') if geometry else None
        self.cloud = (cloud.getField('translation'), radius) if cloud and radius else None
        self._cloud_size = -1.0
        self._set_ac(True, quiet=True)

    def set_stove(self, on):
        self.stove = on
        for a in self.burners:
            _set_color(a, (1.0, 0.45, 0.1) if on else (0.16, 0.16, 0.16), (1.0, 0.35, 0.05) if on else (0, 0, 0))
        return 'Умный дом: плита включена' if on else 'Умный дом: плита выключена'

    def set_gas_cloud(self, size):
        """size 0..1: visible yellow-green cloud over the stove (purely visual)."""
        if not self.cloud or abs(size - self._cloud_size) < 0.01:
            return
        self._cloud_size = size
        translation, radius = self.cloud
        if size <= 0.02:
            translation.setSFVec3f([4.3, -2.45, -5.0])
        else:
            radius.setSFFloat(0.25 + 0.7 * size)
            translation.setSFVec3f([4.3, -2.45, 0.6 + 0.3 * size])

    # ---------------------------------------------------------------- commands
    def _set_ac(self, on, quiet=False):
        self.ac = on
        _set_color(self.ac_led, (0.31, 0.76, 0.97) if on else (0.27, 0.27, 0.27), (0.16, 0.71, 0.96) if on else (0, 0, 0))
        return None if quiet else ('Умный дом: кондиционер включён' if on else 'Умный дом: кондиционер выключен')

    def _set_doors(self, open_all):
        self.doors_all_open = open_all
        for d in self.doors:
            d['manual'] = open_all
        return 'Умный дом: все двери открыты' if open_all else 'Умный дом: двери в авто-режиме'

    def _set_door(self, key, open_):
        for d in self.doors:
            if d['key'] == key:
                d['manual'] = open_
        return 'Умный дом: дверь (%s) %s' % (L.ROOM_NAMES.get(key, key), 'открыта' if open_ else 'в авто-режиме')

    def _set_curtains(self, open_, key=None):
        if key is None:
            self.curtains = open_
        for w in self.wins:
            if key is None or w['key'] == key:
                w['curtain_open'] = open_
        where = '' if key is None else ' (%s)' % L.ROOM_NAMES.get(key, key)
        return 'Умный дом: шторы%s %s' % (where, 'открыты' if open_ else 'закрыты')

    def _set_windows(self, open_, key=None):
        if key is None:
            self.windows = open_
        for w in self.wins:
            if key is None or w['key'] == key:
                w['open'] = open_
        where = '' if key is None else ' (%s)' % L.ROOM_NAMES.get(key, key)
        return 'Умный дом: окна%s %s' % (where, 'открыты' if open_ else 'закрыты')

    def _set_vacuum(self, on):
        self.vacuum = on
        if self.vac:
            _set_color(self.vac['led'], (0.31, 0.76, 0.97), (0.16, 0.71, 0.96) if on else (0.04, 0.16, 0.22))
            if on:
                self.vac['idx'] = 0
        return 'Умный дом: робот-пылесос запущен' if on else 'Умный дом: пылесос возвращается на базу'

    def reset_defaults(self):
        """Initial state of the virtual home: AC on, doors automatic, curtains open, windows closed,
        stove off, vacuum parked on its base. Doors and windows then move to it smoothly."""
        self._set_ac(True, quiet=True); self._set_doors(False); self._set_curtains(True); self._set_windows(False)
        self.set_stove(False); self.set_gas_cloud(0.0); self.vacuum = False
        if self.vac:
            _set_color(self.vac['led'], (0.31, 0.76, 0.97), (0.04, 0.16, 0.22))
            self.vac.update({'x': L.VAC_DOCK[0], 'y': L.VAC_DOCK[1], 'heading': math.pi / 2, 'idx': 0})
            self.vac['t'].setSFVec3f([self.vac['x'], self.vac['y'], 0]); self.vac['r'].setSFRotation([0, 0, 1, self.vac['heading']])
        return 'Умный дом: исходное состояние'

    def toggle(self, name):
        """Dashboard buttons."""
        return {'ac': lambda: self._set_ac(not self.ac), 'doors': lambda: self._set_doors(not self.doors_all_open),
                'curtains': lambda: self._set_curtains(not self.curtains), 'windows': lambda: self._set_windows(not self.windows),
                'vacuum': lambda: self._set_vacuum(not self.vacuum)}.get(name, lambda: None)()

    def apply(self, action):
        """AI actions with the same names as in the HTML version. Returns a log message or None."""
        rooms = {'bedroom': 'bedroom', 'bath': 'bath', 'toilet': 'toilet', 'living': 'living', 'kitchen': 'kitchen'}
        if action in ('ac_on', 'ac_off'):
            return self._set_ac(action == 'ac_on')
        if action in ('doors_open', 'doors_close'):
            return self._set_doors(action == 'doors_open')
        if action in ('curtains_open', 'curtains_close'):
            return self._set_curtains(action == 'curtains_open')
        if action in ('windows_open', 'windows_close'):
            return self._set_windows(action == 'windows_open')
        if action in ('vacuum_on', 'vacuum_off'):
            return self._set_vacuum(action == 'vacuum_on')
        if action in ('stove_on', 'stove_off'):
            return self.set_stove(action == 'stove_on')
        parts = action.split('_')
        if len(parts) == 3 and parts[1] in rooms and parts[2] in ('open', 'close'):
            open_ = parts[2] == 'open'
            if parts[0] == 'door':
                return self._set_door(parts[1], open_)
            if parts[0] == 'curtain':
                return self._set_curtains(open_, parts[1])
            if parts[0] == 'win':
                return self._set_windows(open_, parts[1])
        return None

    def door_states(self):
        """For the map: hinge x, leaf width, current leaf angle (0 closed .. pi/2 open), open flag, room."""
        return [(hx, w, round(d['angle'], 3), bool(d['open']), d['key']) for (hx, w, _), d in zip(L.DOORS, self.doors)]

    def state(self):
        return {'ac': self.ac, 'doors': self.doors_all_open, 'curtains': self.curtains, 'windows': self.windows, 'vacuum': self.vacuum}

    # ---------------------------------------------------------------- camera
    def set_view(self, kind, nova_xy=None, nova_yaw=0.0, resident_xy=None, resident_yaw=0.0):
        if not self.view:
            return
        self.face_view = None
        self.human_view = False
        self.view.getField('fieldOfView').setSFFloat(1.55 if kind == 'human' else self.initial_fov)
        if kind == 'human' and resident_xy:
            self.view.getField('follow').setSFString('')
            self.human_view = True
            self.human_view_step(resident_xy, resident_yaw)
            return
        if kind == 'face' and nova_xy:
            # Camera in front of NOVA looking at its face; moved every step by face_view_step().
            self.view.getField('follow').setSFString('')
            self.face_view = [nova_xy[0], nova_xy[1], nova_yaw, None]
            self.face_view_step(0.0, nova_xy, nova_yaw, snap=True)
            return
        if kind == 'robot' and nova_xy:
            x, y = nova_xy
            eye = (x - 1.0 * math.cos(nova_yaw) - 0.35 * math.sin(nova_yaw), y - 1.0 * math.sin(nova_yaw) + 0.35 * math.cos(nova_yaw), 0.62)
            target = (x, y, 0.16)
            self.view.getField('follow').setSFString('NOVA')
        else:
            eye, target = L.VIEW_HOUSE
            self.view.getField('follow').setSFString('')
        self.view.getField('position').setSFVec3f(list(eye))
        self.view.getField('orientation').setSFRotation(L.look_at(eye, target))

    # ---------------------------------------------------------------- per-step animation
    FACE_DIST = 0.6      # metres in front of NOVA
    FACE_EYE_Z = 0.36    # camera height (NOVA's screen is at ~0.24 m)

    def face_view_step(self, dt, nova_xy, nova_yaw, snap=False):
        """Smoothly keep the viewpoint in front of NOVA, pulled closer when a wall or furniture is in the way."""
        if not self.view or self.face_view is None:
            return
        x, y = nova_xy
        state = self.face_view
        if snap or state[3] is None:
            state[2] = nova_yaw
        else:   # low-pass the heading so the shot does not shake while NOVA corrects its course
            k = 1 - math.exp(-dt * 3.0)
            state[2] += k * math.atan2(math.sin(nova_yaw - state[2]), math.cos(nova_yaw - state[2]))
        c, s = math.cos(state[2]), math.sin(state[2])
        dist = self.FACE_DIST
        for x0, x1, y0, y1 in L.COLLIDERS:     # stay on this side of the first obstacle in front
            hit = _ray_rect(x + c * 0.15, y + s * 0.15, c, s, (x0, x1, y0, y1), self.FACE_DIST)
            dist = min(dist, 0.15 + hit - 0.08)
        dist = max(0.32, dist)
        target = (x + c * dist, y + s * dist)
        if snap or state[3] is None or math.hypot(target[0] - state[3][0], target[1] - state[3][1]) > 1.0:
            state[3] = list(target)      # first frame or NOVA was teleported (scenario reset)
        else:
            k = 1 - math.exp(-dt * 6.0)
            state[3][0] += k * (target[0] - state[3][0]); state[3][1] += k * (target[1] - state[3][1])
        eye = (state[3][0], state[3][1], self.FACE_EYE_Z)
        self.view.getField('position').setSFVec3f(list(eye))
        self.view.getField('orientation').setSFRotation(L.look_at(eye, (x, y, 0.22)))

    def human_view_step(self, resident_xy, resident_yaw=0.0):
        if not self.view or not self.human_view or resident_xy is None:
            return
        x, y = resident_xy
        c, s = math.cos(resident_yaw), math.sin(resident_yaw)
        eye = (max(-4.75, min(4.75, x + 2.1 * c - 1.1 * s)), max(-3.75, min(3.75, y + 2.1 * s + 1.1 * c)), 2.25)
        self.view.getField('position').setSFVec3f(list(eye))
        self.view.getField('orientation').setSFRotation(L.look_at(eye, (x, y, .78)))

    def update(self, dt, nova_xy, resident_xy=None):
        k = min(1.0, dt * 10)
        for d in self.doors:
            open_ = d['manual'] or math.hypot(nova_xy[0] - d['center'][0], nova_xy[1] - d['center'][1]) < 1.15
            if resident_xy is not None:
                open_ = open_ or math.hypot(resident_xy[0] - d['center'][0], resident_xy[1] - d['center'][1]) < 1.15
            if open_ != d['open']:
                d['open'] = open_
                _set_color(d['led'], GREEN if open_ else RED, GREEN_GLOW if open_ else RED_GLOW)
            target = math.pi / 2 if open_ else 0.0
            if abs(target - d['angle']) > 1e-3:
                d['angle'] += (target - d['angle']) * k
                d['rot'].setSFRotation([0, 0, 1, d['angle']])
        k = min(1.0, dt * 5)
        for w in self.wins:
            target = 0.75 if w['open'] else 0.0
            if abs(target - w['sash_angle']) > 1e-3:
                w['sash_angle'] += (target - w['sash_angle']) * k
                w['sash'].setSFRotation([0, 0, 1, w['sash_angle']])
            tl = -(w['w'] * 0.56 if w['curtain_open'] else w['w'] * 0.23)
            tr = (w['w'] * (0.72 if w['open'] else 0.56)) if w['curtain_open'] else w['w'] * 0.23
            if abs(tl - w['cl_x']) > 1e-3 or abs(tr - w['cr_x']) > 1e-3:
                w['cl_x'] += (tl - w['cl_x']) * k
                w['cr_x'] += (tr - w['cr_x']) * k
                w['cl'].setSFVec3f([w['cl_x'], -0.12, 0.86])
                w['cr'].setSFVec3f([w['cr_x'], -0.12, 0.86])
        self._update_vacuum(dt, nova_xy)

    def _vac_blocked(self, x, y, nova_xy):
        if math.hypot(x - nova_xy[0], y - nova_xy[1]) < 0.155 + 0.16:
            return True
        r = 0.16
        for x0, x1, y0, y1 in L.COLLIDERS:
            cx, cy = max(x0, min(x, x1)), max(y0, min(y, y1))
            if (x - cx) ** 2 + (y - cy) ** 2 < r * r:
                return True
        return False

    def _update_vacuum(self, dt, nova_xy):
        v = self.vac
        if not v:
            return
        if self.vacuum:
            target = L.VAC_WAYPOINTS[v['idx']]
        elif v['x'] < 0.75:
            target = (1.05, -1.5)
        else:
            target = L.VAC_DOCK
        dx, dy = target[0] - v['x'], target[1] - v['y']
        dist = math.hypot(dx, dy)
        # Skip a waypoint that is reached, or occupied by NOVA (otherwise the vacuum circles around the robot).
        if self.vacuum and (dist < 0.22 or math.hypot(target[0] - nova_xy[0], target[1] - nova_xy[1]) < 0.5):
            v['idx'] = (v['idx'] + 1) % len(L.VAC_WAYPOINTS)
            return
        if dist <= 0.06:
            if not self.vacuum and target == L.VAC_DOCK and abs(_wrap(v['heading'] - math.pi / 2)) > 0.01:
                v['x'], v['y'], v['heading'] = L.VAC_DOCK[0], L.VAC_DOCK[1], math.pi / 2
                v['t'].setSFVec3f([v['x'], v['y'], 0]); v['r'].setSFRotation([0, 0, 1, v['heading']])
            return
        angle = math.atan2(dy, dx)
        if math.hypot(nova_xy[0] - v['x'], nova_xy[1] - v['y']) < 0.45:   # move away from NOVA
            angle = math.atan2(v['y'] - nova_xy[1], v['x'] - nova_xy[0]) + 0.5
        diff = _wrap(angle - v['heading'])
        v['heading'] = _wrap(v['heading'] + max(-1.0, min(1.0, diff * 1.5)) * 2.6 * dt)
        if abs(diff) < 1.1:
            step = 0.3 * dt
            nx, ny = v['x'] + math.cos(v['heading']) * step, v['y'] + math.sin(v['heading']) * step
            if not self._vac_blocked(nx, ny, nova_xy):
                v['x'], v['y'] = nx, ny
            elif not self._vac_blocked(nx, v['y'], nova_xy):
                v['x'] = nx
            elif not self._vac_blocked(v['x'], ny, nova_xy):
                v['y'] = ny
        v['t'].setSFVec3f([v['x'], v['y'], 0])
        v['r'].setSFRotation([0, 0, 1, v['heading']])

    def vacuum_ahead(self, x, y, yaw):
        """Distance from NOVA's front to the vacuum if it is in front (the vacuum is lower than NOVA's sensors)."""
        v = self.vac
        if not v:
            return 2.0
        d = math.hypot(v['x'] - x, v['y'] - y)
        a = _wrap(math.atan2(v['y'] - y, v['x'] - x) - yaw)
        if abs(a) < 0.45 and d < 2.0:
            return max(0.0, d * math.cos(a) - 0.155 - 0.095)
        return 2.0
