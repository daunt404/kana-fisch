# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Follow a reel through anything drawn over it, using its own recent appearance.

Nothing here knows what an effect or a rod looks like. The last clear frame
supplies the colors of the marker, the fill and the track. Pixels matching
none of them belong to an effect and are left out of the measurement.
"""
from dataclasses import replace

import cv2 as cv
import numpy as np


TOLERANCE = 24
# Seconds to keep aiming at the last known spot while the marker is covered.
# Letting go instead would always send the bar to the left.
HIDDEN = 1.5


def nearest(rows, samples):
    """Color distance from each pixel to the closest sample on the same row."""
    best = None
    for i in range(samples.shape[1]):
        blue,green,red = np.moveaxis(np.abs(rows-samples[:,i:i+1]),2,0)
        distance = np.maximum(np.maximum(blue,green),red)
        best = distance if best is None else np.minimum(best,distance)
    return best


class Appearance:
    """Colors of a reel in one clear frame, sampled row by row."""
    def __init__(self, strip, left, right, fish):
        span = strip.shape[1]
        self.span = span
        self.half = len(strip)//2
        inner = max(3,round(span*.018))
        self.rows = slice(self.half-inner,self.half+inner,2)
        columns = np.arange(span)
        gap = span*.02
        clear = abs(columns-fish)>gap
        bar = columns[(columns>left+2)&(columns<right-2)&clear]
        track = columns[((columns<left-gap)|(columns>right+gap))&clear&(columns>4)&(columns<span-5)]
        self.valid = len(bar)>=6 and len(track)>=6
        if not self.valid:
            return
        lane = strip[self.rows].astype(np.int16)
        self.fill = lane[:,bar[np.linspace(0,len(bar)-1,5).astype(int)]]
        self.track = lane[:,track[np.linspace(0,len(track)-1,5).astype(int)]]
        x = min(span-2,max(1,round(fish)))
        # Neighbouring columns allow for antialiasing, but a column that has
        # already left the marker would make the fill look like a marker.
        marker = strip[:,x-1:x+2].astype(np.int16)
        core = marker[:,1:2]
        differs = np.abs(marker-core).max(axis=2,keepdims=True)>30
        self.marker = np.where(differs,core,marker)

    def surfaces(self, strip):
        """Per column, how much shows the fill (+) or track (-), and how much neither."""
        lane = strip[self.rows].astype(np.int16)
        fill,track = nearest(lane,self.fill),nearest(lane,self.track)
        is_fill = (fill<=TOLERANCE)&(fill<track)
        is_track = (track<=TOLERANCE)&(track<fill)
        return is_fill.mean(axis=0)-is_track.mean(axis=0),1-(is_fill|is_track).mean(axis=0)

    def bar(self, balance, width, center, reach):
        """Place a bar of known width where it explains the visible surfaces best."""
        total = np.concatenate(([0.],np.cumsum(balance)))
        lefts = np.arange(max(0,round(center-width/2-reach)),
                          min(self.span-width,round(center-width/2+reach))+1)
        if not len(lefts):
            return None
        inside = total[lefts+width]-total[lefts]
        best = np.flatnonzero(inside>=inside.max()-.5)
        left = int(lefts[best[len(best)//2]])
        outside = np.concatenate((balance[:left],balance[left+width:]))
        if balance[left:left+width].mean()<.30 or -outside.mean()<.40:
            return None
        return left,left+width

    def find_marker(self, strip, expected, reach):
        """Find the marker by the parts of its column that remain visible."""
        offset = max(4,round(self.span*.02))
        lo = max(0,round(expected-reach)-offset)
        hi = min(self.span,round(expected+reach)+offset+1)
        window = strip[:,lo:hi].astype(np.int16)
        if window.shape[1]<=2*offset:
            return None
        match = nearest(window,self.marker)<=18
        def standout(rows):
            # A track of the marker's own color matches everywhere. Only the
            # part that stands out from both sides is evidence.
            shown = rows.mean(axis=0)
            padded = np.pad(shown,offset,mode='edge')
            return shown-np.maximum(padded[:-2*offset],padded[2*offset:])
        # A gap between two teeth may show just the middle of the marker.
        middle = standout(match[self.half-self.half//4:self.half+self.half//4])
        strength = np.maximum(standout(match),np.where(middle>.75,.4*middle,0))
        columns = np.arange(lo,hi)
        score = strength-.25*abs(columns-expected)/max(1,reach)
        score[abs(columns-expected)>reach] = -1
        peak = int(score.argmax())
        if strength[peak]<.30:
            return None
        low = high = peak
        while low and strength[low-1]>=strength[peak]*.75:
            low -= 1
        while high+1<len(strength) and strength[high+1]>=strength[peak]*.75:
            high += 1
        return lo+(low+high)/2 if high-low<=self.span*.03 else float(columns[peak])

    def marker_shown(self, strip, x):
        """How much of the marker is in plain view at this measured column."""
        lo = max(0,round(x)-2)
        window = strip[:,lo:round(x)+3].astype(np.int16)
        return (nearest(window,self.marker)<=18).mean(axis=0).max() if window.size else 0.


class Occlusion:
    """Prefer a live reading. Fall back to the visible parts, then briefly to prediction."""
    def __init__(self):
        self.last = None
        self.look = None
        self.width = None
        self.trend = 0.
        self.obscured = False
        self.assumed = False
        self.stable = False
        self.when = self.seen = 0.
        self.fish_speed = self.bar_speed = 0.

    def forget(self):
        self.last = self.look = self.width = None
        self.trend = 0.
        self.stable = False

    def touching(self, reading):
        """Which single end of the bar the marker obscures: -1, 1 or 0."""
        near = reading.lane*.04
        return int(abs(reading.right-reading.fish)<near)-int(abs(reading.left-reading.fish)<near)

    def settle(self, reading):
        """Keep the known width while the marker makes one end hard to see."""
        side = self.touching(reading)
        if not side or not self.width:
            return reading
        width = round(self.width+self.trend)
        if not reading.lane*.004<abs(reading.width-width)<reading.lane*.09:
            return reading
        if side<0:
            return replace(reading,left=reading.right-width)
        return replace(reading,right=reading.left+width)

    def learn_width(self, reading):
        if self.width and (self.assumed or self.touching(reading)):
            # Carry a steady change on briefly. It fades rather than running away.
            self.width = min(.98*reading.lane,max(.012*reading.lane,self.width+self.trend))
            self.trend *= .97
            return
        if self.width:
            change = reading.width-self.width
            steady = abs(change)<=reading.lane*.016
            self.trend = self.trend+.3*(change-self.trend) if steady else 0.
        self.width = reading.width

    def observe(self, frame, reading, position, now):
        self.obscured = False
        if reading and reading.lane_start is None:
            self.forget()
            return reading
        if reading:
            measured = reading
            reading = self.settle(measured)
            # A width we supplied ourselves is not evidence about the width.
            self.assumed = reading is not measured
        if self.look and position is not None and now-self.seen<=HIDDEN:
            reading,clear = self.check(frame,reading,*position,now)
            if not clear:
                return reading
        if not reading:
            self.forget()
            return None
        self.accept(frame,reading,now)
        return reading

    def accept(self, frame, reading, now):
        """Learn from a clear frame."""
        start,span = reading.lane_start,int(reading.lane)
        half = round(span*.036)
        if reading.y<half or reading.y+half>len(frame) or half<5:
            self.forget()
            return
        self.learn_width(reading)
        old,steady = self.last,self.stable
        self.move(reading,now)
        # One odd first frame must never become the reference.
        if old and not steady and not self.stable:
            self.look = None
        if self.stable:
            strip = frame[reading.y-half:reading.y+half,start:start+span]
            look = Appearance(strip,reading.left-start,reading.right-start,reading.fish-start)
            # Small samples of an effect must not creep into the marker's
            # colors. Renew them only from a complete match, or a new start.
            known = self.look
            if known and look.valid and look.half==known.half and look.span==known.span:
                shown = known.marker_shown(strip,reading.fish-start)
                if .6<shown<.93:
                    look.marker = known.marker
            self.look = look if look.valid else None
        self.seen = now

    def move(self, reading, now):
        old = self.last
        self.stable = False
        if old and old.lane==reading.lane and 0<now-self.when<.10:
            dt,span = max(.008,now-self.when),reading.lane
            df = (reading.fish-reading.lane_start)-(old.fish-old.lane_start)
            db = reading.local_center-old.local_center
            if (max(abs(df),abs(db))<span*.085
                    and abs(reading.width-old.width)<max(8,.15*old.width)):
                self.stable = True
                mix = min(1.,dt/.03)
                self.fish_speed += mix*(float(np.clip(df/dt,-span,span))-self.fish_speed)
                self.bar_speed += mix*(float(np.clip(db/dt,-2*span,2*span))-self.bar_speed)
        self.last,self.when = reading,now

    def partly(self, reading, now):
        """Follow a correct reading without learning its colors."""
        self.move(reading,now)
        self.seen = now
        self.obscured = True

    def check(self, frame, reading, y, start, now):
        """Return the best reading, and whether it is an unobstructed one."""
        old,look = self.last,self.look
        span,half = look.span,look.half
        if (y<half or y+half>len(frame) or start<0 or start+span>frame.shape[1]
                or reading and int(reading.lane)!=span):
            return reading,True
        strip = frame[y-half:y+half,start:start+span]
        age = now-self.when
        ahead = min(age,.12)
        fish = min(span-1,max(0,old.fish-old.lane_start+self.fish_speed*ahead))
        center = old.local_center+self.bar_speed*ahead
        hidden = now-self.seen
        reach = span*min(.35,.05+1.5*age)
        fish_reach = span*min(.25,.04+.7*hidden)
        width = round(self.width)
        balance,unknown = look.surfaces(strip)
        def explained(left,right):
            return 2*balance[left:right].sum()-balance.sum()
        if reading:
            left,right = reading.left-start,reading.right-start
            x = reading.fish-start
            follows = abs(x-fish)<fish_reach and abs(reading.local_center-center)<reach
            same_width = abs(reading.width-self.width)<max(7,span*.024)
            shown = look.marker_shown(strip,x)
            if same_width and shown>.6:
                anywhere = None if follows else look.bar(balance,width,span/2,span)
                if follows or not anywhere or explained(left,right)>=explained(*anywhere)-span*.02:
                    inside = np.arange(max(0,left+3),min(span,right-3))
                    inside = inside[abs(inside-x)>span*.02]
                    if shown>.8 and (not len(inside) or not .12<=unknown[inside].mean()<=.9):
                        return reading,True
                    # Correct, but keep the effect out of the reference.
                    if abs(reading.width-self.width)<=span*.01:
                        self.learn_width(reading)
                    self.partly(reading,now)
                    return reading,False
        bar = look.bar(balance,width,center,reach)
        marker = look.find_marker(strip,fish,fish_reach)
        if reading and marker is not None and abs(marker-x)<span*.02:
            # The bar really may have changed size or color. Believe a reading
            # that explains the visible surfaces better than the old width.
            if not bar or explained(left,right)>=explained(*bar)+span*.01:
                if same_width:
                    self.partly(reading,now)
                return reading,not same_width
        effect = bar and (unknown[bar[0]+3:bar[1]-3].mean()>.03
                          or unknown[max(0,round(fish)-8):round(fish)+9].mean()>.25)
        if (reading and bar and marker is not None and abs(marker-x)<span*.01
                and max(abs(left-bar[0]),abs(right-bar[1]))<span*.01):
            self.partly(reading,now)
            return reading,False
        if bar and (marker is not None or hidden<=HIDDEN and effect):
            result = replace(old,left=start+bar[0],right=start+bar[1],
                             fish=start+(fish if marker is None else marker),
                             y=y,lane_start=start,estimated=True)
            if marker is not None:
                self.partly(result,now)
            else:
                # Keep following the bar. The marker's clock keeps running.
                self.last,self.when = result,now
                if hidden>.12:
                    self.fish_speed = 0.
                self.obscured = True
            return result,False
        if marker is not None and hidden<=.24:
            left = round(min(span-width,max(0,center-width/2)))
            self.obscured = True
            return replace(old,left=start+left,right=start+left+width,
                           fish=start+marker,y=y,lane_start=start,estimated=True),False
        # The marker's own look may have changed. Only accept a new one after
        # the old one has been gone too long to be passing behind an effect.
        repainted = reading and unknown[max(0,left+3):right-3].mean()>.9
        if reading and (repainted or not bar and (hidden>.24 or follows and same_width)):
            return reading,True
        self.obscured = True
        return None,False
