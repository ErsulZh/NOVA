"""Grid planner for the known virtual home; not SLAM or real-world localization."""
import heapq
import math

import nova_layout as L


class GridPlanner:
    def __init__(self, radius=.19, step=.10, rects=()):
        self.radius = radius
        self.step = step
        self.rects = list(L.COLLIDERS) + list(rects)     # e.g. L.DOOR_LEAVES for NOVA
        self.xmin, self.xmax, self.ymin, self.ymax = -4.95, 4.95, -3.95, 3.95

    def world(self, cell):
        return self.xmin + cell[0] * self.step, self.ymin + cell[1] * self.step

    def cell(self, point):
        return (round((point[0] - self.xmin) / self.step), round((point[1] - self.ymin) / self.step))

    def free(self, point, extra=()):
        x, y = point
        if not (self.xmin + self.radius <= x <= self.xmax - self.radius and self.ymin + self.radius <= y <= self.ymax - self.radius):
            return False
        for x0, x1, y0, y1 in self.rects:
            dx = max(x0 - x, 0.0, x - x1); dy = max(y0 - y, 0.0, y - y1)
            if dx * dx + dy * dy < self.radius * self.radius:
                return False
        for ox, oy, radius in extra:
            if math.hypot(x - ox, y - oy) < self.radius + radius:
                return False
        return True

    def nearest(self, point, extra=()):
        center = self.cell(point)
        best = None
        for ring in range(0, 21):
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    c = center[0] + dx, center[1] + dy
                    p = self.world(c)
                    if self.free(p, extra):
                        d = (p[0] - point[0]) ** 2 + (p[1] - point[1]) ** 2
                        if best is None or d < best[0]: best = d, c
            if best is not None:
                return best[1]
        return None

    def line_free(self, a, b, extra=()):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        count = max(1, math.ceil(d / (self.step * .4)))
        return all(self.free((a[0] + (b[0] - a[0]) * i / count, a[1] + (b[1] - a[1]) * i / count), extra)
                   for i in range(count + 1))

    def plan(self, start, goal, extra=()):
        begin, end = self.nearest(start, extra), self.nearest(goal, extra)
        if begin is None or end is None:
            return []
        todo = [(0.0, begin)]; came = {}; costs = {begin: 0.0}; closed = set()
        while todo:
            _, cur = heapq.heappop(todo)
            if cur in closed: continue
            closed.add(cur)
            if cur == end: break
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
                nxt = cur[0] + dx, cur[1] + dy
                if not self.free(self.world(nxt), extra): continue
                if dx and dy and (not self.free(self.world((cur[0] + dx, cur[1])), extra) or not self.free(self.world((cur[0], cur[1] + dy)), extra)):
                    continue
                cost = costs[cur] + (math.sqrt(2) if dx and dy else 1)
                if cost < costs.get(nxt, float('inf')):
                    costs[nxt] = cost; came[nxt] = cur
                    heapq.heappush(todo, (cost + math.hypot(nxt[0] - end[0], nxt[1] - end[1]), nxt))
        if end not in costs:
            return []
        cells = [end]
        while cells[-1] != begin: cells.append(came[cells[-1]])
        points = [self.world(c) for c in reversed(cells)]
        # Preserve line-of-sight clearance while reducing waypoint count.
        result = []
        if math.hypot(points[0][0] - start[0], points[0][1] - start[1]) > .015 and self.line_free(start, points[0], extra):
            result.append(points[0])
        i = 0
        while i < len(points) - 1:
            j = len(points) - 1
            while j > i + 1 and not self.line_free(points[i], points[j], extra): j -= 1
            result.append(points[j]); i = j
        return result or [self.world(end)]
