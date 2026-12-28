# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read the Oppressor's reel, and parry the ball that drops on it."""
from collections import deque
from functools import lru_cache
import math
from pathlib import Path

import cv2 as cv
import numpy as np


SPAN = 780
# Where the middles of the two end pieces are, from the start and the middle row of the track.
LEFT,RIGHT = (-17,-12),(835,-5)
# What the end pieces must reach together, and what one of them must reach on its own.
PAIR,ALONE = .70,.95


@lru_cache(maxsize=1)
def art():
    with np.load(Path(__file__).with_name('oppressor-reel.npz')) as data:
        art = {name:data[name] for name in data}
    # Only what looks the same in front of any scenery counts.
    art['steady'] = (art['noise']<16).astype(np.float32)
    art['needle'] = art['needle'].astype(np.float32)
    for name in ('diamond','inside'):
        art[name] = cv.resize(art[name][1:43,1:43].astype(np.float32),(21,21),interpolation=cv.INTER_AREA)
    art['inside'] = (art['inside']>.99).astype(np.float32)
    return art


@lru_cache(maxsize=32)
def ends(scale):
    return [cv.resize(art()[side],None,fx=scale,fy=scale,interpolation=cv.INTER_AREA) for side in ('left','right')]


def shade(frame):
    """The strongest colour of each pixel. It stays the same when a miss turns the reel red."""
    blue,green,red = cv.split(frame)
    return cv.max(cv.max(blue,green),red)


def find_end(light, piece, x, y, dx, dy):
    """How well an end piece matches near a place, and its middle."""
    h,w = piece.shape
    left,top = max(0,round(x-dx-w/2)),max(0,round(y-dy-h/2))
    patch = light[top:round(y+dy+h/2)+1,left:round(x+dx+w/2)+1]
    if patch.shape[0]<h or patch.shape[1]<w:
        return 0,0,0
    _,score,_,(u,v) = cv.minMaxLoc(cv.matchTemplate(patch,piece,cv.TM_CCOEFF_NORMED))
    return score,left+u+w/2,top+v+h/2


def reel_ends(light, scale=1., place=None, reach=60):
    """Start, middle row and tilt of the track, and how well it matches, or None."""
    height,width = light.shape
    start,row = place or (width/2-SPAN/2*scale,height*.58)
    sides = tuple(zip(ends(scale),(LEFT,RIGHT)))
    found = []
    for piece,(x,y) in sides:
        score,px,py = find_end(light,piece,start+x*scale,row+y*scale,min(54,reach)*scale,reach*scale)
        found.append((score,px-x*scale,py-y*scale))
        if not place and score<PAIR and len(found)==1:
            return None   # The left one is never covered, except for a moment.
    (left,ax,ay),(right,bx,by) = found
    if min(left,right)>=PAIR and abs(ax-bx)<9*scale and abs(ay-by)<50*scale:
        # How far they are apart tells the size better than how well they match.
        return (ax+bx)/2,(ay+by)/2,by-ay,1+min(left,right)-abs(ax-bx)/(9*scale)
    # The ball or a flash can cover one of them. Close to where it just was, the other one is enough.
    score,x,y = max(found)
    if score>=(PAIR if place and reach<10 else ALONE):
        return x,y,0.,score/2


def guitar(frame, scale=1.):
    """How well the reel shows, or 0."""
    if frame.shape[1]<1010*scale or frame.shape[0]<200*scale:
        return 0
    found = reel_ends(shade(frame),scale)
    return found[3] if found else 0


class OppressorReel:
    """Follow the track, the needle, the bar and the landing mark, whatever flies over them."""
    TALL = 52        # Rows of the needle above and below the middle of the track.
    HIDDEN = .5      # Seconds to believe the last place of something covered.

    def __init__(self):
        self.found = False
        self.place = None      # Start and middle row of the track.
        self.fish = self.bar = None
        self.fish_seen = self.bar_seen = float('-inf')
        self.widths = deque(maxlen=9)
        self.target = None     # The landing mark: its place on the track and how far its brackets are apart.
        self.other = None      # Another width of the bar, and since when it shows.
        self.apart = 144
        self.guessed = False   # Something in the last reading was covered.

    def locate(self, frame, now):
        """(left, right, fish, row, span, start) in the frame, or None."""
        self.target = None
        found = None
        if self.place:
            # Nothing but the reel, which hardly moves.
            left,top = (max(0,round(v)) for v in (self.place[0]-110,self.place[1]-100))
            light = shade(frame[top:top+200,left:left+1010])
            place = self.place[0]-left,self.place[1]-top
            found = reel_ends(light,1.,place,8) or reel_ends(light,1.,place,34)
        if not found:
            left = top = 0
            light = shade(frame)
            found = reel_ends(light)
        if not found:
            self.place = None
            return None
        start,row,tilt,_ = found
        self.place,self.found = (left+start,top+row),True
        strip = self.straighten(light,start,row,tilt)
        if strip is None:
            return None
        fish = self.find_needle(strip)
        self.target = self.find_target(strip,fish)
        if fish is not None:
            self.fish,self.fish_seen = fish,now
        elif now-self.fish_seen>self.HIDDEN:
            return None
        bar = self.find_bar(strip,now)
        if bar:
            self.bar,self.bar_seen = bar,now
        elif now-self.bar_seen>self.HIDDEN:
            return None
        self.guessed = fish is None or bar is None
        start,row = (round(v) for v in self.place)
        return start+self.bar[0],start+self.bar[1],start+self.fish,row,SPAN,start

    @property
    def half(self):
        return (self.bar[1]-self.bar[0])/2 if self.bar else 0

    def straighten(self, light, start, row, tilt):
        x,y = round(start),round(row)
        top = y-self.TALL
        if x<0 or x+SPAN>light.shape[1] or top<0 or y+self.TALL>len(light):
            return None
        if abs(tilt)<3:
            return light[top:y+self.TALL,x:x+SPAN]
        # A parry or a miss shakes the reel, and it leans to one side for a moment.
        lean = np.float32([[1,0,x],[tilt/(RIGHT[0]-LEFT[0]),1,top-tilt/2]])
        return cv.warpAffine(light,lean,(SPAN,2*self.TALL),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)

    def find_needle(self, strip):
        needle,steady = art()['needle'],art()['steady']
        rows,half = len(needle),needle.shape[1]//2
        small = cv.resize(strip,(SPAN,rows),interpolation=cv.INTER_AREA)
        small = cv.copyMakeBorder(small,0,0,half,half,cv.BORDER_REPLICATE).astype(np.float32)
        # The bell-shaped top, the shaft and the tip. One of them may be covered.
        parts = np.array([cv.matchTemplate(small[a:b],needle[a:b],cv.TM_SQDIFF,mask=steady[a:b])[0]/steady[a:b].sum()
                          for a,b in ((0,5),(5,9),(9,13))])
        whole = parts.mean(axis=0)
        x = int(whole.argmin())
        if whole[x]<30**2:
            return float(x)
        two = np.sort(parts,axis=0)[:2].mean(axis=0)
        x = int(two.argmin())
        return float(x) if two[x]<17**2 else None

    def find_target(self, strip, fish):
        middle = self.TALL
        small = cv.resize(strip[middle-23:middle+23],(SPAN//2,23),interpolation=cv.INTER_AREA).astype(np.float32)
        inside,diamond = art()['inside'],art()['diamond']
        shown = np.ones_like(small)
        if fish is not None:
            # The needle may stand in front of it.
            shown[:,max(0,round(fish)//2-5):round(fish)//2+6] = 0
        def total(picture, kernel):
            return cv.matchTemplate(picture,kernel,cv.TM_CCORR)
        # The squared difference over what can be seen of it.
        light = small*shown
        size = total(shown,inside)
        error = total(light*small,inside)-2*total(light,inside*diamond)+total(shown,inside*diamond**2)
        error = np.where(size>.45*inside.sum(),error/np.maximum(size,1),1e6)
        error[:,shown[0,10:10+error.shape[1]]==0] = 1e6   # Its white mark has to show in any case.
        best,_,(x,_),_ = cv.minMaxLoc(error)
        if best>26**2:
            return None
        x = 2*x+20
        # White strokes stand on both sides, and close in on it.
        upright = np.minimum(strip[middle-24:middle-11].mean(axis=0),strip[middle+11:middle+24].mean(axis=0))>180
        sides = [next((d for d in range(78,22,-1) if 0<=x+way*d<SPAN and upright[x+way*d]),None) for way in (-1,1)]
        seen = [d for d in sides if d]
        return x,2*sum(seen)//len(seen) if seen else None

    def find_bar(self, strip, now):
        """The bar hides the dots in the lower half of the track, lit up or not."""
        middle = self.TALL
        upper = strip[middle-15:middle-1].mean(axis=0)
        lower = strip[middle+1:middle+17].mean(axis=0)
        usual = art()['contrast']
        columns = np.arange(SPAN)
        known = (usual>22)&(columns>3)&(abs(columns-self.fish)>9)
        if self.target:
            x,apart = self.target
            self.apart = apart or self.apart
            known &= abs(columns-x)>self.apart/2+4
        else:
            self.apart = 144
        dots = (lower-upper)/np.maximum(usual,1)
        vote = np.where(known,np.where(dots<.42,1,-1),0)
        total = np.concatenate(([0],np.cumsum(vote)))
        usual_width = round(float(np.median(self.widths))) if len(self.widths)>=3 else None
        # The stretch that explains the columns best.
        right = int((total-np.minimum.accumulate(total)).argmax())
        left = int(total[:right+1].argmin())
        if right-left<40:
            return None
        def between(x):
            """Where this end may be, as far as anything there can tell."""
            low = high = x
            while low>0 and not known[low-1]:
                low -= 1
            while high<SPAN and not known[high]:
                high += 1
            return low,high
        a,b = between(left),between(right)
        def agrees(a, b):
            seen = abs(vote).sum()
            return (2*vote[a:b].sum()-vote.sum())/seen if seen>200 else 0
        sure = agrees(left,right)
        left,right = sum(a)//2,sum(b)//2
        if a[1]-a[0]<12 and b[1]-b[0]<12 and sure>.93:
            other = usual_width and abs(right-left-usual_width)>=.03*SPAN
            if other and (not self.other or abs(right-left-self.other[0])>=.03*SPAN):
                self.other = right-left,now
            if not other or now-self.other[1]>.3:
                # A flash may look like another width, but not for this long.
                if other:
                    self.widths.clear()
                self.other = None
                self.widths.append(right-left)
                return left,right
        if not usual_width:
            return (a[1],b[0]) if sure>.8 else None
        # Something covers an end. The width is known, so the other one is enough.
        starts = np.arange(0,SPAN-usual_width+1)
        fit = total[starts+usual_width]-total[starts]
        best = starts[fit>=fit.max()-1]
        near = self.bar[0] if self.bar else best[len(best)//2]
        left = int(best[abs(best-near).argmin()])
        return (left,left+usual_width) if agrees(left,left+usual_width)>.7 else None


class Parry:
    """When and where to hit the ball. The first time a mark tells, and then its flight.

    All times are on the clock of the pictures.
    """
    # Seconds after the mark appears: it glows, and the ball lands. In between it can be hit.
    GLOWS,AIM,LANDS = 1.34,1.46,1.60
    # How far the brackets are apart on their way, and when.
    CLOSING = ((53,57,62,66,72,83,96,112,124,140),(1.34,1.29,1.16,1.09,1.03,.89,.76,.63,.49,.43))
    # The second time, players hit it .08 to .12 s before it lands. .15 s after that it counts as missed.
    BEFORE = .10
    HOP = .27
    RADIUS = 62

    def __init__(self, later=0.):
        self.later = later     # Seconds to click later than usual, to the player's taste.
        self.high = False      # It was seen to fly high, so there is time to look where it goes.
        self.reset()

    def reset(self):
        self.place = None      # Where the ball lands, on the track.
        self.since = self.marked = float('-inf')
        self.started = []
        self.hit = None        # When and where the ball was hit, and which way it flies.
        self.again = 0         # When it was hit the second time.
        self.tried = False     # The second hit was tried without seeing the ball.
        self.looks = deque(maxlen=14)
        self.landing = None
        self.sure = False      # Two looks in a row foretold about the same landing.

    def look(self, reel, now, pace=0.):
        if not reel.target:
            if self.place is not None and now>self.starts+self.LANDS+.1:
                self.place = None
            return
        x,apart = reel.target
        if self.place is None or abs(x-self.place)>40 or now-self.marked>1:
            # It showed up some time since the last look.
            self.since,self.started = now-min(pace,.1)/2,[]
            self.hit = self.landing = None
        self.place,self.marked = x,now
        if apart and 53<apart<140:
            self.started.append(now-float(np.interp(apart,*self.CLOSING)))

    @property
    def starts(self):
        return float(np.median(self.started)) if self.started else self.since

    @property
    def flying(self):
        return self.hit is not None

    def due(self, now, delay):
        """When the next right click should act, or None."""
        if self.hit is None:
            return self.starts+self.AIM+self.later if self.place is not None and now<self.starts+self.LANDS else None
        when,_,_ = self.hit
        if self.again:
            # Unless the ball turned out to fly much longer.
            return again if self.sure and (again := self.landing[0]-self.BEFORE+self.later)>self.again+.15 else None
        if self.place is not None and self.marked>when+.10 and now<self.starts+self.LANDS:
            return now   # The mark is still there, so that click did nothing.
        if self.landing and self.sure:
            return self.landing[0]-self.BEFORE+self.later
        # Some balls hop so low that there is no time to see where to.
        if self.tried or self.high or now<when+self.HOP+self.later-delay-.03 or any(
                b<-240 and abs(a-self.hit[1])<140 for _,balls in self.looks for a,b in balls):
            return None
        return when+self.HOP+self.later

    def clicked(self, acts):
        """The right button acts at this moment."""
        if self.hit is None or self.place is not None and self.marked>self.hit[0]+.10:
            # So far it always flew towards the roomier side.
            self.hit = acts,self.place,1 if self.place<.6*SPAN else -1
            self.looks.clear()
            self.landing,self.sure = None,False
            self.again,self.tried = 0,False
        elif self.landing:
            self.again = acts
        else:
            self.tried = True

    def notes(self, now, half):
        """Where the middle of the bar must be, in how many seconds, and how exactly, in lane widths."""
        if self.hit is None:
            if self.place is None:
                return ()
            way = 1 if self.place<.6*SPAN else -1
            # Hold the ball with the near end, which leaves less way to the next place.
            room = max(0,half-.06*SPAN)
            return ((self.place+.5*way*room)/SPAN,self.starts+self.GLOWS-.1-now,.3*room/SPAN),
        when,x,way = self.hit
        if now<when:
            return (x/SPAN,0,max(0,half-.04*SPAN)/SPAN),
        if self.landing:
            at,x = self.landing
            return ((x/SPAN,at-.25-now,max(0,.6*half-.03*SPAN)/SPAN),) if now<at else ()
        if now>when+.6:
            return ()
        return ((x+way*.40*SPAN)/SPAN,.3,.05),

    def follow(self, sky, now, zoom, start, row):
        """Look for the ball in a picture of what is above the reel. `start` and `row` say where the track is in it."""
        when,x,_ = self.hit
        if not when+.08<now<when+1.9:
            return
        step = 8*zoom
        size = round(sky.shape[1]/step),round(sky.shape[0]/step)
        small = shade(cv.resize(sky,size,interpolation=cv.INTER_AREA))
        balls = [((a+.5)*step-start,(b+.5)*step-row) for a,b in self.balls(small)]
        self.looks.append((now,[(a/zoom,b/zoom) for a,b in balls]))
        landing = self.solve(when+.10,x)
        if landing:
            # The first guesses at a rising ball come far too early.
            self.sure = bool(self.landing) and abs(landing[0]-self.landing[0])<.08
            self.landing = landing
        self.high |= bool(self.landing) and self.landing[0]-when>.65

    def balls(self, small):
        """Round dark things in front of something brighter."""
        disc,ring = kernels(self.RADIUS/8)
        small = small.astype(np.float32)
        inner,outer = (cv.filter2D(small,-1,k,borderType=cv.BORDER_REPLICATE) for k in (disc,ring))
        rough = cv.filter2D(small*small,-1,disc,borderType=cv.BORDER_REPLICATE)-inner*inner
        score = outer-inner-1.5*np.sqrt(np.maximum(0,rough))
        score[inner>60] = 0
        found = []
        for _ in range(4):
            _,best,_,place = cv.minMaxLoc(score)
            if best<12:
                break
            found.append(place)
            cv.circle(score,place,9,0,-1)
        return found

    def solve(self, up, x):
        """Find the thrown ball among everything round and dark: (when, where) it lands."""
        points = [(t-up,a,b) for t,balls in self.looks for a,b in balls]
        # The ball never rests, unlike the scenery.
        points = [p for p in points if not any(abs(p[0]-t)>.12 and max(abs(p[1]-a),abs(p[2]-b))<10 for t,a,b in points)]
        if len(points)<3:
            return None
        new = [(t,a,b) for t,a,b in points if t==self.looks[-1][0]-up]
        table = np.array(points)
        best = None
        for t2,x2,y2 in new:
            for t1,x1,y1 in points:
                if t2-t1<.03 or min(t1,-y1,-y2)<=0:
                    continue
                speed = (x2-x1)/(t2-t1)
                if abs(x1-speed*t1-x)>60 or abs(speed)>2500:
                    continue
                # y = fall*t*t-rise*t goes through where it was hit and both places.
                fall = (y2/t2-y1/t1)/(t2-t1)
                rise = fall*t1-y1/t1
                if fall<=0 or not .25<rise/fall<1.8:
                    continue
                t = table[:,0]
                fits = (abs(table[:,1]-x1-speed*(t-t1))<24)&(abs(table[:,2]-fall*t*t+rise*t)<34)
                if best is None or fits.sum()>best.sum():
                    best = fits
        if best is None or best.sum()<3:
            return None
        t,a,b = table[best].T
        weight = np.append(np.ones(len(t)),.4)
        t,a,b = np.append(t,0),np.append(a,x),np.append(b,0)
        across,curve = np.polyfit(t,a,1,w=weight),np.polyfit(t,b,2,w=weight)
        if curve[0]<=0 or curve[1]**2<4*curve[0]*curve[2]:
            return None
        lands = (-curve[1]+math.sqrt(curve[1]**2-4*curve[0]*curve[2]))/(2*curve[0])
        where = float(np.polyval(across,lands))
        return (up+lands,min(SPAN,max(0.,where))) if lands>.2 and -40<where<SPAN+40 else None


@lru_cache(maxsize=4)
def kernels(radius):
    """Averages of a disc and of a ring around it."""
    reach = math.ceil(radius*1.5)
    y,x = np.mgrid[-reach:reach+1,-reach:reach+1]
    far = np.hypot(x,y)
    disc,ring = far<radius*.93,(far>radius*1.12)&(far<radius*1.5)
    return [(mask/mask.sum()).astype(np.float32) for mask in (disc,ring)]
