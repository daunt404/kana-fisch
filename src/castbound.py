# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read Castbound's reel in its default and Christmas look.

Its bar shrinks while the catch is perfect, grows back, and fades while the fish is outside. So the bar's ends are
found by how they are drawn, never by an expected width, and a hidden end by the piece that marks the bar's middle.
The sword that marks the fish is solid in any light.
"""
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


SPAN = 780
TOP = 118        # How far the top of the sword's drawing is above the middle of the track.
DROP = 20        # Each slash pushes the sword down by up to this much, but not the track.
MIDDLE = 42      # The column of the drawing that is at the fish.
ROWS = np.arange(-12,13,3)   # Of the track, to compare the bar's ends at.
OUT = 10         # Columns outside the bar in the drawings of its ends: an outline and a gap.
ALIKE = 45       # Real swords differ less than 40 from their drawing, and anything else more than 60.
SURE = .7        # How well the drawing of an end must fit,
MIDST = .6       # and that of the middle.
NARROW = 60      # The narrowest bar is 80 wide.


@lru_cache(maxsize=1)
def drawings():
    """For each skin the sword, its mask, and the left end, right end and middle of the bar, lit and faded."""
    with np.load(Path(__file__).with_name('castbound-reel.npz')) as data:
        return {skin:(data[f'{skin} sword'],data[f'{skin} mask'].astype(np.float32),
                      [[data[f'{skin} {state} {part}'] for part in ('left','right','middle')] for state in ('lit','faded')])
                for skin in ('default','Christmas')}


@lru_cache(maxsize=2)
def outlook(skin):
    """The sword small and in gray for a first look, and a thousand of its pixels to be sure."""
    sword,mask,_ = drawings()[skin]
    size = dict(dsize=None,fx=.5,fy=.25)
    rows,columns = (a[::4] for a in np.nonzero(mask))
    return (cv.resize(cv.cvtColor(sword,cv.COLOR_BGR2GRAY),interpolation=cv.INTER_AREA,**size),
            np.float32(cv.resize(mask,interpolation=cv.INTER_AREA,**size)>.9),
            (rows,columns,sword[rows,columns].astype(np.int16)))


class CastboundReel:
    """Follow the sword and both ends of the bar."""
    HIDDEN = .5      # Seconds to believe the last place of something covered.

    def __init__(self):
        self.found = False
        self.place = None      # Start and middle row of the track.
        self.looks = 0
        self.rested = False    # Whether it has reached its place.
        self.skin = None
        self.fish = self.bar = None
        self.fish_seen = self.bar_seen = float('-inf')
        self.guessed = False   # Something in the last reading was covered.

    def locate(self, frame, now):
        """(left, right, fish, row, span, start) in the frame, or None."""
        start,usual = frame.shape[1]//2-SPAN//2,round(len(frame)*.585)
        if start<MIDDLE or usual<TOP+4 or usual+DROP+40>len(frame):
            return None
        self.looks += 1
        if not self.found and self.looks%4!=1 and not self.opens(frame,start,usual):
            return None   # Looking everywhere takes longer, so less often.
        sword = self.sword(frame,start,usual)
        if sword:
            self.skin,fish,row = sword
            # It slides in from below and then rests. Later only slashes push the sword down, not the track.
            self.rested |= row<=usual+2
            rows = {usual} if self.rested else {row,usual}
            bar,row = max((self.ends(frame,start,r,fish) for r in rows),key=lambda found:found[0])[1:]
            if not self.found and not bar:
                return None
            self.found,self.place = True,(start,row)
            self.fish,self.fish_seen = fish,now
            if bar:
                self.bar,self.bar_seen = bar,now
        if not self.found or now-min(self.fish_seen,self.bar_seen)>self.HIDDEN:
            return None
        self.guessed = min(self.fish_seen,self.bar_seen)<now
        return start+self.bar[0],start+self.bar[1],start+self.fish,self.place[1],SPAN,start

    def opens(self, frame, start, usual):
        """Whether the sword could be where every reel starts: in the middle, sliding in from below."""
        places = np.array([(start+SPAN//2+2-MIDDLE+dx,usual-TOP+dy) for dy in range(-2,DROP+1,2) for dx in (-1,1)])
        return any(self.differs(frame,skin,places,8).min()<ALIKE+15 for skin in drawings())

    def sword(self, frame, start, usual):
        """(skin, place on the track, row of the track if no slash pushes it) or None."""
        # It hardly ever moves further than this from one look to the next.
        near = [(max(0,round(self.fish)-90),min(SPAN,round(self.fish)+90))] if self.found else []
        for first,last in near+[(0,SPAN)]:
            best = None
            for skin in [self.skin] if self.skin else drawings():
                place = self.glimpse(frame,skin,start+first-MIDDLE,start+last+MIDDLE,usual)
                if not place:
                    continue
                places = np.array([(place[0]+dx,place[1]+dy) for dy in range(-4,5) for dx in range(-2,3)])
                places = places[np.argsort(self.differs(frame,skin,places,8))[:3]]
                off = self.differs(frame,skin,places)
                found = float(off.min()),*places[off.argmin()].tolist()
                if found[0]<ALIKE and (best is None or found<best[0]):
                    best = found,skin
            if best:
                (_,x,y),skin = best
                return skin,x+MIDDLE-start,y+TOP

    @staticmethod
    def glimpse(frame, skin, left, right, usual):
        """About where the sword could be: its left column and its top."""
        drawn,mask,_ = outlook(skin)
        top = usual-TOP-4
        area = frame[top:top+DROP+12+4*len(drawn),left:right]
        gray = cv.cvtColor(cv.resize(area,None,fx=.5,fy=.25,interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        off,_,(x,y),_ = cv.minMaxLoc(cv.matchTemplate(gray,drawn,cv.TM_SQDIFF,mask=mask))
        if off<(ALIKE+10)**2*mask.sum():
            return left+2*x,top+4*y

    @staticmethod
    def differs(frame, skin, places, step=1):
        """How much the picture differs from the sword in these places."""
        rows,columns,colors = (a[::step] for a in outlook(skin)[2])
        x,y = places.T
        rows = np.clip(rows+y[:,None],0,len(frame)-1)
        columns = np.clip(columns+x[:,None],0,frame.shape[1]-1)
        off = frame[rows,columns].astype(np.float32)-colors
        return np.sqrt((off*off).mean(axis=(1,2)))

    def ends(self, frame, start, row, fish):
        """How well the ends fit in this row, the bar on the track or None, and the row."""
        lane = frame[row+ROWS,start-OUT-4:start+SPAN+OUT+4]
        width = self.bar and self.bar[1]-self.bar[0]
        best = 0,None,row
        for drawn in drawings()[self.skin][2]:
            lefts,rights,middles = (cv.matchTemplate(lane,part,cv.TM_CCOEFF_NORMED)[0] for part in drawn)
            # As columns of the track. Its own ends look a little like those of a bar.
            lefts = [(score,x-4) for score,x in self.peaks(lefts) if x-4<=SPAN-NARROW]
            rights = [(score,x-4-2*OUT+drawn[1].shape[1]) for score,x in self.peaks(rights)]
            rights = [(score,x) for score,x in rights if x>=NARROW]
            score,middle = max(self.peaks(middles,MIDST),default=(0,0))
            middle += drawn[2].shape[1]//2-OUT-4
            # The middle only hides behind the sword. Ends around any other place are likely something else.
            pairs = [((a+b)*(1 if score or abs((x+y)/2-fish)<32 else .4),(x,y),row) for a,x in lefts for b,y in rights
                     if NARROW<=y-x<SPAN-10 and (not score or abs((x+y)/2-middle)<=4)]
            if score:
                # The sword or a slash covers an end.
                for a,x in lefts+rights:
                    other = 2*middle-x
                    if abs(other-x)>=NARROW and -4<=other<=SPAN+4:
                        pairs.append((.5*(a+score)*(1 if abs(other-fish)<30 else .8),(min(x,other),max(x,other)),row))
                if width:
                    pairs.append((.3*score,(middle-width/2,middle+width/2),row))
            elif not pairs and width:
                # The width only changes a little from look to look.
                pairs = ([(.5*a,(x,self.behind(x+width,fish)),row) for a,x in lefts]+
                         [(.5*b,(self.behind(y-width,fish),y),row) for b,y in rights])
            best = max([best,*pairs],key=lambda found:found[0])
        return best

    @staticmethod
    def behind(end, fish):
        """Where a hidden end is. Close to the sword, it must be behind it to be hidden."""
        if abs(end-fish)<70:
            end = min(fish+20,max(fish-20,end))
        return min(SPAN,max(0,end))

    @staticmethod
    def peaks(scores, sure=SURE):
        """(score, column) where a drawing fits best."""
        found,scores = [],scores.copy()
        for _ in range(3):
            x = int(scores.argmax())
            if scores[x]<sure:
                break
            found.append((float(scores[x]),x))
            scores[max(0,x-12):x+13] = 0
        return found
