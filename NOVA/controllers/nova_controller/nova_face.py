"""Animated face on NOVA's front screen (Webots Display device "face display").

Expressions: normal, happy, surprised, thinking, talking, sleepy (charging), sad (low battery),
alert (gas / emergency). The eyes blink and glance in the turning direction.
"""
import math
import random

BG = 0x061219
CYAN = 0x6fe3ff
GREEN = 0x7dffb0
RED = 0xff5a4f
AMBER = 0xffc466


class Face:
    def __init__(self, display):
        self.d = display
        self.w = display.getWidth() if display else 0
        self.h = display.getHeight() if display else 0
        self.next_blink = 2.0
        self.blink_until = 0.0
        self.last_draw = -1.0
        self.happy_until = 0.0
        self.key = None

    def happy(self, now, seconds=2.5):
        self.happy_until = now + seconds

    def update(self, now, expression, glance=0.0, talking=False):
        if not self.d or now - self.last_draw < 0.08:
            return
        self.last_draw = now
        if now >= self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 5.5)
        if now < self.happy_until and expression == 'normal':
            expression = 'happy'
        blink = now < self.blink_until and expression not in ('sleepy', 'alert')
        mouth = (math.sin(now * 18) + 1) / 2 if talking else -1
        key = (expression, blink, round(glance, 1), round(mouth, 1), int(now * 2) % 2 if expression in ('alert', 'sleepy', 'thinking') else 0)
        if key == self.key:
            return
        self.key = key
        self._draw(expression, blink, glance, mouth, now)

    # ---------------------------------------------------------------- drawing
    def _rect(self, color, x, y, w, h):
        self.d.setColor(color); self.d.fillRectangle(int(x), int(y), max(1, int(w)), max(1, int(h)))

    def _oval(self, color, cx, cy, rx, ry):
        self.d.setColor(color); self.d.fillOval(int(cx), int(cy), max(1, int(rx)), max(1, int(ry)))

    def _draw(self, expression, blink, glance, mouth, now):
        w, h = self.w, self.h
        self._rect(BG, 0, 0, w, h)
        color = {'alert': RED, 'sad': AMBER, 'happy': GREEN}.get(expression, CYAN)
        ex = w * 0.27; cy = h * 0.42; rx = w * 0.11; ry = h * 0.26
        shift = max(-1.0, min(1.0, glance)) * w * 0.05
        for side in (-1, 1):
            cx = w / 2 + side * ex + shift
            if blink:
                self._rect(color, cx - rx, cy - 1, 2 * rx, 3)
            elif expression == 'happy':           # ^ ^ eyes
                self._oval(color, cx, cy + ry * 0.3, rx, ry * 0.8)
                self._oval(BG, cx, cy + ry * 0.75, rx * 1.2, ry * 0.8)
            elif expression == 'surprised':
                self._oval(color, cx, cy, rx * 1.15, ry * 1.1)
                self._oval(BG, cx, cy, rx * 0.45, ry * 0.42)
            elif expression == 'sleepy':           # closed eyes while charging
                self._rect(color, cx - rx, cy + ry * 0.2, 2 * rx, 3)
            elif expression == 'sad':
                self._oval(color, cx, cy, rx, ry * 0.85)
                self.d.setColor(BG)
                # droop on the outer side
                self.d.fillPolygon([int(cx - rx - 2), int(cx + rx + 2), int(cx - rx - 2) if side < 0 else int(cx + rx + 2)],
                                   [int(cy - ry - 2), int(cy - ry - 2), int(cy - ry * 0.1)])
            elif expression == 'alert':
                self._oval(color, cx, cy, rx * 1.1, ry * 1.05)
                self.d.setColor(BG)
                # frown on the inner side
                self.d.fillPolygon([int(cx - rx - 2), int(cx + rx + 2), int(cx + rx + 2) if side < 0 else int(cx - rx - 2)],
                                   [int(cy - ry - 2), int(cy - ry - 2), int(cy - ry * 0.05)])
            elif expression == 'thinking':         # eyes look up
                self._oval(color, cx + w * 0.03, cy - ry * 0.35, rx * 0.9, ry * 0.7)
            else:
                self._oval(color, cx, cy, rx, ry)
                self._oval(0xd8fbff, cx + rx * 0.35, cy - ry * 0.4, rx * 0.25, ry * 0.18)   # highlight
        my = h * 0.86
        if mouth >= 0:
            self._oval(color, w / 2, my, w * 0.07, 1 + mouth * h * 0.08)
        elif expression == 'happy':
            self._oval(color, w / 2, my - 2, w * 0.09, h * 0.07); self._rect(BG, w / 2 - w * 0.1, my - h * 0.12, w * 0.2, h * 0.09)
        elif expression == 'surprised':
            self._oval(color, w / 2, my, w * 0.035, h * 0.06)
        elif expression == 'thinking':
            phase = int(now * 3) % 4
            for i in range(3):
                if i < phase:
                    self._oval(color, w / 2 - 10 + i * 10, my, 2, 2)
        elif expression == 'sleepy':
            if int(now * 2) % 2:
                self.d.setColor(color); self.d.drawText('z', int(w * 0.82), int(h * 0.12))
        elif expression == 'alert':
            if int(now * 4) % 2:
                self._rect(RED, 0, 0, w, 3); self._rect(RED, 0, h - 3, w, 3)
            self.d.setColor(RED); self.d.drawText('GAS!', int(w / 2 - 12), int(h * 0.78))
        else:
            self._rect(color, w / 2 - w * 0.05, my, w * 0.1, 2)
