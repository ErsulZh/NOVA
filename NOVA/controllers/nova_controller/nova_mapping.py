"""Occupancy-grid mapping study: build a map of an unknown room from range rays, save it, load it, reuse it.

Each ray (sensor origin, direction, measured range) marks the cells it passes through as free and the cell at the
measured range as occupied (log-odds update). Rays of "nothing within range" only clear cells. The pose of every ray
comes from outside (in the simulator: the Webots reference or a pose estimate), so this is mapping with a known pose,
the first half of SLAM, not SLAM. Six narrow-cone sonars give a sparse map; a scanning LiDAR (many rays per step)
is what a usable map needs - see docs/ИССЛЕДОВАНИЕ_КАРТА_SLAM_ROS2.md.
"""
import json
import math

import numpy as np

L_FREE, L_OCC, L_MIN, L_MAX = -.4, .85, -4., 4.


class OccupancyGrid:
    def __init__(self, x0=-5.2, y0=-4.2, width=10.4, height=8.4, cell=.05):
        self.x0, self.y0, self.cell = x0, y0, cell
        self.nx, self.ny = int(round(width / cell)), int(round(height / cell))
        self.logodds = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.rays = 0

    def _index(self, x, y):
        return int((x - self.x0) / self.cell), int((y - self.y0) / self.cell)

    def inside(self, i, j):
        return 0 <= i < self.nx and 0 <= j < self.ny

    def add_ray(self, ox, oy, heading, rng, max_range=2.):
        """One range reading: origin (m), heading (rad), measured range (m)."""
        hit = rng < max_range - .02
        length = min(rng, max_range)
        n = max(1, int(length / (self.cell * .5)))
        c, s = math.cos(heading), math.sin(heading)
        seen = set()
        for k in range(n):                                      # free space up to the hit
            d = length * k / n
            cell = self._index(ox + c * d, oy + s * d)
            if cell not in seen and self.inside(*cell):
                seen.add(cell); self.logodds[cell[1], cell[0]] += L_FREE
        if hit:
            i, j = self._index(ox + c * rng, oy + s * rng)
            if self.inside(i, j): self.logodds[j, i] += L_OCC - (L_FREE if (i, j) in seen else 0.)
        np.clip(self.logodds, L_MIN, L_MAX, out=self.logodds)
        self.rays += 1

    def occupied(self, x, y):
        i, j = self._index(x, y)
        return self.inside(i, j) and self.logodds[j, i] > .5

    def known_fraction(self):
        return float(np.mean(np.abs(self.logodds) > .3))

    def save(self, path):
        """JSON with the grid geometry and log-odds rounded to 0.1 - readable and diff-able, not compact."""
        data = {'x0': self.x0, 'y0': self.y0, 'cell': self.cell, 'nx': self.nx, 'ny': self.ny, 'rays': self.rays,
                'logodds': np.round(self.logodds, 1).tolist()}
        with open(path, 'w', encoding='utf-8') as fh: json.dump(data, fh)

    @classmethod
    def load(cls, path):
        with open(path, encoding='utf-8') as fh: data = json.load(fh)
        g = cls(data['x0'], data['y0'], data['nx'] * data['cell'], data['ny'] * data['cell'], data['cell'])
        g.logodds = np.array(data['logodds'], dtype=np.float32); g.rays = data['rays']
        return g

    def obstacle_rects(self):
        """Occupied cells as small rectangles (xmin, xmax, ymin, ymax) - the form nova_planner.GridPlanner takes as rects."""
        js, is_ = np.nonzero(self.logodds > .5)
        c = self.cell
        return [(self.x0 + i * c, self.x0 + (i + 1) * c, self.y0 + j * c, self.y0 + (j + 1) * c) for j, i in zip(js, is_)]
