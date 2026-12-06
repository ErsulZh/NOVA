"""Journal classification, pose estimates without ground truth, door leaves in the planner, panel map view."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'controllers' / 'nova_controller'))
import nova_layout as L                     # noqa: E402
from nova_journal import classify           # noqa: E402
from nova_odometry import PoseEstimate      # noqa: E402
from nova_planner import GridPlanner        # noqa: E402


class JournalTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(classify('Еду: кухня'), 'task')
        self.assertEqual(classify('Приехала: точка 1.0, 2.0 м'), 'task')
        self.assertEqual(classify('Задача отменена: поездка: кухня'), 'task')
        self.assertEqual(classify('Показания датчика «задний» не обновляются: робот проехал 0.16 м, значение то же'), 'error')
        self.assertEqual(classify('Сначала снимите аварийную остановку'), 'error')
        self.assertEqual(classify('Новый путь вокруг препятствия построен'), 'decision')
        self.assertEqual(classify('Запомнила препятствие: 0.10, 0.20 м'), 'decision')
        self.assertEqual(classify('Фонари включены'), 'info')


class EstimateTest(unittest.TestCase):
    R, TRACK = .05, .23

    def test_straight_line(self):
        e = PoseEstimate(self.R, self.TRACK); e.reset(1., 2., 0.)
        e.update((0., 0.)); e.update((10., 10.))           # 10 rad * 5 cm = 0.5 m
        self.assertAlmostEqual(e.x, 1.5); self.assertAlmostEqual(e.y, 2.)
        self.assertAlmostEqual(e.distance, .5)

    def test_turn_in_place_encoders(self):
        e = PoseEstimate(self.R, self.TRACK); e.reset(0., 0., 0.)
        quarter = math.pi / 2 * self.TRACK / 2 / self.R        # wheel angle for a 90 degree spin
        e.update((0., 0.)); e.update((-quarter, quarter))
        self.assertAlmostEqual(e.yaw, math.pi / 2, places=6); self.assertAlmostEqual(math.hypot(e.x, e.y), 0., places=9)

    def test_imu_heading_ignores_wheel_slip(self):
        # The wheels report a spin that did not happen (slip); the IMU says the heading did not change.
        enc = PoseEstimate(self.R, self.TRACK); imu = PoseEstimate(self.R, self.TRACK, 'imu')
        for e in (enc, imu): e.reset(0., 0., 0.); e.update((0., 0.), .3)
        enc.update((-1., 1.), .3); imu.update((-1., 1.), .3)
        enc.update((9., 11.), .3); imu.update((9., 11.), .3)
        self.assertGreater(enc.error(.5, 0., 0.)[1], .3)     # encoders think it turned
        self.assertLess(imu.error(.5, 0., 0.)[1], 1e-9)      # IMU heading stays right
        self.assertAlmostEqual(imu.x, .5); self.assertAlmostEqual(imu.y, 0.)


class DoorLeafTest(unittest.TestCase):
    def test_leaves_block_planner_but_doorway_stays_open(self):
        p = GridPlanner(radius=round(L.FOOTPRINT_RADIUS + .02, 3), rects=L.DOOR_LEAVES)
        for hx, w, _ in L.DOORS:
            self.assertFalse(p.free((hx + .05, w / 2)))                   # right next to the open leaf
            self.assertTrue(p.free((hx + w / 2 + .02, 0.)))               # middle of the doorway
        route = p.plan((-1.5, -1.3), (-2.6, 1.9))
        self.assertTrue(route)
        for a, b in zip([(-1.5, -1.3)] + route, route):
            for i in range(21):                                           # the robot disc never touches a leaf
                x = a[0] + (b[0] - a[0]) * i / 20; y = a[1] + (b[1] - a[1]) * i / 20
                for x0, x1, y0, y1 in L.DOOR_LEAVES:
                    gap = math.hypot(max(x0 - x, 0., x - x1), max(y0 - y, 0., y - y1))
                    self.assertGreater(gap, L.FOOTPRINT_RADIUS - .07)     # grid step tolerance


class PanelMapTest(unittest.TestCase):
    def test_view_transform_round_trip(self):
        from nova_dashboard import Dashboard
        panel = Dashboard.__new__(Dashboard)
        panel.view = (-2.25, 2., 2.)
        X, Y, s = panel._transform(400, 270)
        self.assertAlmostEqual(X(-2.25), 200); self.assertAlmostEqual(Y(2.), 135)
        panel.canvas = type('C', (), {'winfo_width': lambda self: 400, 'winfo_height': lambda self: 270})()
        x, y = panel._to_world(X(-3.1), Y(1.2))
        self.assertAlmostEqual(x, -3.1); self.assertAlmostEqual(y, 1.2)
        self.assertTrue(panel._on('plan'))                                # no layer switches -> everything drawn


if __name__ == '__main__':
    unittest.main()
