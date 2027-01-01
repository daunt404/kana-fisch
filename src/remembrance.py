# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read Remembrance's reel in its Living and Departed mode, and aim so that the dark fish stays out of the bar.

With both fish in the bar the progress stops in Living and falls in Departed. All of the reel is plain: one gray for
the track of each mode, a white and a black line, and a bar that changes its color but always has a rim.
"""
import numpy as np


SPAN = 780
RISE = 31        # How far its track is above that of other reels.
MODES = (116,58),(38,157)   # Living and Departed: the gray of the track and of the bar's rim.
ROWS = np.arange(-12,13,2)  # Of the track, to read.
LINE = 8         # Columns of a line.
ROOM = 10        # How far inside or outside the bar a fish has to be at least.


def aim(white, dark, half, side):
    """Where the middle of the bar belongs, and on which side of the dark fish, or 0 if it's too far to matter.

    The white fish stays in the bar at any rate. `side` is the last answer, so that it doesn't jump while they cross.
    """
    if abs(white-dark)>=half+ROOM:
        return white,0
    if not side or (white-dark)*side<=-ROOM:
        side = 1 if white>=dark else -1
    return side*min(side*dark+half+ROOM,side*white+half-ROOM),side


def line(good):
    """The middle of a line, given which pixels have its color, or None. A slash may cross it."""
    share = good.mean(axis=0)
    total = np.r_[0,np.cumsum(share)]
    score = (total[LINE:]-total[:-LINE])/LINE
    score[2:-2] -= (share[:-LINE-3]+share[1:-LINE-2]+share[LINE+2:-1]+share[LINE+3:])/4
    score[:2] = score[-2:] = 0
    if score.max()>=.45:
        return float(np.flatnonzero(score>score.max()-.02).mean())+(LINE-1)/2


class RemembranceReel:
    """Follow both fish and the bar."""
    HIDDEN = .5      # Seconds to believe the last place of something covered.

    def __init__(self):
        self.found = False
        self.place = None      # Start and middle row of the track.
        self.mode = None
        self.width = None      # Of the bar. It stays the same for the whole reel.
        self.white = self.dark = self.bar = None
        self.seen = {}         # When each of them was seen last.
        self.side = 0
        self.guessed = False   # Something in the last reading was covered.

    def locate(self, frame, now):
        """(left, right, aim, row, span, start) in the frame, or None."""
        start,usual = frame.shape[1]//2-SPAN//2,round(len(frame)*.585)-RISE
        if start<0 or usual<25 or usual+40>len(frame):
            return None
        row = self.track(frame,start,usual)
        if row is None:
            if not self.found:
                return None
            row = self.place[1]
        # Without the outermost columns, which the track's own rim fills.
        lane = frame[row+ROWS,start+1:start+SPAN-1].astype(np.int16)
        dark = line(lane.max(axis=2)<=20)
        white = self.light(lane.min(axis=2)>=236,dark,now)
        bar = self.ends(lane,[x for x in (white,dark) if x is not None])
        if not self.found and None in (white,dark,bar):
            return None
        self.found,self.place = True,(start,row)
        for name,seen in (('white',white and white+1),('dark',dark and dark+1),('bar',bar)):
            if seen is not None:
                setattr(self,name,seen)
                self.seen[name] = now
        last = min(self.seen['white'],self.seen['bar'])
        if now-last>self.HIDDEN:
            return None
        self.guessed = last<now
        left,right = self.bar
        if now-self.seen['dark']<=self.HIDDEN:
            place,self.side = aim(self.white,self.dark,(right-left)/2,self.side)
        else:
            place = self.white
        return start+left,start+right,start+min(SPAN,max(0,place)),row,SPAN,start

    def track(self, frame, start, usual):
        """The middle row of the track, which is 30 high, or None."""
        top = usual-20
        area = frame[top:usual+47,start+100:start+680:10].astype(np.int16)
        for mode in [self.mode] if self.mode else MODES:
            rows = np.flatnonzero((abs(area-mode[0]).max(axis=2)<=9).mean(axis=1)>=.35)
            if 28<=len(rows)<=32 and rows[-1]-rows[0]<=31:
                self.mode = mode
                return top+round((rows[0]+rows[-1])/2)

    def light(self, good, dark, now):
        """The white line, which the dark one may hide partly or entirely."""
        found = line(good)
        if dark is None or found is not None and abs(found-dark)>LINE+5:
            return found
        if found is None and now-self.seen.get('white',-9)<self.HIDDEN and abs(self.white-1-dark)>25:
            return None   # Something else covers it: it was too far away a moment ago.
        # Only its far side is sure to be seen.
        shown = np.flatnonzero(good.mean(axis=0)>.6)-dark
        for way in (1,-1):
            edge = (shown*way)[(shown*way>5)&(shown*way<LINE*2+2)]
            if len(edge):
                return dark+way*(float(edge.max())-(LINE-1)/2)
        return dark if found is None else found

    def ends(self, lane, lines):
        """Both ends of the bar on the track, or None: all that is neither track nor a line belongs to it."""
        gray,rim = self.mode
        color = lane.mean(axis=0)
        columns = np.arange(len(color))
        # The track gets a little darker, or lighter, towards its ends.
        near = np.minimum(columns,columns[::-1])
        track = (abs(color-gray).max(axis=1)<7+19*(1-near/130).clip(0))&(np.ptp(color,axis=1)<9)
        sign = np.where(track,-1,1)
        sign[:3] = sign[-3:] = 0
        for x in lines:
            sign[max(0,round(x)-7):round(x)+8] = 0
        total = np.r_[0,np.cumsum(sign)]
        # The stretch with the most of the bar and the least of the track.
        right = int((total-np.minimum.accumulate(total)).argmax())
        left = right-int(total[right::-1].argmin())
        # Measured where nothing hides either end. A moving rim is a little blurred.
        if (60<=right-left<=600 and sign[left-1]<0<sign[left] and sign[right]<0<sign[right-1]
                and all(abs(color[x:x+3].mean(axis=1)-rim).min()<25 for x in (left,right-3))):
            self.width = right-left
        if self.width:
            # A line may hide an end, but not both.
            inside = total[self.width:]-total[:-self.width]
            if inside.max()>.5*self.width:
                left = float(np.flatnonzero(inside==inside.max()).mean())
                return round(left)+1,round(left)+1+self.width
