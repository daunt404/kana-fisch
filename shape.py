# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Find the catch bar by its shape: two upright ends, taller than the track.

The game recolors, dims, stretches and shrinks the bar during a reel. Its
shape is what stays, so nothing here depends on a color or a known width.
"""
import time

import cv2 as cv
import numpy as np


def change(a,b):
    blue,green,red = cv.split(cv.absdiff(a,b))
    return cv.max(cv.max(blue,green),red)


class BarShape:
    # The weakest pair of ends worth steering by, and to start with.
    ENOUGH = .75
    CLEAR = 1.8

    def __init__(self,green=False,patience=15):
        self.green = green   # Only the green middle of the bar counts.
        # Seconds of a suddenly different width before it is believed. Counted
        # in looks at 50 a second, but slow PCs take far fewer.
        self.patience = patience/50
        self.width = self.center = self.score = None
        self.odd = None   # A different width, how often it was seen, and since when.
        self.looks = 0
        self.seen = 0.
        self.started = False
        # Whether both ends were plain to see: now, and when the width was learned.
        self.firm = self.sure = False

    def look(self):
        """Note how far the width may change since the last look."""
        now = time.perf_counter()
        self.slack = .008+.1*min(.5,now-self.seen)
        self.seen = now
        self.looks += 1
        self.started = self.started or bool(self.width)

    def matched(self,left,right):
        """The bar was recognized by its drawing instead."""
        self.look()
        self.width,self.center = right-left,(left+right)/2
        self.sure = True

    def ends(self,band,fish,half):
        """Columns where most rows change at once, strongest first."""
        step = change(band[:,3:],band[:,:-3])
        # Slashes and lettering cover some rows. A real end crosses nearly all.
        rank = int(len(step)*.3)
        steep = np.partition(step,rank,axis=0)[rank].astype(np.float32)
        # A colorful fill changes everywhere a little. An end stands out.
        steep -= cv.erode(steep[None],np.ones((1,11)))[0]
        steep = np.concatenate(([0,0],steep,[0]))   # Centered between the columns.
        steep[max(0,fish-half):fish+half+1] = 0
        found,left = [],steep.copy()
        for _ in range(9):
            x = int(left.argmax())
            if left[x]<5:
                break
            top = np.flatnonzero(steep[x:x+4]>=left[x]*.95)
            found.append((x+int(top[-1])//2,float(left[x])))
            left[max(0,x-4):x+5] = 0
        return found

    def locate(self,strip,y,span,fish,thick,expected=.3,hint=None):
        """Return the bar as (left,right,row) within the strip, or None.

        A hint is a likely (left,right) from elsewhere and how much it counts.
        """
        scale = span/780
        fish = round(fish)
        margin = round(34*scale)
        if y-margin<0 or y+margin>=len(strip):
            return None
        self.look()
        middle = span*.012
        if (self.width and self.looks<45 and abs(fish-span/2)<middle
                and abs(self.center-span/2)>middle):
            # A reel opens with the bar held in the middle for a second.
            # Something else was read while it was sliding into view.
            self.width = None
        rows = strip[y-margin:y+margin+1]
        row,tall = self.overhang(rows,margin,scale)
        reach = round(18*scale)
        band = rows[row-reach:row+reach+1]
        # Markers have a glow or an outline, which must not pass for an end.
        # Only a bar hardly wider than the marker is looked for closer to it.
        half = max(round(13*scale),thick//2+round((14 if thick>.018*span else 9)*scale))
        close = round(8*scale)
        tiny = self.width and self.width<=2.5*half
        bar = None if tiny else self.choose(band,tall,span,fish,half,scale,expected,hint)
        if not bar and thick<=.018*span:
            bar = self.choose(band,tall,span,fish,close,scale,expected,hint)
            if bar and (bar[1]-bar[0]>3*half or not tiny and not bar[0]-half<=fish<=bar[1]+half):
                bar = None
        if not bar:
            return None
        a,b = bar
        if self.sudden(a,b,span,fish):
            # An effect may be covering one end. Trust the one that stayed.
            if abs(a+self.width/2-self.center)<=abs(b-self.width/2-self.center):
                b = min(span,a+self.width)
            else:
                a = max(0,b-self.width)
        else:
            self.width,self.sure = b-a,self.firm
        self.center = (a+b)/2
        return a,b,y+row-margin

    def sudden(self,a,b,span,fish):
        """Doubt a very different width until it lasts."""
        width = b-a
        if (self.green or not self.width or abs(width-self.width)<=self.slack*span
                or self.firm and not self.sure
                or self.looks<45 and max(abs(fish-span/2),abs((a+b)/2-span/2))<span*.012):
            self.odd = None
            return False
        again = self.odd and abs(width-self.odd[0])<.02*span
        self.odd = (width,self.odd[1]+1,self.odd[2]) if again else (width,1,self.seen)
        return self.odd[1]<3 or self.seen-self.odd[2]<self.patience

    def choose(self,band,tall,span,fish,half,scale,expected,hint):
        found = self.ends(band,fish,half)
        # The track's own ends can hide an end of the bar.
        for x in (0,span):
            if all(abs(x-a)>4 for a,_ in found):
                found.append((x,5.))
        if self.width:
            # So can the marker. The other end then tells where it must be.
            for a,strong in found[:]:
                for x in (a-self.width,a+self.width):
                    near = max(0,fish-half,min(span,fish+half,x))
                    if strong>5 and abs(x-near)<=.02*span and all(abs(near-b)>4 for b,_ in found):
                        found.append((near,5.))
        for x in hint[0] if hint else ():
            if all(abs(x-a)>4 for a,_ in found):
                found.append((min(span,max(0,x)),5.))
        x = np.array([a for a,_ in found])
        strength = np.minimum([p for _,p in found],30)/30
        width = x[None]-x[:,None]
        shown = np.ones(span,bool)
        shown[max(0,fish-half):fish+half+1] = False
        area = np.concatenate(([0],np.cumsum(np.where(shown,tall,0))))[x]
        count = np.concatenate(([0],np.cumsum(shown)))[x]
        whole,total = np.where(shown,tall,0).sum(),shown.sum()
        inside,clear = area[None]-area[:,None],count[None]-count[:,None]
        inside,outside = inside/np.maximum(1,clear),(whole-inside)/np.maximum(1,total-clear)
        score = strength[:,None]+strength[None]+1.2*(inside-outside)
        # A stretch that shows the rims of the track is not the bar.
        score -= 1.5*np.clip(-inside-.2,0,.6)
        score += self.alike(band,x,fish,half,scale)
        if hint:
            (left,right),worth = hint
            if self.width and abs(right-left-self.width)>.02*span:
                worth *= .3
            score[abs(x-left).argmin(),abs(x-right).argmin()] += worth
        middle = (x[:,None]+x[None])/2
        if self.width:
            score -= np.clip(30*(abs(width-self.width)/span-.006),0,.4 if self.green else .9)
            score -= np.minimum(1,3*abs(middle-self.center)/span)
        else:
            score -= .6*abs(width/span-expected)
            if abs(fish-span/2)<span*.012:
                score -= np.clip(30*(abs(middle-span/2)/span-.006),0,1.5)
        score[(width<(.04 if half>10*scale else .02)*span)|(width>.99*span)] = -np.inf
        a,b = np.unravel_index(score.argmax(),score.shape)
        self.score = float(score[a,b])
        self.firm = bool(min(strength[a],strength[b])>=1)
        if self.score<(self.ENOUGH if self.started else self.CLEAR-.6*self.green):
            return None
        return tuple(self.settle(band,int(x[i]),fish,half) for i in (a,b))

    @staticmethod
    def settle(band,x,fish,half):
        """Move an end to the exact column where the change is sharpest."""
        span = band.shape[1]
        if not 3<x<span-3 or abs(x-fish)<=half:
            return x
        step = change(band[:,x-3:x+3],band[:,x-4:x+2])
        sharp = np.partition(step,int(len(step)*.3),axis=0)[int(len(step)*.3)]
        return x-3+int((sharp-.1*abs(np.arange(6)-3)).argmax())

    @staticmethod
    def overhang(rows,middle,scale):
        """Center the track, and tell where something taller covers its rims."""
        rise = change(rows[2:],rows[:-2]).astype(np.float32)   # Row r+1.
        reach = round(6*scale)
        def rims(y,near,far):
            near,far = round(near*scale),round(far*scale)
            return np.minimum(rise[y-far-1:y-near].max(axis=0),rise[y+near-1:y+far].max(axis=0))
        best = None
        for y in sorted(range(middle-reach,middle+reach+1),key=lambda y:abs(y-middle)):
            total = cv.mean(cv.min(cv.max(rims(y,15,17),rims(y,19,21)),30.))[0]
            if best is None or total>best[0]+.3:
                best = total,y
        y = best[1]
        track = rims(y,13,17)
        tall = np.clip((rims(y,19,24)-track)/40,-1,1)
        # The track darkens any daylight behind it. Without a rim there, a
        # light bar covers it, though its own rims are lost in the glare.
        beyond = round(27*scale)
        light = np.minimum(rows[y-beyond].max(axis=1),rows[y+beyond].max(axis=1))
        return y,np.where((light>170)&(track<25),1,tall)

    def alike(self,band,x,fish,half,scale):
        """Both ends look alike just inside the bar, and unlike the outside."""
        span = band.shape[1]
        inset = max(3,round(8*scale))
        columns = cv.blur(band,(5,1)).astype(np.int16).transpose(1,0,2)
        def beside(inward):
            at = x+inward*inset
            hidden = (abs(at-fish)<=half)|(abs(x-fish)<=half)&((x-fish)*inward>0)
            # Read beyond the marker instead of on it.
            at = np.where(hidden,fish+inward*(half+2),at)
            return columns[at.clip(0,span-1)],(at>=0)&(at<span)
        def differ(p,q):
            return np.median(np.abs(p-q).max(axis=-1),axis=-1)
        right,seen_right = beside(1)
        left,seen_left = beside(-1)
        contrast = np.where(seen_right&seen_left,.35*np.minimum(1,differ(right,left)/25),0)
        score = contrast[:,None]+contrast[None]
        score -= np.where(seen_right[:,None]&seen_left[None],
                          np.minimum(.8,differ(right[:,None],left[None])/50),0)
        if self.green:
            def green(side,seen):
                tone = np.median(side,axis=1)
                # The track itself has a slight green tint.
                return np.where(seen,np.clip((tone[:,1]-np.maximum(tone[:,0],tone[:,2])-10)/12,-1,1),0)/2
            to_right,to_left = green(right,seen_right),green(left,seen_left)
            score += (1.8*to_right-.8*to_left)[:,None]+(1.8*to_left-.8*to_right)[None]
        return score
