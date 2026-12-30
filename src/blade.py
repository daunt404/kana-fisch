# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Track the illustrated reel using its two end pieces as fixed landmarks."""
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


@lru_cache(maxsize=1)
def patterns():
    # Small luminance patches from the supplied reel, centred at (459,186).
    with np.load(Path(__file__).with_name('blade-reel.npz')) as data:
        return dict(data)


@lru_cache(maxsize=16)
def scaled(scale):
    return {k:cv.resize(v,None,fx=scale,fy=scale) for k,v in patterns().items()}


def match(gray,template,x,y,dx,dy):
    """Find the centre of a pattern within a local displacement window."""
    h,w = template.shape
    left,top = max(0,round(x-dx-w/2)),max(0,round(y-dy-h/2))
    patch = gray[top:round(y+dy+h/2)+1,left:round(x+dx+w/2)+1]
    if patch.shape[0]<h or patch.shape[1]<w:
        return 0,0,0
    scores = cv.matchTemplate(patch,template,cv.TM_CCOEFF_NORMED)
    _,score,_,(u,v) = cv.minMaxLoc(scores)
    return score,left+u+w/2,top+v+h/2


def rough(gray,template,x,y,dx,dy):
    """About how well it matches there, from pictures of half the size. That takes a tenth of the time.

    In 126 matches of saved reels this was at most .03 below the exact one.
    """
    h,w = template.shape
    left,top = max(0,round(x-dx-w/2)),max(0,round(y-dy-h/2))
    patch = gray[top:round(y+dy+h/2)+1,left:round(x+dx+w/2)+1]
    if patch.shape[0]<h or patch.shape[1]<w:
        return 0
    patch,template = (cv.resize(part,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA) for part in (patch,template))
    return cv.minMaxLoc(cv.matchTemplate(patch,template,cv.TM_CCOEFF_NORMED))[1]


def follow(gray,template,x,y,dx,dy,last,sure,scale):
    """The same, but around the last place first. Only a match beyond doubt settles it there."""
    if last is not None:
        near = max(x-dx,min(x+dx,last))
        found = match(gray,template,near,y,min(dx,90*scale),dy)
        # Not at the edge of that area, where a better one could lie just outside.
        if found[0]>=sure and abs(found[1]-near)<70*scale:
            return found
    return match(gray,template,x,y,dx,dy)


def outline(gray,start,stop,y,scale,fish):
    # The dark translucent fill changes with the scene. The two thin,
    # brighter horizontal rims remain aligned even over the guitar strings.
    half = round(20*scale)
    radius = max(2,round(2*scale))
    if y-half-3*radius<0 or y+half+3*radius>=len(gray):
        return None
    def rim(row,direction):
        inside = gray[row-radius:row+radius+1,start:stop]
        outer = row+direction*radius
        outside = gray[outer-radius:outer+radius+1,start:stop]
        return cv.subtract(inside.max(axis=0),outside.min(axis=0)).ravel()

    support = (rim(y-half,-1)>25) & (rim(y+half-1,1)>9)
    # The blade can obscure both rims. Bridge that gap, but reject
    # isolated highlights or unrelated fragments beyond the rectangle.
    hits = np.flatnonzero(support)
    if not len(hits):
        return None
    runs = np.split(hits,np.flatnonzero(np.diff(hits)>max(2,round(5*scale)))+1)
    runs = [r for r in runs if len(r)>=max(4,round(10*scale))]
    if not runs:
        return None
    best = max(runs,key=len)
    left,right = int(best[0]),int(best[-1])+1
    for run in runs:
        if (run[0] <= right+32*scale and run[-1] >= left-32*scale
                and run[0]-32*scale <= fish-start <= run[-1]+32*scale):
            left,right = min(left,int(run[0])),max(right,int(run[-1])+1)
    if not 45*scale <= right-left < (stop-start)*.93 or support[left:right].mean()<.60:
        return None
    # Snap to the bright vertical strokes. A dark piece of scenery can
    # reduce the contrast along part of a horizontal rim.
    def endpoint(estimate,direction):
        distance = round(32*scale)
        lo,hi = max(start,estimate-distance),min(stop,estimate+distance)
        band = gray[y-half+radius:y+half-radius,lo:hi]
        columns = np.arange(lo,hi)
        strength = band.mean(axis=0)-band.std(axis=0)
        valid = (strength>61) & (abs(columns-fish)>7*scale)
        if valid.any():
            score = strength-.35*abs(columns-estimate)
            edge = int(columns[valid][score[valid].argmax()])
            return edge+direction
        if abs(estimate-fish)<=12*scale:
            return round(fish)
        return estimate
    left,right = endpoint(start+left,0),endpoint(start+right,1)
    if 40*scale<=right-left<(stop-start)*.93:
        return left,right
    return None


def side_strokes(gray, start, stop, y, scale, fish, previous):
    """Measure both vertical borders when an effect breaks the horizontal rims."""
    half = round(16*scale)
    if y<half or y+half>len(gray):
        return None
    band = gray[y-half:y+half,start:stop].astype(np.int16)
    dx = max(2,round(4*scale))
    core = band[:,dx:-dx]
    contrast = core-np.maximum(band[:,:-2*dx],band[:,2*dx:])
    strength = (contrast>=9).mean(axis=0)
    xs = np.arange(dx,band.shape[1]-dx)
    good = (strength>=.53) & (abs(start+xs-fish)>10*scale)
    peaks = xs[good & (strength>=cv.dilate(strength.astype(np.float32)[None,:],
                                           np.ones((1,2*dx+1),np.uint8))[0]-1e-6)]
    if not len(peaks):
        return None
    groups = np.split(peaks,np.flatnonzero(np.diff(peaks)>dx)+1)
    peaks = [int(run[len(run)//2]) for run in groups]
    old_left,old_right = previous
    width = old_right-old_left
    best = None
    for left in peaks:
        for right in peaks:
            width_error = abs(right+1-left-width)
            motion = abs((left+right+1-old_left-old_right)/2)
            if width_error>max(6*scale,width*.04) or motion>105*scale:
                continue
            score = strength[left-dx]+strength[right-dx] - (motion+3*width_error)/(260*scale)
            if best is None or score>best[0]:
                best = score,left,right+1
    return (start+best[1],start+best[2]) if best else None


# What one end piece alone must reach. Other scenes and reels stay below .57.
ALONE = .76
# How far below the exact match a rough one may be.
SLACK = .12


def guitar(frame,scale=1.):
    """How well the reel's end pieces show, or 0. Darkness can hide one of them."""
    height,width = frame.shape[:2]
    if width<840*scale or height<200*scale:
        return 0
    (right,rx,ry),(left,lx,ly) = BladeReel().landmarks(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),scaled(scale),scale)
    best = max(right,left)
    pair = min(right,left)>=.56 and abs(ry-ly)<6*scale and abs(rx-lx-776*scale)<10*scale
    return best if best>ALONE or pair else 0


class BladeReel:
    def __init__(self):
        self.scale = None
        self.position = None
        self.center = None
        self.bar = None
        self.fish = None
        self.bar_width = None
        self.width_sample = None
        self.width_from_grip = False
        self.inferred_width = False

    def landmarks(self,gray,patterns,scale):
        h,w = gray.shape
        if self.center is not None:
            x,y = self.center
            score,rx,ry = match(gray,patterns['right'],x+372*scale,y,4*scale,4*scale)
            left,lx,ly = match(gray,patterns['left'],x-404*scale,y,4*scale,4*scale)
            if (score>=.65 and left>=.60 and abs(ry-ly)<6*scale
                    and abs(rx-lx-776*scale)<10*scale):
                return (score,rx,ry),(left,lx,ly)
        places = [(gray,patterns[side],w/2+x*scale,h*.58,54*scale,47*scale) for side,x in (('right',372),('left',-404))]
        right,left = (rough(*place)+SLACK for place in places)
        # Neither both together nor one alone can be enough then.
        if max(right,left)<ALONE and (right<.56 or left<.48):
            return (0,0,0),(0,0,0)
        return tuple(match(*place) for place in places)

    def locate(self,frame):
        self.position = None
        self.inferred_width = False
        height,width = frame.shape[:2]
        gray = cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        scales = [self.scale] if self.scale else dict.fromkeys(
            [round(width/1920,3),round(height/285,3),1.])
        for s in scales:
            if not .45<=s<=2.5 or 840*s>width:
                continue
            p = scaled(s)
            # The end pieces are 776 reference pixels apart. Follow their
            # common translation, independently of the fish and fill.
            (score,rx,ry),(left,lx,ly) = self.landmarks(gray,p,s)
            def enough(x, y, offset):
                # The bar covers the right piece at the end of the track. The
                # other one then counts in the place where it just was.
                if self.center is None:
                    return ALONE
                near = max(abs(x-offset*s-self.center[0]),abs(y-self.center[1]))<=5*s
                return .60 if near else .76
            if (score>=.56 and left>=.48 and abs(ry-ly)<6*s
                    and abs(rx-lx-776*s)<18*s):
                scale = self.scale or (rx-lx)/776
                # Keep one width for the reel. Agreement between the two
                # landmarks measures translation even when one is noisy.
                center = round((lx+404*scale+rx-372*scale)/2)
                y = round((ry+ly)/2)
            elif left>enough(lx,ly,-404) and left>score:
                # A blade at either wall can cover one of the decorations.
                scale = s
                center,y = round(lx+404*s),round(ly)
            elif score>enough(rx,ry,372):
                scale = s
                center,y = round(rx-372*s),round(ry)
            else:
                continue
            scale = round(scale,3)
            half = round(390*scale)
            start,stop = center-half,center+half
            if start<0 or stop>width:
                return None
            self.position = y,start
            last = None if self.fish is None else start+self.fish
            score,fish,_ = follow(gray,p['blade'],center,y-10*scale,half,24*scale,last,.75,scale)
            jewel_score,jewel,_ = follow(gray,p['jewel'],center,y-131.5*scale,
                                         half,round(7*scale),last,.88,scale)
            if jewel_score>=.80 and (score<.60 or abs(fish-jewel)>9*scale):
                score,fish = jewel_score,jewel
            if score<.51 and self.fish is not None:
                # The shark can cover the hilt while the pointed lower tip
                # stays on screen. Search close to the last marker position.
                blade = p['blade']
                drop = len(blade)//2
                partial,point,_ = match(gray,blade[drop:],start+self.fish,
                                        y-10*scale+drop/2,76*scale,10*scale)
                if partial>=.72:
                    score,fish = partial,point
            if score < .51 or not start<=fish<stop:
                return None
            bar = outline(gray,start,stop,y,scale,fish)
            dark = np.minimum(gray[max(0,y-round(27*scale)):y+round(27*scale),start:stop],65)
            last = None if self.bar is None else sum(self.bar)/2
            grip_score,grip,_ = follow(dark,np.minimum(p['grip'],65),half,
                                       round(27*scale)-2.5*scale,half,6*scale,last,.9,scale)
            grip += start
            if grip_score>=.81:
                # The centre grip remains measurable through the shark's
                # teeth. Ignore any rim fragments that end at the grip.
                if bar and abs(sum(bar)/2-grip)<=12*scale:
                    self.bar_width = bar[1]-bar[0]
                    self.width_from_grip = True
                elif self.bar_width is not None:
                    left = max(start,min(stop-self.bar_width,round(grip-self.bar_width/2)))
                    bar = left,left+self.bar_width
                    self.inferred_width = True
            if self.bar is not None and not self.inferred_width and (not bar or
                    abs((bar[1]-bar[0])-(self.bar[1]-self.bar[0]))>32*scale):
                bar = side_strokes(gray,start,stop,y,scale,fish,self.bar) or bar
            if not self.width_from_grip and bar and not self.inferred_width:
                width_sample = bar[1]-bar[0]
                # At hook-in the fish can hide the grip. Two agreeing
                # measurements of the outer edges can supply the width.
                if (self.width_sample is not None and abs(width_sample-self.width_sample)<=4*scale
                        and (self.bar_width is None or width_sample>self.bar_width+8*scale)):
                    self.bar_width = width_sample
                self.width_sample = width_sample
            elif not bar:
                self.width_sample = None
            if bar:
                if self.scale is None:
                    self.scale = scale
                self.center = center,y
                self.bar = bar[0]-start,bar[1]-start
                self.fish = fish-start
                return (*bar,fish,y,stop-start,start)
        return None
