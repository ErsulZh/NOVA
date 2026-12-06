import math
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'controllers' / 'nova_controller'))
import nova_layout as L
from nova_planner import GridPlanner


class FootprintTests(unittest.TestCase):
    def test_footprint_matches_the_robot_bounding_objects_in_the_world(self):
        world = (Path(__file__).resolve().parents[1] / 'modeling' / 'build_house_world.py').read_text(encoding='utf-8')
        box = re.search(r'Pose \{ translation (-?[\d.]+) 0 [\d.]+ children \[ Box \{ size ([\d.]+) ([\d.]+) [\d.]+ \} \] \}\n    Pose \{ translation -0.145', world)
        cx, sx, sy = map(float, box.groups())
        self.assertAlmostEqual(L.FOOTPRINT[0], cx - sx / 2, places=3)
        self.assertAlmostEqual(L.FOOTPRINT[1], cx + sx / 2, places=3)
        self.assertGreaterEqual(L.FOOTPRINT[3], .115 + .015 - 1e-9)   # wheel axle offset + half tyre width
        self.assertGreater(L.FOOTPRINT_RADIUS, .21)

    def test_clearance_is_negative_inside_a_wall(self):
        self.assertLess(L.footprint_clearance(0.0, 3.95, 0.0), 0)
        self.assertGreater(L.footprint_clearance(-1.5, -1.3, 0.0), .5)

    def test_turning_close_to_a_wall_is_flagged(self):
        # bath corner start of the route trials: 0.19 m from the divider, rear corner sweeps 0.214 m
        self.assertLess(L.spin_clearance(2.75, 0.35), 0)
        self.assertGreater(L.spin_clearance(-1.5, -1.3), .5)
        d, ax, ay = L.nearest_obstacle(2.75, 0.35)
        self.assertLess(ax, -.9)            # away from the x = 3 divider means towards -X

    def test_unwedge_manoeuvre_is_contact_free_and_ends_where_turning_is_safe(self):
        x, y, yaw = 2.75, 0.35, -math.pi / 2
        heading, d = L.unwedge_plan(x, y, yaw)
        step = math.copysign(math.radians(2), math.remainder(heading - yaw, 2 * math.pi))
        angle = yaw
        while abs(math.remainder(heading - angle, 2 * math.pi)) > abs(step):
            angle += step; self.assertGreater(L.footprint_clearance(x, y, angle), 0)
        end = (x + d * math.cos(heading), y + d * math.sin(heading))
        self.assertGreater(L.footprint_clearance(*end, heading), 0)
        self.assertGreaterEqual(L.spin_clearance(*end), .02)
        self.assertIsNone(L.unwedge_plan(-1.5, -1.3, 0.0))

    def test_destinations_and_route_points_allow_turning_in_place(self):
        points = [v[1][-1] for v in L.TARGETS.values()] + [L.DOCK_APPROACH]
        for start in [(-1.5, -1.3), (0.0, 1.25), (3.6, -1.6)]:
            for target in L.TARGETS:
                points += L.route_to(*start, target)
        for p in points:
            self.assertGreaterEqual(L.spin_clearance(*p), 0, p)

    def test_planner_with_real_radius_still_passes_every_doorway(self):
        planner = GridPlanner(radius=round(L.FOOTPRINT_RADIUS + .02, 3))
        for target in ('bedroom', 'bath', 'toilet', 'fridge', 'tv'):
            goal = L.TARGETS[target][1][-1]
            route = planner.plan(L.START, goal)
            self.assertTrue(route, target)
            self.assertLess(math.dist(route[-1], goal), .15)


if __name__ == '__main__': unittest.main()
