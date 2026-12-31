# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""All coordinates here are relative to the captured strip. Images are BGR."""
import base64
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
import math
from pathlib import Path
import time

import cv2 as cv
import numpy as np
from lullaby import steer
from migu import CLEAR, UNSURE, Escape
from profiles import shown_at
from scanner import SPAN, Scanner, reel_roi, track_width, fill_bounds, find_bar, follow_reel, gradient_bounds, line_core
from occlusion import Occlusion


@dataclass(frozen=True)
class Reading:
    left: int
    right: int
    fish: float
    y: int
    lane: float
    lane_start: int | None = None
    profile_name: str = ''
    estimated: bool = False
    estimated_width: bool = False

    def borders(self, frame_width):
        start = self.lane_start if self.lane_start is not None else (frame_width-self.lane)/2
        return start, start+self.lane

    @property
    def center(self):
        return (self.left + self.right) / 2

    @property
    def width(self):
        return self.right - self.left

    @property
    def local_center(self):
        return self.center - (self.lane_start or 0)

    def consistent_with(self, old):
        return (abs(self.lane-old.lane)<=max(20,.04*self.lane)
                and abs(self.y-old.y)<=max(8,.08*self.lane)
                and abs(self.local_center-old.local_center)<=.18*self.lane)


def regions(mask):
    contours = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
    return map(cv.boundingRect, contours)


class CatchNotice:
    """Match the 'You just caught' text at any size, ignoring the variable item name."""
    SIZES = [round(.6*1.1**i,3) for i in range(16)]

    def __init__(self, width, height, known=None):
        self.width,self.height = width,height
        # The lines are centred and stack upwards, so larger ones start further left and higher.
        self.roi = (max(0,int(width/2-height*.75)),int(height*.62),
                    min(width,int(width/2+height*.25)),int(height*.87))
        # High-pass luminance from the first saved catch, before the item name.
        with np.load(Path(__file__).with_name('catch-notice.npz')) as data:
            self.text = data['text'].astype(np.float32)
        # A size from an earlier run counts as likely until it is seen again.
        self.saved = bool(known)
        self.usual = [known] if known else list(dict.fromkeys([round(height/1017,3),round(width/1920,3),1.]))
        self.known = None
        self.turn = 0

    def visible(self, image):
        gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
        # Scenery and other text stay below .33; the text half faded in over a checkered wall gets .47.
        size = self.known or self.usual[self.turn%len(self.usual)]
        if self.score(gray,size)>=.45:
            self.known = size
            return True
        # Look for a few other sizes each time. They have to match better.
        self.turn += 1
        if self.known or self.saved:
            # It rarely changes, so don't spend much on that.
            step = 16 if self.known else 5
            sizes = self.SIZES[self.turn//4%step::step] if self.turn%4==1 else ()
        else:
            sizes = self.SIZES[self.turn%5::5]
        for near in sizes:
            match,size = self.search(gray,near)
            if match>=.45:
                match,size = max((self.score(gray,s),s) for s in (size*.99,size,size*1.01))
                if match>=.5:
                    self.known = round(size,3)
                    return True
        return False

    def score(self, gray, size):
        """How well the text matches at exactly this size. 2% off is already too much."""
        scale = min(1,1/size)
        gray = self.part(gray,size)
        word = self.word(size*scale)
        if len(word)<18:
            return self.compare(self.detail(gray,scale,size),word).max(initial=0)
        # Half the detail tells the few places worth a close look.
        places = self.compare(self.detail(gray,scale/2,size),self.word(size*scale/2))
        best = 0
        for _ in range(4 if places.size else 0):
            _,match,_,(x,y) = cv.minMaxLoc(places)
            if match<.1:
                break
            places[max(0,y-3):y+4,max(0,x-5):x+6] = -1
            left,top = (max(0,int((2*v-8)/scale)) for v in (x,y))
            spot = gray[top:int((2*y+word.shape[0]+9)/scale)+1,left:int((2*x+word.shape[1]+9)/scale)+1]
            best = max(best,self.compare(self.detail(spot,scale,size),word).max(initial=0))
        return best

    def search(self, gray, near):
        """The best match and its size within 5% of this one: a single word tells where to try the whole text."""
        scale = min(1,.75/near)
        detail,size = self.detail(self.part(gray,near),scale,near),near*scale
        places = self.compare(detail,self.word(size,40,78))
        best = 0,near
        for _ in range(3 if places.size else 0):
            _,match,_,(x,y) = cv.minMaxLoc(places)
            if match<.4:
                break
            spot = detail[max(0,y-2):y+round(24*size)+4,max(0,round(x-44*size)):round(x+120*size)+4]
            for change in (.964,.988,1.012,1.036):
                best = max(best,(self.compare(spot,self.word(size*change)).max(initial=0),near*change))
            places[max(0,y-3):y+4,max(0,x-5):x+6] = -1
        return best

    def part(self, gray, size):
        # Lines of the usual size reach .45 of the height to the left and up to .69 of it.
        grown = max(1,size*1017/self.height)
        left = max(0,int(self.width/2-.6*grown*self.height)-self.roi[0])
        top = max(0,int((.79-.11*grown)*self.height)-self.roi[1])
        return gray[top:,left:]

    @staticmethod
    def detail(gray, scale, size):
        if scale<1:
            gray = cv.resize(gray,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
        return cv.subtract(gray,cv.GaussianBlur(gray,(7,7),1.7*min(1,size*scale)),dtype=cv.CV_32F)

    def word(self, size, start=0, stop=None):
        word = cv.resize(self.text[:,start:stop],None,fx=size,fy=size)
        return word-word.mean()

    @staticmethod
    def compare(detail, word):
        if word.shape[0]>detail.shape[0] or word.shape[1]>detail.shape[1]:
            return np.empty((0,0),np.float32)
        # Neither has a mean to subtract, which makes this as good as CCOEFF and faster.
        return cv.matchTemplate(detail,word,cv.TM_CCORR_NORMED)


@lru_cache(maxsize=1)
def prompts():
    """Pictures of what the game shows: the SHAKE lettering, the notes and "Lure Progress"."""
    with np.load(Path(__file__).with_name('prompts.npz')) as data:
        return {name:data[name].astype(np.float32) for name in data}


def summit(scores):
    """The highest score and its place, between the pixels."""
    _,best,_,(x,y) = cv.minMaxLoc(scores)
    def between(before, after):
        bend = before+after-2*best
        return .5*(before-after)/bend if bend<0 else 0
    rows,columns = scores.shape
    right = between(float(scores[y,x-1]),float(scores[y,x+1])) if 0<x<columns-1 else 0
    down = between(float(scores[y-1,x]),float(scores[y+1,x])) if 0<y<rows-1 else 0
    return best,x+right,y+down


class ScreenViews:
    """Smaller and gray versions of one picture, each made once and only if needed.

    `memory` keeps the arrays for the next picture, since new ones this large cost more time than what is done in them.
    """
    def __init__(self, frame, memory=None):
        self.frame = frame
        self.rings = {}
        self.memory = {} if memory is None else memory

    def kept(self, name, make, *args, **more):
        self.memory[name] = make(*args,dst=self.memory.get(name),**more)
        return self.memory[name]

    @cached_property
    def gray(self):
        return self.kept('gray',cv.cvtColor,self.frame,cv.COLOR_BGR2GRAY)

    @cached_property
    def half(self):
        height,width = self.frame.shape[:2]
        return self.kept('half',cv.resize,self.frame[:height&-2,:width&-2],(width//2,height//2),interpolation=cv.INTER_AREA)

    @cached_property
    def half_gray(self):
        return self.kept('half gray',cv.cvtColor,self.half,cv.COLOR_BGR2GRAY)

    def ring(self, level):
        """Where the picture, halved this many times, has the color of the ring, from 0 to 255."""
        if level not in self.rings:
            self.rings[level] = ring_tint(self.half,self.memory) if level==1 else cv.resize(
                self.ring(level-1),None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
        return self.rings[level]


class ShakeFinder:
    """Match the word SHAKE, then require the thin ring around it."""
    # Perks, rods and the size of the player's UI change the button.
    SIZES = [round(1.02*1.07**i,3) for i in range(-10,15)]
    USUAL = .998

    def __init__(self, known=None):
        self.size = known
        self.turn = 0
        self.memory = {}

    def find(self, frame):
        """Look for the last size first, and for a few others each time."""
        views = ScreenViews(frame,self.memory)
        # Once the size is known it rarely changes. Between two looks for it, there is
        # time for one other size or for the ring.
        known = self.size
        other = not known or self.turn%2
        if known:
            sizes = [known]+[self.SIZES[self.turn//2%len(self.SIZES)]]*other
        else:
            sizes = [self.USUAL,*self.SIZES[self.turn%6::6]]
        found = self.match(frame,dict.fromkeys(sizes),views)
        self.turn += 1
        if found:
            self.size = found[2]
            # A button still growing gets larger, so start there once this size no longer fits.
            self.turn = 2*sum(size<=self.size for size in self.SIZES)+1
            return found[:2]
        if known and other:
            return None
        # The game writes messages across the button. The ring still shows.
        # Under text it takes the exact size, and the last one can be that of a button still growing.
        sizes = (known,1,known*.97,known*1.03) if known else (1,self.SIZES[self.turn*7%len(self.SIZES)])
        for size in dict.fromkeys(sizes):
            found = find_ring(frame,size,views)
            if found:
                self.size = size
                return found

    @staticmethod
    def word(scale):
        word = cv.resize(prompts()['shake'],None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
        # Without a mean the plain correlation is as good as CCOEFF and faster.
        return word-word.mean()

    @staticmethod
    def bright_detail(shared, area, shrink):
        """The bright detail in this part of the picture, and where there is any.

        Detail alone, so a light sea or sand behind the button doesn't matter.
        """
        left,top,right,bottom = area
        if shrink>.5:
            small,rest = shared.gray[top:bottom,left:right],shrink
        else:
            # Halving takes hardly any time, and saves most of it afterwards.
            small,rest = shared.half_gray[top//2:bottom//2,left//2:right//2],2*shrink
        if rest<1:
            small = cv.resize(small,None,fx=rest,fy=rest,interpolation=cv.INTER_AREA)
        small = cv.subtract(small,cv.GaussianBlur(small,(0,0),2),dtype=cv.CV_32F)
        bright = (small>=10).view(np.uint8)
        return cv.min(cv.max(small,-30.,small),30.,small),bright

    @staticmethod
    def candidates(small, bright, word):
        """The middles of the places most like the word."""
        if min(word.shape)<5 or word.shape[1]>small.shape[1]//2:
            return
        scores = cv.matchTemplate(small,word,cv.TM_CCORR_NORMED)
        # An even background matches anything by chance.
        bright = cv.dilate(bright,np.ones(word.shape,np.uint8),anchor=(0,0))
        scores[bright[:scores.shape[0],:scores.shape[1]]==0] = -1
        high,wide = word.shape
        for _ in range(3):
            _,match,_,(x,y) = cv.minMaxLoc(scores)
            if match<.36:
                return
            yield x+wide/2,y+high/2
            scores[max(0,y-high//2):y+high//2+1,max(0,x-wide//2):x+wide//2+1] = -1

    def match(self, frame, sizes=SIZES, shared=None):
        height,width = frame.shape[:2]
        shared = shared or ScreenViews(frame)
        # The button never appears at the very edge of the screen.
        left,top = 2*round(width*.04),2*round(height*.03)
        area = left,top,width-left,2*round(height*.46)
        views = {}
        best = None
        for size in sizes:
            scale = size*height/1080
            # Where in a small picture could it be? In such a one the word is seven rows high or more.
            detail = 1/2 if size<.62 else 1/3 if size<.9 else 1/4
            shrink = min(1,detail*1080/height)
            if shrink not in views:
                views[shrink] = self.bright_detail(shared,area,shrink)
            for x,y in self.candidates(*views[shrink],self.word(scale*shrink)):
                # Then look closely at that place.
                x,y = left+x/shrink,top+y/shrink
                detail = .6 if size<.75 else 1/2 if size<1.2 else 1/3 if size<1.9 else 1/4
                near = min(1,detail*1080/height)
                word = self.word(scale*near)
                reach = [n/near/2+14/near+4 for n in word.shape[::-1]]
                spot = [2*int(max(low,v)/2) for low,v in ((left,x-reach[0]),(top,y-reach[1]))]
                spot += [2*int(min(high,v)/2) for high,v in ((area[2],x+reach[0]),(area[3],y+reach[1]))]
                small,_ = self.bright_detail(shared,spot,near)
                if small.shape[0]<word.shape[0] or small.shape[1]<word.shape[1]:
                    continue
                match,u,v = summit(cv.matchTemplate(small,word,cv.TM_CCORR_NORMED))
                # Scenery gets up to .46 at some size.
                if match>.48 and (best is None or match>best[0]):
                    best = match,(u+word.shape[1]/2)/near+spot[0],(v+word.shape[0]/2)/near+spot[1],size,57*scale
        if best is None:
            return None
        match,cx,cy,size,radius = best
        view = shared.gray
        angles = np.arange(60)*(math.pi/30)
        radii = np.arange(.84*radius,1.16*radius)[:,None]
        xs = np.rint(cx+np.cos(angles)*radii).astype(int).clip(0,view.shape[1]-1)
        ys = np.rint(cy+np.sin(angles)*radii).astype(int).clip(0,view.shape[0]-1)
        ring = view[ys,xs].astype(float)
        # The ring is a hair wide and may be a pixel or two off its place.
        hair = max(2,round(radius/30))
        ring = cv.dilate(ring[hair:-hair]-(ring[:-2*hair]+ring[2*hair:])/2,np.ones((5,1)))
        around = np.mean(ring>7,axis=1).max()
        # Scenery with such a ring has a word of up to .42.
        if around>=.75 and (size==self.size or match+around>=1.35):
            return int(cx),int(cy),size


def find_shake(frame):
    found = ShakeFinder().match(frame)
    return found and found[:2]


class Caption:
    """Find a line of text that the game shows only while no reel is up.

    The lure's bar and the hotbar look much like the meter of a reel, in the
    dark even more so. These captions settle it, and they look the same
    anywhere. On light scenery only their dark outline shows.
    """
    # Name: the lowest and highest place it has, in rows from the bottom at
    # size 1, the sizes to look for around a known one, and around a guess. The
    # lure's text pulsates, so the known size may be any of those it takes on.
    KINDS = dict(lure=(130,244,np.arange(.84,1.2,.03),np.arange(.90,1.07,.04)),
                 open=(50,105,(1.,.98,1.02),(1.,.97,1.03)))
    HALF = 80   # The texts are centred, unlike others that resemble them.

    def __init__(self, name, width, height, known=None):
        self.name = name
        self.width,self.height = width,height
        *self.rows,self.near,self.wide = self.KINDS[name]
        # Some players see larger text in a window of the same size. Nothing on
        # their PC tells, so try all sizes until the text has shown up once,
        # the likely ones first and only a few others in each picture.
        step = 1.13 if name=='lure' else 1.06
        usual = [round(s,2) for s in (height/1017,1.,1.25*height/1017,1.25)]
        ladder = .62*step**np.arange(math.log(2.5/.62,step)+2)
        self.ladder = list(dict.fromkeys(s for s in [*usual,*ladder.round(3)] if .6<=s<=2.8))
        self.scales = [known] if known else self.ladder
        self.turn = self.missed = 0
        places = [self.place(s) for s in self.ladder+self.scales]
        self.roi = *np.min(places,axis=0)[:2].tolist(),*np.max(places,axis=0)[2:].tolist()
        self.dark = False
        prompts()   # Loading them later would hold up the start of a reel.

    @property
    def known(self):
        return self.scales[0] if len(self.scales)==1 else None

    def place(self, scale):
        """Where in the window the text is at this size."""
        bottom,top = (r*scale for r in self.rows)
        if self.name=='lure':   # It may keep its place in the window instead.
            bottom,top = min(bottom,.13*self.height),max(top,.24*self.height)
        half = round(self.HALF*scale)
        return (max(0,self.width//2-half),max(0,round(self.height-top)),
                min(self.width,self.width//2+half),round(self.height-bottom))

    def like(self, other):
        """Both texts grow together, so the size of one saves trying most for the other."""
        if other.known and not self.known:
            self.scales = [s for s in self.ladder if .9<=s/other.known<=1.12] or self.scales

    @staticmethod
    def detail(image):
        gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY).astype(np.float32)
        return np.clip(gray-cv.GaussianBlur(gray,(0,0),2.5),-70,70)

    def match(self, image, scale, sizes, fit=1, enough=2):
        """The best score of the text at these sizes, with its size and shade, or the first that is `enough`."""
        x,y,right,bottom = np.subtract(self.place(scale),self.roi[:2]*2)
        view = image[y:bottom,x:right]
        if not view.size:
            return 0,scale,False
        # Shrinking larger text to this fraction of the template costs less.
        shrink = fit/scale if scale>1.1*fit else 1
        if shrink<1:
            view = cv.resize(view,None,fx=shrink,fy=shrink,interpolation=cv.INTER_AREA)
        view = self.detail(view)
        best = 0,scale,False
        for dark in (self.dark,not self.dark):
            letters = prompts()[self.name+'_dark'*dark]
            marks = (view<-25 if dark else view>25).astype(np.float32)
            if marks.mean()<.004:
                continue
            for size in sizes:
                zoom = size*scale*shrink
                text = cv.resize(letters,None,fx=zoom,fy=zoom,
                                 interpolation=cv.INTER_AREA if zoom<1 else cv.INTER_LINEAR)
                if text.shape[0]>view.shape[0] or text.shape[1]>view.shape[1]:
                    continue
                scores = cv.matchTemplate(view,text,cv.TM_CCOEFF_NORMED)
                # An even background matches anything by chance.
                filled = cv.matchTemplate(marks,np.ones(text.shape,np.float32),cv.TM_CCORR)
                scores[filled<.06*text.size] = 0
                best = max(best,(float(scores.max()),float(size*scale),dark))
                if best[0]>=enough:
                    return best
            if best[0]>=.55:
                break
        return best

    def visible(self, image):
        known = self.known
        if known:
            score,_,dark = self.match(image,known,self.near,enough=.46)
            if score>=.46:
                self.dark,self.missed = dark,0
                return True
        self.missed += 1
        # Searching costs time, and a reel hides the text for a while.
        lost = self.missed>600
        if known and not lost:
            return False
        # Look for a few sizes in a small picture, then for the best in full.
        guesses = self.ladder if lost else self.scales
        count = 1 if known else 3 if self.name=='lure' else 6
        guesses = guesses[:1]+[guesses[1:][(self.turn+k)%(len(guesses)-1)] for k in range(count) if len(guesses)>1]
        self.turn += count
        score,size,_ = max(self.match(image,scale,self.wide,.6) for scale in guesses)
        if score<.42:
            return False
        # Real reels stay below .40, a caption under a catch message has .54.
        near = (1.,.98,1.02) if self.name=='lure' else np.arange(.96,1.05,.01)
        score,size,dark = self.match(image,size,near)
        if score<.55:
            return False
        self.scales,self.dark,self.missed = [round(size,3)],dark,0
        return True


def ring_tint(image, memory=None):
    """The light blue of the ring that Roblox's navigation puts around SHAKE. `memory` is that of `ScreenViews`."""
    parts = (memory or {}).get('tint')
    if parts is None or parts.shape[1:]!=image.shape[:2]:
        parts = np.empty((5,*image.shape[:2]),np.uint8)
        if memory is not None:
            memory['tint'] = parts
    blue,green,red,found,more = parts
    cv.split(image,[blue,green,red])
    cv.inRange(blue,166,255,found)
    cv.min(found,cv.inRange(green,106,255,more),found)
    cv.min(found,cv.inRange(cv.subtract(blue,red,blue),76,255,more),found)
    return cv.min(found,cv.inRange(cv.subtract(green,red,green),29,255,more),found)


@lru_cache(maxsize=32)
def ring_shape(radius):
    """The ring as a template, and what lies inside and outside of it."""
    reach = int(radius*1.35)+1
    y,x = np.mgrid[-reach:reach+1,-reach:reach+1]
    distance = np.hypot(x,y)/radius
    ring = ((distance>.95) & (distance<1.04)).astype(np.float32)
    return reach,ring.sum(),ring/ring.sum(),distance<.88,(distance>1.12) & (distance<1.3)


def navigated(frame, button, size):
    """Whether navigation has this SHAKE button selected."""
    height,width = frame.shape[:2]
    angles = np.arange(60)*(math.pi/30)
    radii = np.arange(.9,1.07,.02)[:,None]*68*size*height/1080
    xs = np.rint(button[0]+np.cos(angles)*radii).astype(int).clip(0,width-1)
    ys = np.rint(button[1]+np.sin(angles)*radii).astype(int).clip(0,height-1)
    # The centre is a pixel or two off, so no single circle fits all around.
    return bool(ring_tint(frame[ys,xs]).any(axis=0).mean()>=.55)


def find_ring(frame, size, views=None):
    views = views or ScreenViews(frame)
    whole = 68*size*frame.shape[0]/1080
    # Large ones show as well in a smaller picture, which is faster.
    level = 1
    while whole/2**level>30 and level<3:
        level += 1
    tint = views.ring(level)
    reach,pixels,ring,inside,outside = ring_shape(whole/2**level)
    if cv.sumElems(tint)[0]<.36*255*pixels:
        return None
    # The button never appears at the very edge, where Roblox has a round icon of its own.
    rows,columns = round(tint.shape[0]*.06),round(tint.shape[1]*.08)
    around = np.float32(cv.copyMakeBorder(tint,reach,reach,reach,reach,cv.BORDER_CONSTANT))/255
    found = cv.matchTemplate(around,ring,cv.TM_CCORR)
    found[:rows] = found[:,:columns] = found[:,-columns:] = 0
    for _ in range(4):
        _,score,_,(x,y) = cv.minMaxLoc(found)
        if score<.36:
            return None
        area = around[y:y+2*reach+1,x:x+2*reach+1]
        # A large area of that color fills the inside or the outside as well.
        clear = score-max(area[inside].mean(),area[outside].mean())>=.3
        place = clear and look_at_ring(views.ring(max(1,level-1)),whole/2**max(1,level-1),x*2**min(1,level-1),y*2**min(1,level-1))
        if place:
            return tuple(v*2**max(1,level-1)+2**max(1,level-1)//2 for v in place)
        found[max(0,y-reach//2):y+reach//2+1,max(0,x-reach//2):x+reach//2+1] = 0


def look_at_ring(tint, radius, x, y):
    """The exact place of a ring near this one, or None."""
    reach,_,ring,inside,outside = ring_shape(radius)
    room = reach+5
    around = cv.copyMakeBorder(tint[max(0,y-room):y+room+1,max(0,x-room):x+room+1],
                               max(0,room-y),max(0,y+room+1-tint.shape[0]),
                               max(0,room-x),max(0,x+room+1-tint.shape[1]),cv.BORDER_CONSTANT)
    around = np.float32(around)/255
    _,score,_,(u,v) = cv.minMaxLoc(cv.matchTemplate(around,ring,cv.TM_CCORR))
    area = around[v:v+2*reach+1,u:u+2*reach+1]
    # Other scenes stay below .4 at any size, a ring under three lines of text has .5.
    if min(score,score-max(area[inside].mean(),area[outside].mean()))>=.44:
        return x+u-5,y+v-5


def segments(signal, gap):
    indices = np.flatnonzero(signal)
    if len(indices):
        for group in np.split(indices, np.flatnonzero(np.diff(indices) > gap+1)+1):
            yield int(group[0]), int(group[-1])+1, len(group)


def encode(image):
    return base64.b64encode(cv.imencode('.png', image)[1]).decode()


def decode(data):
    return cv.imdecode(np.frombuffer(base64.b64decode(data), np.uint8), cv.IMREAD_COLOR)


def pink_mask(image):
    return cv.inRange(image, (199,181,220), (219,204,242)) > 0


def missed_bar_mask(band):
    blue, green, red = cv.split(band)
    return (cv.subtract(red,blue) > 14) & (green < 115) & (red > 65)


def profile_from_frame(frame, lane, bar, marker):
    x, y, r, b = lane
    if r-x < 100 or b-y < 6:
        raise ValueError('Select the entire horizontal track.')
    data = dict(size=list(frame.shape[1::-1]), lane=lane)
    for key, (a, t, z, u) in [('bar', bar), ('marker', marker)]:
        if z-a < (10 if key == 'bar' else 2) or u-t < 4:
            raise ValueError(f'Select a larger {key}.')
        if not x <= (a+z)/2 <= r or not y <= (t+u)/2 <= b:
            raise ValueError(f'The {key} must be on the track.')
        if key == 'bar' and (a < x-3 or z > r+3):
            raise ValueError('The track must include the entire control bar.')
        patch = frame[t:u, a:z]
        if key == 'bar':
            # Do not teach the bar template the fish's position at calibration.
            start, end = max(0, marker[0]-a-1), min(z-a, marker[2]-a+1)
            if 0 < end-start < z-a:
                patch = patch.copy()
                source = start-1 if start>=z-a-end else end
                patch[:, start:end] = patch[:, source:source+1]
        data[key] = [t, encode(patch)]
    return data


class Tracker:
    def __init__(self, size, profile=None, scans=(), reel=1.):
        width, height = size
        self.previous = self.frame = self.result = None
        self.effects = Occlusion()
        rod = profile.get('rod') if profile else None
        manual = profile.get('automatic',{}) if profile else {}
        if rod or profile and 'automatic' in profile:
            profile = None
        self.profile = profile
        if not profile:
            self.roi = reel_roi(width,height,reel)
            # Older scans stored just the row within the lower capture.
            expected_y = (self.roi[3]-self.roi[1])*.58
            def compatible(scan):
                if 'size' in scan:
                    return tuple(scan['size']) == size
                return abs(scan['y']-expected_y) <= scan['height']*.65
            self.zoom = track_width(width,height,reel)/SPAN
            if abs(self.zoom-1)<.004:
                self.zoom = 1
            shown_at(self.zoom)
            matches = [dict(s,**{k:round(s[k]/self.zoom) for k in ('y','height','span')}) for s in scans
                       if compatible(s) and (not rod or s.get('rod')==rod)]
            self.scanner = Scanner(matches,rod)
            self.manual = {}
            self.selected = None
            self.misses = 0
            for name,data in manual.items():
                if tuple(data['size'])!=size:
                    continue
                candidate = Tracker(size,data)
                if self.roi[1]<=candidate.roi[1] and candidate.roi[3]<=self.roi[3]:
                    self.manual[name] = candidate
            return
        if tuple(profile['size']) != size:
            raise ValueError('Window size changed. Press F6 during a reel to recalibrate.')
        x, y, r, b = profile['lane']
        self.lane = r-x
        self.bar_y, self.marker_y = profile['bar'][0], profile['marker'][0]
        bar, self.marker = [decode(profile[k][1]) for k in ('bar','marker')]
        self.pink = pink_mask(self.marker).mean(axis=0).max() > .6
        # Manual selections often include a few columns of the bar on
        # either side. Only learn the solid centre of a tall line marker.
        mh,mw = self.marker.shape[:2]
        centre = self.marker[:,mw//2].astype(int)
        ink = np.median(centre,axis=0)
        solid = (np.max(abs(centre-ink),axis=1) <= 12).mean()
        self.ink = ink if mh >= 2*mw and solid >= .65 else None
        # In older narrow samples the outlined line can occupy more than
        # half of the patch. Remove it before estimating the vertical fill.
        if self.ink is not None and bar.shape[1]<mh:
            core = (np.max(abs(bar-self.ink),axis=2)<16).mean(axis=0)>.65
            pad = max(1,round(mh*.03))
            covered = cv.dilate(core[None,:].astype('uint8'),np.ones((1,2*pad+1),np.uint8))[0]
            if core.any() and not covered.all():
                bar = bar[:,covered==0]
        self.fill = np.median(bar,axis=1,keepdims=True).astype(np.int16)
        top = min(y, self.bar_y, self.marker_y)
        bottom = max(b, self.bar_y+len(bar), self.marker_y+len(self.marker))
        pad = round((b-y)*.85)+4
        self.roi = (max(0,x-pad), max(0,top-pad), min(width,r+pad), min(height,bottom+pad))
        self.anchor = ((y+b)//2-self.roi[1],b-y,self.lane,x-self.roi[0])
        self.bar_y -= self.roi[1]
        self.marker_y -= self.roi[1]

    def match_manual(self,frame,name):
        candidate = self.manual[name]
        x,top,r,bottom = candidate.roi
        y = top-self.roi[1]
        crop = frame[y:bottom-self.roi[1],x:r]
        reading = candidate.locate(crop)
        if not reading:
            return None
        if not self.selected:
            if reading.estimated:
                return None
            # A fallback edge match alone isn't proof of a saved design.
            # Require the calibrated fill across most of the detected bar.
            h = len(candidate.fill)
            band = crop[max(0,reading.y-h//5):reading.y+h//5,reading.left:reading.right]
            target = np.median(candidate.fill,axis=0)
            visible = abs(np.arange(reading.left,reading.right)-reading.fish)>h*.14
            if not band.size or not visible.any() or (np.abs(band[:,visible]-target).max(axis=2)<28).mean()<.55:
                return None
        return Reading(x+reading.left,x+reading.right,x+reading.fish,y+reading.y,
                       reading.lane,x+reading.lane_start,name,reading.estimated)

    def automatic(self,frame,screen):
        if self.selected:
            result = self.match_manual(screen,self.selected)
            covered = self.manual[self.selected].effects.obscured
            self.misses = 0 if result or covered else self.misses+1
            if self.misses>=4:
                self.selected = None
                self.scanner = Scanner(self.scanner.saved)
            return result
        found = self.scanner.locate(frame,self.previous)
        if self.manual and not self.scanner.gallery and not self.scanner.blade.scale:
            for name in self.manual:
                result = self.match_manual(screen,name)
                if result:
                    self.selected = name
                    return result
        if found:
            own = next((reel for reel in (self.scanner.oppressor,self.scanner.migu,self.scanner.lullaby) if reel.found),None)
            held = (own.guessed if own else
                    self.scanner.matched_art and self.scanner.gallery and self.scanner.gallery.held)
            return Reading(*found,profile_name=self.scanner.rod or self.scanner.detected or '',
                           estimated=bool(held),estimated_width=self.scanner.blade.inferred_width)

    def locate(self, frame):
        now = time.perf_counter()
        # Where the game draws fewer pictures than we take, some are the same one again.
        # At the start of a reel there still is something to find out about it.
        if (self.result and not self.result.estimated and not self.profile and not self.selected
                and self.scanner.checks>60 and not self.scanner.search and self.frame.shape==frame.shape
                and not np.may_share_memory(self.frame,frame) and not cv.norm(self.frame,frame,cv.NORM_INF)):
            return self.result
        self.frame,self.result = frame,self.read(frame,now)
        return self.result

    def read(self, frame, now):
        if self.profile:
            y,h,span,start = self.anchor
            aligned = follow_reel(frame,*self.anchor)
            row,start = aligned or (y,start)
            # Only the alignment step sees the margin around the lane.
            # Match colours and artwork strictly inside the shifted walls.
            dy = row-y
            previous = self.previous.fish-start if self.previous else None
            result = self.custom(frame[:,start:start+self.lane],dy,previous)
            if result:
                result = Reading(start+result.left,start+result.right,start+result.fish,
                                 result.y,self.lane,start)
            result = self.effects.observe(frame,result,(row,start),now)
        else:
            previous_color = self.scanner.last_color
            screen = frame
            if self.zoom!=1:
                frame = cv.resize(screen,None,fx=1/self.zoom,fy=1/self.zoom,
                                  interpolation=cv.INTER_AREA if self.zoom>1 else cv.INTER_CUBIC)
            result = self.automatic(frame,screen)
            if not self.selected:
                position = (result.y,result.lane_start) if result else self.scanner.position
                if self.scanner.matched_art:
                    # The rod's own artwork is better evidence than what the
                    # reel looked like a moment ago.
                    self.effects.obscured = False
                    if not result.estimated:
                        self.effects.accept(frame,result,now)
                else:
                    result = self.effects.observe(frame,result,position,now)
                if self.effects.last and (self.effects.obscured or result and result.estimated):
                    self.scanner.last_color = previous_color
                    self.scanner.detected = self.effects.last.profile_name
                    self.scanner.signature = None
                    self.scanner.misses = 0
        self.previous = result
        return result if self.profile or self.selected else self.on_screen(result)

    def on_screen(self,reading):
        """Turn a reading from the resized frame into screen pixels."""
        if not reading or self.zoom==1:
            return reading
        def back(value):
            return value and value*self.zoom
        return replace(reading,left=round(back(reading.left)),right=round(back(reading.right)),
                       fish=back(reading.fish),y=round(back(reading.y)),lane=round(back(reading.lane)),
                       lane_start=back(reading.lane_start) and round(back(reading.lane_start)))

    @property
    def signature(self):
        found = self.scanner.signature
        return found and dict(found,**{k:round(found[k]*self.zoom) for k in ('y','height','span')})

    @property
    def blade(self):
        """Size, row and start, and center of the Black Fairy's reel on screen."""
        blade = self.scanner.blade
        if self.profile or not blade.scale:
            return None
        return (blade.scale*self.zoom,blade.position and tuple(round(v*self.zoom) for v in blade.position),
                blade.center and tuple(v*self.zoom for v in blade.center))

    @property
    def oppressor(self):
        """The Oppressor's reel, and where its track starts and its middle row on screen."""
        return self.own(self.scanner.oppressor) if not self.profile else None

    @property
    def migu(self):
        """The same for MiguRod."""
        return self.own(self.scanner.migu) if not self.profile else None

    @property
    def lullaby(self):
        """The same for the Lullaby."""
        return self.own(self.scanner.lullaby) if not self.profile else None

    def own(self, reel):
        if reel.place:
            return reel,*(v*self.zoom for v in reel.place)

    def custom(self, frame,dy,previous):
        h = len(self.marker)
        marker_y = self.marker_y+dy
        bar_y = self.bar_y+dy
        bh = len(self.fill)
        if min(marker_y,bar_y)<0 or max(marker_y+h,bar_y+bh)>len(frame):
            return None
        crop = frame[marker_y:marker_y+h]
        cy = bar_y+bh//2
        if self.pink:
            return self.fabulous(frame,crop,marker_y,cy,previous)
        if self.ink is not None:
            fish = line_core(crop,self.ink,previous)
            if fish is None and h>=32:
                # A hand-drawn marker often includes padding beyond both
                # rounded tips. Keep testing well above and below the fill.
                trim = h//14
                fish = line_core(crop[trim:-trim],self.ink,previous)
        else:
            fish = self.match_marker(crop,previous)
        if fish is None:
            return None
        inset = bh//8
        band = frame[bar_y+inset:bar_y+bh-inset]
        error = np.abs(band-self.fill[inset:bh-inset])
        mask = np.max(error,axis=2) <= 25
        return self.measure_bar(band,fish,cy,[mask,missed_bar_mask(band)])

    def measure_bar(self,band,fish,cy,masks):
        # Measure the current extent of the fill, bridging interior gaps
        # from the arrow and fish. Never substitute the calibration width.
        bh = len(self.fill)
        gap = max(4,round(.85*bh),min(self.marker.shape[1],bh))
        edges = (fill_bounds(masks[0],fish,gap) or gradient_bounds(band,bh,fish)
                 or fill_bounds(masks[1],fish,gap) or find_bar(band,max(5,round(bh*.73)),fish))
        if edges:
            return Reading(*edges,fish,cy,self.lane)
        return None

    def match_marker(self, crop,previous):
        # Compare raw colour error, since normalised correlation degenerates
        # for a uniform dark line or a solid colour bar.
        h, w = self.marker.shape[:2]
        if w > crop.shape[1]:
            return None
        distances = cv.matchTemplate(crop, self.marker, cv.TM_SQDIFF)[0] / (h*w*3)
        if previous is not None:
            distances += np.minimum(220, abs(np.arange(len(distances))+(w-1)/2-previous)*3)
        index = int(distances.argmin())
        if distances[index] > 36**2:
            return None
        # A plain background near the marker colour is not a fish.
        surround = crop[:,max(0,index-w-3):index+2*w+3]
        if np.max(np.ptp(surround.mean(axis=0),axis=0)) < 12:
            return None
        return index + (w-1)/2

    def fabulous(self, frame,crop,marker_y,cy,previous):
        # The slash animation hides the middle of the line, while its ends
        # retain their pink colour even after the control bar turns red.
        h = len(self.marker)
        marker = pink_mask(crop)
        strength = marker.mean(axis=0)
        lines = [(left,right) for left,right,_ in segments(strength > .35,0)
                 if right-left <= h*.32 and strength[left:right].max() >= .42]
        if not lines:
            return None
        if len(lines)>1:
            if previous is None:
                return None
            lines.sort(key=lambda pair:abs((sum(pair)-1)/2-previous))
        left,right = lines[0]
        fish = (left+right-1)/2
        peak = left+int(strength[left:right].argmax())
        bh = len(self.fill)
        # While the reel slides into view, sample inside the moving bar
        # instead of crossing its upper border and clipping the arrow.
        top = np.argmax(marker[:,peak])
        if marker[-max(1,h//5):,peak].mean() < .35:
            return None
        if top > h*.20 and previous is None:
            cy = min(len(frame)-1, marker_y+int(top)+h//2)
        band = frame[max(0,cy-bh//3):cy+bh//3]
        blue, green, red = cv.split(band)
        pale = (blue > 189) & (green > 135) & (red > 165)
        # The slash can turn part of the marker pale. Exclude the whole
        # marker column so it can't extend a nearby bar across empty space.
        pale[:,left:right] = False
        return self.measure_bar(band,fish,cy,[pale,missed_bar_mask(band)])


class Controller:
    """Drive the bar like the mass it is: holding pulls it right, letting go left.

    The game accelerates the bar at a constant rate either way. Every choice
    is made for the moment it takes effect, so the reaction time of the game
    and the screen doesn't turn into overshoot.
    """
    # The game reads the mouse once per frame. A press and release inside the
    # same frame can be missed, leaving the game released while Windows holds.
    SHORTEST = .030
    # Seconds of holding (or releasing) that must visibly move the bar.
    RESPONSE = .30
    # Lane widths per second squared, measured on recordings of several rods.
    PULL = 1.5
    # Part of the speed the bar keeps when it bounces off the end of the track.
    BOUNCE = .35
    # Seconds that clicks may act later than Brake lead says on a slow PC, or sooner if it is set high.
    LATE = (-.06,-.03,0,.03,.06,.09,.12)
    # Rods that need their own rhythm: shortest and longest time between two
    # clicks, and how much stronger the bar is pulled.
    # Requiem snaps the line when clicks follow too quickly, and every click
    # with the fish on the bar adds progress if the last was not long ago.
    HABITS = {'Requiem':(.28,.50,1.),"Pinion's Aria":(.030,None,1.7),
              'Oppressor':(.030,None,1.3),'MiguRod':(.030,None,1.3)}

    def __init__(self, brake_ms=100):
        self.brake_ms = brake_ms
        self.rod = ''
        self.shortest,self.longest,self.pull = self.SHORTEST,None,self.PULL
        self.last = None
        self.speed = self.fish_speed = 0
        self.hold = False
        self.sent = False
        self.can_invert = self.inverted = False
        self.resent = 0
        self.changed = float('-inf')
        self.trail = []
        self.clicks = []
        self.pace = 0
        # A PC that looks slowly also runs the game slowly, so clicks act later.
        self.late = self.timed = 0
        self.guesses = {late:[None,0,0] for late in self.LATE}
        self.escape = None   # The plan to dodge slashes, while one is needed.
        self.taken = float('-inf')   # The middle of the last mark on Lullaby's metronome that got a press.
        self.seek = True   # Whether to press on marks for the bonus too, not only to steer.

    @property
    def delay(self):
        """Seconds from a click until its effect shows up in a reading."""
        return self.usual+max(0,self.late)

    @property
    def usual(self):
        return .03+max(0,self.brake_ms)/1000*.25

    @property
    def lead(self):
        """Seconds a single click must come early to be on time.

        Brake lead is taste in steering, so it has no say here. Slow PCs go by what they measured.
        """
        slow = max(.02,self.usual+self.late) if self.timed>1 else .055
        return float(np.interp(self.pace,(.02,.035),(.02,slow)))

    def suit(self, rod):
        if rod!=self.rod:
            self.rod = rod
            self.shortest,self.longest,pull = self.HABITS.get(rod,(self.SHORTEST,None,1.))
            self.pull = self.PULL*pull

    def step(self, reading, now, notes=(), seen=None, avoid=()):
        """Return the button state to send for this frame, whose picture was taken at `seen`.

        The bar has to be at the `notes` in time, and must not be at the places to `avoid`.
        """
        self.suit(reading.profile_name)
        want = self.decide(reading,now,notes,now if seen is None else seen,avoid)!=self.inverted
        if now-self.changed>=self.RESPONSE and want==self.sent and self.ignored(reading,now):
            # The game missed the last click. Send it again. If that did not
            # help either, a rod that swaps its controls has just done so.
            self.resent += 1
            if self.can_invert and self.resent>=2:
                self.inverted = not self.inverted
                self.resent = 0
            want = not want
            self.trail = []
        elif reading.left<=reading.fish<=reading.right:
            self.resent = 0
        if want!=self.sent and now-self.changed>=self.shortest:
            self.click(want,now)
        # Predict from what the game was told, not from what was wished.
        self.hold = self.sent!=self.inverted
        return self.sent

    def step_on_marks(self, reading, now, chances, seen=None):
        """The same for the Lullaby, where a press outside the `chances` costs progress. Without any, it only lets go."""
        self.suit(reading.profile_name)
        center,speed,target,moving,half,_,_ = self.ahead(reading,now,now if seen is None else seen)
        # Never twice on one mark.
        left = [(first-self.lead-now,last-self.lead-now,middle) for first,last,middle in chances if middle>self.taken+.15]
        left = [chance for chance in left if chance[1]>=0]
        since = now-self.changed
        want,press = steer(center,speed,target,moving,half,self.pull,self.sent,since,[c[:2] for c in left],self.seek)
        if want!=self.sent and since>=self.SHORTEST:
            if want and press and left[0][0]<=0:
                self.taken = left[0][2]
                self.click(True,now)
            elif not want:
                self.click(False,now)
        self.hold = self.sent
        return self.sent

    def click(self, down, now):
        self.sent = down
        self.changed = now
        self.clicks = [c for c in self.clicks if now-c[0]<.5]+[(now,down!=self.inverted)]

    def release(self, now):
        """Let go while there is nothing to steer by."""
        self.last = None
        self.trail = []
        # Even now a rod that snaps under quick clicks must not get one.
        if self.sent and (not self.longest or now-self.changed>=self.shortest):
            self.click(False,now)
        self.hold = self.sent!=self.inverted
        return self.sent

    def bend(self, reading, now, enough):
        """How the bar speeds up under the current button: (rate, speed)."""
        self.trail = [p for p in self.trail if p[0]>=max(self.changed+self.delay+.02,now-.25)]
        if len(self.trail)<6 or self.trail[-1][0]-self.trail[0][0]<enough:
            return None
        rate,speed,_ = np.polyfit([p[0]-now for p in self.trail],[p[1] for p in self.trail],2)
        return 2*rate,speed

    def ignored(self, reading, now):
        """The bar speeds up, or rests, against the button."""
        way = 1 if self.sent!=self.inverted else -1
        half,center = reading.width/reading.lane/2,reading.local_center/reading.lane
        if (1-half-center if way>0 else center-half)<=.01:
            return False   # It rests at the wall the button pulls it to.
        bend = self.bend(reading,now,.12)
        if bend is None:
            return False
        resting = abs(self.trail[-1][1]-self.trail[0][1])<.002
        return resting or bend[0]*way<-.5*self.pull and bend[1]*way<0

    def learn(self, reading, now):
        """Enchantments and rods change how strongly the bar is pulled."""
        half = reading.width/reading.lane/2
        bend = self.bend(reading,now,.16)
        if bend and all(half+.02<p[1]<.98-half for p in self.trail):
            pull = bend[0]*(1 if self.hold else -1)
            if .5<pull<8:
                self.pull += .1*(pull-self.pull)

    def drive(self, position, speed, half, start, stop):
        """Move the bar on from one moment to another under the clicks sent."""
        held = False
        for at,down in self.clicks:
            if at<=start:
                held = down
        moments = [start,*(at for at,_ in self.clicks if start<at<stop),stop]
        for a,b in zip(moments,moments[1:]):
            held = next((down for at,down in reversed(self.clicks) if at<=a),held)
            pull = self.pull if held else -self.pull
            position += speed*(b-a)+pull*(b-a)**2/2
            speed += pull*(b-a)
            low,high = min(half,.5),max(1-half,.5)
            if not low<=position<=high:
                position = min(high,max(low,position))
                speed = -self.BOUNCE*speed if (speed>0)==(position==high) else speed
        return position,speed

    def coast(self, center, speed, pull, half, time):
        low,high = min(half,.5),max(1-half,.5)
        place = center+speed*time+pull*time**2/2
        return (place,speed+pull*time) if low<=place<=high else (min(high,max(low,place)),0)

    def time_clicks(self, center, half, now, dt):
        """Find out how late clicks act: the right delay foretells the bar best."""
        for late,guess in self.guesses.items():
            position,speed,error = guess
            if position is None or dt>.35:
                guess[:] = center,0,error
                continue
            lag = max(0,self.usual+late)
            position,speed = self.drive(position,speed,half,now-dt-lag,now-lag)
            miss = center-position
            if abs(miss)>max(.10,dt):
                guess[:] = center,0,error
                continue
            speed += min(1,14*dt)*miss/dt
            guess[:] = position+.65*miss,max(-3,min(3,speed)),error+min(1,dt)*(miss*miss-error)
        self.timed += min(dt,.35)
        best = min(self.guesses,key=lambda late:self.guesses[late][2])
        if self.timed>1 and self.guesses[best][2]<.7*self.guesses[self.late][2]:
            self.late = best

    def follow(self, reading, now):
        """Update the measured speeds of the bar and the fish."""
        lane,start = reading.lane,reading.lane_start or 0
        center,fish = reading.local_center/lane,(reading.fish-start)/lane
        half = reading.width/lane/2
        old = self.last
        if old is None or now-old[0]>.35 or now<=old[0]:
            self.speed = self.fish_speed = 0
        else:
            dt = now-old[0]
            self.pace += .2*(dt-self.pace)
            if self.pace>.035:
                self.time_clicks(center,half,now,dt)
            position,speed = self.drive(old[1],self.speed,half,old[0]-self.delay,now-self.delay)
            miss = center-position
            if abs(miss)>max(.10,dt):
                speed = 0   # The bar was placed anew.
            else:
                center = position+.65*miss
                speed += min(1,14*dt)*miss/dt
            self.speed = max(-3,min(3,speed))
            moved = fish-old[2]
            rate = 0 if abs(moved)>max(.10,1.5*dt) else moved/dt
            self.fish_speed += (1-math.exp(-dt/.05))*(max(-2,min(2,rate))-self.fish_speed)
        self.last = now,center,fish
        self.trail.append((now,reading.local_center/lane))
        self.learn(reading,now)
        return center,fish,half

    def dodge(self, center, speed, target, moving, half, low, high, avoid):
        """Whether to hold so that no slash meets the bar, or None if following the fish does it anyway."""
        avoid = [(x,wait-self.delay) for x,wait in avoid if wait>self.delay-UNSURE]
        position,fast,now,step = center,speed,0.,.02
        last = max((wait for _,wait in avoid),default=0)+UNSURE
        while now<=last:
            if any(abs(now-wait)<=UNSURE and abs(x-position)<half+CLEAR for x,wait in avoid):
                break
            gap = min(high,max(low,target+moving*min(now,.2)))-position
            closing = (moving if now<.2 else 0)-fast
            position,fast = self.coast(position,fast,self.pull if gap+closing*abs(closing)/(1.8*self.pull)>0 else -self.pull,half,step)
            now += step
        else:
            self.escape = None
            return None
        pull = round(self.pull,1)
        if not self.escape or abs(self.escape.half-half)>.006 or self.escape.pull!=pull:
            self.escape = Escape(half,pull)
        return self.escape.hold(center,speed,target+.15*moving,avoid)

    def ahead(self, reading, now, seen):
        """The bar, its aim and its limits at the moment a click would take effect."""
        center,fish,half = self.follow(reading,seen)
        # A slow PC needs a while to read a picture. The game went on meanwhile.
        center,speed = self.drive(center,self.speed,half,seen-self.delay,now)
        fish += self.fish_speed*(now-seen+self.delay)
        # The middle of the bar can't reach the ends of the track.
        low,high = min(half,.5),max(1-half,.5)
        target,moving = min(high,max(low,fish)),self.fish_speed
        if target!=fish:
            moving = 0
        return center,speed,target,moving,half,low,high

    def decide(self, reading, now, notes, seen, avoid=()):
        """Whether to hold, judged for that moment."""
        center,speed,target,moving,half,low,high = self.ahead(reading,now,seen)
        for x,wait,*exact in sorted(notes,key=lambda note:note[1]):
            # A note must land on the bar. Leave for it no sooner than needed.
            reach = exact[0] if exact else max(.01,half-.03)
            near = min(high,max(low,min(x+reach,max(x-reach,target))))
            travel = 2*math.sqrt(abs(near-center)/self.pull)+abs(speed)/self.pull*.5+.10
            if exact:
                # It has to stay there for a moment, so allow for stopping and coming back.
                way = near-center
                turn = math.copysign(1,way-speed*abs(speed)/(2*self.pull))
                travel = (2*math.sqrt(max(0,speed*speed/2+turn*self.pull*way))-turn*speed)/self.pull+.15
            if wait-self.delay<=travel:
                target,moving = near,0
            break
        hold = self.dodge(center,speed,target,moving,half,low,high,avoid) if avoid else None
        if hold is not None:
            return hold
        if self.longest:
            return self.rhythm(center,speed,target,moving,half,now)
        pace = self.pace
        if pace>.035:
            # The next click has to wait for the next look, so pick the button for that long.
            miss = []
            for pull in (-self.pull,self.pull):
                place,fast = self.coast(center,speed,pull,half,pace)
                gap,closing = target+moving*pace-place,moving-fast
                miss.append(abs(gap+closing*abs(closing)/(2*.9*self.pull)))
            return miss[1]<miss[0]
        gap,closing = target-center,moving-speed
        # Brake a little early. Falling short is easier to mend than a bounce.
        ahead = gap+closing*abs(closing)/(2*.9*self.pull)
        if abs(ahead)>.0006:
            return ahead>0
        return self.hold

    def rhythm(self, center, speed, target, moving, half, now):
        """Plan the next clicks for a rod that limits how fast they may come."""
        since = now-self.changed
        beat = self.shortest+np.array([0,.05,.12,.25])
        first = np.arange(max(0,self.shortest-since),.8,.04)
        first,second,third,fourth = (g.ravel() for g in np.meshgrid(first,beat,beat,beat[[0,2]],indexing='ij'))
        times = np.arange(1,32)[:,None]*.03
        turns = (times>first).astype(int)+(times>first+second)+(times>first+second+third)+(
            times>first+second+third+fourth)
        state = 1 if self.hold else -1
        speeds = speed+np.cumsum(np.where(turns%2,-state,state)*self.pull,axis=0)*.03
        place = np.clip(center+np.cumsum(speeds,axis=0)*.03,min(half,.5),max(1-half,.5))
        off = np.abs(target+moving*np.minimum(times,.2)-place)/half
        # What happens soon matters most. Losing the fish costs far more than
        # letting it wander off the middle.
        weight = np.exp(-times/.6)
        cost = ((off**2+20*np.maximum(0,off-.5))*weight).sum(axis=0)/weight.sum()
        if off[0].min()<1 and since<3:
            # Clicks only add progress while they keep coming.
            cost += .5*np.maximum(0,first+since-self.longest)
        best = int(cost.argmin())
        return self.hold if first[best]>.02 else not self.hold
