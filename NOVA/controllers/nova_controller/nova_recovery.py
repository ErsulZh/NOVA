"""Detect sustained lack of progress and perform bounded recovery manoeuvres."""
import math


class Recovery:
    def __init__(self):
        self.reset()

    def reset(self):
        self.phase = 'idle'; self.deadline = 0.0; self.anchor = None
        self.anchor_time = 0.0; self.goal_distance = None; self.goal_key = None
        self.direction = 1; self.attempts = 0; self.replan = False; self.anchor_yaw = None

    def update(self, now, x, y, vl, vr, front, left, right, rear, goal=None, yaw=None):
        self.replan = False
        if self.phase == 'failed':
            return 0., 0., 'Путь заблокирован: остановка, нужна новая цель'
        if self.phase == 'reverse':
            if now < self.deadline and rear > .20:
                return -1.8, -1.8, 'Отъезжаю от препятствия'
            self.phase = 'turn'; self.deadline = now + 1.1
        if self.phase == 'turn':
            if now < self.deadline:
                return -2.2 * self.direction, 2.2 * self.direction, 'Разворачиваюсь к свободной стороне'
            self.phase = 'idle'; self.anchor = (x, y); self.anchor_time = now
            self.goal_distance = math.hypot(goal[0] - x, goal[1] - y) if goal else None
            if self.attempts >= 1:   # the controller now knows where it got stuck, so plan around it
                self.replan = True
            return 0., 0., 'Проверяю новый путь'
        active = abs(vl) + abs(vr) > 1.0
        key = tuple(round(v, 2) for v in goal) if goal else None
        distance = math.hypot(goal[0] - x, goal[1] - y) if goal else None
        if not active:
            self.anchor = (x, y); self.anchor_time = now; self.goal_distance = distance; self.goal_key = key; self.anchor_yaw = yaw
            return None
        if self.anchor is None or key != self.goal_key:
            self.anchor = (x, y); self.anchor_time = now; self.goal_distance = distance; self.goal_key = key; self.anchor_yaw = yaw
            return None
        # Turning to face the goal is progress too (a jammed spin or back-and-forth wiggling is not).
        if goal and yaw is not None and self.anchor_yaw is not None:
            bearing = math.atan2(goal[1] - y, goal[0] - x)
            before = abs(math.remainder(bearing - self.anchor_yaw, 2 * math.pi)); now_err = abs(math.remainder(bearing - yaw, 2 * math.pi))
            if before - now_err > .5:
                self.anchor = (x, y); self.anchor_time = now; self.goal_distance = distance; self.anchor_yaw = yaw
                return None
        moved = math.hypot(x - self.anchor[0], y - self.anchor[1])
        closer = self.goal_distance is not None and distance is not None and self.goal_distance - distance > .10
        if moved > .15 and (goal is None or closer):
            self.anchor = (x, y); self.anchor_time = now; self.goal_distance = distance; self.attempts = 0
            return None
        if now - self.anchor_time < 5.0:
            return None
        self.attempts += 1
        if self.attempts > 4:
            self.phase = 'failed'
            return 0., 0., 'Путь заблокирован: остановка, нужна новая цель'
        self.direction = (1 if left >= right else -1) * (-1 if self.attempts % 2 == 0 else 1)
        self.phase = 'reverse' if rear > .25 else 'turn'
        self.deadline = now + (.8 if self.phase == 'reverse' else 1.1)
        if self.phase == 'reverse':
            return -1.8, -1.8, 'Застрял: отъезжаю назад'
        return -2.2 * self.direction, 2.2 * self.direction, 'Застрял: разворачиваюсь'
