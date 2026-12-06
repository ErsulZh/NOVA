"""Deterministic differential-drive command limiting for the Webots demo.

Distances are simulated measurements in metres; this is not a certified safety system.
"""
import math


def valid_distance(value):
    return isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 2.01


def clamp(value, low, high):
    return max(low, min(high, value))


class MotionLimiter:
    """Ramp wheel targets, then immediately limit translation near an obstacle."""
    def __init__(self, acceleration=8.0, max_velocity=9.5):
        self.acceleration = acceleration
        self.max_velocity = max_velocity
        self.left = 0.0
        self.right = 0.0

    def reset(self):
        self.left = self.right = 0.0

    def step(self, desired_left, desired_right, dt, front, rear, stop=False, docking_reverse=False):
        if stop or not all(valid_distance(d) for d in (front, rear)):
            self.reset()
            return 0.0, 0.0, 'stop'
        delta = self.acceleration * clamp(dt, 0.0, 0.1)
        left = self.left + clamp(clamp(desired_left, -self.max_velocity, self.max_velocity) - self.left, -delta, delta)
        right = self.right + clamp(clamp(desired_right, -self.max_velocity, self.max_velocity) - self.right, -delta, delta)
        forward = (left + right) / 2.0
        turn = (right - left) / 2.0
        reason = ''
        if forward > 0:
            cap = max(0.0, (front - .14) * 16.0)
            if forward > cap:
                forward = cap
                reason = 'front'
        elif forward < 0:
            # A docking manoeuvre must get closer to its known stationary pad.
            threshold = .025 if docking_reverse else .12
            cap = max(0.0, (rear - threshold) * 12.0)
            if -forward > cap:
                forward = -cap
                reason = 'rear'
        self.left = clamp(forward - turn, -self.max_velocity, self.max_velocity)
        self.right = clamp(forward + turn, -self.max_velocity, self.max_velocity)
        return self.left, self.right, reason
