"""Scripted resident for the virtual house; gestures are illustrative animations."""
import math
import random

from nova_planner import GridPlanner


# label, free approach point, facing angle, animation, duration in simulation seconds
ACTIVITIES = {
    'cook': ('Готовит у плиты', (3.65, -2.42), 0, 'work', 18),
    'fridge': ('Берёт продукты из холодильника', (3.60, -3.40), 0, 'work', 10),
    'dishes': ('Моет посуду у раковины', (3.62, -1.28), 0, 'work', 16),
    'table': ('Накрывает стол', (2.35, -.95), -math.pi/2, 'work', 12),
    'water': ('Пьёт воду на кухне', (3.50, -1.10), 0, 'drink', 10),
    'sofa': ('Отдыхает на диване', (-3.35, -1.95), math.pi/2, 'sit', 22),
    'read': ('Читает на диване', (-3.35, -1.95), math.pi/2, 'sit_read', 25),
    'tv': ('Смотрит телевизор', (-3.35, -1.95), math.pi/2, 'sit', 24),
    'living': ('Стоит в гостиной', (-1.9, -1.9), 0, 'stand', 12),
    'window': ('Стоит у окна гостиной', (-4.45, -1.80), math.pi, 'stand', 12),
    'bed': ('Заправляет кровать', (-2.20, 2.50), math.pi, 'work', 16),
    'wardrobe': ('Выбирает одежду у шкафа', (-4.10, .90), math.pi, 'work', 13),
    'bedroom': ('Отдыхает в спальне', (-1.60, 1.40), 0, 'stand', 12),
    'bath': ('Умывается в ванной', (2.10, 1.70), 0, 'work', 16),
    'bathtub': ('Проверяет ванну', (1.80, 2.30), math.pi/2, 'work', 12),
    'toilet': ('Находится в туалетной комнате', (3.90, 2.40), math.pi/2, 'stand', 10),
    'walk': ('Прогуливается по дому', (.0, -1.05), 0, 'stand', 5),
    'passage': ('Стоит в проходе, разговаривает по телефону', (.6, -1.3), math.pi / 2, 'phone', 20),
}
# Walking with something in the hands (illustrative animation, the objects themselves are not modelled).
CARRY = {'table': 'Несёт тарелки к столу', 'dishes': 'Несёт посуду к раковине', 'cook': 'Несёт продукты к плите'}
WALK_SPEED = .52          # m/s at speed 1.0
DAILY = ('bed', 'wardrobe', 'bath', 'fridge', 'cook', 'table', 'water', 'sofa', 'read', 'tv', 'window', 'walk', 'toilet', 'dishes', 'bedroom')
START = (-2.0, -1.9)
SOFA_SEAT = (-3.35, -2.43)


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


class Resident:
    def __init__(self, supervisor):
        self.node = supervisor.getFromDef('RESIDENT')
        self.fields = {}
        for key in ('TORSO', 'ARM_L', 'ARM_R', 'LEG_L', 'LEG_R', 'SHIN_L', 'SHIN_R'):
            node = supervisor.getFromDef('RESIDENT_' + key)
            if node: self.fields[key] = node.getField('rotation')
        self.planner = GridPlanner(radius=.19)
        self.enabled = False; self.auto = False; self.index = 0; self.activity = None
        self.x, self.y = START; self.yaw = 0.0; self.route = []; self.phase = 'hidden'
        self.timer = 0.0; self.sit = 0.0; self.cycle = 0.0; self.pending = None
        self.waiting = 0.0; self.avoid_robot = False
        self.status = 'Человек не добавлен'
        self.speed = 1.0                      # walking speed factor (0.4 ... 1.6)
        self.sequence = list(DAILY); self.day_scale = 1.0; self.day_paused = False
        self.surprises = False; self.rng = random.Random(7); self.next_surprise = None; self.stop_until = 0.0
        self.wait_robot = 0.0                 # how long the robot has been blocking the way
        self.note = None                      # one-off event for the journal (read and cleared by the controller)
        self.translation = self.node.getField('translation') if self.node else None
        self.rotation = self.node.getField('rotation') if self.node else None

    def add(self):
        if not self.node: return 'Модель человека отсутствует в мире'
        if not self.enabled:
            self.enabled = True; self.x, self.y = START; self.yaw = 0; self.sit = 0; self.phase = 'activity'
            self.activity = 'living'; self.auto = False; self.route = []; self.timer = 0.0; self.status = ACTIVITIES['living'][0]
            self.translation.setSFVec3f([self.x, self.y, 0]); self.rotation.setSFRotation([0, 0, 1, self.yaw])
            return 'Человек добавлен в гостиную'
        return 'Человек уже находится в доме'

    def remove(self):
        self.enabled = False; self.auto = False; self.phase = 'hidden'; self.route = []; self.activity = None
        self.status = 'Человек не добавлен'
        if self.translation: self.translation.setSFVec3f([self.x, self.y, -5])
        return 'Человек убран из симуляции'

    def daily(self, sequence=None, scale=None):
        """Run a day: the default sequence or an own one (activity keys); scale multiplies the activity durations."""
        if not self.node: return 'Модель человека отсутствует в мире'
        if sequence is not None:
            bad = [k for k in sequence if k not in ACTIVITIES]
            if bad or not sequence: return 'Неизвестные занятия: ' + ', '.join(bad) if bad else 'Пустой распорядок дня'
            self.sequence = list(sequence)
        if scale is not None: self.day_scale = max(.1, min(5., scale))
        if not self.enabled:
            self.enabled = True; self.x, self.y = START; self.sit = 0.0
        self.auto = True; self.index = 0; self.day_paused = False
        return self.choose(self.sequence[0], keep_auto=True)

    def set_speed(self, factor):
        self.speed = max(.4, min(1.6, factor))
        return 'Скорость человека: %.0f %%' % (self.speed * 100)

    def pause_day(self, paused):
        self.day_paused = paused
        return 'Распорядок дня на паузе: человек продолжает текущее занятие' if paused else 'Распорядок дня продолжается'

    def set_surprises(self, on):
        self.surprises = on; self.next_surprise = None
        return 'Неожиданные остановки и смена планов: ' + ('включены' if on else 'выключены')

    def choose(self, key, keep_auto=False):
        if key not in ACTIVITIES: return 'Неизвестное занятие человека'
        if not self.enabled:
            self.enabled = True; self.x, self.y = START; self.sit = 0.0
        if not keep_auto: self.auto = False
        self.activity = key; self.timer = 0.0
        if self.sit > .01:
            self.phase = 'stand_up'; self.pending = key
        else:
            self._plan(key)
        return 'Человек: ' + ACTIVITIES[key][0]

    def _plan(self, key):
        target = ACTIVITIES[key][1]
        self.route = self.planner.plan((self.x, self.y), target)
        self.phase = 'walk' if self.route else 'blocked'
        self.waiting = 0.0; self.avoid_robot = False; self.wait_robot = 0.0
        self.status = 'Идёт: ' + ACTIVITIES[key][0] if self.route else 'Нет свободного пути: ' + ACTIVITIES[key][0]

    def _joint(self, key, angle):
        if key in self.fields: self.fields[key].setSFRotation([0, 1, 0, angle])

    def update(self, dt, now, nova_xy):
        if not self.enabled or not self.node: return
        dt = min(max(dt, 0.0), .1); moving = False
        if self.phase == 'stand_up':
            old = self.sit; self.sit = max(0.0, self.sit - dt / 1.2)
            if old > 0:
                factor = min(1.0, (old - self.sit) / old)
                self.x += (-3.35 - self.x) * factor; self.y += (-1.95 - self.y) * factor
            self.status = 'Встаёт с дивана'
            if self.sit == 0: self._plan(self.pending or self.activity); self.pending = None
        elif self.phase == 'walk' and self.route and now < self.stop_until:
            self.status = 'Остановился посреди пути'
        elif self.phase == 'walk' and self.route:
            if self.surprises and self._surprise(now): return self._pose(now, False)
            tx, ty = self.route[0]; dx, dy = tx - self.x, ty - self.y; dist = math.hypot(dx, dy)
            if dist < .055:
                self.route.pop(0)
                if not self.route: self.phase = 'arrive'; self.timer = 0.0
            else:
                target = math.atan2(dy, dx); diff = wrap(target - self.yaw)
                self.yaw = wrap(self.yaw + max(-2.0 * dt, min(2.0 * dt, diff)))
                separation = math.hypot(self.x - nova_xy[0], self.y - nova_xy[1])
                if self.avoid_robot:
                    self.status = 'Обходит робота'
                    self.wait_robot += dt
                    if self.wait_robot > 10:
                        if self.status != 'Ждёт, пока робот освободит проход': self.note = 'Ждёт, пока робот освободит проход'
                        self.status = 'Ждёт, пока робот освободит проход'
                    if separation >= .70:
                        route = self.planner.plan((self.x, self.y), ACTIVITIES[self.activity][1], [(nova_xy[0], nova_xy[1], .40)])
                        if route: self.route = route; self.avoid_robot = False
                    elif separation > .43:
                        away = math.atan2(self.y - nova_xy[1], self.x - nova_xy[0]); step = .42 * dt
                        for offset in (0, .5, -.5, 1.0, -1.0, 1.4, -1.4):
                            angle = away + offset; nx = self.x + math.cos(angle) * step; ny = self.y + math.sin(angle) * step
                            if self.planner.free((nx, ny)) and math.hypot(nx - nova_xy[0], ny - nova_xy[1]) > separation:
                                self.x, self.y = nx, ny; self.yaw = angle; self.cycle += dt * 7; moving = True; break
                elif abs(diff) < .7:
                    step = min(dist, WALK_SPEED * self.speed * dt)
                    nx = self.x + math.cos(self.yaw) * step; ny = self.y + math.sin(self.yaw) * step
                    if math.hypot(nx - nova_xy[0], ny - nova_xy[1]) < .54:
                        self.avoid_robot = True; self.status = 'Обходит робота'; self.note = 'Уступает дорогу роботу'
                    else:
                        self.x, self.y = nx, ny; self.waiting = 0.0
                        self.cycle += dt * 7 * self.speed; moving = True
                        self.status = CARRY.get(self.activity, 'Идёт: ' + ACTIVITIES[self.activity][0])
        elif self.phase in ('arrive', 'activity'):
            label, _, angle, animation, duration = ACTIVITIES[self.activity]
            self.yaw = wrap(self.yaw + max(-2.0 * dt, min(2.0 * dt, wrap(angle - self.yaw))))
            if animation.startswith('sit') and self.sit < 1.0:
                previous = self.sit; self.sit = min(1.0, self.sit + dt / 1.4)
                factor = (self.sit - previous) / max(1e-6, 1.0 - previous)
                self.x += (SOFA_SEAT[0] - self.x) * factor; self.y += (SOFA_SEAT[1] - self.y) * factor
                self.status = 'Садится на диван'
            else:
                self.phase = 'activity'; self.timer += dt; self.status = label
                if self.auto and not self.day_paused and self.timer >= duration * self.day_scale:
                    self.index = (self.index + 1) % len(self.sequence); self.choose(self.sequence[self.index], keep_auto=True)
        self._pose(now, moving)

    def _surprise(self, now):
        """Every few seconds of walking: sometimes stop for a moment, sometimes change the plan (seeded, repeatable)."""
        if self.next_surprise is None: self.next_surprise = now + self.rng.uniform(4., 9.)
        if now < self.next_surprise: return False
        self.next_surprise = now + self.rng.uniform(5., 10.); roll = self.rng.random()
        if roll < .3:
            self.stop_until = now + self.rng.uniform(1.5, 3.); self.status = self.note = 'Остановился посреди пути'; return True
        if roll < .45:
            key = self.rng.choice([k for k in ACTIVITIES if k != self.activity])
            self.activity = key; self._plan(key); self.status = self.note = 'Передумал: ' + ACTIVITIES[key][0]; return True
        return False

    def _pose(self, now, moving):
        stride = math.sin(self.cycle) * .5 if moving else 0.0
        self._joint('LEG_L', -1.18 * self.sit + stride * (1-self.sit))
        self._joint('LEG_R', -1.18 * self.sit - stride * (1-self.sit))
        self._joint('SHIN_L', 1.18 * self.sit); self._joint('SHIN_R', 1.18 * self.sit)
        anim = ACTIVITIES[self.activity][3] if self.activity else 'stand'
        left = right = 0.0; lean = 0.0
        if self.phase == 'activity':
            if anim == 'work': left = .45 + .25 * math.sin(now * 2.5); right = .36 + .25 * math.sin(now * 2.5 + 1.6); lean = .08
            elif anim == 'drink': right = 1.2 + .5 * max(0., math.sin(now * .8)); left = .1     # raises the glass now and then
            elif anim == 'sit_read': left = right = .7 + .05 * math.sin(now * .6)
            elif anim == 'phone': right = 1.9; left = .05 * math.sin(now)                         # hand at the ear
            elif anim in ('stand', 'sit'): left = right = .06 * math.sin(now * .7)                # slight sway
        elif moving and self.activity in CARRY and self.phase == 'walk' and not self.avoid_robot:
            left = right = .9; stride *= .6                                                    # carrying in front
        self._joint('ARM_L', -stride * .75 - left); self._joint('ARM_R', stride * .75 - right)
        self._joint('TORSO', lean * (1 - self.sit))
        self.translation.setSFVec3f([self.x, self.y, -.28 * self.sit])
        self.rotation.setSFRotation([0, 0, 1, self.yaw])

    def distance_ahead(self, x, y, yaw):
        """Conservative proximity from known virtual actor pose, not human recognition."""
        if not self.enabled: return 2.0
        dx, dy = self.x - x, self.y - y
        along = dx * math.cos(yaw) + dy * math.sin(yaw)
        lateral = -dx * math.sin(yaw) + dy * math.cos(yaw)
        if along <= 0 or abs(lateral) > .34: return 2.0
        return max(0.0, along - .19 - .069)
