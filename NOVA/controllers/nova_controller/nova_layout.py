"""Shared layout of the NOVA house in Webots coordinates (ENU, metres, Z up).

The house mirrors the browser (Three.js) version: a point (x, z) there is (x, -z) here.
Used by the controller (navigation, smart home) and by modeling/build_house_world.py.
"""
import math

# Robot start pose (living room, facing +X towards the kitchen archway).
START = (-1.5, -1.3)
START_YAW = 0.0

# NOVA charging station against the south wall of the living room.
DOCK = (-1.5, -3.6)            # where the robot centre stops while charging
DOCK_APPROACH = (-1.5, -2.95)  # straight run-in point in front of the station
DOCK_YAW = math.pi / 2         # robot faces into the room while charging
DOCK_STATION = (-1.5, -3.72)   # visual pad of the station

# Robot vacuum and its own station (kitchen / hallway).
VAC_DOCK = (1.05, -3.72)
VAC_WAYPOINTS = [(1.05, -2.4), (1.15, -1.05), (0.0, -1.05), (-1.5, -1.2), (-1.5, -2.1),
                 (0.0, -1.05), (1.15, -1.05), (1.15, -2.4)]

# Automatic tour through every room (same order as the HTML version).
TOUR = [(-1.5, -1.2), (0.0, -1.05), (0.0, 1.25), (-1.5, 1.4), (0.0, 1.25), (0.0, -1.05),
        (1.75, -1.05), (1.75, 1.25), (1.75, 1.4), (1.75, 1.25), (1.75, -1.05),
        (3.95, -1.05), (3.95, 1.25), (3.95, 1.4), (3.95, 1.25), (3.95, -1.05),
        (1.2, -1.05), (1.2, -2.2)]

# Walls: centre x, centre y, size x, size y, height.
WALLS = [
    (0.0, 4.0, 10.0, 0.14, 1.35), (0.0, -4.0, 10.0, 0.14, 1.35),
    (-5.0, 0.0, 0.14, 8.0, 1.35), (5.0, 0.0, 0.14, 8.0, 1.35),
    # y = 0 partition with doorways to the bedroom, bathroom and toilet
    (-2.75, 0.0, 4.5, 0.12, 1.30), (0.9, 0.0, 0.8, 0.12, 1.30),
    (2.85, 0.0, 1.3, 0.12, 1.30), (4.7, 0.0, 0.6, 0.12, 1.30),
    # bedroom | bathroom | toilet dividers
    (0.5, 2.0, 0.12, 4.0, 1.30), (3.0, 2.0, 0.12, 4.0, 1.30),
    # living room | kitchen divider with a 2 m archway
    (0.5, -0.25, 0.12, 0.5, 1.30), (0.5, -3.25, 0.12, 1.5, 1.30),
]

# Smart doors in the y = 0 partition: hinge x, leaf width, room key. They swing into +Y.
DOORS = [(-0.48, 0.92, 'bedroom'), (1.32, 0.88, 'bath'), (3.52, 0.88, 'toilet')]

# Windows with curtains: x, y, width, rotation about Z, room key.
WINDOWS = [(-4.92, -1.8, 1.2, math.pi / 2, 'living'),
           (-3.6, 3.92, 1.3, 0.0, 'bedroom'),
           (2.6, -3.92, 1.3, math.pi, 'kitchen')]

# Furniture footprints (centre x, centre y, size x, size y) for the vacuum's simple planner.
FURNITURE = [
    (-3.6, 2.6, 1.8, 1.4), (-2.4, 3.5, 0.52, 0.48), (-4.6, 1.0, 0.55, 1.3),       # bedroom
    (1.75, 3.35, 1.6, 0.75), (2.65, 1.7, 0.52, 0.95),                            # bathroom
    (4.0, 3.45, 0.46, 0.65), (4.65, 1.6, 0.42, 0.60),                            # toilet
    (-3.4, -2.6, 2.0, 0.85), (-3.4, -1.25, 1.15, 0.65), (-0.2, -3.65, 1.5, 0.42),  # living
    (-4.45, -3.45, 0.44, 0.44), (-1.5, -3.92, 0.38, 0.08),
    (4.55, -1.9, 0.72, 2.3), (4.55, -3.56, 0.72, 0.74), (2.35, -2.1, 1.3, 0.85),  # kitchen
    (2.0, -1.45, 0.34, 0.34), (2.7, -1.45, 0.34, 0.34), (2.0, -2.75, 0.34, 0.34), (2.7, -2.75, 0.34, 0.34),
]


def rect(cx, cy, sx, sy):
    return (cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2)


COLLIDERS = [rect(cx, cy, sx, sy) for cx, cy, sx, sy, _ in WALLS] + [rect(*f) for f in FURNITURE]
# Door leaves when open (auto doors open as NOVA approaches): 4 cm thick panels along +Y from the hinge.
# Not in COLLIDERS (a closed door stands in the doorway), but NOVA's grid planner keeps clear of them.
DOOR_LEAVES = [(hx - .02, hx + .02, 0.0, w) for hx, w, _ in DOORS]


def ray_hit(x, y, heading, maxd=2.0, rects=None):
    """Distance along a ray to the first wall / furniture rectangle of the known map (maxd if nothing)."""
    dx, dy = math.cos(heading), math.sin(heading); best = maxd
    for x0, x1, y0, y1 in (COLLIDERS if rects is None else rects):
        lo, hi = 0.0, best
        for p, d, a, b in ((x, dx, x0, x1), (y, dy, y0, y1)):
            if abs(d) < 1e-12:
                if p < a or p > b: lo, hi = 1.0, 0.0
            else:
                t0, t1 = (a - p) / d, (b - p) / d
                lo, hi = max(lo, min(t0, t1)), min(hi, max(t0, t1))
        if lo <= hi and lo < best: best = lo
    return best


# Robot footprint in its own frame (x forward, metres), from the bounding objects in build_house_world.py:
# body box x -0.17..0.06, wheels out to y = +/-0.13. The rotation centre (wheel axle) is at x = 0, so the
# rear corners sweep a circle of FOOTPRINT_RADIUS when NOVA turns in place.
FOOTPRINT = (-0.17, 0.06, -0.13, 0.13)
FOOTPRINT_RADIUS = math.hypot(FOOTPRINT[0], FOOTPRINT[2])   # 0.214 m


def footprint_points(x, y, yaw, n=6):
    """Points along the outline of the robot footprint in world coordinates."""
    x0, x1, y0, y1 = FOOTPRINT; c, s = math.cos(yaw), math.sin(yaw); pts = []
    for i in range(n):
        t = i / n
        for px, py in ((x0 + (x1 - x0) * t, y0), (x1, y0 + (y1 - y0) * t), (x1 - (x1 - x0) * t, y1), (x0, y1 - (y1 - y0) * t)):
            pts.append((x + c * px - s * py, y + s * px + c * py))
    return pts


def footprint_clearance(x, y, yaw, colliders=None):
    """Smallest gap between the robot outline and walls / furniture (negative = overlap)."""
    best = 9.0
    for px, py in footprint_points(x, y, yaw):
        for x0, x1, y0, y1 in (colliders or COLLIDERS):
            dx = max(x0 - px, 0.0, px - x1); dy = max(y0 - py, 0.0, py - y1)
            d = math.hypot(dx, dy)
            if d == 0.0:
                d = -min(px - x0, x1 - px, py - y0, y1 - py)
            best = min(best, d)
    return best


def nearest_obstacle(x, y, colliders=None):
    """Distance from a point to the nearest wall / furniture and the unit vector pointing away from it."""
    best = (9.0, 0.0, 0.0)
    for x0, x1, y0, y1 in (colliders or COLLIDERS):
        px, py = max(x0, min(x, x1)), max(y0, min(y, y1))
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            best = (d, (x - px) / d, (y - py) / d) if d > 1e-9 else (0.0, 0.0, 0.0)
    return best


def spin_clearance(x, y):
    """Free space left when NOVA turns in place here (negative = a rear corner would hit something)."""
    return nearest_obstacle(x, y)[0] - FOOTPRINT_RADIUS


def _straight_free(x, y, heading, distance, margin):
    steps = max(1, int(abs(distance) / .04))
    return all(footprint_clearance(x + distance * i / steps * math.cos(heading), y + distance * i / steps * math.sin(heading), heading) > margin
               for i in range(1, steps + 1))


def unwedge_plan(x, y, yaw, margin=.02):
    """When turning in place here would hit something: the cheapest contact-free 'turn a little, then drive
    straight' manoeuvre to a spot where turning in place is safe. Returns (heading, distance) or None."""
    if spin_clearance(x, y) >= margin:
        return None
    best = None
    for direction in (1, -1):
        for k in range(0, 19):                            # turn 0..180 degrees in 10 degree steps
            heading = yaw + direction * math.radians(10 * k)
            if k and min(footprint_clearance(x, y, heading - direction * math.radians(5)), footprint_clearance(x, y, heading)) <= .01:
                break                                     # cannot turn further this way without touching
            for sign in (1, -1):
                for i in range(1, 9):                     # 5 .. 40 cm
                    d = sign * .05 * i
                    if not _straight_free(x, y, heading, d, .01):
                        break
                    if spin_clearance(x + d * math.cos(heading), y + d * math.sin(heading)) >= margin:
                        cost = .25 * math.radians(10 * k) + abs(d) + (.1 if d < 0 else 0.)   # prefer forward
                        if best is None or cost < best[0]:
                            best = (cost, heading, d)
                        break
    return (best[1], best[2]) if best else None


def room_of(x, y):
    """Name of the room that contains a point (for messages and the dock planner)."""
    if y > 0:
        return 'bedroom' if x < 0.5 else 'bath' if x < 3.0 else 'toilet'
    return 'living' if x < 0.5 else 'kitchen'


ROOM_NAMES = {'bedroom': 'спальня', 'bath': 'ванная', 'toilet': 'туалет', 'living': 'гостиная', 'kitchen': 'кухня'}

# ---------------------------------------------------------------- voice navigation
# Free "corridor" line through the living room and kitchen, and the doorway x of each north room.
CORRIDOR_Y = -0.95   # 0.3 m from the partition wall, 0.18 m clear of the dining chairs
DOOR_X = {'bedroom': 0.0, 'bath': 1.75, 'toilet': 3.95}
STOVE = (4.52, -2.45)
# Destinations: corridor entry x, points after the corridor, final heading (None = any).
TARGETS = {
    'bedroom': (0.0, [(0.0, 1.25), (-1.5, 1.4)], None),
    'bath': (1.75, [(1.75, 1.25), (1.75, 1.5)], None),
    'toilet': (3.95, [(3.95, 1.25), (3.95, 1.4)], None),
    'living': (-1.5, [(-1.5, -1.3)], 0.0),
    'kitchen': (3.6, [(3.6, -1.6)], -math.pi / 2),
    'fridge': (3.45, [(3.45, -3.4)], 0.0),          # facing the fridge door, whole door in the camera view
    'tv': (-0.2, [(-0.2, -2.9)], -math.pi / 2),       # facing the TV
    'stove': (3.4, [(3.4, -2.3)], -0.12),             # facing the stove (gas emergency)
    'table': (2.35, [(2.35, -1.05)], -math.pi / 2),   # facing the dining table
}
TARGET_NAMES = {'bedroom': 'спальня', 'bath': 'ванная', 'toilet': 'туалет', 'living': 'гостиная', 'kitchen': 'кухня',
                'fridge': 'холодильник', 'tv': 'телевизор', 'stove': 'плита', 'table': 'обеденный стол'}


def route_to(x, y, target):
    """Waypoints from (x, y) to a named target through doorways and the corridor line."""
    entry, points, _ = TARGETS[target]
    route = []
    room = room_of(x, y)
    if room in DOOR_X:                                    # leave a north room through its door
        dx = DOOR_X[room]
        if TARGETS[target][1][0] == (dx, 1.25) and room == room_of(*points[-1]):
            return list(points[1:]) or list(points)       # already in the target room
        route += [(dx, 1.25), (dx, CORRIDOR_Y)]
    elif abs(y - CORRIDOR_Y) > 0.08:
        route.append((max(-2.2, min(3.95, x)), CORRIDOR_Y))  # join the corridor line first
    route.append((entry, CORRIDOR_Y))
    route += points
    # drop points the robot is already standing on
    while len(route) > 1 and math.hypot(route[0][0] - x, route[0][1] - y) < 0.25:
        route.pop(0)
    return route


# Camera presets: eye position and look-at target.
VIEW_HOUSE = ((0.0, -9.6, 12.0), (0.0, -0.4, 0.0))


def look_at(eye, target):
    """Webots Viewpoint rotation (axis-angle) for a camera at eye looking at target.

    A Webots viewpoint looks along its local +X with +Z up (FLU convention).
    """
    f = [t - e for t, e in zip(target, eye)]
    n = math.sqrt(sum(v * v for v in f)) or 1.0
    f = [v / n for v in f]
    left = [-f[1], f[0], 0.0]                       # (0, 0, 1) x f
    n = math.hypot(left[0], left[1])
    left = [1.0, 0.0, 0.0] if n < 1e-9 else [v / n for v in left]
    up = [f[1] * left[2] - f[2] * left[1], f[2] * left[0] - f[0] * left[2], f[0] * left[1] - f[1] * left[0]]
    r = [[f[0], left[0], up[0]], [f[1], left[1], up[1]], [f[2], left[2], up[2]]]
    angle = math.acos(max(-1.0, min(1.0, (r[0][0] + r[1][1] + r[2][2] - 1) / 2)))
    if angle < 1e-6:
        return [0.0, 0.0, 1.0, 0.0]
    axis = [r[2][1] - r[1][2], r[0][2] - r[2][0], r[1][0] - r[0][1]]
    n = math.sqrt(sum(v * v for v in axis))
    if n < 1e-6:  # angle close to pi
        axis = [math.sqrt(max(0.0, (r[i][i] + 1) / 2)) for i in range(3)]
        if r[0][1] < 0: axis[1] = -axis[1]
        if r[0][2] < 0: axis[2] = -axis[2]
        n = math.sqrt(sum(v * v for v in axis)) or 1.0
    return [axis[0] / n, axis[1] / n, axis[2] / n, angle]
