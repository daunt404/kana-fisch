# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Fast pictures of the screen through Windows' desktop duplication.

BitBlt waits for the screen on every call, which left a friend's laptop at
nine looks a second. Here one new picture serves every region that is read
from it, whichever way it was taken.
"""
import ctypes
from ctypes import wintypes as wt
import struct
import threading
import time

import numpy as np
import win32api
import win32con as con
import win32gui as gui

LOST,TIMEOUT = -0x7785FFDA,-0x7785FFD9


gdi = ctypes.WinDLL('gdi32', use_last_error=True)
gdi.CreateCompatibleDC.argtypes = [wt.HDC]
gdi.CreateCompatibleDC.restype = wt.HDC
gdi.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                 ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi.CreateDIBSection.restype = wt.HANDLE
gdi.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
gdi.SelectObject.restype = wt.HANDLE
gdi.BitBlt.argtypes = [wt.HDC, wt.INT, wt.INT, wt.INT, wt.INT, wt.HDC, wt.INT, wt.INT, wt.DWORD]
gdi.DeleteDC.argtypes = [wt.HDC]


class Bitmap:
    """A reusable top-down BGRA buffer shared with a Windows drawing context."""
    def __init__(self, size, hwnd=0):
        self.size = size
        self.hwnd = hwnd

    def __enter__(self):
        self.screen = gui.GetDC(self.hwnd)
        self.dst = gdi.CreateCompatibleDC(self.screen)
        w, h = self.size
        header = struct.pack('<IiiHH24x', 40, w, -h, 1, 32)
        bits = ctypes.c_void_p()
        self.bmp = gdi.CreateDIBSection(self.screen, header, 0, ctypes.byref(bits), None, 0)
        if not self.bmp or not self.dst:
            self.__exit__()
            raise OSError('Could not allocate the capture buffer.')
        self.old = gdi.SelectObject(self.dst, self.bmp)
        buf = (ctypes.c_ubyte * (w*h*4)).from_address(bits.value)
        self.pixels = np.ctypeslib.as_array(buf).reshape(h, w, 4)
        return self

    def __exit__(self, *_):
        if getattr(self, 'old', None):
            gdi.SelectObject(self.dst, self.old)
        if self.dst:
            gdi.DeleteDC(self.dst)
        if self.bmp:
            gui.DeleteObject(self.bmp)
        gui.ReleaseDC(self.hwnd, self.screen)


def guid(text):
    a,b,c,d,e = text.split('-')
    return (ctypes.c_ubyte*16)(*bytes.fromhex(a)[::-1],*bytes.fromhex(b)[::-1],*bytes.fromhex(c)[::-1],
                               *bytes.fromhex(d+e))


FACTORY = guid('770aae78-f26f-4dba-a829-253c83d1b387')
OUTPUT1 = guid('00cddea8-939b-4b83-a340-a685226666cc')
TEXTURE = guid('6f15aaf2-d208-4e89-9ab4-489535d34f9c')


class OutputDesc(ctypes.Structure):
    _fields_ = [('name',wt.WCHAR*32),('area',wt.RECT),('attached',wt.BOOL),('rotation',wt.UINT),
                ('monitor',wt.HMONITOR)]


class FrameInfo(ctypes.Structure):
    _fields_ = [('presented',ctypes.c_longlong),('mouse',ctypes.c_longlong),('frames',wt.UINT),
                ('coalesced',wt.BOOL),('masked',wt.BOOL),('pointer',wt.INT*3),('metadata',wt.UINT),
                ('shape',wt.UINT)]


class TextureDesc(ctypes.Structure):
    _fields_ = [(name,wt.UINT) for name in ('width','height','mips','layers','format','samples','quality',
                                            'usage','bind','access','misc')]


class Mapped(ctypes.Structure):
    _fields_ = [('data',ctypes.c_void_p),('pitch',wt.UINT),('depth',wt.UINT)]


class Com:
    """A pointer to a Windows object whose methods are called by their place in its table."""
    def __init__(self):
        self.pointer = ctypes.c_void_p()

    @property
    def new(self):
        return ctypes.byref(self.pointer)

    def __call__(self, place, *args, fine=()):
        table = ctypes.cast(self.pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        kinds = [type(arg) if isinstance(arg,ctypes._SimpleCData) else ctypes.c_void_p for arg in args]
        result = ctypes.WINFUNCTYPE(ctypes.c_long,ctypes.c_void_p,*kinds)(table[place])(self.pointer,*args)
        if result<0 and result not in fine:
            raise OSError(f'Screen picture failed: {result & 0xFFFFFFFF:08X}')
        return result

    def release(self):
        if self.pointer:
            table = ctypes.cast(self.pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            ctypes.WINFUNCTYPE(wt.ULONG,ctypes.c_void_p)(table[2])(self.pointer)
            self.pointer = ctypes.c_void_p()


class Duplicate:
    """The latest picture of one monitor."""
    def __init__(self, monitor):
        self.objects = []
        self.mapped = self.image = None
        self.fresh = time.monotonic()
        try:
            self.open(monitor)
            # It can start with a black picture.
            until = time.monotonic()+.5
            while (self.image is None or not self.image[::8,::8,:3].any()) and time.monotonic()<until:
                self.refresh(50)
            if self.image is None or not self.image[::8,::8,:3].any():
                raise OSError('The screen sent no picture.')
        except BaseException:
            self.close()
            raise

    def new(self):
        self.objects.append(Com())
        return self.objects[-1]

    def open(self, monitor):
        factory = self.new()
        if ctypes.windll.dxgi.CreateDXGIFactory1(FACTORY,factory.new)<0:
            raise OSError('No DXGI.')
        output = adapter = None
        uint = wt.UINT
        for i in range(16):
            adapter = self.new()
            if factory(12,uint(i),adapter.new,fine=(-0x7785FFFE,))<0:
                raise OSError('That monitor has no graphics card.')
            for j in range(16):
                output = self.new()
                if adapter(7,uint(j),output.new,fine=(-0x7785FFFE,))<0:
                    output = None
                    break
                desc = OutputDesc()
                output(7,ctypes.byref(desc))
                if desc.monitor==monitor:
                    break
            if output:
                break
        if desc.rotation>1:
            raise OSError('The screen is turned.')
        self.left,self.top = desc.area.left,desc.area.top
        device,self.context = self.new(),self.new()
        create = ctypes.windll.d3d11.D3D11CreateDevice
        create.argtypes = [ctypes.c_void_p,uint,ctypes.c_void_p,uint,ctypes.c_void_p,uint,uint,
                           ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p]
        if create(adapter.pointer,0,None,0x20,None,0,7,device.new,None,self.context.new)<0:
            raise OSError('No Direct3D 11.')
        output1,self.copies = self.new(),self.new()
        output(0,OUTPUT1,output1.new)
        output1(22,device.pointer,self.copies.new)
        self.size = desc.area.bottom-desc.area.top,desc.area.right-desc.area.left
        self.staging = self.new()
        # BGRA, in memory the processor can read.
        wanted = TextureDesc(self.size[1],self.size[0],1,1,87,1,0,3,0,0x20000,0)
        device(5,ctypes.byref(wanted),None,self.staging.new)

    def refresh(self, wait=0):
        """Take the newest picture, if there is one."""
        info,frame = FrameInfo(),Com()
        if self.copies(8,wt.UINT(wait),ctypes.byref(info),frame.new,fine=(TIMEOUT,))<0:
            return
        texture = Com()
        try:
            if info.presented or self.image is None:
                frame(0,TEXTURE,texture.new)
                desc = TextureDesc()
                ctypes.WINFUNCTYPE(None,ctypes.c_void_p,ctypes.c_void_p)(self.method(texture,10))(
                    texture.pointer,ctypes.byref(desc))
                if (desc.height,desc.width,desc.format)!=(*self.size,87):
                    raise OSError('Unexpected kind of screen picture.')
                self.unmap()
                ctypes.WINFUNCTYPE(None,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p)(
                    self.method(self.context,47))(self.context.pointer,self.staging.pointer,texture.pointer)
                mapped = Mapped()
                self.context(14,self.staging.pointer,wt.UINT(0),wt.UINT(1),wt.UINT(0),ctypes.byref(mapped))
                self.mapped = mapped
                height,width = self.size
                memory = (ctypes.c_ubyte*(mapped.pitch*height)).from_address(mapped.data)
                self.image = np.ctypeslib.as_array(memory).reshape(height,mapped.pitch//4,4)[:,:width]
                self.fresh = time.monotonic()
        finally:
            texture.release()
            frame.release()
            self.copies(14,fine=(LOST,))

    @staticmethod
    def method(thing, place):
        return ctypes.cast(thing.pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][place]

    def unmap(self):
        self.image = None
        if self.mapped:
            ctypes.WINFUNCTYPE(None,ctypes.c_void_p,ctypes.c_void_p,wt.UINT)(self.method(self.context,15))(
                self.context.pointer,self.staging.pointer,0)
            self.mapped = None

    def close(self):
        self.unmap()
        for thing in reversed(self.objects):
            thing.release()
        self.objects = []


class Slow(Bitmap):
    """The same through BitBlt, for a PC that refuses duplication."""
    def __init__(self, monitor):
        self.left,self.top,right,bottom = win32api.GetMonitorInfo(monitor)['Monitor']
        super().__init__((right-self.left,bottom-self.top))
        self.__enter__()
        self.size = bottom-self.top,right-self.left
        self.image = self.pixels
        self.refresh()

    def refresh(self):
        height,width = self.size
        if not gdi.BitBlt(self.dst,0,0,width,height,self.screen,self.left,self.top,con.SRCCOPY):
            raise OSError('BitBlt failed.')
        gdi.GdiFlush()

    def close(self):
        self.image = None
        self.__exit__()


class Screen:
    """One view shared by every region, since Windows allows a program only one duplicate per monitor."""
    def __init__(self):
        self.lock = threading.Lock()
        self.users = 0
        self.view = self.monitor = None
        self.retry,self.pause,self.check = 0,1,0
        # Between two calls of look() every region shares one picture.
        self.paced = False
        self.old = True
        self.trouble,self.cost = '',0

    def enter(self):
        with self.lock:
            self.users += 1

    def leave(self):
        with self.lock:
            self.users -= 1
            if not self.users:
                self.drop()
                self.paced = False

    def look(self):
        """Let the next region take a new picture. The ones after it share that."""
        self.paced = self.old = True

    def open(self):
        """Duplication where it works."""
        if time.monotonic()>=self.retry:
            self.drop()
            try:
                self.view = Duplicate(self.monitor)
                if self.differs(False):
                    raise OSError('The screen picture has other colours.')   # HDR does that.
                return
            except OSError as error:
                self.failed(error)
        if self.view is None:
            self.view = Slow(self.monitor)

    def differs(self, stale):
        """Whether duplication shows something else than BitBlt does."""
        try:
            slow = Slow(self.monitor)
        except OSError:
            return False
        try:
            fresh = self.view.fresh
            self.view.refresh()
            if stale and self.view.fresh!=fresh:
                return False
            gap = abs(slow.image[::8,::8,:3].astype(np.int16)-self.view.image[::8,::8,:3])
            return bool((gap>12).mean()>.002 if stale else np.median(gap)>6)
        finally:
            slow.close()

    def drop(self):
        if self.view:
            self.view.close()
        self.view = None

    def failed(self, error):
        # A try can take half a second, so let them get rare.
        self.trouble = str(error)
        self.drop()
        self.retry,self.pause = time.monotonic()+self.pause,min(64,self.pause*4)

    def grab(self, x, y, size, copy=np.ndarray.copy):
        """The BGRA pixels at this place, or None where duplication can't see them.

        `copy` takes them out of the shared picture, and may convert them on the way.
        """
        width,height = size
        with self.lock:
            monitor = int(win32api.MonitorFromPoint((x+width//2,y+height//2),con.MONITOR_DEFAULTTONEAREST))
            if monitor!=self.monitor:
                self.drop()
                self.monitor,self.retry,self.pause = monitor,0,1
            try:
                if self.view is None or self.old or not self.paced:
                    start = time.perf_counter()
                    if self.view is None or isinstance(self.view,Slow) and time.monotonic()>=self.retry:
                        self.open()
                    else:
                        self.view.refresh()
                        now = time.monotonic()
                        if not isinstance(self.view,Slow) and now>=max(self.check,self.view.fresh+.5):
                            # Windows 11 sometimes stops sending new pictures of a game.
                            self.check = now+2
                            if self.differs(True):
                                self.pause = 64
                                raise OSError('The screen picture stood still.')
                    self.cost += .1*((time.perf_counter()-start)*1000-self.cost)
                    self.old = False
                x,y = x-self.view.left,y-self.view.top
                rows,cols = self.view.size
                if x<0 or y<0 or x+width>cols or y+height>rows:
                    return
                return copy(self.view.image[y:y+height,x:x+width])
            except OSError as error:
                # Another program or a change of screen mode took it.
                self.failed(error)


screen = Screen()
