"""Mapping study (Stage 4): occupancy grid from simulated rays against the known layout, save / load / reuse."""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'controllers', 'nova_controller'))
import nova_layout as L
from nova_mapping import OccupancyGrid


def rect_distance(x, y, rects):
    return min(math.hypot(max(r[0] - x, 0., x - r[1]), max(r[2] - y, 0., y - r[3])) for r in rects)


def scan(grid, x, y, rays=360, max_range=4.):
    """A virtual 2-D LiDAR at (x, y): rays cast against the walls and furniture of nova_layout."""
    rects = L.COLLIDERS + L.DOOR_LEAVES
    for k in range(rays):
        a = 2 * math.pi * k / rays
        grid.add_ray(x, y, a, L.ray_hit(x, y, a, max_range, rects), max_range)


class MappingTest(unittest.TestCase):
    def setUp(self):
        self.grid = OccupancyGrid()
        self.poses = [L.TARGETS[t][1][-1] for t in ('living', 'kitchen', 'tv', 'table')]
        for x, y in self.poses: scan(self.grid, x, y)

    def test_occupied_cells_lie_on_known_obstacles(self):
        rects = L.COLLIDERS + L.DOOR_LEAVES
        cells = self.grid.obstacle_rects()
        self.assertGreater(len(cells), 100)
        near = sum(rect_distance((c[0] + c[1]) / 2, (c[2] + c[3]) / 2, rects) < .06 for c in cells)
        self.assertGreater(near / len(cells), .95)

    def test_save_load_reuse_in_planner(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'map.json')
            self.grid.save(path)
            again = OccupancyGrid.load(path)
        self.assertEqual(again.rays, self.grid.rays)
        self.assertAlmostEqual(again.known_fraction(), self.grid.known_fraction(), places=2)
        for x, y in self.poses: self.assertFalse(again.occupied(x, y))
        from nova_planner import GridPlanner                  # the loaded map's cells as extra planner obstacles
        route = GridPlanner(rects=again.obstacle_rects()).plan(self.poses[0], self.poses[1])
        self.assertTrue(route)

    def test_sparse_sonar_sees_far_less_than_lidar(self):
        sonar = OccupancyGrid()
        x, y = self.poses[0]
        for a in (0., .45, -.45, math.pi): sonar.add_ray(x, y, a, L.ray_hit(x, y, a, 2.), 2.)
        self.assertLess(sonar.known_fraction() * 20, self.grid.known_fraction())


if __name__ == '__main__':
    unittest.main()
