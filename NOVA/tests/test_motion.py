import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'controllers' / 'nova_controller'))
from nova_motion import MotionLimiter, valid_distance


class MotionTests(unittest.TestCase):
    def test_accelerates_in_steps(self):
        m = MotionLimiter()
        left, right, reason = m.step(6, 6, .1, 2, 2)
        self.assertAlmostEqual(left, .8)
        self.assertAlmostEqual(right, .8)
        self.assertEqual(reason, '')

    def test_front_obstacle_limits_even_existing_motion(self):
        m = MotionLimiter()
        m.left = m.right = 5
        left, right, reason = m.step(5, 5, .02, .14, 2)
        self.assertEqual((left, right, reason), (0, 0, 'front'))

    def test_rear_obstacle_blocks_reverse(self):
        m = MotionLimiter()
        m.left = m.right = -4
        left, right, reason = m.step(-4, -4, .02, 2, .12)
        self.assertEqual((left, right, reason), (0, 0, 'rear'))

    def test_spin_is_not_mistaken_for_forward_motion(self):
        m = MotionLimiter()
        left, right, _ = m.step(-2, 2, .1, .01, .01)
        self.assertLess(left, 0)
        self.assertGreater(right, 0)

    def test_invalid_readings_and_emergency_stop_immediately(self):
        m = MotionLimiter()
        for invalid in (float('nan'), float('inf'), -.1, 2.1):
            self.assertFalse(valid_distance(invalid))
            m.left = m.right = 3
            self.assertEqual(m.step(3, 3, .02, invalid, 2), (0, 0, 'stop'))
        m.left = m.right = 3
        self.assertEqual(m.step(3, 3, .02, 2, 2, stop=True), (0, 0, 'stop'))

    def test_docking_uses_separate_rear_clearance(self):
        m = MotionLimiter()
        m.left = m.right = -1
        self.assertEqual(m.step(-1, -1, .02, 2, .07)[0], 0)
        m.left = m.right = -1
        self.assertLess(m.step(-1, -1, .02, 2, .07, docking_reverse=True)[0], 0)


if __name__ == '__main__':
    unittest.main()
