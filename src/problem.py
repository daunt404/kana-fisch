# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Record what the macro sees on a PC where it fails, and send it to kana."""
import ctypes
from io import BytesIO
import json
import platform
import threading
import time
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

import cv2 as cv
import win32api
import win32gui as gui

import desktop
from duplicate import screen as fast_screen
from updater import VERSION, app_folder

try:
    # shortcut: anyone can dig this link out of the app and post to the channel, use a relay server if that happens.
    from report_link import WEBHOOK
except ImportError:
    WEBHOOK = None   # Only kana's own builds can send. Others keep the report beside the app.

SECONDS = 60
LIMIT = 10_000_000   # Discord refuses files over 10 MB.


def pack(path):
    """The report, with fewer pictures if it is too large to send."""
    data,step = path.read_bytes(),1
    while len(data)>LIMIT and step<SECONDS:
        step += 1
        smaller = BytesIO()
        with ZipFile(path) as report, ZipFile(smaller,'w',ZIP_DEFLATED) as kept:
            for name in report.namelist():
                if name.endswith('.json') or int(name.split('-')[0])%step==0:
                    kept.writestr(name,report.read(name))
        data = smaller.getvalue()
    return data


def send(path, note):
    """Post the report in kana's Discord channel."""
    edge = uuid4().hex
    # Nobody gets pinged by what the note says. Discord takes 2000 letters.
    message = json.dumps(dict(content=f'kana macro {VERSION}\n{note[:1800]}',allowed_mentions=dict(parse=[])))
    body = (f'--{edge}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
            f'Content-Type: application/json\r\n\r\n{message}\r\n'
            f'--{edge}\r\nContent-Disposition: form-data; name="files[0]"; filename="{path.name}"\r\n'
            'Content-Type: application/zip\r\n\r\n').encode()+pack(path)+f'\r\n--{edge}--\r\n'.encode()
    # Discord turns away Python's own name.
    with urlopen(Request(WEBHOOK+'?wait=true',body,{'Content-Type':f'multipart/form-data; boundary={edge}',
                                                    'User-Agent':'kana macro'}),timeout=60) as answer:
        return json.load(answer)


def save_appraisal(hwnd, pictures, log, state, end):
    """Keep what appraising saw and read when it had to stop, for the same report."""
    path = app_folder()/'kana report.zip'
    try:
        about = facts(hwnd)
    except Exception as error:   # The game may be gone.
        about = dict(version=VERSION,trouble=repr(error))
    with ZipFile(path,'w',ZIP_DEFLATED) as report:
        report.writestr('facts.json',json.dumps(about,indent=1))
        for number,(when,pixels) in enumerate(pictures):
            report.writestr(f'{number:03d}-{when:05.1f}-look.jpg',cv.imencode('.jpg',pixels,[cv.IMWRITE_JPEG_QUALITY,92])[1].tobytes())
        report.writestr('states.json',json.dumps(dict(end=end,**state,log=list(log)),indent=1,default=str))
    return path


def facts(hwnd):
    user = ctypes.windll.user32
    x,y = gui.ClientToScreen(hwnd,(0,0))
    _,_,w,h = gui.GetClientRect(hwnd)
    cover = gui.WindowFromPoint((x+w//2,y+h//2))
    _,name,shielded = desktop.front_program()
    aware = ctypes.c_int()
    ctypes.windll.shcore.GetProcessDpiAwareness(None,ctypes.byref(aware))
    cards = []
    while True:
        try:
            cards.append(win32api.EnumDisplayDevices(None,len(cards)))
        except win32api.error:
            break
    return dict(version=VERSION,windows=platform.version(),program=name,shielded=shielded,
                client=[x,y,w,h],window=gui.GetWindowRect(hwnd),
                on_top=None if cover==hwnd else gui.GetClassName(cover),
                dpi=dict(system=user.GetDpiForSystem(),game=user.GetDpiForWindow(hwnd),aware=aware.value),
                monitors=[rect for _,_,rect in win32api.EnumDisplayMonitors()],
                cards=[(card.DeviceString,card.StateFlags) for card in cards])


class Recorder:
    """Pictures of the game from its own thread, so tracking keeps its pace."""
    def __init__(self, hwnd, stop):
        self.hwnd,self.stop = hwnd,stop
        self.path = app_folder()/'kana report.zip'
        self.start = time.monotonic()
        self.states = []
        self.view = ''
        self.zip = ZipFile(self.path,'w',ZIP_DEFLATED)
        self.thread = threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def note(self, state, reading, frame, fps, reels, down):
        last = self.states[-1] if self.states else [0,None]
        now = round(time.monotonic()-self.start,2)
        if state!=last[1] or now-last[0]>=.25:
            self.states.append([now,state,fps,reading and [reading.left,reading.right,round(reading.fish),
                                                          reading.y,round(reading.lane),reading.profile_name]])

    def picture(self, number, screen, top):
        _,_,w,h = desktop.geometry(self.hwnd)
        with desktop.Capture((0,round(h*top),w,h),self.hwnd,screen) as view:
            pixels = view.grab()
            if fast_screen.view:
                self.view = type(fast_screen.view).__name__
            saved = cv.imencode('.jpg',pixels,[cv.IMWRITE_JPEG_QUALITY,80])[1]
        name = f'{number:03d}-{time.monotonic()-self.start:05.1f}-{"screen" if screen else "window"}.jpg'
        self.zip.writestr(name,saved.tobytes())

    def run(self):
        number = 0
        try:
            self.zip.writestr('facts.json',json.dumps(facts(self.hwnd),indent=1))
            while True:
                # The whole game now and then, otherwise the part with the reel.
                whole = number%8==0
                self.picture(number,True,0 if whole else .5)
                if whole:
                    self.picture(number,False,0)
                number += 1
                if time.monotonic()-self.start>=SECONDS or self.stop.wait(1):
                    break
        except Exception as error:
            self.states.append([round(time.monotonic()-self.start,2),f'Recording failed: {error!r}'])
        self.stop.set()

    def save(self, end, sizes=None):
        self.stop.set()
        self.thread.join()
        self.zip.writestr('states.json',json.dumps(dict(end=end,sizes=sizes,from_screen=desktop.Capture.from_screen,view=self.view,
                                                       trouble=fast_screen.trouble,cost=round(fast_screen.cost,1),
                                                       states=self.states)))
        self.zip.close()
        return self.path
