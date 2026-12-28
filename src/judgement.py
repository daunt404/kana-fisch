# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Time Black Fairy's Soul Judgement input from the on-screen marker."""
from collections import deque

import cv2 as cv
import numpy as np


# The moving line from top to bottom: green tip, black, grey tip (BGR).
LINE = np.stack([np.interp(np.arange(53),(0,6,9,13,16,34,40,46,50,54),shade) for shade in
                 ((96,83,52,45,3,2,20,67,120,141),(149,128,82,65,4,1,22,71,125,139),
                  (125,109,69,56,3,2,20,69,122,139))],axis=1).round().astype(np.uint8)[:,None].repeat(4,axis=1)
MISMATCH = 27


def knife_marker(frame, center, reel_y, lane):
    """Return the moving line's offset when the knife and keycap are visible."""
    scale = lane/390
    if not .75<scale<4:
        return None
    # Work at a common scale. The knife sits above the main reel and can
    # move slightly relative to it during the rod's animations.
    width,height = 270,140
    origin_x = center-width/2*scale
    origin_y = reel_y-213*scale
    if (origin_x<0 or origin_y<0 or origin_x+width*scale>frame.shape[1]
            or origin_y+height*scale>frame.shape[0]):
        return None
    left,top = round(origin_x),round(origin_y)
    right,bottom = round(origin_x+width*scale),round(origin_y+height*scale)
    view = cv.resize(frame[top:bottom,left:right],(width,height),interpolation=cv.INTER_AREA)
    # The keycap is a white patch on a dark diamond, as wide as the name of the player's
    # key. Bright scenery beside the diamond reaches the edge of this part.
    key = np.uint8(view[99:133,105:165].min(axis=2)>170)
    _,_,patches,_ = cv.connectedComponentsWithStats(key,connectivity=4)
    caps = [(area,x,y,wide,high) for x,y,wide,high,area in patches[1:]
            if x and y and x+wide<key.shape[1] and y+high<key.shape[0]
            and 8<=wide<=46 and 6<=high<=15 and area>=.45*wide*high]
    if not caps:
        return None
    _,x,y,wide,high = max(caps)
    key_y,target = round(y+(high-1)/2)+99,x+(wide-1)/2+105

    # Nothing shines through the line, so its colors are the same on any scenery.
    top = key_y-82
    found = cv.matchTemplate(view[top:key_y-23],LINE,cv.TM_SQDIFF)/LINE.size
    x = np.arange(found.shape[1])+(LINE.shape[1]-1)/2
    found[:,abs(x-target)>=123] = np.inf
    _,column = np.unravel_index(found.argmin(),found.shape)
    if found.min()>MISMATCH**2:
        return None
    return float(2*(x[column]-target))


class SoulJudgement:
    def __init__(self, later=0.):
        self.later = later   # Seconds after the middle, to the player's taste.
        self.positions = deque(maxlen=12)
        self.last_seen = None
        self.fired = False

    def due(self, seen, marker):
        """When to click, as the line crosses the middle, on the clock of the pictures taken at `seen`."""
        # Brief obscuration keeps a prompt from triggering twice.
        if self.last_seen is None or seen-self.last_seen>.25:
            self.positions.clear()
            self.fired = False
        if marker is None:
            return None
        self.last_seen = seen
        if self.fired:
            return None
        self.positions.append((seen,marker))
        times,offsets = np.array(self.positions).T
        times = times-seen
        a,b = np.triu_indices(len(times),1)
        far = times[b]-times[a]>=.016
        if not far.any():
            return None
        # The line moves evenly. Medians ignore a single wrong reading.
        speed = np.median((offsets[b]-offsets[a])[far]/(times[b]-times[a])[far])
        place = np.median(offsets-speed*times)
        fits = abs(offsets-speed*times-place)<12
        if fits.sum()<3 or not 25<abs(speed)<3500 or not (offsets[fits]*speed<0).any():
            return None
        crossing = self.later-place/speed
        return seen+crossing if crossing>=-.020 else None
