# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read the Lullaby's reel and its metronome, and steer with presses that land on a mark.

Every press while the hand is off a mark costs progress. Holding, letting go and leaving out a mark are free.
The moon, its black ring, the hand, the track and the bar are solid, so light or dark places don't change them.
"""
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


SPAN = 780
# How far above the middle of the track the hand turns.
PIVOT = 18
# The moon in the drawing: its left end and top, counted from the middle of the track.
MOON = -128,-135
# The hand is compared at these distances from where it turns, all of them over the moon and its ring.
RADII = np.arange(56,145,2)
REACH = 116
ANGLES = np.arange(-REACH,REACH+1)
RING = slice(-4,None)   # The last of these distances are on the ring.


@lru_cache(maxsize=1)
def drawings():
    with np.load(Path(__file__).with_name('lullaby-reel.npz')) as data:
        moon,solid,hand,mask = (data[k] for k in ('moon','moon_mask','hand','hand_mask'))
    half = [cv.resize(a,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA if a is moon else cv.INTER_NEAREST) for a in (moon,solid)]
    mask = mask.astype(np.float32)
    hand = hand*mask
    # Of the strip around the moon, only what is above the bar.
    above = (PIVOT+RADII[:,None]*np.cos(np.deg2rad(ANGLES))>26).astype(np.float32)
    known = cv.matchTemplate(above,mask,cv.TM_CCORR)[0]
    return dict(moon=moon[::2,::2].astype(np.int16),solid=solid[::2,::2]>0,half=half,hand=hand,mask=mask,above=above,
                known=known,own=cv.matchTemplate(above,hand*hand,cv.TM_CCORR)[0])


class LullabyReel:
    """Follow the track, the fish, the bar and the hand of the metronome."""
    HIDDEN = .5      # Seconds to believe the last place of something covered.

    def __init__(self):
        self.found = False
        self.place = None      # Start and middle row of the track.
        self.steady = False
        self.fish = self.bar = None
        self.fish_seen = self.bar_seen = float('-inf')
        self.guessed = False   # Something in the last reading was covered.
        self.hand = None       # (Angle, how far it differs from its drawing), 0 is upright and 90 at the right.
        self.light = {}        # How bright the ring lately was at some angles.

    def locate(self, frame, now):
        """(left, right, fish, row, span, start) in the frame, or None."""
        self.hand = None
        if not (self.place and self.steady and self.shows(frame,*self.place)):
            place = self.search(frame)
            if place:
                self.place = place
            elif not self.found or now-self.fish_seen>self.HIDDEN:
                self.place = self.place if self.found else None
                return None
        start,row = self.place
        fish,bar = self.read(frame,start,row)
        if not self.found:
            if fish is None or bar is None:
                self.place = None
                return None
            self.found = True
        if fish is not None:
            self.fish,self.fish_seen = fish,now
        if bar:
            self.bar,self.bar_seen = bar,now
        if now-min(self.fish_seen,self.bar_seen)>self.HIDDEN:
            return None
        self.guessed = fish is None or bar is None
        self.look(frame,start,row)
        # At a place that is a little off, the hand does not look like its drawing.
        self.steady = self.hand is not None and self.hand[1]<30
        return start+self.bar[0],start+self.bar[1],start+self.fish,row,SPAN,start

    @staticmethod
    def shows(frame, start, row, enough=.45):
        """How well the moon fits at this place, from 0 to 1. The hand covers up to a half of it."""
        art = drawings()
        left,top = start+SPAN//2+MOON[0],row+MOON[1]
        h,w = art['moon'].shape
        view = frame[max(0,top):top+2*h:2,max(0,left):left+2*w:2,1]
        if top<0 or left<0 or view.shape!=(h,w) or row+34>len(frame):
            return 0
        off = abs(view.astype(np.int16)-art['moon'])[art['solid']]
        return 1-np.minimum(off,20).mean()/20 if (off<20).mean()>=enough else 0

    def search(self, frame):
        """Where the track starts and its middle row, by the moon above it."""
        height,width = frame.shape[:2]
        (moon,solid),middle,usual = drawings()['half'],width//2,round(height*.585)
        # The moon is light nearly everywhere, so a few coarse steps tell quickly that there is none.
        if not any(self.shows(frame,middle-SPAN//2,usual+dy,.30) for dy in range(-16,65,8)):
            return None
        # The reel slides in from below.
        left,top = middle+MOON[0]-20,max(0,usual+MOON[1]-24)
        area = frame[top:usual+MOON[1]+2*len(moon)+60,max(0,left):left+2*moon.shape[1]+40]
        area = cv.cvtColor(cv.resize(area,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        if left<0 or area.shape[0]<moon.shape[0] or area.shape[1]<moon.shape[1]:
            return None
        _,_,(x,y),_ = cv.minMaxLoc(cv.matchTemplate(area,moon,cv.TM_SQDIFF,mask=solid))
        start,row = left+2*x-MOON[0]-SPAN//2,top+2*y-MOON[1]
        if not self.shows(frame,start,row,.35):
            return None
        around = [(self.shows(frame,start+dx,row+dy),-abs(dx)-abs(dy),start+dx,row+dy) for dx in range(-2,3) for dy in range(-3,4)]
        share,_,start,row = max(around)
        if not share:
            return None
        # Snow and clouds can be as light, but they have no black ring.
        ring = self.unroll(frame,start,row)[RING,REACH-85:REACH+86].max(axis=0)
        return (start,row) if (ring<60).sum()>20 else None

    @staticmethod
    def unroll(frame, start, row):
        """The surroundings of the hand's middle, one column for each degree."""
        turn = np.deg2rad(ANGLES)
        x = start+SPAN/2-.3+RADII[:,None]*np.sin(turn)
        y = row-PIVOT-RADII[:,None]*np.cos(turn)
        strip = cv.remap(frame,x.astype(np.float32),y.astype(np.float32),cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        return cv.cvtColor(strip,cv.COLOR_BGR2GRAY).astype(np.float32)

    def look(self, frame, start, row):
        """Find the hand and how bright the ring is at the places that tell the modes apart."""
        art,strip = drawings(),self.unroll(frame,start,row)
        seen = strip*art['above']
        def fit(image, drawing):
            return cv.matchTemplate(image,drawing,cv.TM_CCORR)[0]
        square = fit(seen*seen,art['mask'])-2*fit(seen,art['hand'])+art['own']
        error = np.sqrt(np.maximum(square,0)/np.maximum(art['known'],1))
        error[art['known']<.25*art['mask'].sum()] = 255
        i = int(error.argmin())
        angle = i+art['mask'].shape[1]//2-REACH
        if 0<i<len(error)-1:
            a,b,c = error[i-1:i+2]**2
            angle += .5*(a-c)/(a-2*b+c) if a-2*b+c>0 else 0
        far = np.delete(error,slice(max(0,i-14),i+15))
        if error[i]<45 and far.min()-error[i]>12:
            self.hand = float(angle),float(error[i])
        ring = strip[RING]
        for place in (-80,-45,0,45,80):
            if self.hand and abs(place-angle)>16:
                reach = 3 if abs(place)==80 else 5
                level = np.median(ring[:,place-reach+REACH:place+reach+1+REACH])
                self.light[place] = [*self.light.get(place,())[-8:],level]

    @property
    def layout(self):
        """Which parts of the ring are marked, or None while that isn't clear."""
        if len(self.light)<5:
            return None
        marked = tuple(place for place in sorted(self.light) if np.median(self.light[place])>95)
        return {(0,):'middle',(-80,0,80):'ends and middle',(-80,80):'ends',(-80,-45,0):'left',(0,45,80):'right',
                (-80,-45):'left',(45,80):'right'}.get(marked)

    def read(self, frame, start, row):
        """The fish and both ends of the bar on the track, or None for what is covered."""
        lane = frame[row-24:row+24,start:start+SPAN]
        light = lane.max(axis=2)
        # White lines run along the track and the bar. Only the fish crosses them.
        rims = np.maximum(light[1:9].max(axis=0),light[37:47].max(axis=0)).astype(np.float32)
        rims = cv.blur(rims[None],(5,1),borderType=cv.BORDER_REPLICATE)[0]
        x = int(rims.argmin())
        near = np.arange(max(0,x-7),min(SPAN,x+8))
        weight = np.maximum(0,rims[x]+40-rims[near])
        fish = float((near*weight).sum()/weight.sum()) if rims[x]<130 and np.median(rims)-rims[x]>80 else None
        # The bar is light, or brown while the fish is outside. The track is dark, with a touch of blue.
        # Only these rows tell: a star covers the middle of the bar, and the track has a white knob at each end.
        rows = np.r_[8:11,34:37]
        inside = lane[rows]
        brown = inside[:,:,2].astype(np.int16)-inside[:,:,0]
        bar = (np.median(light[rows],axis=0)>200)|(np.median(brown,axis=0)>12)
        if fish is not None:
            # It and its shadow cover what is behind them.
            a,b = max(5,round(fish)-14),min(SPAN-6,round(fish)+14)
            bar[a:b] = bar[a-1] and bar[b]
        columns = np.flatnonzero(bar[6:-6])+6
        if len(columns)<12:
            return fish,None
        run = max(np.split(columns,np.flatnonzero(np.diff(columns)>60)+1),key=len)
        return fish,(2 if run[0]==6 else int(run[0]),SPAN-2 if run[-1]==SPAN-7 else int(run[-1])+1)


# Where a press counts: the middle of each mark, and from how far before it to how far after it. In degrees of
# the swing, which goes 90 to the right, 90 back, 90 to the left and 90 back. The marks light up a moment before
# the drawn hand reaches them, and go out late. Measured on kana's recordings, where every hit lay in that time.
LAYOUTS = {
    'middle':((0,-24,21),(180,-24,21)),
    'ends':((90,-44,27),(270,-44,27)),
    'ends and middle':((0,-20,17),(90,-42,30),(180,-20,17),(270,-42,30)),
    'left':((270,-88,86),),
    'right':((90,-88,76),),
}


def swing(phase):
    """The angle of the hand, which moves at the same speed all the way."""
    return 90-abs((phase+90)%360-180)


class Metronome:
    """Foretell when the hand is on a mark, on the clock of the pictures."""
    GUARD = .028     # Seconds to stay away from both ends of a mark.
    MEMORY = 1.6     # Seconds of looks that tell how the hand moves.
    # A swing there and back takes about .8 or 1.5 seconds, depending on the mode.
    PERIODS = np.r_[.70:.92:.01,1.36:1.70:.02]

    def __init__(self, later=0.):
        self.later = later   # Seconds to press later, to the player's taste.
        self.reset()

    def reset(self):
        self.looks = []
        self.last = None
        self.motion = None   # The phase at the time 0 and degrees per second.
        self.layout = None

    def look(self, seen, hand, layout):
        """`hand` is a (angle, error) from the picture taken at `seen`."""
        self.layout = layout or self.layout
        if hand is None or hand is self.last:
            return   # The same picture again tells nothing about the time.
        self.last = hand
        if self.looks and seen-self.looks[-1][0]>.5:
            self.looks,self.motion = [],None
        self.looks = [look for look in self.looks if seen-look[0]<self.MEMORY]+[(seen,hand[0])]
        times,angles = np.array(self.looks).T
        if self.motion and np.median(abs(self.off(times[-5:],angles[-5:])))>15:
            self.motion = None   # It jumped or changed its speed.
            self.looks = self.looks[-5:]
            times,angles = times[-5:],angles[-5:]
        if self.motion is None:
            self.motion = self.start(times,angles)
        if self.motion:
            self.refine(times,angles)

    def off(self, times, angles):
        phase,speed = self.motion
        return angles-swing(phase+speed*times)

    def start(self, times, angles):
        """Try every speed and phase."""
        if len(times)<6 or times[-1]-times[0]<.30:
            return None
        few = np.unique(np.linspace(0,len(times)-1,20).astype(int))
        speeds,phases = 360/self.PERIODS,np.arange(0,360,8)
        off = abs(angles[few]-swing(phases[None,:,None]+speeds[:,None,None]*(times[few]-times[-1]))).mean(axis=2)
        i,j = np.unravel_index(off.argmin(),off.shape)
        return (float(phases[j]-speeds[i]*times[-1]),float(speeds[i])) if off[i,j]<9 else None

    def refine(self, times, angles):
        now = times[-1]
        for _ in range(3):
            phase,speed = self.motion
            place = phase+speed*times
            off = angles-swing(place)
            way = np.where((place+90)%360<180,1.,-1.)
            # Close to a turn the way is not sure.
            use = (abs(off)<12)&(abs(angles)<84)
            if use.sum()<4:
                return
            # The speed may only drift a little from what it was.
            hold = .05*use.sum()
            a = np.c_[np.ones(use.sum()),times[use]-now]
            left = a.T@a+np.diag([0,hold])
            turn,faster = np.linalg.solve(left,a.T@(way*off)[use])
            self.motion = phase+turn-faster*now,speed+faster

    def chances(self, now):
        """((first moment, last moment, middle), ...) to press within the next two seconds."""
        if self.motion is None or self.layout is None or now-self.looks[-1][0]>.25:
            return ()
        times,angles = np.array(self.looks[-12:]).T
        unsure = np.median(abs(self.off(times,angles)))
        if len(self.looks)<8 or unsure>7:
            return ()
        phase,speed = self.motion
        # The first looks don't tell the speed exactly yet.
        guard = self.GUARD+unsure/speed+.03*max(0,.8-(self.looks[-1][0]-self.looks[0][0]))
        found = []
        for middle,before,after in LAYOUTS[self.layout]:
            at = now+((middle-phase-speed*now)%360-360)/speed
            for at in (at,at+360/speed,at+720/speed,at+1080/speed):
                first,last = at+before/speed+guard+self.later,at+after/speed-guard+self.later
                if last>now and first<now+2 and last>first:
                    found.append((first,last,at))
        return tuple(sorted(found))


STEP = .035
MOMENTS = np.arange(1,35)[:,None]*STEP
# What a hit is worth, in seconds with the fish outside the bar.
HIT = .15


@lru_cache(maxsize=1)
def holds():
    """Ways to go on: when to let go if the button is down, which chances to take, where in them, and how long to hold."""
    first,early,long,second,again = np.meshgrid([0,.035,.08,.14,.22,.32,.48,.7,9],[0,.5,1,9],[.04,.09,.16,.25,.38,.55,9],[.5,9],[.05,.2,.4],indexing='ij')
    keep = ~((early>1)&(long>.04))&~((second>1)&(again>.05))   # Without a press it does not matter how long.
    return tuple(a[keep] for a in (first,early,long,second,again))


def steer(center, speed, target, moving, half, pull, down, since, chances, seek=True):
    """Whether to hold the button now, and whether a new press is one of the chances. Places are in lane widths.

    `chances` holds each (first moment, last moment) to press, in seconds from now.
    """
    if not down and not any(first<=0 for first,_ in chances):
        return False,False   # There is nothing to decide.
    first,early,long,second,again = holds()
    if not down:
        only = first==0
        first,early,long,second,again = (a[only] for a in (first,early,long,second,again))
    soon = [chance for chance in chances if chance[1]>=0][:3]
    never = np.full(len(first),99.)
    def press(at, chance, after):
        """The moment to press in this chance, or never. The button must have been up for a moment."""
        a,b = max(0,chance[0]),chance[1]
        when = np.maximum(a+np.minimum(at,1)*(b-a),after)
        return np.where((at<=1)&(when<=b),when,99.)
    start = np.maximum(first,0 if since>=STEP else STEP-since) if down else np.zeros(len(first))
    ready = start+STEP if down else np.full(len(first),max(0,STEP-since))
    one = press(early,soon[0],ready) if soon else never
    # Without the first one, the next is as good as it.
    left_one = np.minimum(one+long,99.)
    two = press(second,soon[1],np.where(one<99,left_one,start)+STEP) if len(soon)>1 else never
    left_two = np.minimum(two+again,99.)
    left_one = np.where(one<99,np.minimum(left_one,np.where(two<99,two-STEP,99)),99.)
    t = MOMENTS-STEP/2
    held = ((t<start) if down else False)|((t>=one)&(t<left_one))|((t>=two)&(t<left_two))
    low,high = min(half,.5),max(1-half,.5)
    place,fast = np.full(len(first),float(center)),np.full(len(first),float(speed))
    gone = target+moving*np.minimum(MOMENTS[:,0],.2)
    cost = np.zeros(len(first))
    for i,at in enumerate(gone):
        fast = fast+np.where(held[i],pull,-pull)*STEP
        place = place+fast*STEP
        over = (place<low)|(place>high)
        place = np.clip(place,low,high)
        fast = np.where(over,-.35*fast,fast)
        off = abs(min(high,max(low,at))-place)/half
        # Nobody knows where the fish goes next, so staying near the middle pays, and soon counts more than later.
        cost += np.exp(-MOMENTS[i,0]/.7)*(.12*off*off+np.clip((off-.6)/.4,0,1)*.5+(off>1))*STEP
    if seek:
        cost -= HIT*((one<99)*np.exp(-np.minimum(one,9)/.7)+(two<99)*np.exp(-np.minimum(two,9)/.7))
    best = int(cost.argmin())
    if down:
        return bool(start[best]>STEP/2),False
    return (True,True) if one[best]<=1e-6 else (False,False)
