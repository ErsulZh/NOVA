"""Native Tk control panel for the Webots controller.

Tabs: driving, sensors with a house map, and the smart home with the NOVA voice assistant.
The panel only queues commands; the controller executes them inside the simulation loop.
"""
from collections import deque
import math
import os
import tkinter as tk
from tkinter import ttk
from nova_resident import ACTIVITIES
from nova_journal import ICONS

BG = '#eef2ef'; CARD = '#ffffff'; INK = '#20312b'; MUTED = '#71857b'; GREEN = '#287b54'; RED = '#a34942'
ON_BG = '#e5f2e8'; OFF_BG = '#f0f5f1'
SUMMARY = (('sum_mode', 'Режим'), ('sum_task', 'Задача'), ('room', 'Комната'), ('sum_speed', 'Скорость'), ('battery', 'Заряд'),
           ('sum_near', 'Ближайшее препятствие'), ('sum_sensors', 'Датчики'), ('sum_stop', 'Причина остановки'))
# Map layers: key, label, shown by default.
LAYERS = (('plan', 'План', True), ('furniture', 'Мебель', True), ('doors', 'Двери', True), ('robot', 'Робот', True),
          ('sensors', 'Лучи датчиков', True), ('human', 'Человек', True), ('vacuum', 'Пылесос', True), ('goal', 'Цель и маршрут', True),
          ('trace', 'След (Webots)', True), ('odom', 'Одометрия', False), ('estimate', 'Энкодеры+IMU', False),
          ('map_est', '+ сверка с картой', False), ('blocked', 'Метки препятствий', True))
VIEWS = (('Весь дом', (0., 0., 1.)), ('Спальня', (-2.25, 2., 2.)), ('Ванная', (1.75, 2., 2.4)), ('Туалет', (4., 2., 2.4)),
         ('Гостиная', (-2.25, -2., 2.)), ('Кухня', (2.75, -2., 2.)))
JOURNAL_FILTER = (('Все', None), ('Задачи', 'task'), ('Решения', 'decision'), ('Ошибки', 'error'))


class Dashboard:
    def __init__(self):
        self.root = tk.Tk(); self.root.title('NOVA | Тестовый пульт' if os.environ.get('NOVA_TEST_GUI') == '1' else 'NOVA | Пульт симуляции Webots'); self.root.configure(bg=BG)
        # Fit the window into the visible screen (minus the taskbar and title bar), e.g. 1536x864 at 125 % scaling.
        height = max(480, min(900, self.root.winfo_screenheight() - 100))
        self.root.geometry('480x%d+30+8' % height); self.root.minsize(400, 420)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.queue = deque(); self.held = None; self.alive = True; self.values = {}; self.map = None; self.smart_buttons = {}
        self.root.bind('<FocusOut>', lambda e: self.release())
        for key, direction in (('Up', 'forward'), ('Down', 'back'), ('Left', 'left'), ('Right', 'right')):
            self.root.bind('<KeyPress-%s>' % key, lambda e, d=direction: self.hold(d)); self.root.bind('<KeyRelease-%s>' % key, lambda e: self.release())
        top = tk.Frame(self.root, bg=BG); top.pack(fill='x', padx=18, pady=(8, 2))
        tk.Label(top, text='NOVA  /  ROBOTICS LAB', bg=BG, fg=GREEN, font=('Segoe UI', 8, 'bold')).pack(anchor='w')
        tk.Label(top, text='Пульт управления', bg=BG, fg=INK, font=('Segoe UI', 15, 'bold')).pack(anchor='w')
        style = ttk.Style(self.root); style.theme_use('clam'); style.configure('TNotebook', background=BG, borderwidth=0)
        style.configure('TNotebook.Tab', font=('Segoe UI', 10, 'bold'), padding=(12, 8), background='#e0e9e2', foreground=INK); style.map('TNotebook.Tab', background=[('selected', CARD)])
        tabs = ttk.Notebook(self.root); tabs.pack(fill='both', expand=True, padx=10, pady=(4, 10))
        # Every tab scrolls, so nothing is cut off on small or scaled screens.
        drive = self._scroll_tab(tabs, 'Управление'); telemetry = self._scroll_tab(tabs, 'Датчики')
        resident = self._scroll_tab(tabs, 'Человек'); smart = self._scroll_tab(tabs, 'Дом · ИИ'); kitchen = self._scroll_tab(tabs, 'Кухня')
        self.root.bind_all('<MouseWheel>', self._wheel)
        self.targets = []; self._lists = {}; self._recipe = None
        self._build_drive(drive); self._build_telemetry(telemetry); self._build_resident(resident); self._build_smart(smart); self._build_kitchen(kitchen)

    # ---------------------------------------------------------------- layout
    def _scroll_tab(self, tabs, text):
        """A notebook tab whose content scrolls vertically (mouse wheel or scrollbar)."""
        outer = tk.Frame(tabs, bg=CARD); tabs.add(outer, text=text)
        canvas = tk.Canvas(outer, bg=CARD, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
        inner = tk.Frame(canvas, bg=CARD)
        window = canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side='left', fill='both', expand=True); bar.pack(side='right', fill='y')

        def resize(_=None):
            canvas.itemconfigure(window, width=canvas.winfo_width())
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), max(inner.winfo_reqheight(), canvas.winfo_height())))
        inner.bind('<Configure>', resize); canvas.bind('<Configure>', resize)
        inner._scroll_canvas = canvas; canvas._scroll_canvas = canvas
        if not hasattr(self, '_scroll_canvases'): self._scroll_canvases = []
        self._scroll_canvases.append(canvas)
        return inner

    def _wheel(self, event):
        """Scroll the tab under the mouse; lists and the recipe text keep their own scrolling."""
        widget = event.widget
        if isinstance(widget, (tk.Text, tk.Listbox)) or not hasattr(widget, 'winfo_parent'):
            return
        while widget is not None and not hasattr(widget, '_scroll_canvas'):
            parent = widget.winfo_parent() if hasattr(widget, 'winfo_parent') else ''
            widget = widget.nametowidget(parent) if parent else None
        if widget is not None:
            canvas = widget._scroll_canvas
            if canvas.yview() != (0.0, 1.0): canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), 'units')

    def _build_drive(self, drive):
        self.status = tk.StringVar(value='ЗАГРУЗКА'); self.sub = tk.StringVar(value='Ожидание запуска Webots')
        box = tk.Frame(drive, bg='#eaf5ed', padx=13, pady=8); box.pack(fill='x', padx=14, pady=(10, 6))
        tk.Label(box, textvariable=self.status, bg='#eaf5ed', fg=GREEN, font=('Segoe UI', 11, 'bold')).pack(anchor='w')
        tk.Label(box, textvariable=self.sub, bg='#eaf5ed', fg=MUTED, font=('Segoe UI', 9), wraplength=380, justify='left').pack(anchor='w')
        # Main screen summary: everything needed to understand what NOVA is doing and why it stopped.
        summary = tk.Frame(drive, bg=CARD); summary.pack(fill='x', padx=16, pady=(0, 6)); self.summary_vars = {}
        for i, (key, label) in enumerate(SUMMARY):
            tk.Label(summary, text=label, bg=CARD, fg=MUTED, font=('Segoe UI', 8)).grid(row=i, column=0, sticky='nw', padx=(0, 8))
            v = tk.StringVar(value='—'); self.summary_vars[key] = v
            tk.Label(summary, textvariable=v, bg=CARD, fg=INK, font=('Segoe UI', 8, 'bold'), wraplength=270, justify='left').grid(row=i, column=1, sticky='w')
        summary.grid_columnconfigure(1, weight=1)
        task = tk.Frame(drive, bg=CARD); task.pack(fill='x', padx=14, pady=(0, 4))
        self.pause_text = tk.StringVar(value='⏸ Пауза')
        tk.Button(task, textvariable=self.pause_text, command=lambda: self.send('pause_toggle'), bg='#eaf1ec', fg=INK, relief='flat', font=('Segoe UI', 9, 'bold'),
                  pady=6, cursor='hand2').pack(side='left', fill='x', expand=True, padx=(0, 3))
        self.button(task, '✕ Отменить задачу', lambda: self.send('cancel'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(3, 0))
        # Camera first: the big green button puts the Webots camera in front of NOVA to watch its face.
        self.button(drive, '🙂  Вид спереди — лицо и эмоции', lambda: self.send('view:face'), GREEN, 'white', 10).pack(fill='x', padx=14, pady=(0, 4))
        cam = tk.Frame(drive, bg=CARD); cam.pack(fill='x', padx=14, pady=(0, 4))
        self.button(cam, '◎ Камера сзади', lambda: self.send('view:robot'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(0, 3))
        self.button(cam, '▦ Весь дом', lambda: self.send('view:house'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(3, 0))
        bars = tk.Frame(drive, bg=CARD); bars.pack(fill='x', padx=16)
        self.front_text = tk.StringVar(value='—'); self.battery_text = tk.StringVar(value='—')
        self.front_bar = self._bar(bars, 'Расстояние впереди', self.front_text)
        self.battery_bar = self._bar(bars, 'Заряд батареи', self.battery_text)
        self.title(drive, 'ДВИЖЕНИЕ')
        pad = tk.Frame(drive, bg=CARD); pad.pack(pady=(0, 6))
        for txt, cmd, row, col in [('▲', 'forward', 0, 1), ('◀', 'left', 1, 0), ('▼', 'back', 1, 1), ('▶', 'right', 1, 2)]:
            b = tk.Button(pad, text=txt, width=6, height=1, bg='#eef5ef', fg=GREEN, relief='flat', font=('Segoe UI', 11, 'bold'), cursor='hand2'); b.grid(row=row, column=col, padx=3, pady=3, ipady=3)
            b.bind('<ButtonPress-1>', lambda e, c=cmd: self.hold(c, force=True)); b.bind('<ButtonRelease-1>', lambda e: self.release()); b.bind('<Leave>', lambda e: self.release())
        speed = tk.Frame(drive, bg=CARD); speed.pack(fill='x', padx=16, pady=(0, 4))
        tk.Label(speed, text='Скорость', bg=CARD, fg=INK, font=('Segoe UI', 9, 'bold')).pack(side='left')
        self.speed_text = tk.StringVar(value='100 % · 0.33 м/с')
        tk.Label(speed, textvariable=self.speed_text, bg=CARD, fg=MUTED, font=('Segoe UI', 9), width=15, anchor='e').pack(side='right')
        self.speed_var = tk.DoubleVar(value=100)
        ttk.Style(self.root).configure('Speed.Horizontal.TScale', background=GREEN, troughcolor='#dfe9e2', bordercolor=CARD, lightcolor=GREEN, darkcolor=GREEN)
        self.speed_scale = ttk.Scale(speed, from_=40, to=140, orient='horizontal', variable=self.speed_var, length=200,
                                     style='Speed.Horizontal.TScale', command=self._speed_moved)
        self.speed_scale.pack(side='left', fill='x', expand=True, padx=8)
        self._speed_job = None
        clock = tk.Frame(drive, bg=CARD); clock.pack(fill='x', padx=16, pady=(2, 5))
        tk.Label(clock, text='Время симуляции', bg=CARD, fg=INK, font=('Segoe UI', 9, 'bold')).pack(side='left')
        self.sim_rate = ttk.Combobox(clock, state='readonly', values=('1×', '2×', '4×', '8×', 'Максимум'), width=10)
        self.sim_rate.current(0); self.sim_rate.pack(side='right'); self.sim_rate.bind('<<ComboboxSelected>>', self._sim_rate_selected)
        self.sim_rate_info = tk.StringVar(value='1× — реальное время')
        tk.Label(drive, textvariable=self.sim_rate_info, bg=CARD, fg=MUTED, font=('Segoe UI', 8), wraplength=400, justify='left').pack(anchor='w', padx=17)
        actions = tk.Frame(drive, bg=CARD); actions.pack(fill='x', padx=14, pady=(0, 6))
        self.button(actions, '▶ Автопоездка', lambda: self.send('auto'), GREEN, 'white').pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.button(actions, 'Ручной режим', lambda: self.send('manual'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(4, 0))
        stop = tk.Frame(drive, bg=CARD); stop.pack(fill='x', padx=14)
        self.button(stop, '■ АВАРИЙНАЯ ОСТАНОВКА', lambda: self.send('estop'), RED, 'white').pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.button(stop, 'Снять', lambda: self.send('release'), '#f8e9e7', RED).pack(side='left')
        self.title(drive, 'СЦЕНАРИИ')
        sc = tk.Frame(drive, bg=CARD); sc.pack(fill='x', padx=14)
        scenarios = [('Дом · обход комнат', 'room'), ('Коробка впереди', 'box'), ('Низкая коробка', 'low_box'), ('Коробка сзади', 'rear_box'), ('Узкий проход', 'corridor'), ('Движущийся человек', 'person'),
                     ('Низкий заряд', 'battery'), ('Отказ датчика', 'fault'), ('Газ · имитация', 'gas'), ('Дверь спальни перекрыта', 'blocked_door'),
                     ('Коробка, обход есть', 'partial_block'), ('Коробка на карте', 'known_block'), ('Появится коробка', 'appearing_box'),
                     ('Стул на пути', 'chair_in_path')]
        for i, (label, cmd) in enumerate(scenarios):
            self.button(sc, label, lambda c=cmd: self.send('scenario:' + c), OFF_BG, INK, 9).grid(row=i // 2, column=i % 2, sticky='ew', padx=3, pady=3, ipady=1)
        sc.grid_columnconfigure(0, weight=1); sc.grid_columnconfigure(1, weight=1)
        bottom = tk.Frame(drive, bg=CARD); bottom.pack(fill='x', padx=14, pady=(8, 0))
        self.button(bottom, '⚡ На станцию', lambda: self.send('go_dock'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(0, 3))
        self.button(bottom, '💡 Фонари', lambda: self.send('lights'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=3)
        self.button(bottom, '↺ Сбросить всё', lambda: self.send('reset'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(3, 0))
        self.record_text = tk.StringVar(value='● Начать запись телеметрии CSV')
        tk.Button(drive, textvariable=self.record_text, command=lambda: self.send('record'), bg='#eaf1ec', fg=GREEN, relief='flat', font=('Segoe UI', 9, 'bold'), pady=7, cursor='hand2').pack(fill='x', padx=14, pady=(6, 0))
        tk.Label(drive, text='Клавиши в окне Webots: стрелки, A — авто, M — ручной, D — станция,\nV — камеры по кругу, F — лицо робота, L — что видишь, пробел — стоп.', bg=CARD, fg=MUTED, font=('Segoe UI', 8), justify='left').pack(anchor='w', padx=17, pady=8)

    def _speed_moved(self, value):
        pct = round(float(value) / 10) * 10; self.speed_text.set('%d %% · %.2f м/с' % (pct, 6.5 * 0.05 * pct / 100))
        if self._speed_job: self.root.after_cancel(self._speed_job)
        self._speed_job = self.root.after(150, lambda: self.send('speed:%.2f' % (round(self.speed_var.get() / 10) / 10)))

    def set_speed(self, scale):
        """Reflect a speed change made by voice; does not echo a command back."""
        if not self.alive: return
        pct = round(scale * 100); self.speed_var.set(pct)
        self.speed_text.set('%d %% · %.2f м/с' % (pct, 6.5 * 0.05 * scale))
        if self._speed_job: self.root.after_cancel(self._speed_job); self._speed_job = None

    def _sim_rate_selected(self, _event=None):
        value = ('1', '2', '4', '8', 'max')[max(0, self.sim_rate.current())]
        self.send('simrate:' + value)

    def _build_resident(self, panel):
        self.title(panel, 'ЧЕЛОВЕК В ДОМЕ')
        tk.Label(panel, text='Виртуальный персонаж перемещается между занятиями. Действия и движения являются анимацией симуляции.', bg=CARD, fg=MUTED, font=('Segoe UI', 9), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=(0, 8))
        controls = tk.Frame(panel, bg=CARD); controls.pack(fill='x', padx=14)
        self.button(controls, '＋ Добавить', lambda: self.send('human:on'), GREEN, 'white').pack(side='left', fill='x', expand=True, padx=(0, 3))
        self.button(controls, 'Убрать', lambda: self.send('human:off'), OFF_BG, INK).pack(side='left', fill='x', expand=True, padx=(3, 0))
        self.resident_status = tk.StringVar(value='Человек не добавлен')
        tk.Label(panel, textvariable=self.resident_status, bg='#eaf5ed', fg=GREEN, font=('Segoe UI', 10, 'bold'), wraplength=400, justify='left', padx=10, pady=10).pack(fill='x', padx=14, pady=10)
        self.button(panel, '◎ Камера следует за человеком', lambda: self.send('view:human'), '#eaf1ec', INK, 10).pack(fill='x', padx=14, pady=(0, 8))
        self.button(panel, '▶ День человека — много занятий', lambda: self.send('human:daily'), GREEN, 'white', 10).pack(fill='x', padx=14, pady=(0, 8))
        self.title(panel, 'ВЫБРАТЬ ЗАНЯТИЕ')
        self.resident_keys = list(ACTIVITIES)
        self.resident_choice = ttk.Combobox(panel, state='readonly', values=[ACTIVITIES[k][0] for k in self.resident_keys], font=('Segoe UI', 10))
        self.resident_choice.current(0); self.resident_choice.pack(fill='x', padx=14, pady=4)
        self.button(panel, '▶ Выполнить выбранное', self._resident_selected, '#eaf1ec', INK, 10).pack(fill='x', padx=14, pady=4)
        tk.Label(panel, text='Например: приготовление еды, мытьё посуды, отдых и чтение на диване, умывание, спальня или прогулка. Человек отмечен H на карте.', bg=CARD, fg=MUTED, font=('Segoe UI', 9), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=10)
        self.title(panel, 'ПОВЕДЕНИЕ ЧЕЛОВЕКА')
        row = tk.Frame(panel, bg=CARD); row.pack(fill='x', padx=14, pady=2)
        for text, factor in (('Медленно', .6), ('Обычно', 1.), ('Быстро', 1.4)):
            self.button(row, text, lambda f=factor: self.send('human:speed:%g' % f), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        row = tk.Frame(panel, bg=CARD); row.pack(fill='x', padx=14, pady=2)
        self.button(row, '⏸ Пауза дня', lambda: self.send('human:day_pause'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        self.button(row, '▶ Продолжить день', lambda: self.send('human:day_resume'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        row = tk.Frame(panel, bg=CARD); row.pack(fill='x', padx=14, pady=2)
        self.button(row, 'Неожиданности: вкл', lambda: self.send('human:surprises:on'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        self.button(row, 'выкл', lambda: self.send('human:surprises:off'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        tk.Label(panel, text='Свой распорядок: занятия через запятую, @ — масштаб длительности (например: bed,bath,cook@0.5).', bg=CARD, fg=MUTED, font=('Segoe UI', 9), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=(6, 2))
        row = tk.Frame(panel, bg=CARD); row.pack(fill='x', padx=14, pady=2)
        self.day_entry = tk.Entry(row, font=('Segoe UI', 10)); self.day_entry.insert(0, 'bed,bath,cook,sofa'); self.day_entry.pack(side='left', fill='x', expand=True)
        self.button(row, '▶ День', lambda: self.send('human:day:' + self.day_entry.get().strip()), GREEN, 'white', 9).pack(side='left', padx=(4, 0))
        self.title(panel, 'ОБНАРУЖЕНИЕ КАМЕРОЙ · ИССЛЕДОВАНИЕ')
        row = tk.Frame(panel, bg=CARD); row.pack(fill='x', padx=14, pady=2)
        self.button(row, 'Включить', lambda: self.send('detect:on'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        self.button(row, 'Выключить', lambda: self.send('detect:off'), '#eaf1ec', INK, 9).pack(side='left', fill='x', expand=True, padx=2)
        self.detect_info = tk.StringVar(value='выключено')
        tk.Label(panel, textvariable=self.detect_info, bg=CARD, fg=INK, font=('Segoe UI', 9), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=(2, 2))
        tk.Label(panel, text='OpenCV HOG по кадру камеры, отдельно от учебного режима. Поведение робота от него не зависит.', bg=CARD, fg=MUTED, font=('Segoe UI', 9), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=(0, 10))

    def _resident_selected(self):
        index = self.resident_choice.current()
        if 0 <= index < len(self.resident_keys): self.send('human:' + self.resident_keys[index])

    def _build_telemetry(self, telemetry):
        self.title(telemetry, 'ТЕЛЕМЕТРИЯ')
        stats = tk.Frame(telemetry, bg=CARD); stats.pack(fill='x', padx=14)
        rows = [('room', 'Комната'), ('front', 'Спереди'), ('low', 'Нижние лево / право'), ('rear', 'Сзади'), ('left', 'Слева'), ('right', 'Справа'),
                ('speed', 'Скорость по энкодерам'), ('battery', 'Условный заряд'),
                ('imu', 'IMU: крен / тангаж / курс'), ('enc', 'Энкодеры лево / право'), ('odom', 'Путь по одометрии'), ('gps', 'Эталон Webots (GPS)'),
                ('odom_err', 'Ошибка оценки положения'), ('light', 'Освещённость'), ('gas', 'Газ · имитация'), ('camera', 'Камера')]
        for k, label in rows:
            row = tk.Frame(stats, bg=CARD); row.pack(fill='x', pady=1); tk.Label(row, text=label, bg=CARD, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
            v = tk.StringVar(value='—'); self.values[k] = v; tk.Label(row, textvariable=v, bg=CARD, fg=INK, font=('Segoe UI', 9, 'bold'), wraplength=260, justify='right').pack(side='right')
        self.title(telemetry, 'КАРТА ДОМА · ВИД СВЕРХУ')
        tools = tk.Frame(telemetry, bg=CARD); tools.pack(fill='x', padx=14, pady=(0, 4))
        self.button(tools, '−', lambda: self._zoom(1 / 1.4), '#eaf1ec', INK).pack(side='left')
        self.button(tools, '+', lambda: self._zoom(1.4), '#eaf1ec', INK).pack(side='left', padx=(3, 6))
        self.view_choice = ttk.Combobox(tools, state='readonly', values=[name for name, _ in VIEWS], width=10); self.view_choice.current(0); self.view_choice.pack(side='left')
        self.view_choice.bind('<<ComboboxSelected>>', lambda e: self._set_view(VIEWS[self.view_choice.current()][1]))
        self.cursor_text = tk.StringVar(value='x, y: —')
        tk.Label(tools, textvariable=self.cursor_text, bg=CARD, fg=MUTED, font=('Segoe UI', 8)).pack(side='right')
        self.canvas = tk.Canvas(telemetry, width=400, height=270, bg='#f3f7f3', highlightthickness=0, cursor='crosshair'); self.canvas.pack(fill='x', padx=14)
        self.canvas.bind('<Motion>', self._map_motion); self.canvas.bind('<Leave>', lambda e: self.cursor_text.set('x, y: —'))
        self.canvas.bind('<Button-1>', lambda e: self._map_click(e, False)); self.canvas.bind('<Shift-Button-1>', lambda e: self._map_click(e, True))
        self.view = (0., 0., 1.); self.picked = []; self._last_t = None
        go = tk.Frame(telemetry, bg=CARD); go.pack(fill='x', padx=14, pady=(4, 0))
        self.pick_text = tk.StringVar(value='Щелчок по карте — точка, Shift+щелчок — промежуточная')
        tk.Label(go, textvariable=self.pick_text, bg=CARD, fg=MUTED, font=('Segoe UI', 8), wraplength=230, justify='left').pack(side='left')
        self.button(go, '▶ Ехать в точку', self._go_picked, GREEN, 'white', 8).pack(side='right')
        self.button(go, '✕', self._clear_picked, '#eaf1ec', INK, 8).pack(side='right', padx=3)
        layers = tk.Frame(telemetry, bg=CARD); layers.pack(fill='x', padx=14, pady=(4, 0)); self.layers = {}
        for i, (key, label, on) in enumerate(LAYERS):
            var = tk.BooleanVar(value=on); self.layers[key] = var
            tk.Checkbutton(layers, text=label, variable=var, bg=CARD, fg=INK, activebackground=CARD, font=('Segoe UI', 8),
                           command=self._redraw).grid(row=i // 3, column=i % 3, sticky='w')
        self.show_odom = self.layers['odom']
        maprow = tk.Frame(telemetry, bg=CARD); maprow.pack(fill='x', padx=14, pady=(2, 0))
        self.button(maprow, '✕ Очистить траекторию', lambda: self.send('clear_path'), '#eaf1ec', INK, 8).pack(side='right')
        tk.Label(telemetry, text='R — робот (эталон Webots), H — человек, синяя точка — пылесос, синий квадрат — его база. '
                 'Двери: зелёная — открыта, красная — закрыта. Лучи датчиков: красный < 0,3 м, жёлтый < 0,8 м, пунктир — ничего ближе 2 м. '
                 'Зелёная линия — след Webots; фиолетовый пунктир — энкодеры; голубой — энкодеры+IMU. Верх карты = +Y мира.',
                 bg=CARD, fg=MUTED, font=('Segoe UI', 8), justify='left', wraplength=400).pack(anchor='w', padx=17, pady=5)
        self.title(telemetry, 'ЖУРНАЛ')
        jrow = tk.Frame(telemetry, bg=CARD); jrow.pack(fill='x', padx=14)
        tk.Label(jrow, text='Показать', bg=CARD, fg=MUTED, font=('Segoe UI', 8)).pack(side='left')
        self.journal_choice = ttk.Combobox(jrow, state='readonly', values=[n for n, _ in JOURNAL_FILTER], width=10); self.journal_choice.current(0)
        self.journal_choice.pack(side='left', padx=6); self.journal_choice.bind('<<ComboboxSelected>>', lambda e: self._refill_journal())
        tk.Label(jrow, text='▶ задача  ◆ решение  ⚠ ошибка', bg=CARD, fg=MUTED, font=('Segoe UI', 8)).pack(side='right')
        self.journal = []
        self.logbox = tk.Listbox(telemetry, height=7, bg='#f5f8f5', fg=INK, relief='flat', font=('Segoe UI', 8), highlightthickness=0); self.logbox.pack(fill='both', expand=True, padx=14, pady=(4, 14))

    def _build_smart(self, smart):
        self.title(smart, 'УМНЫЙ ДОМ')
        grid = tk.Frame(smart, bg=CARD); grid.pack(fill='x', padx=14)
        for i, key in enumerate(('ac', 'doors', 'curtains', 'windows', 'vacuum')):
            b = self.button(grid, '', lambda k=key: self.send('smart:' + k), OFF_BG, INK, 9); b.grid(row=i // 2, column=i % 2, sticky='ew', padx=3, pady=3, ipady=2)
            self.smart_buttons[key] = b
        grid.grid_columnconfigure(0, weight=1); grid.grid_columnconfigure(1, weight=1)
        self._smart_labels({'ac': True, 'doors': False, 'curtains': True, 'windows': False, 'vacuum': False})
        tk.Label(smart, text='Двери в авто-режиме открываются, когда NOVA подъезжает ближе 1,15 м.', bg=CARD, fg=MUTED, font=('Segoe UI', 8), wraplength=400, justify='left').pack(anchor='w', padx=17, pady=(4, 0))
        self.title(smart, 'NOVA ЕДЕТ И СМОТРИТ')
        go = tk.Frame(smart, bg=CARD); go.pack(fill='x', padx=14)
        self.target_choice = ttk.Combobox(go, state='readonly', font=('Segoe UI', 9), width=16); self.target_choice.pack(side='left', fill='x', expand=True)
        self.button(go, '▶ Ехать', self._goto, GREEN, 'white').pack(side='left', padx=(6, 0))
        self.button(smart, '👁 Что ты видишь? (камера + ИИ)', lambda: self.send('look'), '#eaf1ec', INK).pack(fill='x', padx=14, pady=(6, 0))
        self.title(smart, 'ГОЛОСОВОЙ ИИ (NOVA)')
        self.ai_state = tk.StringVar(value='')
        tk.Label(smart, textvariable=self.ai_state, bg=CARD, fg=MUTED, font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=17)
        self.mic_text = tk.StringVar(value='🎤 Включить микрофон')
        self.mic_button = tk.Button(smart, textvariable=self.mic_text, command=lambda: self.send('ai:listen'), bg=GREEN, fg='white', activebackground='#1f6646', relief='flat', font=('Segoe UI', 10, 'bold'), pady=8, cursor='hand2')
        self.mic_button.pack(fill='x', padx=14, pady=(6, 4))
        microw = tk.Frame(smart, bg=CARD); microw.pack(fill='x', padx=14)
        tk.Label(microw, text='Микрофон', bg=CARD, fg=MUTED, font=('Segoe UI', 8)).pack(side='left')
        self.mic_choice = ttk.Combobox(microw, state='readonly', font=('Segoe UI', 9)); self.mic_choice.pack(side='left', fill='x', expand=True, padx=(6, 0))
        self.mic_choice.bind('<<ComboboxSelected>>', lambda e: self._mic_selected()); self.mics = []
        self.level_bar = tk.Canvas(smart, height=6, bg='#edf1ed', highlightthickness=0); self.level_bar.pack(fill='x', padx=14, pady=(6, 6))
        row = tk.Frame(smart, bg=CARD); row.pack(fill='x', padx=14)
        self.entry = tk.Entry(row, font=('Segoe UI', 10), relief='solid', bd=1); self.entry.pack(side='left', fill='x', expand=True, ipady=4)
        self.entry.bind('<Return>', lambda e: self._send_text())
        self.button(row, '➤', self._send_text, '#eaf1ec', INK).pack(side='left', padx=(6, 0))
        self.ai_reply = tk.StringVar(value='Скажите «Нова» и команду или вопрос, например:\n«Нова, открой шторы в спальне». Можно и написать.')
        tk.Label(smart, textvariable=self.ai_reply, bg='#f5f8f5', fg=INK, font=('Segoe UI', 9), wraplength=390, justify='left', anchor='w', padx=10, pady=10).pack(fill='x', padx=14, pady=(10, 0))
        tk.Label(smart, text='Зелёная полоска — громкость микрофона: она должна прыгать, когда вы\nговорите. Ответ озвучивает русский голос Windows (Irina).\nКлюч Gemini хранится в файле gemini_key.txt, он не попадает в git.', bg=CARD, fg=MUTED, font=('Segoe UI', 8), justify='left').pack(anchor='w', padx=17, pady=8)

    def _build_kitchen(self, kitchen):
        self.title(kitchen, 'ПОВАР NOVA')
        row = tk.Frame(kitchen, bg=CARD); row.pack(fill='x', padx=14)
        self.button(row, '🍳 Предложи рецепт', lambda: self.send('kitchen:recipe'), GREEN, 'white').pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.button(row, '🛒 Что купить?', lambda: self.send('kitchen:shopping'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(4, 0))
        lists = tk.Frame(kitchen, bg=CARD); lists.pack(fill='x', padx=14, pady=(8, 0))
        lists.grid_columnconfigure(0, weight=1); lists.grid_columnconfigure(1, weight=1)
        for col, (key, label, add_cmd) in enumerate((('fridge', 'В ХОЛОДИЛЬНИКЕ', 'fridge_add'), ('shopping', 'СПИСОК ПОКУПОК', 'shop_add'))):
            box = tk.Frame(lists, bg=CARD); box.grid(row=0, column=col, sticky='nsew', padx=(0, 4) if col == 0 else (4, 0))
            tk.Label(box, text=label, bg=CARD, fg=MUTED, font=('Segoe UI', 8, 'bold')).pack(anchor='w')
            lb = tk.Listbox(box, height=8, bg='#f5f8f5', fg=INK, relief='flat', font=('Segoe UI', 9), highlightthickness=0, activestyle='none')
            lb.pack(fill='both', expand=True, pady=(3, 3)); self._lists[key] = (lb, None)
            entry = tk.Entry(box, font=('Segoe UI', 9), relief='solid', bd=1); entry.pack(fill='x', ipady=2)
            entry.bind('<Return>', lambda e, en=entry, c=add_cmd: self._kitchen_add(en, c))
            btns = tk.Frame(box, bg=CARD); btns.pack(fill='x', pady=(3, 0))
            self.button(btns, '+', lambda en=entry, c=add_cmd: self._kitchen_add(en, c), '#eaf1ec', INK).pack(side='left', fill='x', expand=True)
            remove = 'fridge_remove' if key == 'fridge' else 'shop_remove'
            self.button(btns, '−', lambda k=key, c=remove: self._kitchen_remove(k, c), '#f8e9e7', RED).pack(side='left', fill='x', expand=True, padx=(3, 0))
        row = tk.Frame(kitchen, bg=CARD); row.pack(fill='x', padx=14, pady=(6, 0))
        self.button(row, '✓ Всё купила', lambda: self.send('kitchen:shop_bought'), '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=(0, 3))
        self.button(row, '📋 Копировать список', self._copy_shopping, '#eaf1ec', INK).pack(side='left', fill='x', expand=True, padx=3)
        self.button(row, 'Очистить', lambda: self.send('kitchen:shop_clear'), '#f8e9e7', RED).pack(side='left', padx=(3, 0))
        self.title(kitchen, 'РЕЦЕПТ')
        self.recipe_box = tk.Text(kitchen, height=12, bg='#f5f8f5', fg=INK, relief='flat', font=('Segoe UI', 9), wrap='word', padx=8, pady=6)
        self.recipe_box.pack(fill='both', expand=True, padx=14, pady=(0, 14)); self.recipe_box.insert('1.0', 'Нажмите «Предложи рецепт» или скажите: «Нова, что приготовить на ужин?»'); self.recipe_box.configure(state='disabled')

    def _kitchen_add(self, entry, command):
        text = entry.get().strip()
        if text: entry.delete(0, 'end'); self.send('kitchen:%s:%s' % (command, text))

    def _kitchen_remove(self, key, command):
        lb = self._lists[key][0]; sel = lb.curselection()
        if sel: self.send('kitchen:%s:%s' % (command, lb.get(sel[0])))

    def _copy_shopping(self):
        items = self._lists['shopping'][1] or []
        self.root.clipboard_clear(); self.root.clipboard_append('Список покупок NOVA:\n' + '\n'.join('- ' + i for i in items))
        self.event('Список покупок скопирован в буфер обмена')

    def _goto(self):
        i = self.target_choice.current()
        if 0 <= i < len(self.targets): self.send('goto:' + self.targets[i][0])

    def set_targets(self, targets):
        self.targets = list(targets); self.target_choice['values'] = [name.capitalize() for _, name in self.targets]
        if self.targets: self.target_choice.current(0)

    def _bar(self, parent, label, var):
        row = tk.Frame(parent, bg=CARD); row.pack(fill='x', pady=(4, 0))
        tk.Label(row, text=label, bg=CARD, fg=MUTED, font=('Segoe UI', 9)).pack(side='left'); tk.Label(row, textvariable=var, bg=CARD, fg=INK, font=('Segoe UI', 10, 'bold')).pack(side='right')
        c = tk.Canvas(parent, height=6, bg='#edf1ed', highlightthickness=0); c.pack(fill='x', pady=(3, 2)); return c

    def _fill(self, canvas, fraction, color):
        canvas.delete('all'); w = max(canvas.winfo_width(), 50); canvas.create_rectangle(0, 0, w * max(0., min(1., fraction)), 6, fill=color, width=0)

    def _smart_labels(self, s):
        texts = {'ac': ('❄ Кондиционер: вкл.', '❄ Кондиционер: выкл.'), 'doors': ('🚪 Двери: открыты', '🚪 Двери: авто'),
                 'curtains': ('🪟 Шторы: открыты', '🪟 Шторы: закрыты'), 'windows': ('🪟 Окна: открыты', '🪟 Окна: закрыты'),
                 'vacuum': ('🤖 Пылесос: работает', '🤖 Пылесос: на базе')}
        for key, b in self.smart_buttons.items():
            on = bool(s.get(key)); b.configure(text=texts[key][0 if on else 1], bg=ON_BG if on else OFF_BG, fg=GREEN if on else INK)

    def _send_text(self):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, 'end'); self.send('ai:text:' + text); self.root.focus_set()

    def title(self, parent, text): tk.Label(parent, text=text, bg=CARD, fg=MUTED, font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=16, pady=(10, 6))
    def button(self, parent, text, cmd, bg, fg, size=9): return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground='#d2e6d6', relief='flat', font=('Segoe UI', size, 'bold'), pady=6, cursor='hand2')

    # ---------------------------------------------------------------- API used by the controller
    def send(self, command): self.held = None; self.queue.append(command)

    def hold(self, direction, force=False):
        if not force and isinstance(self.root.focus_get(), tk.Entry):
            return  # arrows move the cursor while typing a question
        self.held = direction

    def release(self): self.held = None
    def close(self): self.held = None; self.queue.append('manual'); self.alive = False; self.root.destroy()
    def set_map(self, walls, furniture, dock): self.map = (walls, furniture, dock)

    def set_mics(self, mics):
        self.mics = list(mics); self.mic_choice['values'] = [name for _, name in self.mics]
        if self.mics: self.mic_choice.current(0)

    def _mic_selected(self):
        i = self.mic_choice.current()
        if 0 <= i < len(self.mics): self.send('ai:mic_device:%d' % self.mics[i][0])
    def ai_text(self, text): self.ai_reply.set(text) if self.alive else None

    def pump(self):
        if self.alive:
            try: self.root.update()
            except tk.TclError: self.alive = False

    def event(self, msg, kind='info'):
        if not self.alive: return
        self.journal.insert(0, (kind, msg)); del self.journal[300:]
        wanted = JOURNAL_FILTER[max(0, self.journal_choice.current())][1]
        if wanted is None or wanted == kind:
            self.logbox.insert(0, '%s %s' % (ICONS.get(kind, '·'), msg))
            if self.logbox.size() > 120: self.logbox.delete(120, 'end')

    def _refill_journal(self):
        wanted = JOURNAL_FILTER[max(0, self.journal_choice.current())][1]
        self.logbox.delete(0, 'end')
        for kind, msg in self.journal[:120]:
            if wanted is None or wanted == kind: self.logbox.insert('end', '%s %s' % (ICONS.get(kind, '·'), msg))

    # ---------------------------------------------------------------- map view
    def _transform(self, w, h):
        cx, cy, z = getattr(self, 'view', (0., 0., 1.))
        s = min((w - 12) / 10.2, (h - 12) / 8.2) * z
        return (lambda x: w / 2 + (x - cx) * s), (lambda y: h / 2 - (y - cy) * s), s

    def _to_world(self, px, py):
        c = self.canvas; w = max(c.winfo_width(), 300); h = max(c.winfo_height(), 150)
        cx, cy, _ = self.view; _, _, s = self._transform(w, h)
        return cx + (px - w / 2) / s, cy - (py - h / 2) / s

    def _zoom(self, k):
        cx, cy, z = self.view; self.view = (cx, cy, max(1., min(6., z * k))); self._redraw()

    def _set_view(self, view):
        self.view = view; self._redraw()

    def _map_motion(self, e):
        x, y = self._to_world(e.x, e.y); self.cursor_text.set('x %.2f, y %.2f м' % (x, y))

    def _map_click(self, e, add):
        point = tuple(round(v, 2) for v in self._to_world(e.x, e.y))
        self.picked = (self.picked + [point]) if add else [point]
        self.pick_text.set('Точка %.2f, %.2f' % point + ('; промежуточных: %d' % (len(self.picked) - 1) if len(self.picked) > 1 else ''))
        self._redraw()

    def _clear_picked(self):
        self.picked = []; self.pick_text.set('Щелчок по карте — точка, Shift+щелчок — промежуточная'); self._redraw()

    def _go_picked(self):
        if self.picked: self.send('goto_xy:' + ';'.join('%.2f,%.2f' % p for p in self.picked))

    def _redraw(self):
        if self._last_t is not None: self._draw_map(self._last_t)

    def _on(self, key):
        layers = getattr(self, 'layers', None)
        return True if layers is None else layers[key].get()

    def update(self, t):
        if not self.alive: return
        self.status.set(t['status']); self.sub.set(t['message'])
        self.resident_status.set(t.get('human_status', 'Человек не добавлен'))
        self.detect_info.set('Камера: ' + t.get('detect', 'выключено'))
        self.sim_rate_info.set(t.get('sim_rate_text', '1× — реальное время'))
        self.record_text.set('■ Остановить запись CSV' if t.get('recording') else '● Начать запись телеметрии CSV')
        for k, v in self.values.items(): v.set(t.get(k, '—'))
        for k, v in self.summary_vars.items(): v.set(t.get(k, '—'))
        self.pause_text.set('▶ Продолжить' if t.get('paused') else '⏸ Пауза')
        f = t.get('front_m', 2.); b = t.get('battery_pct', 100.)
        self.front_text.set('более 2 м' if f >= 1.99 else '%.2f м' % f); self.battery_text.set('%.0f %%' % b)
        self._fill(self.front_bar, f / 1.4, '#db8071' if f < .22 else '#5ca578'); self._fill(self.battery_bar, b / 100., '#db8071' if b < 15 else '#82b984')
        self._smart_labels(t.get('smart', {}))
        listening = t.get('ai_listening')
        self.mic_text.set('🔴 Микрофон слушает · выключить' if listening else '🎤 Включить микрофон')
        self.mic_button.configure(bg=RED if listening else GREEN)
        level = t.get('ai_level', 0.)
        self._fill(self.level_bar, level, '#5ca578' if level < .8 else '#db8071')
        self.ai_state.set('' if t.get('ai_ready') else 'Нет ключа Gemini: ИИ недоступен (см. gemini_key.txt)')
        for key in ('fridge', 'shopping'):
            items = list(t.get(key, []))
            lb, old = self._lists[key]
            if items != old:
                lb.delete(0, 'end')
                for item in items: lb.insert('end', item)
                self._lists[key] = (lb, items)
        recipe = t.get('recipe') or ''
        if recipe and recipe != self._recipe:
            self._recipe = recipe; self.recipe_box.configure(state='normal'); self.recipe_box.delete('1.0', 'end')
            self.recipe_box.insert('1.0', recipe); self.recipe_box.configure(state='disabled')
        self._last_t = t
        self._draw_map(t)

    def _draw_map(self, t):
        c = self.canvas; c.delete('all'); w = max(c.winfo_width(), 300); h = max(c.winfo_height(), 150)
        X, Y, s = self._transform(w, h)
        on = self._on
        def line(points, **kw):
            pts = []
            for x, y in points[-600:]: pts.extend((X(x), Y(y)))
            if len(pts) >= 4: c.create_line(*pts, **kw)
        if self.map:
            walls, furniture, dock = self.map
            if on('furniture'):
                for cx, cy, sx, sy in furniture:
                    c.create_rectangle(X(cx - sx / 2), Y(cy + sy / 2), X(cx + sx / 2), Y(cy - sy / 2), fill='#e2dccd', outline='')
            if on('plan'):
                for cx, cy, sx, sy, _ in walls:
                    c.create_rectangle(X(cx - sx / 2), Y(cy + sy / 2), X(cx + sx / 2), Y(cy - sy / 2), fill='#9aa89f', outline='')
                c.create_rectangle(X(dock[0] - .23), Y(dock[1] + .23), X(dock[0] + .23), Y(dock[1] - .23), outline=GREEN, width=2)
                for label, x, y in [('СПАЛЬНЯ',-2.1,3.65), ('ВАННАЯ',1.7,3.75), ('ТУАЛЕТ',4,3.75), ('ГОСТИНАЯ',-3.3,-3.75), ('КУХНЯ',3.1,-3.75)]:
                    c.create_text(X(x), Y(y), text=label, fill='#586b61', font=('Segoe UI', 7, 'bold'))
        if on('doors'):
            for hx, dw, angle, open_, _ in t.get('doors') or []:     # leaf from the hinge, as it is in the scene
                c.create_line(X(hx), Y(0), X(hx + dw * math.cos(angle)), Y(dw * math.sin(angle)), fill='#3d9a5f' if open_ else '#c2604f', width=3)
        if on('vacuum') and t.get('vac_dock'):
            vx, vy = t['vac_dock']; c.create_rectangle(X(vx - .18), Y(vy + .18), X(vx + .18), Y(vy - .18), outline='#29b6f6', width=2)
        if on('trace'): line(t.get('path', []), fill='#70ad86', width=2)
        if on('odom') if hasattr(self, 'layers') else self.show_odom.get(): line(t.get('odom_path') or [], fill='#aa6ac1', width=2, dash=(3, 3))
        if on('estimate'): line(t.get('est_path') or [], fill='#3aa0c8', width=2, dash=(5, 2))
        if on('map_est'): line(t.get('map_path') or [], fill='#9a5ac8', width=2, dash=(2, 2))
        route = t.get('route') or []
        p0 = t.get('pose')
        if on('goal') and route and p0:
            line([p0[:2]] + list(route), fill='#e0a33a', width=2, dash=(4, 3))
            c.create_oval(X(route[-1][0]) - 4, Y(route[-1][1]) - 4, X(route[-1][0]) + 4, Y(route[-1][1]) + 4, outline='#e0a33a', width=2)
        if on('goal'):
            for i, (px, py) in enumerate(getattr(self, 'picked', [])):   # points chosen on the map, not sent yet
                last = i == len(self.picked) - 1
                c.create_oval(X(px) - 5, Y(py) - 5, X(px) + 5, Y(py) + 5, outline='#e0a33a' if last else '#b88a3a', width=2, dash=None if last else (2, 2))
        if on('blocked'):
            for kx, ky, kr in t.get('known') or []:         # permanent obstacles known to the map (from the scenario)
                c.create_oval(X(kx - kr), Y(ky + kr), X(kx + kr), Y(ky - kr), fill='#c9b8a6', outline='#8a6d55', width=1)
            for bx, by, br in t.get('blocked') or []:      # spots where NOVA got stuck (temporary obstacles)
                c.create_oval(X(bx - br), Y(by + br), X(bx + br), Y(by - br), outline='#c2604f', width=2)
                c.create_line(X(bx) - 4, Y(by) - 4, X(bx) + 4, Y(by) + 4, fill='#c2604f', width=2)
                c.create_line(X(bx) - 4, Y(by) + 4, X(bx) + 4, Y(by) - 4, fill='#c2604f', width=2)
        vac = t.get('vacuum')
        if on('vacuum') and vac: c.create_oval(X(vac[0]) - 3, Y(vac[1]) - 3, X(vac[0]) + 3, Y(vac[1]) + 3, fill='#29b6f6', outline='')
        human = t.get('human')
        if on('human') and human:
            hx, hy = X(human[0]), Y(human[1]); c.create_oval(hx - 7, hy - 7, hx + 7, hy + 7, fill='#c2604f', outline='white', width=1)
            c.create_text(hx, hy, text='H', fill='white', font=('Segoe UI', 7, 'bold'))
        p = t.get('pose')
        if p and on('sensors'):
            # Each distance sensor: its direction and the measured distance (2 m = nothing in range).
            ca, sa = math.cos(p[2]), math.sin(p[2])
            for (sx, sy), yaw, value in t.get('sensors') or []:
                ox, oy = p[0] + ca * sx - sa * sy, p[1] + sa * sx + ca * sy; a = p[2] + yaw; d = min(value, 2.)
                colour = '#c2604f' if d < .3 else '#e0a33a' if d < .8 else '#9fc7ad'
                c.create_line(X(ox), Y(oy), X(ox + d * math.cos(a)), Y(oy + d * math.sin(a)), fill=colour, width=1, dash=None if d < 1.99 else (2, 3))
        if p and on('robot'):
            px, py = X(p[0]), Y(p[1]); c.create_oval(px - 7, py - 7, px + 7, py + 7, fill=GREEN, outline='white', width=1)
            c.create_text(px, py, text='R', fill='white', font=('Segoe UI', 7, 'bold'))
            c.create_line(px, py, px + 13 * math.cos(p[2]), py - 13 * math.sin(p[2]), fill=GREEN, width=2, arrow='last')
