import math
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'controllers' / 'nova_controller'))
from nova_planner import GridPlanner
from nova_recovery import Recovery
from nova_resident import ACTIVITIES, DAILY, START, Resident
from nova_clock import SimulationClock


class Field:
    def __init__(self): self.value = None
    def setSFVec3f(self, value): self.value = value
    def setSFRotation(self, value): self.value = value


class Node:
    def __init__(self): self.fields = {'translation': Field(), 'rotation': Field()}
    def getField(self, name): return self.fields[name]


class Supervisor:
    def __init__(self): self.nodes = {'RESIDENT': Node()}
    def getFromDef(self, name): return self.nodes.get(name)


class PlannerTests(unittest.TestCase):
    def test_known_room_destinations_have_clear_routes(self):
        planner = GridPlanner(.19)
        start = START
        for key in DAILY:
            end = ACTIVITIES[key][1]
            route = planner.plan(start, end)
            self.assertTrue(route, key)
            for a, b in zip(route, route[1:]):
                self.assertTrue(planner.line_free(a, b), key)
            self.assertLess(math.hypot(route[-1][0] - end[0], route[-1][1] - end[1]), .16)
            start = end

    def test_dynamic_obstacle_is_avoided(self):
        p = GridPlanner(.19)
        start, goal = (-2, -1.9), (-1, -1.9)
        extra = [(-1.5, -1.9, .25)]
        route = p.plan(start, goal, extra)
        self.assertTrue(route)
        self.assertGreater(len(route), 1)
        for a, b in zip(route, route[1:]): self.assertTrue(p.line_free(a, b, extra))

    def test_kinematic_person_sits_then_stands_and_moves(self):
        resident = Resident(Supervisor())
        resident.choose('sofa')
        for i in range(1000): resident.update(.05, i * .05, (4, 3))
        self.assertEqual(resident.phase, 'activity')
        self.assertAlmostEqual(resident.sit, 1)
        self.assertAlmostEqual(resident.y, -2.43, places=2)
        resident.choose('cook')
        for i in range(1600): resident.update(.05, 50 + i * .05, (-4, 3))
        self.assertEqual(resident.phase, 'activity')
        self.assertEqual(resident.activity, 'cook')
        self.assertAlmostEqual(resident.sit, 0)
        self.assertLess(math.hypot(resident.x - 3.65, resident.y + 2.42), .15)

    def test_resident_pauses_when_robot_is_too_close(self):
        resident = Resident(Supervisor()); resident.choose('cook')
        x, y = resident.x, resident.y
        for i in range(40): resident.update(.05, i * .05, (x + .1, y))
        self.assertAlmostEqual(resident.x, x)
        self.assertAlmostEqual(resident.y, y)
        self.assertIn('робота', resident.status)

    def test_resident_routes_around_a_stationary_robot(self):
        resident = Resident(Supervisor()); resident.choose('bed')
        for i in range(3000): resident.update(.05, i * .05, (-1.5, -1.3))
        self.assertEqual(resident.phase, 'activity')
        self.assertEqual(resident.activity, 'bed')

    def test_add_places_resident_in_living_room_without_starting_a_trip(self):
        resident = Resident(Supervisor()); resident.add()
        self.assertEqual(resident.activity, 'living')
        self.assertEqual(resident.phase, 'activity')
        self.assertEqual((resident.x, resident.y), START)


class RecoveryTests(unittest.TestCase):
    def test_stuck_robot_backs_up_then_turns(self):
        recovery = Recovery()
        self.assertIsNone(recovery.update(0, 0, 0, 4, 4, .2, 1, .3, 1, (2, 0)))
        action = recovery.update(5.1, 0, 0, 4, 4, .2, 1, .3, 1, (2, 0))
        self.assertLess(action[0], 0); self.assertLess(action[1], 0)
        action = recovery.update(6.0, 0, 0, 4, 4, .2, 1, .3, 1, (2, 0))
        self.assertLess(action[0], 0); self.assertGreater(action[1], 0)

    def test_rear_obstacle_prevents_reverse(self):
        recovery = Recovery(); recovery.update(0, 0, 0, 3, 3, .2, 1, .3, .1, (1, 0))
        action = recovery.update(5.1, 0, 0, 3, 3, .2, 1, .3, .1, (1, 0))
        self.assertLess(action[0], 0); self.assertGreater(action[1], 0)

    def test_turning_to_face_the_goal_is_not_stuck_but_wiggling_is(self):
        r = Recovery(); goal = (0, 2)                     # goal straight to the left of a robot facing +X
        r.update(0, 0, 0, -2.5, 2.5, 1, 1, 1, 1, goal, 0.0)
        self.assertIsNone(r.update(4.0, 0, 0, -2.5, 2.5, 1, 1, 1, 1, goal, 1.2))   # now nearly facing the goal
        self.assertIsNone(r.update(8.5, 0, 0, 4, 4, 1, 1, 1, 1, goal, 1.5))
        w = Recovery()
        for t in range(0, 12):                            # heading swings +-0.6 rad without facing the goal better
            action = w.update(t * .5, 0, 0, 3, 3, .2, 1, 1, 1, goal, 0.0 if t % 2 else -.6)
        self.assertIsNotNone(action)

    def test_repeated_failure_requests_replanning(self):
        r = Recovery(); goal = (1, 0)
        r.update(0, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(5.1, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(6.0, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(7.2, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(12.3, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(13.2, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        r.update(14.4, 0, 0, 3, 3, .2, 1, .3, 1, goal)
        self.assertTrue(r.replan)


class ClockTests(unittest.TestCase):
    def test_multiplier_throttles_fast_mode(self):
        with patch('nova_clock.time.monotonic', side_effect=[0, 0, .1, .15]), patch('nova_clock.time.sleep') as sleep:
            c = SimulationClock(); c.set(4, 0); c.tick(1)
        sleep.assert_called_once_with(.05)


if __name__ == '__main__': unittest.main()
