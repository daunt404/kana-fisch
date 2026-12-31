# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Windows capture and mouse output. Only the worker owns the mouse button."""
import ctypes
from contextlib import nullcontext
from ctypes import wintypes as wt
from pathlib import Path
import threading
import time

import cv2 as cv
import numpy as np
import win32api
import win32con as con
import win32gui as gui
import win32process

from duplicate import Bitmap, gdi, screen as fast_screen
from fishing import Fishing
from hotbar import HotbarMemory, RodGuard, rod_equipped, strip
from hook import HookMeter, NoteWatch, ReelCue, ReelPresence, ReelSize
from judgement import SoulJudgement, knife_marker
from lullaby import Metronome
from migu import Counterattack, Slashes, counter_line
from oppressor import Parry
from tracker import Caption, CatchNotice, Reading, ShakeFinder, Tracker, navigated
from scanner import SPAN, ScanSession, reel_roi, track_width


def dpi_aware():
    # A plain -4 arrives as a 32-bit number and is refused.
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.user32.SetProcessDPIAware()


def full_speed():
    """Ask Windows not to slow us down for working behind the game.

    Laptops, Windows 11 above all, save power on every program that isn't in front.
    """
    kernel,process = ctypes.windll.kernel32,ctypes.c_void_p(-1)
    for flags in (5,1):   # Windows 10 knows only the second.
        if kernel.SetProcessInformation(process,4,(ctypes.c_ulong*3)(1,flags,0),12):
            break
    kernel.SetPriorityClass(process,0x8000)
    # Otherwise every short wait lasts up to 16 ms, which spoils the timing of clicks.
    ctypes.windll.winmm.timeBeginPeriod(1)


advapi = ctypes.WinDLL('advapi32')
advapi.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]


def front_program():
    """The window in front, its program, and whether Windows shields it from us."""
    hwnd = gui.GetForegroundWindow()
    if hwnd:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            process = win32api.OpenProcess(0x1000, False, pid)
            try:
                path = win32process.GetModuleFileNameEx(process, 0)
                # A program run as administrator won't let an ordinary one look,
                # and Windows then drops our clicks and hides its key presses.
                token = wt.HANDLE()
                shielded = not advapi.OpenProcessToken(int(process), 8, ctypes.byref(token))
                if not shielded:
                    win32api.CloseHandle(token.value)
            finally:
                process.Close()
            return hwnd, Path(path).name, shielded
        except win32api.error:
            pass
    return None, '', False


def game_window():
    hwnd, name, _ = front_program()
    return hwnd if name.lower() == 'robloxplayerbeta.exe' else None


def game_shielded():
    _, name, shielded = front_program()
    return shielded and name.lower() == 'robloxplayerbeta.exe'


def geometry(hwnd):
    if gui.GetForegroundWindow() != hwnd or gui.IsIconic(hwnd):
        raise InterruptedError('Stopped because Roblox lost focus.')
    x, y = gui.ClientToScreen(hwnd, (0, 0))
    _, _, w, h = gui.GetClientRect(hwnd)
    if w < 350 or h < 250:
        raise ValueError('Enlarge Roblox before starting.')
    return x, y, w, h


class Capture(Bitmap):
    # Set by choose_view: photograph the screen where the game is.
    from_screen = False
    # For large pictures that nobody keeps: the next one goes into the same memory, which is much faster.
    reuse,picture = False,None

    def __init__(self, roi, hwnd=0, screen=None):
        self.x, self.y, r, b = roi
        self.roi,self.shown,self.auto = roi,hwnd,screen is None
        self.game = hwnd if (self.from_screen if screen is None else screen) else 0
        super().__init__((r-self.x, b-self.y), 0 if self.game else hwnd)

    def __enter__(self):
        super().__enter__()
        if self.game:
            fast_screen.enter()
        return self

    def __exit__(self, *_):
        if self.game:
            fast_screen.leave()
        super().__exit__()

    def grab(self):
        if self.auto and self.from_screen and not self.game:
            # Pictures of the window went blank or old while fishing.
            self.__exit__()
            self.__init__(self.roi,self.shown)
            self.__enter__()
        # Client-relative capture leaves the separate overlay out of the frame.
        x, y = gui.ClientToScreen(self.game,(self.x,self.y)) if self.game else (self.x,self.y)
        if self.game:
            pixels = fast_screen.grab(x,y,self.size,self.converted)
            if pixels is not None:
                return pixels
        if not gdi.BitBlt(self.dst, 0, 0, *self.size, self.screen, x, y, con.SRCCOPY):
            raise ctypes.WinError(ctypes.get_last_error())
        gdi.GdiFlush()
        return self.converted(self.pixels)

    def converted(self, pixels):
        picture = cv.cvtColor(pixels,cv.COLOR_BGRA2BGR,dst=self.picture)
        if self.reuse:
            self.picture = picture
        return picture


def choose_view(hwnd):
    """Find out how this PC lets us see the game.

    Windows can send a game straight to the screen. Pictures of the game's own
    window then stay blank or old, and only pictures of the screen show it.
    """
    _, _, w, h = geometry(hwnd)
    views = []
    for screen in (False,True,False,True):
        with Capture((0,0,w,h),hwnd,screen) as capture:
            view = cv.resize(capture.grab(),(96,54),interpolation=cv.INTER_AREA)
        views.append(view.astype(np.int16))
        time.sleep(.05)
    window,screen,window2,screen2 = views
    blank = [view.std(axis=(0,1)).max()<2 for view in (window2,screen2)]
    if all(blank):
        raise ValueError('Roblox looks blank. Use a normal window instead of full screen.')
    frozen = (window==window2).all() and (screen!=screen2).any()
    # The median ignores small windows on top of the game. It stays near 1
    # between two live pictures, even while the camera moves.
    Capture.from_screen = bool(blank[0] or not blank[1] and
                               (frozen or np.median(abs(window2-screen2))>6))


class ViewWatch:
    """Windows 11 can start sending the game straight to the screen at any time."""
    def __init__(self):
        self.next = 0
        self.last = None

    def check(self, now, hwnd, full):
        if Capture.from_screen or now<self.next:
            return
        self.next = now+.5
        view = full.grab()[::16,::16].copy()
        if (view==self.last).all() or view.max()<2:
            # Nothing moves in the whole window. Compare it with the screen.
            self.next = now+5
            try:
                choose_view(hwnd)
            except ValueError:
                pass   # The screen is dark as well.
        self.last = view


def snapshot(hwnd):
    choose_view(hwnd)
    _, _, w, h = geometry(hwnd)
    with Capture((0, 0, w, h), hwnd) as cap:
        return cap.grab()


# The choices of the game's Special Action Keybind, without the Mac's Command. A right click works too.
SPECIAL = {'Right click':None,'Shift':con.VK_SHIFT,'Ctrl':con.VK_CONTROL,'Alt':con.VK_MENU,'Space':con.VK_SPACE,'F':ord('F')}


class Mouse:
    def __init__(self, hwnd, stop):
        self.hwnd = hwnd
        self.stop = stop
        self.down = False

    def check(self, point):
        if self.stop.is_set() or gui.GetForegroundWindow() != self.hwnd:
            raise InterruptedError('Stopped')
        if gui.WindowFromPoint(point) != self.hwnd:
            raise InterruptedError('Stopped. Keep Roblox unobstructed.')

    def move(self, point):
        self.check(point)
        win32api.SetCursorPos((point[0]-1,point[1]-1))
        # Roblox ignores a cursor that was merely placed somewhere. Only a
        # real movement tells it which button lies underneath.
        win32api.mouse_event(con.MOUSEEVENTF_MOVE,1,1,0,0)

    def equip(self, point):
        key = ord('1')
        if self.down or any(win32api.GetAsyncKeyState(k) & 0x8000 for k in
                            (key,con.VK_CONTROL,con.VK_SHIFT,con.VK_MENU,con.VK_LWIN,
                             con.VK_RWIN,con.VK_F10,con.VK_LBUTTON)):
            return False
        code = win32api.MapVirtualKey(key,0)
        self.check(point)
        win32api.keybd_event(key,code,0,0)
        try:
            self.stop.wait(.045)
        finally:
            win32api.keybd_event(key,code,con.KEYEVENTF_KEYUP,0)
        return True

    def set(self, down, again=True):
        # A physical click releases the button behind our back. Press it again, unless a press may cost something.
        held = win32api.GetAsyncKeyState(con.VK_LBUTTON) & 0x8000
        if down == self.down and (held or not down or not again):
            return
        if down:
            self.check(win32api.GetCursorPos())
        win32api.mouse_event(con.MOUSEEVENTF_LEFTDOWN if down else con.MOUSEEVENTF_LEFTUP,
                             0, 0, 0, 0)
        self.down = down

    def special_action(self, name='Right click'):
        key = SPECIAL.get(name)
        if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (key or con.VK_RBUTTON, con.VK_F10)):
            return False
        self.check(win32api.GetCursorPos())
        def press(up):
            if key:
                win32api.keybd_event(key,win32api.MapVirtualKey(key,0),con.KEYEVENTF_KEYUP if up else 0,0)
            else:
                win32api.mouse_event(con.MOUSEEVENTF_RIGHTUP if up else con.MOUSEEVENTF_RIGHTDOWN,0,0,0,0)
        press(False)
        try:
            self.stop.wait(.025)
        finally:
            press(True)
        return True


class Navigation:
    """Press SHAKE with Enter, through Roblox's own UI navigation.

    While navigation is on, the game itself selects each new SHAKE and draws a
    light blue ring around it. Enter then presses it, whatever else is on
    screen. No arrow or letter keys: those walk while navigation is off.
    Text often covers the button, so one sighting is enough to keep pressing
    until the fish is hooked. Later looks only check that it gets anywhere.
    Once it works, the next casts don't wait for a sighting at all.
    Enter has its own thread, since every look would hold it up.
    """
    # Key and position. Roblox goes by the position, whatever the keyboard language.
    SWITCH,ENTER = (0xDC,0x2B),(con.VK_RETURN,0x1C)
    # Seconds between those looks, and to go on without seeing any SHAKE.
    LOOK,BLIND = .5,20

    def __init__(self, hwnd, delay=.05, count=1):
        self.hwnd = hwnd
        self.delay,self.count = delay,count
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.thread = None
        self.since = 0
        self.switched = False
        self.rest()
        # One switch, until Enter is known to work. More would turn it off again.
        self.may_switch = True
        self.failed = 0
        self.works = False

    def rest(self):
        self.place = None
        self.expected = False
        self.next_look = self.until = float('-inf')
        self.pressing = False

    def __enter__(self):
        self.thread = threading.Thread(target=self.work,daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.closed.set()
        self.thread.join()

    def work(self):
        while not self.closed.is_set():
            time.sleep(self.delay)
            self.burst()

    def burst(self):
        for i in range(self.count):
            with self.lock:
                if not self.pressing or self.closed.is_set():
                    return
                self.tap(self.ENTER)
            if i<self.count-1:
                time.sleep(.01)

    def expect(self, now):
        """The line is out. The catch messages can cover even the first SHAKE."""
        if self.works and not self.expected:
            self.expected = True
            self.next_look,self.until = now+self.LOOK,now+self.BLIND

    def time_to_look(self, now):
        return now>=min(self.next_look,self.until)

    def tap(self, key):
        # Alt+Enter would change to full screen, and typing elsewhere is worse.
        if gui.GetForegroundWindow()!=self.hwnd or any(win32api.GetAsyncKeyState(k) & 0x8000 for k in
                (con.VK_CONTROL,con.VK_SHIFT,con.VK_MENU,con.VK_LWIN,con.VK_RWIN)):
            return False
        code,position = key
        win32api.keybd_event(code,position,0,0)
        time.sleep(.02)
        win32api.keybd_event(code,position,con.KEYEVENTF_KEYUP,0)
        return True

    def press(self, button, selected, now):
        """Press Enter for this SHAKE. False when it needs the mouse instead."""
        # A new button grows, which moves its middle a little.
        if self.place is None or max(abs(a-b) for a,b in zip(self.place,button))>45:
            if self.place:
                # Enter made the last one go away.
                self.may_switch,self.failed,self.works = True,0,True
            self.place,self.since,self.switched = button,now,False
        self.works |= selected
        waited = now-self.since
        if self.failed>=3 or self.switched or waited>=(4 if selected else 1.6):
            self.rest()
            self.works = False
            self.failed += 1
            return False
        if waited>=(2 if selected else 1) and self.may_switch:
            # Enter does nothing, so navigation must be off. It opens on some
            # other button, so this SHAKE is for the mouse. The game selects
            # the next one by itself.
            with self.lock:
                if self.tap(self.SWITCH):
                    self.may_switch,self.switched = False,True
                    self.until = float('-inf')
                    self.pressing = False
        else:
            self.next_look,self.until = now+self.LOOK,now+self.BLIND
        return True


class Resized(Exception):
    """The window or the reel has another size than everything was set up for."""


def run(hwnd, settings, profile, preview, stop, report, scans=(), scanning=False, guide=None,
        brake_source=None, sizes=None):
    """Fish until stopped. `sizes` keeps how large this PC draws things, for each window size."""
    sizes = {} if sizes is None else sizes
    mouse = Mouse(hwnd, stop)
    loop = Fishing(settings, time.perf_counter())
    fresh = True
    while True:
        try:
            return play(hwnd,settings,profile,preview,stop,report,scans,scanning,guide,
                        brake_source,sizes,mouse,loop,fresh)
        except Resized:
            fresh,size = False,None
            while geometry(hwnd)[2:]!=size and not stop.is_set():
                # Someone may still be dragging the border.
                size = geometry(hwnd)[2:]
                stop.wait(.3)


def play(hwnd, settings, profile, preview, stop, report, scans, scanning, guide, brake_source,
         sizes, mouse, loop, fresh):
    x, y, w, h = geometry(hwnd)
    known = sizes.setdefault(f'{w}x{h}',{})
    # In a window of another size it is probably the same, until measured.
    drawn = known.get('reel') or next((k['reel'] for k in reversed(sizes.values()) if 'reel' in k),1.)
    if scanning:
        preview = True
        if not profile or 'rod' not in profile:
            profile = None
    # A scan must be able to learn a different layout from scratch.
    tracker = Tracker((w, h), profile, () if scanning else scans, drawn)
    notice = CatchNotice(w,h,known.get('caught'))
    meter = HookMeter(w,h,drawn)
    cue = ReelCue(w,h,profile.get('rod') if profile else None,drawn)
    reel_size = ReelSize() if not scanning and not tracker.profile else None
    check_size = 0
    hidden_since = None
    presence = ReelPresence()
    shakes = ShakeFinder(known.get('shake'))
    shaken = False
    hotbar_text,lure = (Caption(name,w,h,known.get(name)) for name in ('open','lure'))
    idle = False
    # For fonts whose lettering we don't know, the hotbar is learned instead.
    memory = HotbarMemory()
    check_memory = 0
    noticed = None
    check_shake = 0
    navigation = None
    if settings.shake and settings.shake_method=='Navigation' and not preview:
        navigation = Navigation(hwnd,settings.enter_ms/1000,settings.enter_count)
    notes = NoteWatch(w,h,drawn)
    falling = ()
    check_notes = 0
    reel_present = False
    slots_shown = False
    check_presence = 0
    check_cue = check_idle = float('-inf')
    shared_cue = cue.roi==tracker.roi
    hook_seen_until = float('-inf')
    caught = False
    check_notice = 0
    scan_session = ScanSession() if scanning else None
    deadline = time.perf_counter()+45
    start = tick = time.perf_counter()
    rod = RodGuard(verified=not fresh) if settings.auto_equip and not preview else None
    hotbar = Capture((0,h-strip(h),w,h),hwnd) if not scanning else nullcontext()
    judgement = SoulJudgement(settings.soul_ms/1000) if settings.soul_judgement and not preview else None
    parry = Parry(settings.parry_ms/1000) if settings.parry and not preview else None
    slashes = Slashes() if settings.dodge and not preview else None
    counter = Counterattack(settings.counter_ms/1000) if settings.counterattack and not preview else None
    metronome = Metronome(settings.lullaby_ms/1000)
    def strike(due):
        """Click early by as much as clicks act late, and don't leave it to the next look if that would come too late."""
        early = due-loop.controller.lead-time.perf_counter()
        if early<1.5*max(.02,loop.controller.pace):
            stop.wait(max(0,early))
            return mouse.special_action(settings.special_key)
    ability_capture = Capture((w//4,int(h*.38),3*w//4,int(h*.74)),hwnd) if judgement or counter else nullcontext()
    refresh = scan = start
    watch = ViewWatch()
    fps, frames = 0, 0
    last = None
    try:
        with (Capture(tracker.roi, hwnd) as small, Capture((0, 0, w, h), hwnd) as full,
              Capture(notice.roi, hwnd) as banner, hotbar as slots, ability_capture as ability,
              Capture(meter.roi, hwnd) as hook_view, Capture(notes.roi, hwnd) as sky,
              navigation or nullcontext(), Capture(lure.roi, hwnd) as lure_view,
              Capture(hotbar_text.roi, hwnd) as text_view, Capture(reel_roi(w,h),hwnd) as reel_view,
              (nullcontext(small) if shared_cue else Capture(cue.roi,hwnd)) as cue_view):
            full.reuse = True
            while not stop.is_set():
                last_tick,tick = tick,time.perf_counter()
                fast_screen.look()
                if win32api.GetAsyncKeyState(con.VK_F10) & 0x8000:
                    break
                x, y, cw, ch = geometry(hwnd)
                if (cw, ch) != (w, h):
                    raise Resized
                watch.check(tick,hwnd,full)
                if not scanning and tick >= check_notice:
                    caught = notice.visible(banner.grab())
                    # Only during a reel it matters at once. Before that it is enough to know one that is still there.
                    rare = loop.last_seen is None and not loop.notice_active and notice.known
                    check_notice = tick+(.25 if rare else .10)
                frame = reading = None
                if loop.last_seen is None and tick>hook_seen_until:
                    noticed = None
                    if not scanning and not hotbar_text.known and loop.can_track and tick>=check_memory:
                        check_memory = tick+.5
                        memory.see(slots.grab(),tick)
                if scanning or loop.can_track:
                    cue_frame = None
                    # The game hides the hotbar half a second before a reel, which then
                    # stands still for another second. No need to look for it all the time.
                    if loop.last_seen is not None:
                        idle = False
                    elif tick>=check_idle:
                        idle = hotbar_text.visible(text_view.grab())
                        check_idle = tick+.05
                        if not idle and not hotbar_text.known and memory.bands:
                            idle = memory.back(slots.grab())
                            check_idle = tick+.2
                    if loop.last_seen is None and tick>hook_seen_until and not idle and tick>=check_cue:
                        check_cue = tick+.05
                        # The text above the hotbar is gone, so a reel is likely.
                        eager = bool(hotbar_text.known) and tick-last_tick>.1
                        hooked = meter.confirm(hook_view.grab(),eager)
                        if not hooked:
                            cue_frame = cue_view.grab()
                            hooked = cue.confirm(cue_frame,eager)
                        # With the hotbar hidden by the player, these tell.
                        if hooked and not scanning and tick>=check_shake:
                            lure.like(hotbar_text)
                            if lure.visible(lure_view.grab()) or shaken and shakes.find(full.grab()):
                                hooked = False
                                meter.reset()
                                cue.reset()
                            else:
                                check_shake = tick+.3
                        if hooked:
                            # Counted from now, since a slow PC may take longer than this for a look.
                            hook_seen_until = time.perf_counter()+.15
                            noticed = tick if noticed is None else noticed
                    if loop.last_seen is not None or tick<=hook_seen_until:
                        taken = time.perf_counter()
                        frame = cue_frame if shared_cue and cue_frame is not None else small.grab()
                        reading = tracker.locate(frame)
                    # The hotbar is gone but no reel shows up. Its size may be wrong.
                    hidden = loop.last_seen is None and not idle and bool(hotbar_text.known)
                    if hidden_since and idle and tick-hidden_since>1.5 and loop.mode=='Waiting':
                        # A reel came and went unread. Don't sit out the rest of the wait.
                        loop.until = tick
                    hidden_since = (hidden_since or tick) if hidden else None
                    if reel_size and tick>=check_size and (reading and 'reel' not in known or
                                                           hidden and tick-hidden_since>1.5):
                        # It hides the hotbar for good, most likely.
                        check_size = tick+(.1 if reading or tick-hidden_since<5 else 1)
                        size = reel_size.look(reel_view.grab(),track_width(w,h)/SPAN)
                        if size:
                            known['reel'] = drawn if abs(size/drawn-1)<.03 else round(size,3)
                            if known['reel']!=drawn:
                                raise Resized
                now = time.perf_counter()
                if scanning:
                    if now >= deadline:
                        raise InterruptedError('No moving reel found. Scan again when the bar appears.')
                    learned = scan_session.observe(tracker.signature,reading)
                    if learned:
                        learned['size'] = [w,h]
                        if profile:
                            learned['rod'] = profile['rod']
                        report('Scan saved',reading,frame,fps,0,False)
                        return learned
                before = loop.mode
                loop.controller.can_invert = bool(profile) and profile.get('rod')=='Dreambreaker'
                if brake_source is not None:
                    loop.controller.brake_ms = brake_source()
                rod_status = None
                if rod and not reading and before in ('Ready','Waiting','Watching','Caught','Resetting'):
                    rod_status = rod.check(now,slots,lambda:mouse.equip((x+w//2,y+h//2)))
                    slots_shown = rod.slot_visible
                    presence.saw_idle_slots |= slots_shown
                    if not tracker.profile:
                        tracker.scanner.equipped_rod = rod.rod_name
                if not scanning and tick>=check_presence:
                    check_presence = tick+.10
                    if loop.last_seen is not None:
                        slot_visible = hotbar_text.visible(text_view.grab())
                        if not slot_visible:
                            bar = slots.grab()
                            slot_visible = rod_equipped(bar) is not None
                            if not slot_visible and not hotbar_text.known:
                                slot_visible = memory.back(bar)
                                if not slot_visible and reading and not reading.estimated and noticed is not None:
                                    memory.learn(bar,noticed)
                        if reading and not reading.estimated:
                            presence.observe(frame,reading,slot_visible)
                            reel_present = True
                        else:
                            reel_present = presence.still_hooked(frame,meter.visible(hook_view.grab()),slot_visible)
                    elif not rod and before in ('Ready','Waiting','Watching'):
                        slots_shown = rod_equipped(slots.grab()) is not None
                        presence.saw_idle_slots |= slots_shown and tick>hook_seen_until
                if presence.over:
                    reading,reel_present = None,False
                if loop.last_seen is None:
                    # Lettering above the hotbar can resemble the progress
                    # meter. Fisch hides the hotbar during a real reel.
                    hooked = tick<=hook_seen_until and not slots_shown and not idle
                else:
                    hooked = reel_present
                if settings.falling_notes and reading and reading.profile_name=="Pinion's Aria":
                    if now>=check_notes:
                        check_notes = now+.045
                        notes.see(sky.grab(),now)
                    falling = notes.coming(now)
                opponent = parry and loop.last_seen is not None and tracker.oppressor
                if opponent:
                    reel,left_end,row = opponent
                    parry.look(reel,tick,loop.controller.pace)
                    if parry.hit:
                        parry.follow(sky.grab(),tick,tracker.zoom,left_end+small.x-sky.x,row+small.y-sky.y)
                    falling = parry.notes(now,reel.half)
                migu,avoid = loop.last_seen is not None and tracker.migu,()
                if migu and slashes:
                    slashes.look(migu[0].marks,tick,loop.controller.pace,migu[0].fish)
                    avoid = slashes.coming(now)
                chances = None
                if reading and reading.profile_name=='Lullaby':
                    # Every press beside a mark costs progress, so without its metronome in sight there is none at all.
                    if tracker.lullaby:
                        metronome.look(taken,tracker.lullaby[0].hand,tracker.lullaby[0].layout)
                    chances = metronome.chances(now)
                    loop.controller.seek = settings.lullaby
                down = loop.step(now,reading,caught,rod_status,hooked,falling if reading else (),tick,avoid=avoid,
                                 **({} if chances is None else {'chances':chances}))
                if rod and loop.mode == 'Reeling' and before != 'Reeling':
                    name = rod.rod_name
                    rod = RodGuard(verified=True)
                    rod.rod_name = name
                if loop.mode in ('Resetting','Caught') and before not in ('Resetting','Caught'):
                    meter.reset()
                    cue.reset()
                    presence.reset()
                    reel_present = False
                    hook_seen_until = float('-inf')
                    if judgement:
                        judgement = SoulJudgement(settings.soul_ms/1000)
                    if parry:
                        parry.reset()
                    if slashes:
                        slashes.reset()
                    metronome.reset()
                    if counter:
                        counter = Counterattack(settings.counter_ms/1000)
                    tracker = Tracker((w,h),profile,scans,drawn)
                    if rod and not tracker.profile:
                        tracker.scanner.equipped_rod = rod.rod_name
                if navigation and loop.mode not in ('Ready','Waiting','Watching'):
                    navigation.rest()
                if not preview:
                    if loop.mode == 'Casting' and before != 'Casting':
                        mouse.move((x+w//2, y+int(h*.42)))
                    if loop.mode == 'Reeling' and before != 'Reeling':
                        mouse.move((x+w//2, y+int(h*.42)))
                    mouse.set(down,chances is None)
                state = rod_status or loop.mode
                if state=='Reeling' and chances==():
                    state += ' / Looking for the metronome'
                if state in ('Watching','Waiting') and hooked:
                    state = 'Finding catch bar'
                elif state=='Watching':
                    state = 'Waiting for hook'
                if (judgement and not tracker.profile and loop.last_seen is not None
                        and state in ('Reeling','Finding bar')
                        and (tracker.scanner.rod or tracker.scanner.equipped_rod)=='Black Fairy'
                        and tracker.blade and (tracker.blade[1] or now-loop.last_seen<=.12)):
                    scale,position,middle = tracker.blade
                    lane = 2*round(390*scale)
                    row,start = position or (middle[1],middle[0]-lane/2)
                    center = start+lane/2 + small.x-ability.x
                    reel_y = row+small.y-ability.y
                    marker = knife_marker(ability.grab(),center,reel_y,lane)
                    due = judgement.due(tick,marker)
                    if due and strike(due):
                        judgement.fired = True
                        state += ' / Soul Judgement'
                if opponent and loop.last_seen is not None:
                    due = parry.due(now,loop.controller.lead)
                    if due and strike(due):
                        parry.clicked(max(due,now+loop.controller.lead))
                        state += ' / Parry'
                if migu and counter and loop.last_seen is not None:
                    span = SPAN*tracker.zoom
                    due = counter.due(tick,counter_line(ability.grab(),migu[1]+span/2+small.x-ability.x,span))
                    if due and strike(due):
                        counter.fired = True
                        state += ' / Counterattack'
                # Only confirmed reels get arrows. Suppress scenery and
                # result-screen matches throughout the reset and next cast.
                visible = reading if scanning or loop.mode == 'Reeling' else None
                if guide:
                    overlay = (hwnd,x+small.x,y+small.y,frame.shape[1],visible) if visible else None
                    if loop.mode=='Finding bar':
                        blade,hidden_reel = tracker.blade,None
                        if blade and blade[1]:
                            hidden_reel = *blade[1],2*round(390*blade[0])
                        elif presence.position and reel_present is True:
                            hidden_reel = presence.position
                        if hidden_reel:
                            row,start,lane = hidden_reel
                            overlay = (hwnd,x+small.x,y+small.y,frame.shape[1],
                                       Reading(start,start,start,row,lane,start),True)
                    guide(overlay)
                if scanning:
                    state = 'Following motion' if reading else 'Waiting for a reel'
                shaking = (not scanning and not reading and settings.shake
                           and state in ('Waiting', 'Waiting for hook'))
                if navigation and shaking and loop.mode=='Waiting':
                    navigation.expect(tick)
                if shaking and now>=scan and (not navigation or navigation.time_to_look(tick)):
                    screen = full.grab()
                    button = shakes.find(screen)
                    # On a slow PC this search must leave the game some room.
                    done = time.perf_counter()
                    scan = done+max(.06,done-now)
                    if navigation and not button:
                        # Covered by text, most likely.
                        navigation.next_look = tick+navigation.LOOK
                    if button:
                        shaken = True
                        state = 'SHAKE   /   Mouse'
                        point = x+button[0],y+button[1]
                        pressed = preview
                        if not preview:
                            mouse.check(point)
                        if navigation:
                            selected = navigated(screen,button,shakes.size or 1)
                            pressed = navigation.press(button,selected,tick)
                        if not pressed:
                            mouse.move(point)
                            # Give the game two frames to notice each step.
                            stop.wait(.040)
                            mouse.set(True)
                            stop.wait(.040)
                            mouse.set(False)
                            scan = time.perf_counter() + .15
                if navigation:
                    navigation.pressing = shaking and tick<navigation.until
                    if navigation.pressing:
                        state = 'SHAKE   /   Navigation'
                frames += 1
                if now-start >= .5:
                    fps = round(frames/(now-start))
                    frames, start = 0, now
                if now >= refresh or state != last:
                    report(state, visible, frame, fps, loop.reels, down)
                    refresh, last = now+.05, state
                # The game hardly ever draws more than 60 pictures a second.
                delay = .015 if reading or loop.last_seen else .030
                stop.wait(max(0, delay-(time.perf_counter()-tick)))
    finally:
        mouse.set(False)
        found = dict(open=hotbar_text.known,lure=lure.known,caught=notice.known,shake=shakes.size)
        known.update({part:size for part,size in found.items() if size})
