# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Fisch desktop controller. Start with python fisch.py on Windows."""
import os
# Before the libraries load: more threads would double the work without being any faster here,
# and take that from the game.
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from collections import deque
import ctypes
from dataclasses import asdict
import json
from pathlib import Path
import sys
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import cv2 as cv
import numpy as np
from PIL import Image, ImageTk
import win32api
import win32con as keys
import win32gui as gui

import appraise
from calibrate import Calibration
from changes import since
import desktop
from fishing import Settings
from guides import Notice, ReelOverlay, draw_guides, MINT, FISH, BORDER
from problem import Recorder, SECONDS, WEBHOOK, save_appraisal, send
from profiles import CATALOG, NOTES, PREFIX, base_fraction, profile_type, rod_name, wiki_page
from updater import VERSION, UpdateFeed, app_folder, version_key


CONFIG = app_folder()/'rods.json'
# Kept outside the app folder, so it stays on this PC when someone shares theirs.
PLACE = Path(os.environ['LOCALAPPDATA'])/'kana macro'/'window.json'
# How large this PC draws the game's parts, measured while fishing.
SIZES = PLACE.with_name('sizes.json')
AUTO = 'Automatic'
PAPER, INK, SLATE = '#eef5f7', '#09354a', '#426877'
SEA = '#006d70'


# Setting, name and what the macro does for it.
MINIGAMES = (('soul_judgement','Soul Judgement (Black Fairy)','Presses when the line crosses the middle of the knife.'),
             ('parry','Parry (Oppressor)','Moves the bar to where the ball lands and presses in time, twice.'),
             ('falling_notes',"Falling notes (Pinion's Aria)",'Catches the notes with the bar, then goes back to the fish. It needs no key.'),
             ('dodge','Dodge slashes (MiguRod)','Moves the bar out of the way of each "!" before it hits. It needs no key.'),
             ('counterattack','Counterattack (MiguRod)','Presses when the white line crosses the middle of the meter.'),
             ('lullaby','Metronome (Lullaby)','Hits every mark it can, for progress and the buff. Off, it presses on a mark only to steer.'))
# Minigames that press a key: the setting that moves the press, its name and limits.
PRESS_LATER = dict(soul_judgement=('soul_ms','Press later by (ms) for Soul Judgement',-150,150),
                   parry=('parry_ms','Press later by (ms) for Parry',-100,100),
                   counterattack=('counter_ms','Press later by (ms) for Counterattack',-150,150),
                   lullaby=('lullaby_ms','Press later by (ms) for Metronome',-100,100))
# What a hotkey can do, and its key unless the player picks another.
HOTKEYS = dict(start=('Start fishing',keys.VK_F8),preview=('Preview',None),
               scan=('Scan reel',None),arrows=('Arrows on / off',None),appraise=('Appraising on / off',keys.VK_F4))
# These have a fixed job here or in the game, or can't be a hotkey alone.
RESERVED = {keys.VK_F2:'adjusts the brake',keys.VK_F3:'adjusts the brake',keys.VK_F6:'opens the manual selection',
            keys.VK_F10:'stops fishing',keys.VK_RETURN:'presses SHAKE',0xDC:'switches navigation',
            ord('1'):'equips the rod',**dict.fromkeys((keys.VK_SHIFT,keys.VK_CONTROL,keys.VK_MENU,keys.VK_LWIN,
            keys.VK_RWIN,keys.VK_CAPITAL),"can't be used alone")}


def key_name(code):
    """What the keyboard calls this key, such as F8 or Num 5."""
    if code is None:
        return 'None'
    place = ctypes.windll.user32.MapVirtualKeyW(code,0)
    text = ctypes.create_unicode_buffer(40)
    # Arrows, Insert to Page Down and a few more share places with the number pad.
    extended = 0x21<=code<=0x28 or code in (0x2D,0x2E,0x6F,0x90)
    ctypes.windll.user32.GetKeyNameTextW(place<<16 | extended<<24,text,40)
    return text.value.title() or f'Key {code}'


def read_hotkeys(saved, seen=VERSION):
    """The player's keys. Anything odd in the file falls back to the default."""
    if isinstance(saved,dict) and saved.get('appraise') is None and (seen is None or version_key(seen)<(1,0,16)):
        # Appraising had no key then, and every settings file says so.
        saved = {name:code for name,code in saved.items() if name!='appraise'}
    found = {}
    for name,(_,default) in HOTKEYS.items():
        code = saved.get(name,default) if isinstance(saved,dict) else default
        fine = code is None or type(code) is int and 7<code<255 and code not in RESERVED
        found[name] = code if fine and (code is None or code not in found.values()) else None if fine else default
    return found


def label(parent, text, size=10, bold=False, **kw):
    return tk.Label(parent, text=text, font=('Segoe UI', size, 'bold' if bold else 'normal'),
                    bg=PAPER, fg=INK, anchor='w', **kw)


def button(parent, text, command, bg='#d6e7eb', fg=INK):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                     activebackground='#acdcd7', activeforeground=INK, cursor='hand2',
                     font=('Segoe UI',10,'bold'), relief='flat', bd=0, padx=14, pady=7)


def restore_place(root):
    """Open where the window was last closed, if a monitor still shows that spot."""
    try:
        x,y = map(int,json.loads(PLACE.read_text(encoding='utf-8')))
    except (OSError,ValueError,TypeError):
        return
    # The title bar must be reachable to drag the window.
    root.update_idletasks()
    if win32api.MonitorFromPoint((x+root.winfo_reqwidth()//2,y+15),keys.MONITOR_DEFAULTTONULL):
        root.geometry(f'+{x}+{y}')


def read_sizes():
    try:
        saved = json.loads(SIZES.read_text(encoding='utf-8'))
        return {str(window):{str(part):float(size) for part,size in found.items() if .2<float(size)<8}
                for window,found in saved.items()}
    except (OSError,ValueError,TypeError,AttributeError):
        return {}


def save_sizes(sizes):
    try:
        SIZES.parent.mkdir(parents=True,exist_ok=True)
        SIZES.write_text(json.dumps(sizes),encoding='utf-8')
    except OSError:
        pass


def remember_place(root):
    # A minimized window reports a place far off the screen.
    if root.state()!='normal':
        return
    try:
        PLACE.parent.mkdir(parents=True,exist_ok=True)
        PLACE.write_text(json.dumps([root.winfo_x(),root.winfo_y()]),encoding='utf-8')
    except OSError:
        pass


class SendReport(simpledialog.Dialog):
    """Ask before anything leaves this PC. `note` stays None unless they click Send."""
    note = None

    def body(self, frame):
        tk.Label(frame,text='Send this report to kana?\n\nIt has pictures of your game, which can show your '
                 'Roblox name and the chat.\n\nYour name, and what went wrong:',justify='left',
                 wraplength=380,font=('Segoe UI',10)).pack(anchor='w')
        self.entry = tk.Entry(frame,width=54,font=('Segoe UI',10))
        self.entry.pack(fill='x',pady=(6,0))
        return self.entry

    def buttonbox(self):
        # Enter does not send, since it is also the key that presses SHAKE.
        row = tk.Frame(self)
        button(row,'Send',self.ok,SEA,'white').pack(side='left',padx=(0,8))
        button(row,"Don't send",self.cancel).pack(side='left')
        row.pack(pady=12)
        self.bind('<Escape>',self.cancel)

    def apply(self):
        self.note = self.entry.get().strip()


class App:
    def __init__(self, root):
        self.root = root
        root.title('kana macro')
        root.iconbitmap(default=str(Path(__file__).with_name('kana.ico')))
        root.configure(bg=PAPER)
        root.resizable(False, False)
        self.worker = self.armed = None
        self.stop = threading.Event()
        self.updates = deque(maxlen=1)
        self.guide_updates = deque(maxlen=1)
        self.next_guide = self.next_shield = 0
        self.update_messages = deque()
        self.updating = False
        self.found = None   # An update that the check at the start found, until the player can be asked.
        self.closed = False
        self.overlay = ReelOverlay()
        self.notice = Notice()
        self.notice_ends = None
        self.binding = None   # The hotkey waiting for its new key.
        self.previous_keys = set()
        self.preview = False
        self.scanning = False
        self.recording = False
        self.appraising = False
        self.report_file = None
        self.failed_appraisal = None
        self.learned = None
        self.last_lock = None
        self.shown = None   # What the picture in the window shows: a reel or a message.
        self.end_message = ''
        self.profiles = {}
        saved = {}
        if CONFIG.exists():
            saved = json.loads(CONFIG.read_text(encoding='utf-8'))
            self.profiles = saved['profiles']
        self.scans = saved.get('scans',[])
        self.hotkeys = read_hotkeys(saved.get('hotkeys'),saved.get('seen'))
        self.arrows = tk.BooleanVar(value=saved.get('arrows',True))
        self.auto_update = tk.BooleanVar(value=saved.get('auto_update') is not False)
        # Start existing installations in Automatic once. An explicit
        # choice in Profiles still pins that selection on later launches.
        self.profile = tk.StringVar(value=saved.get('active', AUTO) if saved.get('profile_choice') else AUTO)
        self.values = {}
        for key, default in asdict(Settings()).items():
            kind = tk.BooleanVar if isinstance(default,bool) else tk.StringVar
            self.values[key] = kind(value=saved.get('settings',{}).get(key,default))
        plan = saved.get('appraise')
        plan = plan if isinstance(plan,dict) else {}
        self.appraise_method = tk.StringVar(value=appraise.NPC if plan.get('method')==appraise.NPC else appraise.INVENTORY)
        self.appraise_tries = tk.StringVar(value=plan.get('tries',100))
        self.appraise_endless = tk.BooleanVar(value=plan.get('endless') is True)
        self.wanted = {name for name in appraise.NAMES if name in str(plan.get('wanted'))}
        self.live_brake_ms = Settings().brake_ms
        self.values['brake_ms'].trace_add('write',self.update_brake)
        self.update_brake()
        style = ttk.Style(root)
        style.configure('Rod.Treeview',font=('Segoe UI',10),rowheight=27,
                        background='white',foreground=INK,fieldbackground='white')
        style.map('Rod.Treeview',background=[('selected',SEA)],foreground=[('selected','white')])
        style.configure('Rod.TNotebook.Tab',font=('Segoe UI',10,'bold'),padding=(18,6))
        self.tabs = ttk.Notebook(root,style='Rod.TNotebook')
        self.tabs.pack(fill='both',expand=True,padx=10,pady=10)
        self.tracker_tab = tk.Frame(self.tabs,bg=PAPER)
        self.library = tk.Frame(self.tabs,bg=PAPER)
        self.shake_tab = tk.Frame(self.tabs,bg=PAPER)
        self.tabs.add(self.tracker_tab,text='Tracker')
        self.tabs.add(self.shake_tab,text='Shake')
        self.minigame_tab = tk.Frame(self.tabs,bg=PAPER)
        self.tabs.add(self.minigame_tab,text='Minigames')
        self.tabs.add(self.library,text='Profiles')
        self.appraise_tab = tk.Frame(self.tabs,bg=PAPER)
        self.tabs.insert(self.library,self.appraise_tab,text='Appraising')
        self.settings_tab = tk.Frame(self.tabs,bg=PAPER)
        self.tabs.add(self.settings_tab,text='Settings')
        body = tk.Frame(self.tracker_tab, bg=PAPER)
        body.pack(padx=18,pady=14,fill='both')
        header = tk.Frame(body,bg=PAPER)
        header.pack(fill='x')
        label(header,'kana macro',19,True).pack(side='left')
        self.update_button = button(header,'Check for updates',self.check_updates)
        self.update_button.pack(side='right',padx=(10,0))
        self.stats = label(header,'Fisch',10,True)
        self.stats.pack(side='right')
        self.graph = tk.Canvas(body, width=475, height=168, bg=INK, highlightthickness=0)
        self.graph.pack(fill='x',pady=(12,8))
        self.graph.create_text(238,52,text='Scan reel learns a design it does not know',
                               fill='white',font=('Segoe UI',11,'bold'))
        self.graph.create_text(238,80,text='Keep fishing manually until the bar moves.',
                               fill='#b5d7e1',font=('Segoe UI',10))
        for x,text,color in ((95,'Fish',FISH),(237,'Catch width',MINT),(380,'Borders',BORDER)):
            self.graph.create_text(x,122,text=text,fill=color,font=('Segoe UI',10,'bold'))
        self.status = label(body,'Ready. Keep your rod in slot 1 and face open water.',10,True,
                            wraplength=465,justify='left')
        self.status.pack(fill='x',pady=(0,12))
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x')
        label(row,'Rod',10,True).pack(side='left')
        self.picker = ttk.Combobox(row,state='readonly',values=self.shortcuts(),
                                   textvariable=self.profile,font=('Segoe UI',10),width=22)
        self.picker.bind('<<ComboboxSelected>>',lambda event:self.choose(self.profile.get()))
        self.picker.pack(side='left',padx=10,fill='x',expand=True)
        button(row,'Load image',self.load).pack(side='right')
        label(body,'One profile works for the same reel design at different bar widths.',9).pack(
            anchor='w',pady=(4,12))
        checks = tk.Frame(body,bg=PAPER)
        checks.pack(fill='x')
        for key, title in [('auto_equip','Equip slot 1'),('cast','Auto cast')]:
            tk.Checkbutton(checks,text=title,variable=self.values[key],bg=PAPER,fg=INK,
                           activebackground=PAPER,font=('Segoe UI',10,'bold')).pack(side='left',padx=(0,14))
        self.arrows_box = tk.Checkbutton(checks,text='Arrows',variable=self.arrows,command=self.save,
                                         bg=PAPER,fg=INK,activebackground=PAPER,
                                         font=('Segoe UI',10,'bold'))
        self.arrows_box.pack(side='right')
        options = tk.Frame(body,bg=PAPER)
        options.pack(fill='x',pady=10)
        self.fields = [('cast_ms','Cast hold (ms)',50,3000),('brake_ms','Brake lead (ms)',0,350),
                       ('wait_s','Bite timeout (s)',5,300),('reset_ms','Recast delay (ms)',0,20000)]
        for i,(key,title,lo,hi) in enumerate(self.fields):
            self.number(options,i,key,title,lo,hi,5 if key in ('brake_ms','wait_s') else 50)
        actions = tk.Frame(body,bg=PAPER)
        actions.pack(fill='x',pady=(6,8))
        self.start_button = button(actions,'Start fishing',lambda: self.toggle(False),SEA,'white')
        self.start_button.pack(side='left',fill='x',expand=True)
        self.view_button = button(actions,'Preview',lambda: self.toggle(True))
        self.view_button.pack(side='left',padx=(10,0))
        self.scan_button = button(actions,'Scan reel',lambda: self.toggle(True,True))
        self.scan_button.pack(side='left',padx=(10,0))
        bottom = tk.Frame(body,bg=PAPER)
        bottom.pack(fill='x')
        label(bottom,'F2 / F3 adjust brake by 5 ms.\nF10 or leaving Roblox stops fishing.',9,justify='left').pack(side='left')
        self.report_button = button(bottom,'Report a problem',self.report_problem)
        self.report_button.pack(side='right')
        self.build_shake()
        self.build_minigames()
        self.build_appraise()
        self.build_library()
        self.build_settings()
        restore_place(root)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(25,self.poll)
        # Without settings the macro is new here, not updated.
        news = since(saved.get('seen')) if saved else []
        if news:
            root.after(300,self.show_changes,news)
        if self.auto_update.get():
            root.after(1000,self.check_updates,True)

    def show_changes(self, news):
        """Once after an update. The macro can be used while this is open."""
        window = tk.Toplevel(self.root,bg=PAPER)
        window.title("What's new")
        window.resizable(False,False)
        window.transient(self.root)
        window.geometry(f'+{self.root.winfo_x()+30}+{self.root.winfo_y()+70}')
        body = tk.Frame(window,bg=PAPER)
        body.pack(padx=20,pady=(6,14))
        # More than these would not fit on a laptop's screen.
        for version,items in news[:3]:
            label(body,f'kana macro {version}',13,True).pack(anchor='w',pady=(10,4))
            for item in items:
                row = tk.Frame(body,bg=PAPER)
                row.pack(anchor='w',pady=2)
                label(row,'•').pack(side='left',anchor='n')
                label(row,item,wraplength=390,justify='left').pack(side='left',padx=(4,0))
        if len(news)>3:
            label(body,'Older changes are listed with the releases on GitHub.',9).pack(anchor='w',pady=(10,0))
        button(body,'OK',window.destroy,SEA,'white').pack(pady=(16,0))
        window.bind('<Escape>',lambda _:window.destroy())
        try:
            self.save()   # Notes that these have been shown.
        except OSError:
            pass

    def shortcuts(self):
        choices = [AUTO,*self.profiles]
        if rod_name(self.profile.get()):
            choices.append(self.profile.get())
        return choices

    def build_settings(self):
        body = tk.Frame(self.settings_tab,bg=PAPER)
        body.pack(padx=18,pady=14,fill='both')
        label(body,'Settings',17,True).pack(anchor='w',pady=(0,10))
        tk.Checkbutton(body,text='Check for updates when kana macro opens',variable=self.auto_update,command=self.save,
                       bg=PAPER,fg=INK,activebackground=PAPER,font=('Segoe UI',10,'bold')).pack(anchor='w')
        label(body,'It asks before it installs anything.',9).pack(anchor='w',padx=(22,0))
        label(body,'Hotkeys',13,True).pack(anchor='w',pady=(18,6))
        table = tk.Frame(body,bg=PAPER)
        table.pack(fill='x')
        table.columnconfigure(0,weight=1)
        self.key_buttons = {}
        for i,(name,(title,_)) in enumerate(HOTKEYS.items()):
            label(table,title,10,True).grid(row=i,column=0,sticky='w',pady=5)
            self.key_buttons[name] = button(table,'',lambda name=name:self.wait_for_key(name))
            self.key_buttons[name].config(width=14)
            self.key_buttons[name].grid(row=i,column=1,padx=8,pady=3)
            button(table,'Remove',lambda name=name:self.bind_key(name,None)).grid(row=i,column=2)
        self.key_help = label(body,'',9,wraplength=465,justify='left')
        self.key_help.pack(anchor='w',pady=(12,0))
        label(body,'These work while Roblox is in front. F10 always stops, F2 and F3 adjust the brake, and F6 opens '
              'the manual selection.',9,wraplength=465,justify='left').pack(anchor='w',pady=(8,0))
        label(body,'kana macro is made by kana (daunt404). © 2026\ngithub.com/daunt404/kana-fisch\n'
              'Free to share under the GNU GPL 3.0, without warranty.',9,justify='left').pack(
            anchor='w',pady=(18,0))
        self.root.bind('<KeyPress>',self.key_pressed,add=True)
        self.tabs.bind('<<NotebookTabChanged>>',lambda _:self.show_hotkeys(),add=True)
        self.show_hotkeys()

    def with_key(self,text,name):
        code = self.hotkeys[name]
        return text if code is None else f'{text}    {key_name(code)}'

    def appraise_stop_key(self):
        return key_name(self.hotkeys['appraise'] or keys.VK_F10)

    def show_hotkeys(self,message='Click a key to change it.'):
        self.binding = None
        for name,widget in self.key_buttons.items():
            widget.config(text=key_name(self.hotkeys[name]))
        self.key_help.config(text=message)
        if not (self.worker or self.armed):
            self.start_button.config(text=self.with_key('Start fishing','start'))
        self.view_button.config(text=self.with_key('Preview','preview'))
        self.scan_button.config(text=self.with_key('Scan reel','scan'))
        self.arrows_box.config(text=self.with_key('Arrows','arrows'))
        if not (self.worker or self.armed):
            self.appraise_button.config(text=self.with_key('Start appraising','appraise'))
        else:
            self.appraise_button.config(text=f'Stop    {self.appraise_stop_key()}')

    def wait_for_key(self,name):
        self.show_hotkeys(f'Press the new key for {HOTKEYS[name][0]}. Esc cancels.')
        self.binding = name
        self.key_buttons[name].config(text='Press a key…')
        self.root.focus_set()

    def key_pressed(self,event):
        if not self.binding:
            return
        name,code = self.binding,event.keycode
        # It is still down. Don't take it for a use of the new hotkey.
        self.previous_keys.add(code)
        if code==keys.VK_ESCAPE:
            self.show_hotkeys()
        elif code in RESERVED or not 7<code<255:
            self.key_help.config(text=f'{key_name(code)} {RESERVED.get(code,"does not work here")}. Press another key.')
        else:
            self.bind_key(name,code)
        return 'break'

    def bind_key(self,name,code):
        message = f'{HOTKEYS[name][0]} has no hotkey now.' if code is None else f'{HOTKEYS[name][0]} is now {key_name(code)}.'
        for other,used in self.hotkeys.items():
            if code is not None and used==code and other!=name:
                self.hotkeys[other] = None
                message += f' {HOTKEYS[other][0]} no longer has a hotkey.'
        self.hotkeys[name] = code
        self.save()
        self.show_hotkeys(message)

    def notify(self,text):
        """Tell the player something while the game is in front."""
        if self.notice_ends:
            self.root.after_cancel(self.notice_ends)
        try:
            self.notice.say(text)
        except Exception:
            return   # The status line says the same.
        self.notice_ends = self.root.after(6000,self.notice.hide)

    def update_brake(self,*_):
        value = self.values['brake_ms'].get()
        if value.isdecimal() and len(value)<=4 and int(value)<=350:
            self.live_brake_ms = int(value)

    def number(self,parent,column,key,title,lo,hi,step):
        parent.columnconfigure(column,weight=1)
        label(parent,title,9).grid(row=0,column=column,sticky='w')
        ttk.Spinbox(parent,textvariable=self.values[key],from_=lo,to=hi,width=9,increment=step,
                    font=('Segoe UI',10)).grid(row=1,column=column,sticky='w',pady=3)

    def build_shake(self):
        body = tk.Frame(self.shake_tab,bg=PAPER)
        body.pack(padx=18,pady=14,fill='both')
        label(body,'Shake',17,True).pack(anchor='w')
        tk.Checkbutton(body,text='Press SHAKE for me',variable=self.values['shake'],command=self.save,
                       bg=PAPER,fg=INK,activebackground=PAPER,
                       font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(10,12))
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x')
        label(row,'Press it with',10,True).pack(side='left')
        method = ttk.Combobox(row,state='readonly',values=('Mouse','Navigation'),width=14,
                              textvariable=self.values['shake_method'],font=('Segoe UI',10))
        method.bind('<<ComboboxSelected>>',lambda _:self.choose_shake())
        method.pack(side='left',padx=10)
        label(body,'Enter key (Navigation only)',10,True).pack(anchor='w',pady=(18,6))
        options = tk.Frame(body,bg=PAPER)
        options.pack(fill='x')
        self.shake_fields = [('enter_ms','Wait between presses (ms)',10,1000),
                             ('enter_count','Presses at once',1,10)]
        for i,(key,title,lo,hi) in enumerate(self.shake_fields):
            self.number(options,i,key,title,lo,hi,10 if key=='enter_ms' else 1)
        label(body,'A shorter wait presses faster. With more presses at once, it taps Enter that many '
              'times in a row before each wait. Changes count from the next start.',9,
              wraplength=465,justify='left').pack(anchor='w',pady=(8,0))

    def build_minigames(self):
        body = tk.Frame(self.minigame_tab,bg=PAPER)
        body.pack(padx=18,pady=14,fill='both')
        label(body,'Minigames',17,True).pack(anchor='w',pady=(0,4))
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x',pady=(6,0))
        label(row,'Key to press',10,True).pack(side='left')
        choice = ttk.Combobox(row,state='readonly',values=tuple(desktop.SPECIAL),width=14,
                              textvariable=self.values['special_key'],font=('Segoe UI',10))
        choice.bind('<<ComboboxSelected>>',lambda _:self.save())
        choice.pack(side='left',padx=10)
        label(body,"Right click works with the game's normal settings. If it doesn't for you, choose the one set as "
              'Special Action Keybind in Fisch.',9,wraplength=465,justify='left').pack(anchor='w',pady=(4,0))
        for key,title,text in MINIGAMES:
            row = tk.Frame(body,bg=PAPER)
            row.pack(fill='x',pady=(10,0))
            tk.Checkbutton(row,text=title,variable=self.values[key],command=self.save,
                           bg=PAPER,fg=INK,activebackground=PAPER,
                           font=('Segoe UI',10,'bold')).pack(side='left')
            if key in PRESS_LATER:
                name,_,lo,hi = PRESS_LATER[key]
                ttk.Spinbox(row,textvariable=self.values[name],from_=lo,to=hi,width=5,increment=5,
                            font=('Segoe UI',10)).pack(side='right')
                label(row,'Press later by (ms)',9).pack(side='right',padx=(0,8))
            label(body,text,9,wraplength=440,justify='left').pack(anchor='w',padx=(22,0))
        label(body,'If it presses too early, raise the number, and if too late, lower it. Below 0 it presses '
              'earlier than usual. Try steps of 20.',9,wraplength=465,justify='left').pack(anchor='w',pady=(16,0))
        label(body,'With a switch off, the macro still reels and leaves that part to you. '
              'Changes count from the next start.',9,
              wraplength=465,justify='left').pack(anchor='w',pady=(16,0))

    def build_appraise(self):
        body = tk.Frame(self.appraise_tab,bg=PAPER)
        body.pack(padx=18,pady=14,fill='both')
        label(body,'Appraising',17,True).pack(anchor='w')
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x',pady=(10,8))
        label(row,'Appraise at',10,True).pack(side='left')
        method = ttk.Combobox(row,state='readonly',values=(appraise.INVENTORY,appraise.NPC),width=20,
                              textvariable=self.appraise_method,font=('Segoe UI',10))
        method.bind('<<ComboboxSelected>>',lambda _:self.save())
        method.pack(side='left',padx=10)
        self.tries_box = ttk.Spinbox(row,textvariable=self.appraise_tries,from_=1,to=99999,width=7,increment=10,
                                     font=('Segoe UI',10))
        self.tries_box.pack(side='right')
        label(row,'Most tries',10,True).pack(side='right',padx=6)
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x')
        tk.Checkbutton(row,text='Keep trying until I get it',variable=self.appraise_endless,command=self.choose_endless,
                       bg=PAPER,fg=INK,activebackground=PAPER,font=('Segoe UI',10,'bold')).pack(side='left')
        key,title,lo,hi = self.confirm_field = 'confirm_ms','Wait before Confirm (ms)',50,2000
        ttk.Spinbox(row,textvariable=self.values[key],from_=lo,to=hi,width=7,increment=50,
                    font=('Segoe UI',10)).pack(side='right')
        label(row,title,10,True).pack(side='right',padx=6)
        self.tries_box.config(state='disabled' if self.appraise_endless.get() else 'normal')
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x',pady=(8,6))
        label(row,'Stop at one of these (click to choose)',10,True).pack(side='left')
        self.goal_query = tk.StringVar()
        ttk.Entry(row,textvariable=self.goal_query,font=('Segoe UI',10),width=16).pack(side='right')
        label(row,'Search',10).pack(side='right',padx=6)
        self.goal_query.trace_add('write',lambda *_:self.show_wanted())
        panel = tk.Frame(body,bg=PAPER)
        panel.pack(fill='both',expand=True)
        self.goals = ttk.Treeview(panel,columns=('on','name','chance','worth','when'),show='headings',
                                  selectmode='browse',height=9,style='Rod.Treeview')
        for key,title,width in (('on','',30),('name','Mutation',150),('chance','Chance per try',110),
                                ('worth','Value',70),('when','When',90)):
            anchor = 'w' if key=='name' else 'center'
            self.goals.heading(key,text=title,anchor=anchor)
            self.goals.column(key,width=width,anchor=anchor,stretch=key=='name')
        for when,rows in (('Always',appraise.ALWAYS),('In its event',appraise.EVENT)):
            for name,chance,worth in rows:
                self.goals.insert('','end',iid=name,values=('',name,'?' if chance is None else f'{chance:f}'.rstrip('0')+'%'
                                  if chance<1 else f'{chance}%','?' if worth is None else f'{worth:g}×',when))
        scroll = ttk.Scrollbar(panel,orient='vertical',command=self.goals.yview)
        self.goals.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        self.goals.pack(fill='both',expand=True)
        self.goals.bind('<ButtonRelease-1>',lambda e:self.want(self.goals.identify_row(e.y)))
        self.goals.bind('<space>',lambda _:self.want(self.goals.focus()))
        self.odds = label(body,'',9,True,wraplength=465,justify='left')
        self.odds.pack(fill='x',pady=(6,4))
        actions = tk.Frame(body,bg=PAPER)
        actions.pack(fill='x')
        self.appraise_button = button(actions,'Start appraising',lambda:self.toggle(False,appraising=True),SEA,'white')
        self.appraise_button.pack(side='left',fill='x',expand=True)
        button(actions,'Clear choice',lambda:self.want(None)).pack(side='right',padx=(8,0))
        self.appraise_status = label(body,'',10,True,wraplength=465,justify='left')
        self.appraise_status.pack(fill='x',pady=(8,0))
        label(body,'Hold the fish first. For the inventory, search for it there so it shows. For the NPC, stand next to '
              'him. Every try costs C$ and replaces the mutation the fish has. Its hotkey or F10 stops.',9,
              wraplength=465,justify='left').pack(anchor='w',pady=(6,0))
        self.show_wanted()

    def choose_endless(self):
        self.tries_box.config(state='disabled' if self.appraise_endless.get() else 'normal')
        self.save()

    def want(self,name):
        """Choose a mutation or take it back. None takes back all."""
        if name is None:
            self.wanted.clear()
        elif name:
            self.wanted ^= {name}
        self.show_wanted()
        self.save()

    def show_wanted(self):
        query = self.goal_query.get().strip().casefold()
        for name in appraise.NAMES:
            self.goals.set(name,'on','✔' if name in self.wanted else '')
            if query in name.casefold():
                self.goals.move(name,'','end')
            else:
                self.goals.detach(name)
        # Events that are not running make this too high.
        chance = sum(row[1] or 0 for row in appraise.ALWAYS+appraise.EVENT if row[0] in self.wanted)
        text = f'{len(self.wanted)} chosen' if self.wanted else 'Nothing chosen yet.'
        if chance:
            text += f'. About 1 in {round(100/chance):,} tries gets one'
            text += ', if its event is on.' if self.wanted & {row[0] for row in appraise.EVENT} else '.'
        self.odds.config(text=text)

    def choose_shake(self):
        self.save()
        if self.values['shake_method'].get()=='Mouse':
            messagebox.showinfo('SHAKE','Hide the rest of the game UI first, so nothing gets in the way of SHAKE.\n\n'
                                'In Roblox, click the three dots at the top right, then the camera icon.',
                                parent=self.root)

    def build_library(self):
        body = tk.Frame(self.library,bg=PAPER)
        body.pack(padx=18,pady=14,fill='both',expand=True)
        top = tk.Frame(body,bg=PAPER)
        top.pack(fill='x')
        label(top,'Rod profiles',17,True).pack(side='left')
        self.count = label(top,'',9,True)
        self.count.pack(side='right')
        self.active = label(body,'',10,True)
        self.active.pack(fill='x',pady=(0,10))
        row = tk.Frame(body,bg=PAPER)
        row.pack(fill='x',pady=(0,8))
        label(row,'Search',10,True).pack(side='left')
        self.query = tk.StringVar()
        self.search = ttk.Entry(row,textvariable=self.query,font=('Segoe UI',11),width=18)
        self.search.pack(side='left',fill='x',expand=True,padx=8)
        self.group = ttk.Combobox(row,state='readonly',font=('Segoe UI',10),width=15,
            values=('All profiles','My profiles','Gallery','Standard','Custom · scan','Special rules','Obtainable'))
        self.group.current(0)
        self.group.pack(side='right')
        panel = tk.Frame(body,bg=PAPER)
        panel.pack(fill='both',expand=True)
        self.tree = ttk.Treeview(panel,columns=('name','type','width'),show='headings',
                                 selectmode='browse',height=9,style='Rod.Treeview')
        for key,title,width in [('name','Rod',220),('type','Tracking',119),('width','Base bar',92)]:
            anchor = 'center' if key=='width' else 'w'
            self.tree.heading(key,text=title,anchor=anchor)
            self.tree.column(key,width=width,minwidth=60,anchor=anchor,stretch=key=='name')
        scroll = ttk.Scrollbar(panel,orient='vertical',command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        self.tree.pack(fill='both',expand=True)
        self.detail = label(body,'',9,wraplength=465,justify='left',height=3)
        self.detail.pack(fill='x',pady=(6,4))
        actions = tk.Frame(body,bg=PAPER)
        actions.pack(fill='x')
        self.use = button(actions,'Use profile',self.use_selected,SEA,'white')
        self.use.pack(side='left',fill='x',expand=True)
        self.wiki = button(actions,'Rod wiki',lambda:self.source(False))
        self.wiki.pack(side='left',padx=8)
        self.remove = button(actions,'Remove',self.remove_selected)
        self.remove.pack(side='left',padx=(0,8))
        self.gallery = button(actions,'View UI',lambda:self.source(True))
        self.gallery.pack(side='right')
        self.query.trace_add('write',lambda *_:self.refresh_profiles())
        self.group.bind('<<ComboboxSelected>>',lambda _:self.refresh_profiles())
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.describe())
        self.tree.bind('<Double-1>',lambda e:self.use_selected() if self.tree.identify_row(e.y) else None)
        self.tree.bind('<Return>',lambda _:self.use_selected())
        self.search.bind('<Return>',lambda _:self.use_selected())
        self.tabs.bind('<<NotebookTabChanged>>',lambda _:self.refresh_profiles())
        self.refresh_profiles()

    def refresh_profiles(self):
        self.active.config(text='Active   '+self.profile.get())
        query,group = self.query.get().strip().casefold(),self.group.get()
        self.tree.delete(*self.tree.get_children())
        self.entries = {}
        def add(key,name,kind,width):
            if query not in name.casefold():
                return
            item = self.tree.insert('','end',values=(name,kind,width))
            self.entries[item] = key
        if group in ('All profiles','My profiles'):
            add(AUTO,AUTO,'Auto detect','Live')
            for key in self.profiles:
                add(key,key,'Manual','Live')
        attached = {s.get('rod') for s in self.scans}
        for name in CATALOG:
            kind = profile_type(name)
            if not (group in ('All profiles',kind) or group=='My profiles' and name in attached
                    or group=='Special rules' and name in NOTES
                    or group=='Obtainable' and CATALOG[name]['obtainable']):
                continue
            width = '—' if kind=='Rhythm' else f'{base_fraction(name):.1%}'.replace('.0%','%')
            add(PREFIX+name,name,'Scanned' if name in attached else kind,width)
        self.count.config(text=f'{len(self.entries)} shown')
        if self.entries:
            current = next((i for i,key in self.entries.items() if key==self.profile.get()),next(iter(self.entries)))
            self.tree.selection_set(current)
            self.tree.see(current)
        self.describe()

    def selected(self):
        selection = self.tree.selection()
        return self.entries.get(selection[0]) if selection else None

    def describe(self):
        key = self.selected()
        name = rod_name(key or '')
        self.wiki.config(state='normal' if name else 'disabled')
        self.gallery.config(state='normal' if name and 'gallery' in CATALOG[name] else 'disabled')
        self.use.config(state='normal' if key and not (self.worker or self.armed) else 'disabled')
        self.remove.config(state='normal' if (key in self.profiles or key and self.own_scans(key))
                           and not (self.worker or self.armed) else 'disabled')
        if not key:
            text = 'No matching rods. Try a shorter name or another filter.'
        elif key==AUTO:
            text = 'Recognizes the reel by its artwork, then your calibrations and scans. Similar rods use the shared tracker.'
        elif not name:
            w,h = self.profiles[key]['size']
            text = f'Manual selection for a {w} × {h} game window. The tracker measures width live.'
        else:
            text = {'Gallery':'Matches the real artwork of this reel: the fish marker and both ends of the bar.',
                    'Standard':'Uses the standard marker and the wiki Control stat as a width hint.',
                    'Custom · scan':'Custom design without a gallery sample. Use Scan reel on a visible reel.',
                    'Rhythm':''}[profile_type(name)]
            if name=='Black Fairy':
                text = 'Uses the built-in tracker for the guitar-shaped reel and blade marker.'
            if name=='Oppressor':
                text = 'Uses the built-in tracker for this reel.'
            if any(s.get('rod')==name for s in self.scans):
                text = 'A saved scan is available for this rod.'
            text = (text+' '+NOTES.get(name,'The bar is measured live. Check the arrows with Preview.')).strip()
        self.detail.config(text=text)

    def source(self,gallery):
        name = rod_name(self.selected() or '')
        if name:
            webbrowser.open(CATALOG[name]['gallery'] if gallery else wiki_page(name))

    def use_selected(self):
        key = self.selected()
        if key and not (self.worker or self.armed):
            self.choose(key)
            self.tabs.select(self.tracker_tab)

    def own_scans(self,key):
        """The scans the player saved for this rod, or with Automatic."""
        return [] if key in self.profiles else [s for s in self.scans if s.get('rod')==rod_name(key)]

    def remove_selected(self):
        key = self.selected()
        if not key or self.worker or self.armed:
            return
        scans = self.own_scans(key)
        what = (f'your profile "{key}"' if key in self.profiles else
                f'{len(scans)} saved {"scan" if len(scans)==1 else "scans"} of {rod_name(key) or "Automatic"}')
        if not messagebox.askyesno('Remove',f'Remove {what}? This cannot be undone.',parent=self.root):
            return
        if key in self.profiles:
            del self.profiles[key]
            if self.profile.get()==key:
                self.profile.set(AUTO)
            self.picker.configure(values=self.shortcuts())
        else:
            self.scans = [s for s in self.scans if s not in scans]
        self.save()
        self.refresh_profiles()

    def choose(self,key):
        self.profile.set(key)
        self.picker.configure(values=self.shortcuts())
        self.save()
        self.status.config(text=NOTES.get(rod_name(key),'Profile selected. Use Preview to check tracking.'))

    def selected_config(self):
        name = rod_name(self.profile.get())
        if self.profile.get()==AUTO:
            return {'automatic':dict(self.profiles)}
        return {'rod':name} if name else self.profiles.get(self.profile.get())

    def save(self):
        remember_place(self.root)
        payload = dict(profiles=self.profiles,active=self.profile.get(),profile_choice=True,scans=self.scans,
                       arrows=self.arrows.get(),hotkeys=self.hotkeys,seen=VERSION,
                       auto_update=self.auto_update.get(),
                       appraise=dict(method=self.appraise_method.get(),tries=self.appraise_tries.get(),
                                     endless=self.appraise_endless.get(),
                                     wanted=sorted(self.wanted)),
                       settings={k:v.get() for k,v in self.values.items()})
        temp = CONFIG.with_suffix('.json.tmp')
        temp.write_text(json.dumps(payload,indent=2),encoding='utf-8')
        temp.replace(CONFIG)

    def add_profile(self,name,data,parent):
        if name == AUTO or rod_name(name):
            messagebox.showerror('Reserved name','Choose another name.',parent=parent)
            return False
        if name in self.profiles and not messagebox.askyesno('Replace profile',
                f'Replace the saved selection for {name}?',parent=parent):
            return False
        self.profiles[name] = data
        self.profile.set(name)
        self.picker.configure(values=self.shortcuts())
        self.save()
        self.status.config(text='Profile saved. Use Preview to check the tracking.')
        return True

    def load(self):
        if self.worker or self.armed:
            return
        path = filedialog.askopenfilename(filetypes=[('Reel screenshot','*.png *.jpg *.jpeg *.bmp')])
        if path:
            frame = cv.imdecode(np.fromfile(path,dtype=np.uint8),cv.IMREAD_COLOR)
            if frame is None:
                self.status.config(text='Could not open that screenshot.')
                return
            Calibration(self.root,frame,self.add_profile)

    def toggle(self, preview, scanning=False, appraising=False):
        if self.updating:
            return
        if self.worker or self.armed:
            self.cancel()
            return
        if appraising:
            tries,endless = self.appraise_tries.get(),self.appraise_endless.get()
            problem = ('Choose at least one mutation first.' if not self.wanted else
                       '' if endless or tries.isdecimal() and 1<=int(tries)<=99999 else 'Set Most tries between 1 and 99999.')
            if problem:
                self.odds.config(text=problem)
                self.notify(problem)
                return
            self.plan = set(self.wanted),self.appraise_method.get(),None if endless else int(tries)
        else:
            self.tabs.select(self.tracker_tab)
        if rod_name(self.profile.get())=='Tranquility Rod' and not appraising:
            self.status.config(text=NOTES['Tranquility Rod'])
            return
        try:
            args = {k:v.get() for k,v in self.values.items()}
            for key,title,lo,hi in (*self.fields,*self.shake_fields,self.confirm_field,*PRESS_LATER.values()):
                if not str(args[key]).removeprefix('-').isdigit() or not lo <= int(args[key]) <= hi:
                    raise ValueError(f'Set {title} between {lo} and {hi}.')
                args[key] = int(args[key])
            if preview:
                args['cast'] = False
            self.settings = Settings(**args)
            self.live_brake_ms = self.settings.brake_ms
            self.save()
            self.show_wanted()   # In place of an earlier complaint.
        except (ValueError, OSError) as err:
            self.status.config(text=str(err))
            if appraising:   # Its own tab does not show the status yet.
                self.odds.config(text=str(err))
                self.notify(str(err))
            return
        self.preview = preview
        self.scanning = scanning
        self.appraising = appraising
        self.recording = False
        self.learned = None
        self.armed = time.monotonic()+12
        self.status.config(text='Switch to Roblox within 12 seconds. '
                           f'{self.appraise_stop_key() if appraising else "F10"} cancels.')
        self.start_button.config(text='Stop    F10',bg='#9c3d2e')
        self.view_button.config(state='disabled')
        self.scan_button.config(state='disabled')
        self.appraise_button.config(text=f'Stop    {self.appraise_stop_key()}',bg='#9c3d2e')
        self.report_button.config(state='disabled')
        self.picker.config(state='disabled')

    def report_problem(self):
        if self.updating or self.worker or self.armed:
            return
        path,self.failed_appraisal = self.failed_appraisal,None
        if path and messagebox.askyesno('Report a problem',
                'Appraising had to stop. The macro kept its last pictures of the game and what it read in them.\n\n'
                'Report that? Choose No to report a problem with fishing.',parent=self.root):
            self.send_report(path)
            return
        if not messagebox.askokcancel('Report a problem',
                f'Switch to Roblox after this and fish by hand for {SECONDS} seconds.\n\n'
                'kana macro only watches and saves pictures of the game. '
                +('It then asks whether to send them to kana.' if WEBHOOK else 'They stay on this PC.'),parent=self.root):
            return
        self.toggle(True)
        self.recording = bool(self.armed)

    def cancel(self):
        self.stop.set()
        self.overlay.hide()
        self.guide_updates.clear()
        self.armed = None
        self.start_button.config(text=self.with_key('Start fishing','start'),bg=SEA)
        self.view_button.config(state='normal')
        self.scan_button.config(state='normal')
        self.appraise_button.config(text=self.with_key('Start appraising','appraise'),bg=SEA)
        self.report_button.config(state='normal')
        self.picker.config(state='readonly')
        self.status.config(text='Stopped')

    def session(self,hwnd,profile):
        if self.appraising:
            try:
                self.end_message = appraise.run(hwnd,self.stop,*self.plan,
                    lambda text:self.updates.append((text,None,None,0,0,False)),self.keep_appraisal,
                    self.settings.confirm_ms/1000)
            except Exception as error:
                self.end_message = str(error) or type(error).__name__
            return
        recorder,sizes = None,read_sizes()
        def report(*args):
            self.updates.append(args)
            if recorder:
                recorder.note(*args)
        try:
            if self.recording:
                recorder = Recorder(hwnd,self.stop)
            desktop.choose_view(hwnd)
            self.learned = desktop.run(hwnd,self.settings,profile,self.preview,self.stop,
                        report,self.scans,self.scanning,
                        guide=self.guide_updates.append,brake_source=lambda:self.live_brake_ms,sizes=sizes)
        except Exception as error:
            self.end_message = str(error) or type(error).__name__
        save_sizes(sizes)
        if recorder:
            self.report_file = recorder.save(self.end_message,sizes)
            self.end_message = 'Open kana macro to send it.'

    def keep_appraisal(self, *seen):
        self.failed_appraisal = save_appraisal(*seen)

    def send_report(self, path):
        if not WEBHOOK:
            self.status.config(text=f'The report is in "{path.name}" beside the app.')
            return
        note = SendReport(self.root,'Report a problem').note
        if note is None:
            self.status.config(text=f'Not sent. The report is in "{path.name}" beside the app.')
            return
        self.status.config(text='Sending the report…')

        def post():
            try:
                send(path,note)
                self.update_messages.append(('sent',None))
            except Exception as error:
                self.update_messages.append(('unsent',(path,error)))
        threading.Thread(target=post,daemon=True).start()

    def poll(self):
        try:
            if self.update_messages:
                self.update_result(*self.update_messages.popleft())
            if self.closed:
                return
            if (self.found and not (self.worker or self.armed or self.updating)
                    and self.root.grab_current() is None and self.root.tk.call('focus')):   # Empty in another window.
                self.updating = True
                self.update_button.config(state='disabled')
                found,self.found = self.found,None
                self.update_result('checked',found)
            self.update()
        except Exception as err:
            self.cancel()
            self.status.config(text=str(err))
        if self.appraising and self.appraise_status['text']!=self.status['text']:
            self.appraise_status.config(text=self.status['text'])
        self.root.after(14 if self.worker else 24,self.poll)

    def check_updates(self, quiet=False):
        """`quiet` is the check at the start: it only shows when there is an update, and never over the game."""
        if self.updating or quiet and not getattr(sys,'frozen',False):
            return
        if self.worker or self.armed:
            self.status.config(text='Stop fishing before checking for updates.')
            return
        if not getattr(sys,'frozen',False):
            self.status.config(text='Use the packaged kana macro app to install updates.')
            return
        try:
            url = (app_folder()/'update-source.txt').read_text(encoding='utf-8').strip()
            feed = UpdateFeed(app_folder(),url)
        except (OSError,ValueError) as error:
            if not quiet:
                messagebox.showerror('kana macro update',str(error),parent=self.root)
            return
        if not quiet:
            self.found = None
            self.updating = True
            self.update_button.config(state='disabled')
            self.status.config(text='Checking for updates…')

        def check():
            try:
                version,changes = feed.check()
                if changes or not quiet:
                    self.update_messages.append(('found' if quiet else 'checked',(feed,version,changes)))
            except Exception as error:
                if not quiet:
                    self.update_messages.append(('error',str(error)))
        threading.Thread(target=check,daemon=True).start()

    def update_result(self, kind, data):
        if kind=='sent':
            self.status.config(text='Report sent to kana. Thank you!')
            self.notify('Report sent to kana. Thank you!')
            return
        if kind=='unsent':
            path,error = data
            self.status.config(text=f'Report not sent: {error}')
            self.notify(f'The report could not be sent.\nSend "{path.name}" to kana yourself.')
            os.startfile(path.parent)
            return
        if kind=='found':
            if not self.updating:
                self.found = data
            return
        if kind=='checked':
            feed,version,changes = data
            if changes:
                size = sum(change.size for change in changes)/1024**2
                if messagebox.askyesno('kana macro update',
                        f'Install version {version}?\n\n'
                        f'{len(changes)} changed files ({size:.1f} MB). The app will reopen automatically.',
                        parent=self.root):
                    self.status.config(text='Downloading changed files…')

                    def download():
                        try:
                            self.update_messages.append(('ready',(feed,feed.stage(changes))))
                        except Exception as error:
                            self.update_messages.append(('error',str(error)))
                    threading.Thread(target=download,daemon=True).start()
                    return
                self.status.config(text='Update skipped.')
            else:
                self.status.config(text=f'kana macro {VERSION} is up to date.')
        elif kind=='ready':
            feed,stage = data
            try:
                feed.apply(stage,os.getpid())
            except OSError as error:
                messagebox.showerror('kana macro update',str(error),parent=self.root)
            else:
                self.close()
                return
        else:
            self.status.config(text='Update check could not finish.')
            messagebox.showerror('kana macro update',data,parent=self.root)
        self.updating = False
        self.update_button.config(state='normal')

    def look_for_shield(self):
        self.next_shield = time.monotonic()+.25
        return desktop.game_shielded()

    def update(self):
        start,preview,scan,arrows,appraising = (self.hotkeys[name] for name in HOTKEYS)
        held = {k for k in (keys.VK_F2,keys.VK_F3,keys.VK_F6,keys.VK_F10,start,preview,scan,arrows,appraising)
                if k is not None and win32api.GetAsyncKeyState(k) & 0x8000}
        pressed = held-self.previous_keys
        self.previous_keys = held
        if win32api.GetAsyncKeyState(keys.VK_MENU) & 0x8000:
            pressed.discard(keys.VK_F4)   # Alt+F4 closes a window.
        if keys.VK_F10 in held and (self.armed or self.worker):
            self.cancel()
        elif self.root.grab_current() is None and not self.binding:
            if (self.worker and not self.scanning and pressed & {keys.VK_F2,keys.VK_F3}
                    and not win32api.GetAsyncKeyState(keys.VK_MENU) & 0x8000 and desktop.game_window()):
                delta = 5 if keys.VK_F3 in pressed else -5
                self.values['brake_ms'].set(str(max(0,min(350,self.live_brake_ms+delta))))
                self.save()
            elif arrows in pressed and not win32api.GetAsyncKeyState(keys.VK_MENU) & 0x8000 and desktop.game_window():
                self.arrows.set(not self.arrows.get())
                self.save()
            elif pressed & {start,preview,scan,appraising}:
                if self.worker or self.armed or desktop.game_window():
                    self.toggle(not pressed & {start,appraising},scan in pressed,appraising in pressed)
                else:
                    self.status.config(text='Focus Roblox before using a hotkey.')
            elif keys.VK_F6 in pressed and not self.worker and not self.armed:
                hwnd = desktop.game_window()
                if hwnd:
                    Calibration(self.root,desktop.snapshot(hwnd),self.add_profile)
                else:
                    self.status.config(text='Press F6 in Roblox with the reel visible.')
        if not self.worker and time.monotonic()>=self.next_shield and self.look_for_shield():
            # Not even a hotkey arrives here while such a window is in front.
            if self.armed:
                self.cancel()
            self.status.config(text='Roblox runs as administrator. Run kana macro that way too.')
        if self.armed:
            hwnd = desktop.game_window()
            if time.monotonic() >= self.armed:
                self.cancel()
                program = desktop.front_program()[1] or 'another program'
                self.status.config(text=f'No active Roblox window. In front was {program}.')
            elif hwnd and (self.preview or not win32api.GetAsyncKeyState(1) & 0x8000):
                self.armed = None
                self.stop.clear()
                self.last_lock = None
                self.end_message = ''
                self.worker = threading.Thread(target=self.session,
                    args=(hwnd,self.selected_config()))
                self.worker.start()
                if self.scanning:
                    self.notify('Scan started. Keep reeling by hand until the bar moves.')
                elif self.recording:
                    self.notify(f'Recording for {SECONDS} seconds. Fish by hand as usual.')
        # Thirty times a second looks smooth. Hiding the arrows never waits.
        if self.guide_updates and (time.monotonic()>=self.next_guide or not self.guide_updates[-1]):
            self.next_guide = time.monotonic()+.030
            guide = self.guide_updates.popleft()
            if guide and self.arrows.get() and not self.stop.is_set():
                self.overlay.show(*guide)
            else:
                self.overlay.hide()
        if self.updates:
            self.render(*self.updates.popleft())
        if self.worker and not self.worker.is_alive():
            self.worker = None
            self.cancel()
            if self.last_lock:
                self.render(*self.last_lock)
            if self.learned:
                new = self.learned
                self.scans = [s for s in self.scans if not (
                    s.get('rod')==new.get('rod') and s.get('size')==new.get('size') and
                    abs(s['y']-new['y'])<5 and abs(s['span']-new['span'])<32 and
                    max(abs(a-b) for a,b in zip(s['color'],new['color']))<16)]
                self.scans.append(new)
                self.profile.set(PREFIX+new['rod'] if 'rod' in new else AUTO)
                self.picker.configure(values=self.shortcuts())
                self.save()
                self.end_message = f'Scan saved. {self.profile.get()} is ready.'
                self.learned = None
            self.status.config(text=self.end_message or 'Stopped')
            if self.scanning:
                self.notify(self.end_message or 'Scan stopped. Nothing was saved.')
            elif self.appraising:
                self.notify(self.end_message)
            elif self.recording:
                self.notify(f'Report finished.\n{self.end_message}')
                if self.report_file:
                    path,self.report_file = self.report_file,None
                    self.send_report(path)

    @staticmethod
    def in_sight(widget):
        """Whether some of it shows, with Roblox in front usually nothing does."""
        x,y,w,h = widget.winfo_rootx(),widget.winfo_rooty(),widget.winfo_width(),widget.winfo_height()
        return any(gui.WindowFromPoint((x+round(part*w),y+h//2))==widget.winfo_id() for part in (.05,.5,.95))

    def render(self, state, reading, frame, fps, reels, down):
        self.stats.config(text='Fisch' if self.appraising else f'{fps} fps     {reels} reels')
        prefix = 'Recording   /   ' if self.recording else 'Scanning   /   ' if self.scanning else 'Preview   /   ' if self.preview else ''
        detected = f'   /   {reading.profile_name}' if reading and reading.profile_name else ''
        if reading and reading.estimated:
            detected += '   /   Estimated'
        lead = f'   /   Brake {self.live_brake_ms} ms' if reading and not self.scanning else ''
        self.status.config(text=prefix+state+detected+lead)
        canvas = self.graph
        if not reading:
            self.last_lock = None
            if self.shown!=state:
                self.shown = state
                canvas.delete('all')
                canvas.create_text(238,84,text=state,fill='white',font=('Segoe UI',15,'bold'))
            return
        self.last_lock = (state,reading,frame,fps,reels,down)
        if self.root.state()=='iconic' or self.worker and not self.in_sight(canvas):
            return   # Nobody sees the picture.
        height,width = frame.shape[:2]
        start,end = reading.borders(width)
        scale = 405/reading.lane
        origin = 35-start*scale
        def project(pos):
            return round(origin+pos*scale)
        preview = Image.new('RGB',(475,108),INK)
        pad = max(1,round(19/scale))
        top,bottom = max(0,reading.y-pad), min(height,reading.y+pad)
        x1,x2 = max(0,int(start)),min(width,round(end))
        band = Image.fromarray(frame[top:bottom,x1:x2,::-1])
        preview.paste(band.resize((405,max(1,round((bottom-top)*scale)))),
                      (35,56-round((reading.y-top)*scale)))
        draw_guides(preview,reading,width,(origin,56),scale)
        if self.shown!='reel':
            # Making these takes many times longer than moving them.
            self.shown = 'reel'
            canvas.delete('all')
            self.photo = ImageTk.PhotoImage(preview)
            canvas.create_image(0,0,image=self.photo,anchor='nw')
            canvas.create_rectangle(35,114,440,126,fill=SLATE,width=0)
            canvas.create_rectangle(0,0,0,0,fill=MINT,width=0,tags='bar')
            canvas.create_line(0,0,0,0,fill=INK,width=2,tags='center')
            canvas.create_line(0,0,0,0,fill=FISH,width=3,tags='fish')
            canvas.create_text(15,147,anchor='w',fill=BORDER,tags='track')
            canvas.create_text(237,147,fill=FISH,tags='offset')
            canvas.create_text(460,147,anchor='e',fill='white',font=('Segoe UI',10,'bold'),tags='action')
        else:
            self.photo.paste(preview)
        center,marker = project(reading.center),project(reading.fish)
        canvas.coords('bar',project(reading.left),114,project(reading.right),126)
        canvas.coords('center',center,114,center,126)
        canvas.coords('fish',marker,110,marker,130)
        canvas.itemconfig('track',text=f'Track   {reading.lane:.0f} px')
        canvas.itemconfig('offset',text=f'From center   {reading.fish-reading.center:+.0f} px')
        canvas.itemconfig('action',text='Scan' if self.scanning else 'Hold' if down else 'Release')

    def close(self):
        remember_place(self.root)
        self.closed = True
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=1)
        self.overlay.close()
        self.notice.close()
        self.root.destroy()


if __name__ == '__main__':
    desktop.dpi_aware()
    desktop.full_speed()
    cv.setNumThreads(1)
    # Otherwise the taskbar shows Python's icon when run from source.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('kana.macro')
    root = tk.Tk()
    App(root)
    root.mainloop()
