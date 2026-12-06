"""Pose correction from the six distance sensors and the known map (no supervisor data inside).

A small search around the dead-reckoning pose: for each candidate pose the expected reading of every sensor is
ray-cast against the walls and furniture of nova_layout (the cone of a sonar sensor is approximated by the
nearest of three rays), and the candidate whose expected readings best match the measured ones wins.
Readings of "nothing within 2 m", of virtual objects (person, vacuum) and readings that disagree with every
candidate (an unknown obstacle) are left out. This is a simple map-matching study, not SLAM.
"""
import math

import nova_layout as L

# Sensor mounting: x, y (robot frame, m), yaw (rad) - as in modeling/build_house_world.py.
MOUNT = {'front': (.069, 0., 0.), 'left': (.064, .06, .45), 'right': (.064, -.06, -.45), 'rear': (-.178, 0., math.pi),
         'low_left': (.069, .035, .14), 'low_right': (.069, -.035, -.14)}
CONE = (-.25, 0., .25)        # three rays across the ~34 degree sonar cone
MAX_RANGE = 2.0


def expected(x, y, yaw, rects):
    out = {}
    c, s = math.cos(yaw), math.sin(yaw)
    for name, (mx, my, myaw) in MOUNT.items():
        ox, oy = x + c * mx - s * my, y + s * mx + c * my
        out[name] = min(L.ray_hit(ox, oy, yaw + myaw + d, MAX_RANGE, rects) for d in CONE)
    return out


def nearby_rects(x, y, radius=MAX_RANGE + .5):
    rects = L.COLLIDERS + L.DOOR_LEAVES
    return [r for r in rects if max(r[0] - x, 0., x - r[1]) ** 2 + max(r[2] - y, 0., y - r[3]) ** 2 < radius * radius]


class MapMatcher:
    def __init__(self, xy_step=.04, xy_span=2, yaw_step=math.radians(2.), yaw_span=2, gain=.5, max_residual=.04):
        self.xy = [i * xy_step for i in range(-xy_span, xy_span + 1)]
        self.yaws = [i * yaw_step for i in range(-yaw_span, yaw_span + 1)]
        self.gain = gain
        self.max_residual = max_residual
        self.last_cost = None; self.used = 0; self.accepted = self.rejected = 0

    def correct(self, pose, readings):
        """pose: (x, y, yaw) estimate; readings: {sensor: metres}. Returns the corrected pose (or the same)."""
        x, y, yaw = pose
        rects = nearby_rects(x, y)
        base = expected(x, y, yaw, rects)
        # Use readings that see the map (< 1.95 m) and agree roughly with it: unknown obstacles are skipped.
        use = [k for k, v in readings.items() if v < 1.95 and base[k] < 1.95 and abs(v - base[k]) < .35]
        self.used = len(use)
        if len(use) < 2:
            return pose
        def cost(px, py, pyaw):
            e = expected(px, py, pyaw, rects)
            return sum((e[k] - readings[k]) ** 2 for k in use)
        best = (cost(x, y, yaw), x, y, yaw)
        for dyaw in self.yaws:
            for dx in self.xy:
                for dy in self.xy:
                    if dx == dy == dyaw == 0: continue
                    c = cost(x + dx, y + dy, yaw + dyaw)
                    if c < best[0]: best = (c, x + dx, y + dy, yaw + dyaw)
        self.last_cost = best[0] / len(use)
        # Accept only a clearly better and good fit: a sonar cone near corners is not exactly three rays, and a
        # correction from an ambiguous fit adds error instead of removing it.
        if best[0] > .5 * cost(x, y, yaw) or self.last_cost > self.max_residual ** 2:
            self.rejected += 1
            return pose
        self.accepted += 1
        k = self.gain
        return x + k * (best[1] - x), y + k * (best[2] - y), yaw + k * math.atan2(math.sin(best[3] - yaw), math.cos(best[3] - yaw))
