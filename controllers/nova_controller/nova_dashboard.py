"""Native Tk control panel for the Webots controller; no browser or network."""
from collections import deque
import tkinter as tk
from tkinter import ttk

BG='#eef2ef'; CARD='#ffffff'; INK='#20312b'; MUTED='#71857b'; GREEN='#287b54'; RED='#a34942'

class Dashboard:
    def __init__(self):
        self.root=tk.Tk();self.root.title('NOVA | Пульт симуляции Webots');self.root.geometry('440x800+36+30');self.root.minsize(390,620);self.root.configure(bg=BG)
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.queue=deque();self.held=None;self.alive=True;self.values={};self.last_state=None
        self.root.bind('<FocusOut>',lambda e:self.release())
        self.root.bind('<KeyPress-Up>',lambda e:self.hold('forward'));self.root.bind('<KeyRelease-Up>',lambda e:self.release())
        self.root.bind('<KeyPress-Down>',lambda e:self.hold('back'));self.root.bind('<KeyRelease-Down>',lambda e:self.release())
        self.root.bind('<KeyPress-Left>',lambda e:self.hold('left'));self.root.bind('<KeyRelease-Left>',lambda e:self.release())
        self.root.bind('<KeyPress-Right>',lambda e:self.hold('right'));self.root.bind('<KeyRelease-Right>',lambda e:self.release())
        top=tk.Frame(self.root,bg=BG);top.pack(fill='x',padx=18,pady=(15,8))
        tk.Label(top,text='NOVA  /  ROBOTICS LAB',bg=BG,fg=GREEN,font=('Segoe UI',9,'bold')).pack(anchor='w')
        tk.Label(top,text='Пульт управления',bg=BG,fg=INK,font=('Segoe UI',19,'bold')).pack(anchor='w')
        tk.Label(top,text='Физика Webots · учебная модель',bg=BG,fg=MUTED,font=('Segoe UI',9)).pack(anchor='w')
        style=ttk.Style(self.root);style.theme_use('clam');style.configure('TNotebook',background=BG,borderwidth=0);style.configure('TNotebook.Tab',font=('Segoe UI',10,'bold'),padding=(15,8),background='#e0e9e2',foreground=INK);style.map('TNotebook.Tab',background=[('selected',CARD)])
        tabs=ttk.Notebook(self.root);tabs.pack(fill='both',expand=True,padx=14,pady=(4,14))
        drive=tk.Frame(tabs,bg=CARD);telemetry=tk.Frame(tabs,bg=CARD);tabs.add(drive,text='Управление');tabs.add(telemetry,text='Датчики и путь')
        self.status=tk.StringVar(value='ЗАГРУЗКА');self.sub=tk.StringVar(value='Ожидание запуска Webots')
        box=tk.Frame(drive,bg='#eaf5ed',padx=13,pady=10);box.pack(fill='x',padx=14,pady=(14,10))
        tk.Label(box,textvariable=self.status,bg='#eaf5ed',fg=GREEN,font=('Segoe UI',11,'bold')).pack(anchor='w')
        tk.Label(box,textvariable=self.sub,bg='#eaf5ed',fg=MUTED,font=('Segoe UI',9)).pack(anchor='w')
        self.title(drive,'ДВИЖЕНИЕ')
        pad=tk.Frame(drive,bg=CARD);pad.pack(pady=(0,6))
        for txt,cmd,row,col in [('▲','forward',0,1),('◀','left',1,0),('▼','back',1,1),('▶','right',1,2)]:
            b=tk.Button(pad,text=txt,width=6,height=1,bg='#eef5ef',fg=GREEN,relief='flat',font=('Segoe UI',11,'bold'),cursor='hand2');b.grid(row=row,column=col,padx=3,pady=3,ipady=3);b.bind('<ButtonPress-1>',lambda e,c=cmd:self.hold(c));b.bind('<ButtonRelease-1>',lambda e:self.release());b.bind('<Leave>',lambda e:self.release())
        actions=tk.Frame(drive,bg=CARD);actions.pack(fill='x',padx=14,pady=(0,6))
        self.button(actions,'▶ Автопоездка',lambda:self.send('auto'),GREEN,'white').pack(side='left',fill='x',expand=True,padx=(0,4))
        self.button(actions,'Ручной режим',lambda:self.send('manual'),'#eaf1ec',INK).pack(side='left',fill='x',expand=True,padx=(4,0))
        stop=tk.Frame(drive,bg=CARD);stop.pack(fill='x',padx=14)
        self.button(stop,'■ АВАРИЙНАЯ ОСТАНОВКА',lambda:self.send('estop'),RED,'white').pack(side='left',fill='x',expand=True,padx=(0,4))
        self.button(stop,'Снять',lambda:self.send('release'),'#f8e9e7',RED).pack(side='left')
        self.title(drive,'СЦЕНАРИИ')
        sc=tk.Frame(drive,bg=CARD);sc.pack(fill='x',padx=14)
        scenarios=[('Коробка впереди','box'),('Узкий проход','corridor'),('Движущийся человек','person'),('Низкий заряд','battery'),('Отказ датчика','fault'),('Газ · имитация','gas')]
        for i,(label,cmd) in enumerate(scenarios):self.button(sc,label,lambda c=cmd:self.send('scenario:'+c),'#f0f5f1',INK,9).grid(row=i//2,column=i%2,sticky='ew',padx=3,pady=3,ipady=1)
        sc.grid_columnconfigure(0,weight=1);sc.grid_columnconfigure(1,weight=1)
        bottom=tk.Frame(drive,bg=CARD);bottom.pack(fill='x',padx=14,pady=(8,0))
        self.button(bottom,'💡 Фонари',lambda:self.send('lights'),'#eaf1ec',INK).pack(side='left',fill='x',expand=True,padx=(0,4))
        self.button(bottom,'↺ Сбросить мир',lambda:self.send('scenario:room'),'#eaf1ec',INK).pack(side='left',fill='x',expand=True,padx=(4,0))
        self.record_text=tk.StringVar(value='● Начать запись телеметрии CSV')
        tk.Button(drive,textvariable=self.record_text,command=lambda:self.send('record'),bg='#eaf1ec',fg=GREEN,relief='flat',font=('Segoe UI',9,'bold'),pady=7,cursor='hand2').pack(fill='x',padx=14,pady=(7,0))
        tk.Label(drive,text='Кнопки движения нужно удерживать. Управление также\nработает стрелками в окне Webots или этого пульта.',bg=CARD,fg=MUTED,font=('Segoe UI',8),justify='left').pack(anchor='w',padx=17,pady=8)
        self.title(telemetry,'ТЕЛЕМЕТРИЯ')
        stats=tk.Frame(telemetry,bg=CARD);stats.pack(fill='x',padx=14)
        rows=[('front','Спереди'),('left','Слева'),('right','Справа'),('speed','Скорость по энкодерам'),('battery','Условный заряд'),('imu','IMU: крен / тангаж / курс'),('enc','Энкодеры лево / право'),('odom','Путь по одометрии'),('gps','Позиция в мире (GPS)'),('light','Освещённость'),('gas','Газ · имитация'),('camera','Камера')]
        for k,label in rows:
            row=tk.Frame(stats,bg=CARD);row.pack(fill='x',pady=1);tk.Label(row,text=label,bg=CARD,fg=MUTED,font=('Segoe UI',9)).pack(side='left');v=tk.StringVar(value='—');self.values[k]=v;tk.Label(row,textvariable=v,bg=CARD,fg=INK,font=('Segoe UI',9,'bold')).pack(side='right')
        self.title(telemetry,'ОДОМЕТРИЯ · ВИД СВЕРХУ')
        self.canvas=tk.Canvas(telemetry,width=380,height=105,bg='#f3f7f3',highlightthickness=0);self.canvas.pack(fill='x',padx=14)
        tk.Label(telemetry,text='Траектория по колёсным энкодерам; возможна ошибка\nот проскальзывания. GPS показывает положение в мире.',bg=CARD,fg=MUTED,font=('Segoe UI',8),justify='left').pack(anchor='w',padx=17,pady=5)
        self.title(telemetry,'ЖУРНАЛ')
        self.logbox=tk.Listbox(telemetry,height=5,bg='#f5f8f5',fg=INK,relief='flat',font=('Segoe UI',8),highlightthickness=0);self.logbox.pack(fill='both',expand=True,padx=14,pady=(0,14))

    def title(self,parent,text):tk.Label(parent,text=text,bg=CARD,fg=MUTED,font=('Segoe UI',8,'bold')).pack(anchor='w',padx=16,pady=(10,6))
    def button(self,parent,text,cmd,bg,fg,size=9):return tk.Button(parent,text=text,command=cmd,bg=bg,fg=fg,activebackground='#d2e6d6',relief='flat',font=('Segoe UI',size,'bold'),pady=6,cursor='hand2')
    def send(self,command):self.held=None;self.queue.append(command)
    def hold(self,direction):self.held=direction
    def release(self):self.held=None
    def close(self):self.held=None;self.queue.append('manual');self.alive=False;self.root.destroy()
    def pump(self):
        if self.alive:
            try:self.root.update()
            except tk.TclError:self.alive=False
    def event(self,msg):
        if not self.alive:return
        self.logbox.insert(0,msg)
        if self.logbox.size()>15:self.logbox.delete(15,'end')
    def update(self,t):
        if not self.alive:return
        self.status.set(t['status']);self.sub.set(t['message'])
        self.record_text.set('■ Остановить запись CSV' if t.get('recording') else '● Начать запись телеметрии CSV')
        for k,v in self.values.items():v.set(t.get(k,'—'))
        c=self.canvas;c.delete('all');w=max(c.winfo_width(),260);h=max(c.winfo_height(),100);scale=20
        c.create_line(w/2,8,w/2,h-8,fill='#d7e3d8',dash=(2,4));c.create_line(8,h/2,w-8,h/2,fill='#d7e3d8',dash=(2,4))
        path=t.get('path',[])
        if len(path)>1:
            pts=[]
            for x,y in path[-350:]:pts.extend((w/2+y*scale,h/2-x*scale))
            c.create_line(*pts,fill='#70ad86',width=2)
        if path:
            x,y=path[-1];px=w/2+y*scale;py=h/2-x*scale;c.create_oval(px-4,py-4,px+4,py+4,fill=GREEN,outline='white',width=1)
