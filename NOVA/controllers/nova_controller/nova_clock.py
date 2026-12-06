"""Requested simulation-time multiplier on top of Webots FAST mode."""
import time


class SimulationClock:
    def __init__(self):
        self.rate = 1.0
        self.limited = False
        self.sim_anchor = 0.0
        self.wall_anchor = time.monotonic()
        self.measure_sim = 0.0
        self.measure_wall = self.wall_anchor
        self.actual = 1.0

    def set(self, rate, now):
        self.rate = rate
        self.limited = rate is not None and rate > 1
        self.sim_anchor = self.measure_sim = now
        self.wall_anchor = self.measure_wall = time.monotonic()

    def tick(self, now):
        wall = time.monotonic()
        if self.limited:
            wait = (now - self.sim_anchor) / self.rate - (wall - self.wall_anchor)
            if wait > 0:
                time.sleep(min(wait, .05))
                wall = time.monotonic()
            elif wait < -.5:
                # Do not accumulate a long catch-up delay when the machine is slow.
                self.sim_anchor, self.wall_anchor = now, wall
        if wall - self.measure_wall >= 1:
            self.actual = (now - self.measure_sim) / (wall - self.measure_wall)
            self.measure_sim, self.measure_wall = now, wall
