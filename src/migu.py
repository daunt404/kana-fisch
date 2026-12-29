# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read MiguRod's reel in each of its skins, dodge the slashes and time the counterattack."""
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


SPAN = 780
# The drawings of both ends are this wide, and this many rows reach from their middle to the edge.
CAP,HALF = 34,17
# The largest color error of an end: with both in sight or close to where it just was, and of one alone
# at its usual place in a new reel. The wrong skin, sand and darkness have 20 or more.
PAIR,ALONE = 17,14

# Dodging a slash: how far the bar keeps away, in lane widths, how many seconds sooner or later
# it may land, and how many seconds off the fish a hit is worth.
CLEAR,UNSURE,HIT = .022,.04,2.


@lru_cache(maxsize=1)
def skins():
    """The look of each skin. Chroma and Baguette share the look of the plain MiguRod."""
    with np.load(Path(__file__).with_name('migu-reel.npz')) as data:
        return [dict(name=str(name),ends=(data[f'cap{i}0'],data[f'cap{i}1']),track=data[f'track{i}'].astype(np.int16),
                     bar=data[f'bar{i}'].astype(np.int16),marker=data[f'marker{i}'][2:62,2:7].mean(axis=1))
                for i,name in enumerate(data['names'])]


@lru_cache(maxsize=1)
def solid():
    """The part of the left end that nothing shines through: a rectangle with round corners."""
    y,x = np.mgrid[-HALF:HALF+1,:CAP].astype(np.float32)
    beyond = np.hypot(np.maximum(0,abs(y)-7.5),np.maximum(0,10-x))
    return np.uint8((beyond<6.5)&(x>=3))


@lru_cache(maxsize=64)
def scaled_ends(skin, scale):
    """Both ends at this size, and which of their pixels count."""
    masks = solid(),solid()[:,::-1]
    def fit(image, how):
        return cv.resize(image,None,fx=scale,fy=scale,interpolation=how)
    return [(fit(end,cv.INTER_AREA),cv.merge([fit(mask.copy(),cv.INTER_NEAREST)]*3))
            for end,mask in zip(skins()[skin]['ends'],masks)]


def find_end(frame, end, x, y, dx, dy):
    """The color error of an end near a place, and where its upper left corner is."""
    drawing,mask = end
    h,w = drawing.shape[:2]
    left,top = max(0,round(x-dx)),max(0,round(y-dy-h/2))
    patch = frame[top:round(y+dy+h/2)+1,left:round(x+dx+w)+1]
    if patch.shape[0]<h or patch.shape[1]<w:
        return 255.,0.,0.
    square = cv.matchTemplate(patch,drawing,cv.TM_SQDIFF,mask=mask)
    error,_,(u,v),_ = cv.minMaxLoc(square)
    return (max(0,error)/mask.sum())**.5,left+u,top+v+(h-1)/2


def both_ends(frame, skin, scale, start, row, dx, dy):
    """[(error, start of the track, row)] as told by the left and the right end."""
    found = []
    for side,end in enumerate(scaled_ends(skin,scale)):
        offset = side*(SPAN-CAP)*scale
        error,x,y = find_end(frame,end,start+offset,row,dx,dy)
        found.append((error,x-offset,y))
    return found


def agree(ends, scale=1., apart=9):
    (_,ax,ay),(_,bx,by) = ends
    return abs(ax-bx)<apart*scale and abs(ay-by)<40*scale


def likely(frame, scale, start):
    """The skins whose track has the colors seen near one of its ends. Takes no time, unlike a closer look."""
    row,reach = round(len(frame)*.585),round((HALF+36)*scale)
    if row<reach or row+reach>len(frame):
        return []
    # Median colors of a few columns, at one row for each of the drawing.
    rows = np.rint(row+np.arange(-HALF-35,HALF+36)*scale).astype(int).clip(0,len(frame)-1)
    looks = []
    for side in (45,SPAN-45):
        x = start+side*scale
        columns = np.rint(x+np.linspace(-14,14,9)*scale).astype(int).clip(0,frame.shape[1]-1)
        looks.append(np.median(frame[rows[:,None],columns],axis=1))
    windows = np.lib.stride_tricks.sliding_window_view(np.array(looks,np.float32),25,axis=1)
    return [i for i,skin in enumerate(skins())
            if (abs(windows-skin['track'][5:30].T).mean(axis=(2,3))).min()<22]


def search(frame, scale=1., apart=9):
    """Which skin's reel shows: (error, skin, start, row, tilt, the only end in sight), or None.

    Both ends may tell starts of the track that are up to `apart` pixels from each other.
    """
    height,width = frame.shape[:2]
    if width<(SPAN+20)*scale or height<150*scale:
        return None
    usual = (width-SPAN*scale)/2
    possible = likely(frame,scale,usual)
    if not possible:
        return None
    # A picture of half the size tells where to look closely.
    small = cv.resize(frame,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
    best = None
    for skin in possible:
        ends,sides = [],[]
        for side,(error,x,y) in enumerate(both_ends(small,skin,scale/2,usual/2,height*.2925,17*scale,34*scale)):
            if error<=PAIR+13:
                offset = side*(SPAN-CAP)*scale
                error,x,y = find_end(frame,scaled_ends(skin,scale)[side],2*x+offset,2*y+.5,4,4)
                ends.append((error,x-offset,y))
                sides.append(side)
        good = [end for end in ends if end[0]<=PAIR]
        if len(good)==2 and agree(good,scale,apart):
            error,x,y = np.mean(good,axis=0)
            found = error+abs(good[0][1]-good[1][1])/scale,skin,x,y,good[1][2]-good[0][2],None
        else:
            # The bar covers the other one.
            good = [end for end in good if end[0]<=ALONE and abs(end[1]-usual)<=6*scale]
            if not good:
                continue
            error,x,y = min(good)
            found = error+10,skin,x,y,0,sides[ends.index((error,x,y))]
        if best is None or found[0]<best[0]:
            best = found
    return best


def guitar(frame, scale=1.):
    """How well one of the skins shows, or 0."""
    found = search(frame,scale,30)   # At a slightly wrong size the ends seem to be apart.
    return 2-found[0]/50 if found else 0


class MiguReel:
    """Follow the track, the fish, the bar and the slash marks."""
    TALL = 43        # Rows above and below the middle of the track.
    HIDDEN = .5      # Seconds to believe the last place of something covered.

    def __init__(self):
        self.found = False
        self.skin = None
        self.look = None
        self.anchor = None     # Which end was in sight, if only one was: 0 or 1.
        self.place = None      # Start and middle row of the track.
        self.fish = self.bar = self.width = None
        self.placed = self.fish_seen = self.bar_seen = float('-inf')
        self.marks = []        # Where slashes are about to land, and how white their marks are, from 0 to 1.
        self.guessed = False   # Something in the last reading was covered.

    def locate(self, frame, now):
        """(left, right, fish, row, span, start) in the frame, or None."""
        self.marks = []
        strip = self.straight(frame,now)
        if strip is None:
            return None
        fish,drop = self.find_fish(strip)
        if drop:
            # The reel leans to one side, and the bar covers the end that would tell.
            seen = self.anchor*SPAN
            strip = self.cut(frame,drop/(fish-seen),seen) if abs(fish-seen)>50 else strip
            if strip is None:
                return None
        self.marks = self.find_marks(strip,self.fish if fish is None else fish)
        if fish is not None:
            self.fish,self.fish_seen = fish,now
        elif now-self.fish_seen>self.HIDDEN:
            self.place = self.place if self.found else None
            return None
        # Without the track in sight, scenery would pass for the bar.
        bar = self.find_bar(strip) if now==self.placed else None
        if bar:
            self.bar,self.bar_seen = bar,now
        elif now-self.bar_seen>self.HIDDEN:
            return None
        if not self.found:
            if fish is None or bar is None:
                self.place = None
                return None
            # Other rods have a track of the same color, but not with this line and bar on it.
            self.found = True
        self.guessed = fish is None or bar is None
        start,row = (round(v) for v in self.place)
        return start+self.bar[0],start+self.bar[1],start+self.fish,row,SPAN,start

    def straight(self, frame, now):
        """The track and what surrounds it, cut out of the frame."""
        tilt = 0
        found = self.anchor = None
        if self.place:
            for reach in (6,30):
                ends = both_ends(frame,self.look,1.,*self.place,reach,reach)
                close = [end for end in ends if end[0]<=PAIR]
                if len(close)==1 or len(close)==2 and agree(close):
                    found = np.mean([end[1:] for end in close],axis=0)
                    if len(close)==2:
                        tilt = close[1][2]-close[0][2]
                    else:
                        self.anchor = ends.index(close[0])
                    break
        if found is None and (self.place is None or now-self.placed>self.HIDDEN):
            new = search(frame)
            if not new:
                self.place = None
                return None
            _,self.look,*found,tilt,self.anchor = new
            self.skin = skins()[self.look]['name']
        if found is not None:
            self.place,self.placed = tuple(float(v) for v in found),now
        return self.cut(frame,tilt/(SPAN-CAP),.5*SPAN)

    def cut(self, frame, slope, level):
        """The track from start to end if it leans this much, with the known row at `level`."""
        x,y = (round(v) for v in self.place)
        top = y-self.TALL
        if x<0 or x+SPAN>frame.shape[1] or top<0 or y+self.TALL>len(frame):
            return None
        if abs(slope*SPAN)<3:
            return frame[top:y+self.TALL,x:x+SPAN]
        lean = np.float32([[1,0,x],[slope,1,top-slope*level]])
        return cv.warpAffine(frame,lean,(SPAN,2*self.TALL),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)

    def find_fish(self, strip):
        """The upright line below the fish, and how many rows too low it is.

        It is taller than the bar, and a slash may cover a part of it.
        """
        marker = skins()[self.look]['marker'].astype(np.float32)[::2,None]
        strip = strip.astype(np.float32)
        best = 1e6,None,0
        partly = None
        for drop in (0,-4,4,-8,8,-12,12):
            top = self.TALL-30+drop
            square = ((strip[top:top+60:2]-marker)**2).mean(axis=2)
            square = cv.blur(square,(5,1),borderType=cv.BORDER_REPLICATE)
            parts = np.array([square[a:b].mean(axis=0) for a,b in ((1,5),(5,15),(15,25),(25,29))])
            whole = parts.mean(axis=0)
            x = int(whole.argmin())
            best = min(best,(whole[x],float(x),drop))
            if drop:
                continue
            if whole[x]<18**2 or self.anchor is None and whole[x]<26**2:
                return float(x),0
            most = np.sort(parts,axis=0)[:3].mean(axis=0)
            x = int(most.argmin())
            partly = float(x) if most[x]<18**2 else None
            if self.anchor is None:
                break
        return best[1:] if best[0]<26**2 else (partly,0)

    def find_marks(self, strip, fish):
        """The exclamation marks: something bright between two dark lines, with a dark gap above the dot."""
        red = strip[:,:,2]
        light = strip.max(axis=2)
        middle = self.TALL
        body = light[middle-8:middle+5].astype(np.float32).mean(axis=0)
        dark = np.concatenate(([False],body<140,[False]))
        edges = np.flatnonzero(np.diff(dark.view(np.int8)))
        found = []
        # Every stretch between two dark ones.
        for left,right in zip(edges[1::2],edges[2::2]):
            x = (left+right-1)/2
            if not 3<=right-left<=13 or fish is not None and abs(x-fish)<6:
                continue
            x = round(x)
            if red[middle-8:middle+5,x].min()<150 or light[middle+5:middle+19,x].min()>160:
                continue
            found.append((float(x),float(strip[middle-8:middle+5,x,1].mean())/255))
        return found

    def find_bar(self, strip):
        look = skins()[self.look]
        middle = self.TALL
        def off(rows, colors):
            """How far each pixel is from the nearest color its row can have."""
            return abs(rows[:,:,None].astype(np.int16)-colors[:,None]).max(axis=3).min(axis=2)
        # Every other row is enough.
        inside = strip[middle-12:middle+13:2]
        track = off(inside,look['track'][HALF-12:HALF+13:2,None])
        bar = off(inside,look['bar'][20-12:20+13:2])
        vote = np.clip((track-bar)/25,-1,1).mean(axis=0)
        # The bar is taller than the track.
        rims = [np.clip((40-off(strip[middle+a:middle+b],look['bar'][20+a:20+b]))/20,-1,1).mean(axis=0)
                for a,b in ((-19,-16),(17,19))]
        vote += .3*np.minimum(*rims)
        columns = np.arange(SPAN)
        known = (columns>3)&(columns<SPAN-4)
        for x,reach in [(self.fish,6)]*(self.fish is not None)+[(x,9) for x,_ in self.marks]:
            known &= abs(columns-x)>reach
        vote = np.where(known,np.clip(2*vote,-1,1),0)
        total = np.concatenate(([0],np.cumsum(vote)))
        # The stretch that explains the columns best.
        right = int((total-np.minimum.accumulate(total)).argmax())
        left = int(total[:right+1].argmin())
        if total[right]-total[left]<8:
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
        plain = [end[1]-end[0]<4 or end[0]==0 or end[1]==SPAN for end in (a,b)]
        left = 2 if a[0]==0 else sum(a)//2
        right = SPAN-2 if b[1]==SPAN else sum(b)//2
        if all(plain):
            self.width = right-left
        elif self.width and any(plain):
            # The marker or a slash mark hides one end. The other one and the width tell where it is.
            if plain[0]:
                right = int(np.clip(left+self.width,*b))
            else:
                left = int(np.clip(right-self.width,*a))
        return left,right


class Slashes:
    """Know when each slash lands. Its mark blinks from red to white and back, faster with Mastery.

    Measured on recordings. All times are on the clock of the pictures.
    """
    # Seconds a blink takes, and from the mark's appearance until the slash hits. First with Mastery.
    MODES = (.30,.90),(.70,1.90)
    # The mark vanishes this long before the hit.
    GONE = .13

    def __init__(self):
        self.mode = 0
        self.reset()

    def reset(self):
        self.marks = []   # [place, first seen, last seen, [(when, how white)], how long it can have shown before]

    def look(self, seen, now, pace, fish=None):
        for x,white in seen:
            for mark in self.marks:
                if abs(mark[0]-x)<8 and now-mark[2]<.4:
                    mark[2] = now
                    mark[3].append((now,white))
                    break
            else:
                self.marks.append([x,now,now,[(now,white)],min(pace,.1)])
        for mark in self.marks:
            if fish is not None and abs(fish-mark[0])<14 and now<mark[1]+self.MODES[self.mode][1]-self.GONE:
                mark[2] = max(mark[2],now)   # The marker of the fish covers it.
            if now-mark[1]<.3 and len(mark[3])>=3:
                self.tell(mark)
        self.marks = [mark for mark in self.marks if now<self.lands(mark,now)+.05]

    def tell(self, mark):
        """Mastery or not: which blinking fits the looks at this mark better."""
        when,white = np.array(mark[3]).T
        if when[-1]-when[0]<.08:
            return
        misses = []
        for period,_ in self.MODES:
            age = when-mark[1]+np.linspace(0,mark[4],4)[:,None]
            misses.append(((1-abs(2*(age/period%1)-1)-white)**2).mean(axis=1).min())
        self.mode = int(misses[1]<misses[0])

    def lands(self, mark, now):
        _,first,last,_,before = mark
        due = first-before/2+self.MODES[self.mode][1]
        if now-last>max(.03,1.5*before):
            return min(due,last+before/2+self.GONE)   # It is gone already.
        # Still there, so it can't land sooner than this.
        return max(due,now+self.GONE)

    def coming(self, now):
        """((place on the track, seconds left), ...), in lane widths."""
        # A single look may be mistaken.
        waits = [(mark[0]/SPAN,self.lands(mark,now)-now) for mark in self.marks if len(mark[3])>1]
        return tuple(slash for slash in waits if slash[1]>-.05)


class Escape:
    """The best button for every place and speed of the bar until the last slash has landed.

    Works backwards from the end: the cost of a moment is what it costs itself plus the cheaper of
    the two moments that the buttons lead to.
    """
    STEP,FAST,BOUNCE = .04,2.4,.35

    def __init__(self, half, pull):
        self.half,self.pull = half,pull
        low,high = min(half,.5),max(1-half,.5)
        self.places,self.speeds = np.linspace(low,max(high,low+.01),61),np.linspace(-self.FAST,self.FAST,49)
        place,speed = np.meshgrid(self.places,self.speeds,indexing='ij')
        self.next = [self.weigh(*self.move(place,speed,way*pull)) for way in (-1,1)]

    def move(self, place, speed, pull):
        speed = speed+pull*self.STEP
        place = place+speed*self.STEP
        over = (place<self.places[0])|(place>self.places[-1])
        return place,np.where(over,-self.BOUNCE*speed,speed)

    def weigh(self, place, speed):
        """The four known states around these, and how much each counts."""
        x = ((place-self.places[0])/(self.places[1]-self.places[0])).clip(0,59.999)
        y = ((speed+self.FAST)/(self.speeds[1]-self.speeds[0])).clip(0,47.999)
        i,j = x.astype(int),y.astype(int)
        x,y = x-i,y-j
        corner = i*49+j
        return [(corner,(1-x)*(1-y)),(corner+49,x*(1-y)),(corner+1,(1-x)*y),(corner+50,x*y)]

    @staticmethod
    def cost(after, corners):
        return sum(after.take(index)*share for index,share in corners)

    def hold(self, center, speed, fish, avoid):
        """Whether to hold the button now. `avoid` holds each (place, seconds until it lands)."""
        off = abs(self.places-min(self.places[-1],max(self.places[0],fish)))/self.half
        stay = self.STEP*np.where(off>.95,1.,.1*off)[:,None]
        after = np.zeros((61,49))
        for i in range(int((max(wait for _,wait in avoid)+.3)/self.STEP),0,-1):
            now = after
            after = np.minimum(*(self.cost(now,corners) for corners in self.next))+stay
            for x,wait in avoid:
                if abs(i*self.STEP-wait)<=UNSURE:
                    # Barely clear costs a little, so that it prefers some room.
                    after += (HIT/3*((self.half+CLEAR-abs(x-self.places))/CLEAR).clip(0,1))[:,None]
        # Which button leads to the better next moment?
        left,right = (self.cost(after,self.weigh(*self.move(np.float64(center),np.float64(speed),way*self.pull))) for way in (-1,1))
        return bool(right<left)


@lru_cache(maxsize=8)
def diamond(size):
    """The middle of the counterattack's meter at half its size, and the pixels to compare on each side."""
    with np.load(Path(__file__).with_name('migu-reel.npz')) as data:
        drawing = cv.resize(data['diamond'],None,fx=size,fy=size,interpolation=cv.INTER_AREA)
    h,w = drawing.shape[:2]
    y,x = np.mgrid[:h,:w]
    y,x = abs(y-(h-1)/2)/(h/2),(x-(w-1)/2)/(w/2)
    inside = (abs(x)<.95)&(y+abs(x)*.5<1)
    # The line may be passing over one half of it.
    return drawing,[cv.merge([np.uint8(inside&(x*way>.2))]*3) for way in (-1,1)]


def counter_line(frame, center, lane):
    """How far the white line of the counterattack is from the middle of its meter, or None.

    `center` is the middle of the track in the frame. The result counts for a track of 780.
    """
    scale = lane/SPAN
    left,right = round(center-330*scale),round(center+330*scale)
    if left<0 or right>frame.shape[1]:
        return None
    # The middle of the meter is orange, even with the line over it.
    core = frame[::2,round(center-24*scale):round(center+24*scale)+1:2]
    orange = (core[:,:,2]>215)&(core[:,:,0]<90)&(core[:,:,1]>70)&(core[:,:,1]<200)
    if orange.sum()<250*scale*scale:
        return None
    view = cv.resize(frame[:,left:right],None,fx=.5/scale,fy=.5/scale,interpolation=cv.INTER_AREA)
    middle = view.shape[1]/2
    best = 60.,0,0
    for size in (1.,.9,1.1):
        drawing,halves = diamond(size)
        h,w = drawing.shape[:2]
        area = view[:,round(middle-w/2)-8:round(middle+w/2)+8]
        if area.shape[0]<h:
            continue
        for mask in halves:
            square = cv.matchTemplate(area,drawing,cv.TM_SQDIFF,mask=mask)
            error,_,(x,y),_ = cv.minMaxLoc(square)
            best = min(best,((max(0,error)/mask.sum())**.5,round(middle-w/2)-8+x+(w-1)/2,y+h//2))
    error,middle,row = best
    if error>=30:
        return None
    # White from top to bottom, unlike the lettering and the marks on the meter.
    blue = view[max(0,row-14):row+22,:,0].astype(np.float32)
    white = np.minimum(blue.mean(axis=0),1.25*np.sort(blue,axis=0)[len(blue)//6])
    # So are the sides of the diamond and, nearly, two curved marks. Further down only the line goes on straight.
    inner = abs(np.arange(len(white))-middle)<115
    white[inner] = np.minimum(white,view[row+17:row+25,:,0].mean(axis=0))[inner]
    around = np.pad(white,8,mode='edge')
    stands = white-np.maximum(around[:-16],around[16:])
    x = int(stands.argmax())
    if stands[x]<45 or white[x]<150:
        return None
    near = np.arange(max(0,x-5),min(len(white),x+6))
    weight = np.maximum(0,white[near]-white[x]*.6)
    return float(2*((near*weight).sum()/weight.sum()-middle))


class Counterattack:
    """Foretell when the white line reaches the middle of the meter.

    It crossed at the same speed in all ten recorded counterattacks, so few looks are enough on a slow PC.
    """
    SPEED = 765     # Per second, on a track of 780.
    MOVES = 290     # Further out than this it still rests, while the meter pops up.

    def __init__(self, later=0.):
        self.later = later   # Seconds after the middle, to the player's taste.
        self.last_seen = float('-inf')
        self.looks = []
        self.fired = False

    def due(self, seen, place):
        """When to press, on the clock of the pictures taken at `seen`, or None."""
        if place is None:
            return None
        if seen-self.last_seen>.25:
            self.looks,self.fired = [],False
        self.last_seen = seen
        if abs(place)<self.MOVES:
            self.looks.append((seen,place))
        if self.fired or len(self.looks)<2:
            return None
        times,places = np.array(self.looks).T
        way = -np.sign(places[0])
        speed = self.SPEED
        a,b = np.triu_indices(len(times),1)
        far = times[b]-times[a]>=.06
        if far.sum()>=3:
            measured = way*float(np.median((places[b]-places[a])[far]/(times[b]-times[a])[far]))
            speed = measured if .5<measured/speed<2 else speed
        middles = (times-way*places/speed)[-5:]
        middle = float(np.median(middles))
        if (abs(middles-middle)<.03).sum()<2:
            return None
        return middle+self.later if middle+self.later>=seen-.02 else None
