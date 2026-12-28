# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Render tracking annotations separately from the detector's input."""
import ctypes
from contextlib import ExitStack
from functools import lru_cache

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import win32api
import win32con as con
import win32gui as gui

from desktop import Bitmap, Capture


INK = '#082435'
FISH = '#ffb668'
MINT = '#63e0c7'
BORDER = '#82cbff'


@lru_cache(maxsize=8)
def font(size):
    return ImageFont.truetype('segoeuib.ttf', size)


def draw_guides(image, reading, frame_width, origin, scale=1, borders_only=False):
    """Origin maps the captured strip's x=0 and the track centre row."""
    draw = ImageDraw.Draw(image)
    x0, y = origin
    def project(x):
        return round(x0+x*scale)

    start, end = map(project, reading.borders(frame_width))
    unit = min(1.5,max(.85,(end-start)/780))
    radius = max(9,round((end-start)*.029))
    face = font(round(14*unit))

    def tag(x,cy,text,color):
        half = round(draw.textlength(text,font=face)/2+6*unit)
        height = round(10*unit)
        draw.rounded_rectangle((x-half,cy-height,x+half,cy+height),
                               radius=height,fill=INK,outline=color)
        draw.text((x,cy-1),text,fill=color,anchor='mm',font=face)

    def arrow(x,cy,dx,dy,color):
        # Tip at (x,cy). Outline keeps the arrows visible on snow and water.
        points = [(0,0),(-10,-7),(-10,-2),(-19,-2),(-19,2),(-10,2),(-10,7)]
        polygon = [(round(x+unit*(a*dx-b*dy)),round(cy+unit*(a*dy+b*dx)))
                   for a,b in points]
        draw.polygon(polygon,fill=color,outline=INK,width=1)

    for x,direction in ((start,1),(end,-1)):
        draw.line((x,y-radius,x,y+radius),fill=INK,width=4)
        draw.line((x,y-radius,x,y+radius),fill=BORDER,width=2)
        arrow(x-direction*2,y,direction,0,BORDER)

    if borders_only:
        return
    left, right = project(reading.left), project(reading.right)
    middle, fish = project(reading.center), project(reading.fish)
    tip = y-round((end-start)*.042)-2
    arrow(fish,tip,0,1,FISH)
    tag(fish,tip-round(28*unit),'Fish',FISH)

    base = y+radius+2
    line = base+round(17*unit)
    for color,weight in ((INK,4),(MINT,2)):
        draw.line((left,line,right,line),fill=color,width=weight)
    for x in (left,right):
        arrow(x,base,0,-1,MINT)
    # A short centre tick stays visible even when the fish is dead centre.
    draw.line((middle,base,middle,base+round(7*unit)),fill=INK,width=4)
    draw.line((middle,base,middle,base+round(7*unit)),fill=MINT,width=2)
    label_y = line if right-left > 88*unit else line+round(13*unit)
    width = f'~{reading.width}' if reading.estimated_width else str(reading.width)
    tag(middle,label_y,f'{width} px',MINT)


class ReelOverlay:
    """Click-through, non-activating layered window owned by the Tk thread."""
    def __init__(self):
        self.hwnd = None
        self.unseen = None
        self.bitmap = None
        self.resources = ExitStack()
        self.visible = False

    def show(self, game, screen_x, screen_y, frame_width, reading, borders_only=False):
        if gui.GetForegroundWindow() != game:
            self.hide()
            return
        if Capture.from_screen and self.unseen is None:
            self.close()
        if not self.hwnd:
            self.create(Capture.from_screen)
        if Capture.from_screen and not self.unseen:
            return
        # Round up to avoid reallocating on small changes in detected width.
        left,right = reading.borders(frame_width)
        center = round((left+right)/2)
        width = ((round(reading.lane)+100+255)//256)*256
        height = max(168,round(width*.10)+112)
        offset = width//2-center
        image = Image.new('RGBA',(width,height))
        draw_guides(image,reading,frame_width,(offset,height//2),borders_only=borders_only)
        self.paint(image,(screen_x-offset,screen_y+reading.y-height//2))

    def create(self, unseen):
        style = con.WS_EX_TRANSPARENT | con.WS_EX_TOOLWINDOW | con.WS_EX_NOACTIVATE
        self.hwnd = gui.CreateWindowEx(style,'Static','',con.WS_POPUP,
                                       0,0,0,0,0,0,0,None)
        if unseen:
            # Keep the arrows out of our pictures of the screen. Windows 10
            # 2004 and later can, but only before the window is layered.
            self.unseen = bool(ctypes.windll.user32.SetWindowDisplayAffinity(self.hwnd,0x11))
        gui.SetWindowLong(self.hwnd,con.GWL_EXSTYLE,style | con.WS_EX_LAYERED)

    def paint(self, image, position):
        size = image.size
        if not self.bitmap or self.bitmap.size != size:
            self.resources.close()
            self.bitmap = None
            self.bitmap = self.resources.enter_context(Bitmap(size))
        # Nothing drawn here is half transparent, so the colors only have to change places.
        cv.cvtColor(np.asarray(image),cv.COLOR_RGBA2BGRA,dst=self.bitmap.pixels)
        gui.UpdateLayeredWindow(self.hwnd,0,position,size,self.bitmap.dst,(0,0),
                                0,(0,0,255,con.AC_SRC_ALPHA),con.ULW_ALPHA)
        if not self.visible:
            gui.SetWindowPos(self.hwnd,con.HWND_TOPMOST,0,0,0,0,con.SWP_NOACTIVATE |
                             con.SWP_NOMOVE | con.SWP_NOSIZE | con.SWP_SHOWWINDOW)
            self.visible = True

    def hide(self):
        if self.visible:
            gui.ShowWindow(self.hwnd,con.SW_HIDE)
            self.visible = False

    def close(self):
        self.hide()
        if self.hwnd:
            gui.DestroyWindow(self.hwnd)
            self.hwnd = None
        self.resources.close()
        self.bitmap = None


class Notice(ReelOverlay):
    """A message at the top of the screen that never takes the focus.

    Windows holds back its own notifications while a game is in front.
    """
    def say(self, text):
        if not self.hwnd:
            self.create(True)
        monitor = win32api.MonitorFromWindow(gui.GetForegroundWindow(),con.MONITOR_DEFAULTTOPRIMARY)
        left,top,right,_ = win32api.GetMonitorInfo(monitor)['Work']
        unit = max(1,(right-left)/1920)
        face,small = font(round(19*unit)),font(round(13*unit))
        pad = round(20*unit)
        draw = ImageDraw.Draw(Image.new('RGBA',(1,1)))
        lines = text.split('\n')
        width = round(max(draw.textlength(line,font=face) for line in lines))+2*pad
        step,head = round(27*unit),round(24*unit)
        height = 2*pad+head+step*len(lines)
        image = Image.new('RGBA',(width,height))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((1,1,width-2,height-2),radius=pad//2,fill=INK,outline=MINT,width=2)
        draw.text((pad,pad-4),'kana macro',fill=MINT,font=small)
        for i,line in enumerate(lines):
            draw.text((pad,pad+head+i*step-4),line,fill='white',font=face)
        self.paint(image,((left+right-width)//2,top+round(70*unit)))
