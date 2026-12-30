# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Recognize the small, centered reel progress meter before searching for a catch bar."""
from collections import deque

import cv2 as cv
import numpy as np

import blade
import migu
import oppressor
from scanner import SPAN, difference, find_lane, find_line, reel_roi, track_width
from profiles import CATALOG, Gallery, identify_gallery, reel_art, shown_at
from tracker import prompts


def guitar(frame, scale=1.):
    """How well a reel with its own reader shows, or 0."""
    # They are in the middle. The widest takes 1070 columns with the room to look for its ends.
    side = max(0,frame.shape[1]//2-round(560*scale))
    middle = frame[:,side:frame.shape[1]-side]
    return max(blade.guitar(middle,scale),oppressor.guitar(middle,scale),migu.guitar(frame,scale))


def few(hits):
    """The ends and middle of each run of neighbouring ones."""
    runs = np.split(hits,np.flatnonzero(np.diff(hits)>1)+1)
    return [int(x) for run in runs if len(run) for x in dict.fromkeys((run[len(run)//2],run[0],run[-1]))]


def filled_meter(view):
    """Some rods draw a filled strip without the two matching rim colors."""
    jump = abs(view[1:]-view[:-1])>=11
    # Rows that change along most of the line. Two of them make a pair.
    likely = np.flatnonzero(jump[:,29:221].sum(axis=1,dtype=np.int32)>.68*192)
    total = np.concatenate((np.zeros((1,view.shape[1]),np.int32),view.cumsum(axis=0,dtype=np.int32)))
    for height in range(2,11):
        for row in likely[np.isin(likely+height,likely)]:
            paired = jump[row] & jump[row+height]
            if paired[29:221].mean()<=.68:
                continue
            body = (total[row+height+1]-total[row+1])/height
            # Both short outside walls should be visible near the ends.
            walls = abs(body[3:]-body[:-3])>15
            starts,stops = few(np.flatnonzero(walls[6:46])+7),few(np.flatnonzero(walls[201:241])+202)
            if not starts or not stops:
                continue
            a,b = np.array(starts)[:,None],np.array(stops)
            count = np.concatenate(([0],np.cumsum(paired)))
            fits = (b-a>=169) & (b-a<=231) & (abs(a+b-250)<=15) & (count[b]-count[a]>=.72*(b-a))
            ends = [(starts[i]+3,stops[k]-3) for i,k in np.argwhere(fits)]
            if ends and one_fill(body,ends):
                return True
    return False


def one_fill(body, ends):
    """Look for the leading fill and a single transition to the unfilled part.

    A static dark groove is insufficient. This counts brightness levels along
    the line once, since a median for every split took up to three seconds.
    """
    changes = np.flatnonzero(abs(body[3:]-body[:-3])>14)+2
    if len(changes)>70:
        # Lettering. Real lines have up to 32 between their ends.
        return False
    start,split,stop = np.array([(a,s,b) for a,b in ends for s in changes if a+5<=s<=b-5]).reshape(-1,3).T
    if not len(split):
        return False
    counts = np.zeros((len(body)+1,256),np.int32)
    counts[np.arange(1,len(body)+1),np.rint(body).astype(int).clip(0,255)] = 1
    counts = counts.cumsum(axis=0).cumsum(axis=1)
    def part(first, last):
        """The median brightness and how much of the part lies near it."""
        # Thousands of combinations share a few hundred parts.
        parts,each = np.unique(first*len(counts)+last,return_inverse=True)
        middle,near = measure(*np.divmod(parts,len(counts)))
        return middle[each],near[each]
    def measure(first, last):
        below,size = counts[last]-counts[first],last-first
        middle = (below*2>=size[:,None]).argmax(axis=1)
        each = np.arange(len(size))
        near = below[each,np.minimum(255,middle+15)]-np.where(middle>=16,below[each,middle-16],0)
        return middle,near/size
    (lead,even),(rest,plain) = part(start,split),part(split,stop)
    return bool(((lead-rest>=17) & (even>.70) & (plain>.79)).any())


class HookMeter:
    def __init__(self, width, height, reel=1.):
        scales = {width/1920*reel, height/1017*reel}
        center = width//2
        half = min(center,round(260*max(scales)))
        # It hangs below the reel, so it moves down as the reel grows.
        self.roi = (center-half,round(height*.85-.004*height*(reel-1)),
                    center+half,min(height,round(height*.958+.104*height*(reel-1))))
        self.widths = sorted({round(250*s) for s in scales if 250*s>=40})
        self.hits = 0

    def visible(self, image):
        gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
        low,high,_,_ = cv.minMaxLoc(gray)
        if high-low<20:
            return False
        center = gray.shape[1]//2
        for half in self.widths:
            if half>center:
                continue
            crop = gray[:,center-half:center+half]
            # Normalize to the same size as the meter on a 960px image.
            rows = max(12,round(len(crop)*125/half))
            view = cv.resize(crop,(250,rows),interpolation=cv.INTER_AREA).astype(np.int16)
            if filled_meter(view):
                return True
            for x in (0,-5,5):
                # The progress meter's outline is level and roughly 210px
                # wide at this scale, independent of catch-bar width.
                rim = view[:,24+x:226+x]
                outside = view[:,np.r_[6+x:15+x,235+x:244+x]]
                color = np.median(rim,axis=1,keepdims=True)
                level = (abs(rim-color)<=11).mean(axis=1)>.88
                # How much each of the next rows differs from this one. Even
                # scenery is level everywhere, so sort it out quickly.
                differs = np.zeros((len(view),9))
                for step in range(1,9):
                    differs[:-step,step] = (abs(rim[step:]-color[:-step])>=13).mean(axis=1)
                for top in np.flatnonzero(level & (differs.max(axis=1)>=.58)):
                    if top<2 or top+9>=len(view):
                        continue
                    for bottom in range(top+4,top+10):
                        if not level[bottom] or abs(color[top,0]-color[bottom,0])>18:
                            continue
                        inside = rim[top+1:bottom]
                        # Require a contrasting body between the rims so
                        # plain scenery or a lone subtitle can't arm tracking.
                        contrast = (abs(inside-color[top,0])>=13).mean(axis=1)
                        edges = outside[top:bottom+1]
                        border = (abs(edges[[0,-1]]-color[top,0])>15).mean()>=.55
                        body = inside[contrast.argmax()]
                        outside_body = edges[contrast.argmax()+1]
                        fill = (inside[:,:32]-np.median(inside,axis=1,keepdims=True)>12)
                        if contrast.max()>=.58 and (border or (fill.sum(axis=1).max()>=5 and
                                (abs(outside_body-np.median(body))>15).mean()>=.75)):
                            return True
        return False

    def confirm(self, image, eager=False):
        """`eager` takes the first sighting, for a PC so slow that a reel is half over at the second."""
        self.hits = self.hits+1 if self.visible(image) else 0
        return self.hits>=2-eager

    def reset(self):
        self.hits = 0


class ReelCue:
    """Recognize a moving fish marker within a reel when its meter is hidden."""
    def __init__(self, width, height, rod=None, reel=1.):
        self.roi = reel_roi(width,height,reel)
        self.zoom = track_width(width,height,reel)/SPAN
        if abs(self.zoom-1)<.004:
            self.zoom = 1
        shown_at(self.zoom)
        self.rod = rod
        self.turn = 0
        self.reset()

    def reset(self):
        self.previous = None
        self.samples = 0
        self.art_samples = 0
        self.pictures = deque(maxlen=6)
        self.awake = 0
        self.origin = 0

    def matches_art(self, frame):
        """Look for the selected rod's own reel, or for any known one."""
        y = round(frame.shape[0]*.585)
        name = self.rod if self.rod in reel_art() and CATALOG[self.rod]['custom'] else 'Flimsy Rod'
        gallery = Gallery(name)
        if gallery.measure(frame,(frame.shape[1]-SPAN)//2,y,SPAN,True) and gallery.error<16:
            return True
        # Comparing every design takes longer, so Automatic does it less often, and
        # hardly ever while nothing new shows up where the reel would be.
        self.stirred(frame,y)
        return (not self.rod and self.turn%3==0 and (self.turn<=self.awake or self.turn%15==0)
                and bool(identify_gallery(frame,[SPAN],self.turn//3,2)))

    def stirred(self, frame, y):
        """Notice when the picture changes where the reel would be. A look or two are enough to be sure."""
        middle = frame.shape[1]//2
        view = cv.resize(frame[y-32:y+32,middle-SPAN//2:middle+SPAN//2],(98,8),interpolation=cv.INTER_AREA).astype(np.int16)
        if not self.pictures or (abs(view-self.pictures[0]).max(axis=2)>20).mean()>.08:
            self.awake = self.turn+15
        self.pictures.append(view)

    def confirm(self, frame, eager=False):
        _,top,width,bottom = self.roi
        if frame.shape[:2]!=(bottom-top,width):
            self.reset()
            return False
        if self.zoom!=1:
            frame = cv.resize(frame,None,fx=1/self.zoom,fy=1/self.zoom,
                              interpolation=cv.INTER_AREA if self.zoom>1 else cv.INTER_CUBIC)
        if self.rod in (None,'Black Fairy','Oppressor','MiguRod') and guitar(frame):
            return True
        self.turn += 1
        if self.matches_art(frame):
            # Matching artwork is proof enough, even while the fish rests.
            self.art_samples += 1
            if self.art_samples>=2-eager:
                return True
        elif self.rod or self.turn%3==0:
            self.art_samples = 0
        reading = self.standard_marker(frame)
        if reading is None:
            self.previous = None
            self.samples = self.origin = 0
            return False
        row,h,span,start,fish = reading
        if self.previous is None:
            self.origin = fish
        else:
            prev_row,prev_span,prev_start,prev_fish = self.previous
            if (abs(row-prev_row)>h*.5 or abs(span-prev_span)>span*.035
                    or abs(start-prev_start)>h or abs(fish-prev_fish)>.18*span):
                self.samples = 0
                self.origin = fish
        self.previous = row,span,start,fish
        self.samples += 1
        return self.samples>=3 and abs(fish-self.origin)>=max(4,span*.008)

    def standard_marker(self, frame):
        lane = find_lane(frame)
        if lane is None:
            return None
        row,h,span,start = lane
        rows,cols = frame.shape[:2]
        if (abs(row-rows*.585)>rows*.105 or abs(span-SPAN)/SPAN>.16
                or not 32*h>=span>=14*h or start<4 or start+span+4>cols):
            return None
        # Both outer walls and a marker extending through the track are
        # required. No catch-bar search runs while confirming this cue.
        if not has_walls(frame,row,h,span,start):
            return None
        radius = round(.97*h)
        fish = find_line(frame[row-radius:row+radius,start:start+span],h)
        if fish is not None:
            return row,h,span,start,fish


class ReelSize:
    """Measure how large the reel is drawn. That differs between players with equal windows."""
    # Neighbours are close enough for the end pieces of the guitar to match one of them.
    SCALES = [round(1.06**i,3) for i in (0,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8,-8)]

    def __init__(self):
        self.seen = []
        self.turn = 0
        self.near = 1.

    def look(self, frame, zoom=1.):
        """Returns how many times the usual size it is, once sure."""
        if abs(zoom-1)>=.004:
            frame = cv.resize(frame,None,fx=1/zoom,fy=1/zoom,
                              interpolation=cv.INTER_AREA if zoom>1 else cv.INTER_CUBIC)
        size = self.measure(frame)
        if size:
            self.seen = self.seen[-5:]+[size]
            near = [s for s in self.seen if abs(s/size-1)<.015]
            if len(near)>=4:
                return float(np.median(near))

    def measure(self, frame):
        self.turn += 1
        found = {s:guitar(frame,s) for s in {self.near,*self.SCALES[self.turn%4::4]}}
        best = max(found,key=found.get)
        if found[best]:
            # Between two steps the fit is best somewhere in the middle.
            self.near = max((round(best*k/100,3) for k in range(94,107)),key=lambda s:guitar(frame,s))
            return self.near
        lane = find_lane(frame)
        if lane and lane[2]>.48*frame.shape[1]:
            lane = find_lane(frame,.42)
        if lane is None:
            return
        row,h,span,start = lane
        if not 19*h<=span<=30*h or not has_walls(frame,row,h,span,start):
            return
        radius = round(.97*h)
        if row<radius or row+radius>len(frame) or find_line(frame[row-radius:row+radius,start:start+span],h) is None:
            return
        return span/(SPAN-2)


def has_walls(frame, row, h, span, start):
    """Whether both ends of the track stand out."""
    pad = max(3,round(h*.17))
    if start<pad or start+span+pad>=frame.shape[1]:
        return False
    def wall(x):
        band = frame[row-h//3:row+h//3,x-pad:x+pad+1]
        return (difference(band[:,1:],band[:,:-1])>13).mean(0).max()>.58
    return wall(start) and wall(start+span)


class ReelPresence:
    """Confirm an active reel independently of its fish marker or catch bar."""
    def __init__(self):
        self.saw_idle_slots = False
        self.reset()

    def reset(self):
        self.hidden_samples = 0
        self.hidden_for_reel = False
        self.slot_returns = 0
        self.slot_looks = 0
        self.anchor = None
        self.patches = ()
        self.position = None

    def observe(self, frame, reading, slots_visible):
        self.slot_looks = self.slot_looks+1 if slots_visible else 0
        if slots_visible:
            self.hidden_samples = 0
        elif self.saw_idle_slots:
            self.hidden_samples += 1
            if self.hidden_samples>=2:
                self.hidden_for_reel = True
        if self.anchor is not None or reading.lane_start is None:
            return
        row,start,span = reading.y,reading.lane_start,round(reading.lane)
        radius = max(5,round(span*.026))
        gray = cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        patches = []
        for x in (start,start+span):
            if min(x,row)<radius or x+radius>gray.shape[1] or row+radius>len(gray):
                return
            patch = gray[row-radius:row+radius,x-radius:x+radius]
            if patch.std()<12:
                return
            patches.append(patch.copy())
        self.anchor = row,start,span
        self.patches = patches

    @property
    def over(self):
        """The hotbar is back, so what still looks like a reel is scenery."""
        return self.hidden_for_reel and self.slot_looks>=4

    def visible_edges(self, frame):
        self.position = None
        if not self.patches:
            return False
        row,start,span = self.anchor
        distance = round(span*.035)
        gray = cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        points = []
        for x,patch in zip((start,start+span),self.patches):
            radius = len(patch)//2
            left,top = max(0,x-radius-distance),max(0,row-radius-distance)
            area = gray[top:row+radius+distance,left:x+radius+distance]
            if min(area.shape)<len(patch):
                return False
            _,score,_,(a,b) = cv.minMaxLoc(cv.matchTemplate(area,patch,cv.TM_CCOEFF_NORMED))
            if score<.76:
                return False
            points.append((left+a+radius-x,top+b+radius-row))
        (dx,dy),(other_x,other_y) = points
        if max(abs(dx-other_x),abs(dy-other_y))>max(3,span*.01):
            return False
        self.position = row+round((dy+other_y)/2),start+round((dx+other_x)/2),span
        return True

    def still_hooked(self, frame, meter_visible, slots_visible):
        self.slot_looks = self.slot_looks+1 if slots_visible else 0
        if self.slot_looks>=4:
            # The hotbar never shows during a reel, whatever resembles a meter.
            return False
        if self.visible_edges(frame) or meter_visible:
            self.slot_returns = 0
            return True
        if self.hidden_for_reel:
            # Fisch hid the hotbar when this reel started. An unreadable
            # screen cannot establish that the fish escaped.
            self.slot_returns = self.slot_returns+1 if slots_visible else 0
            if self.slot_returns<2:
                return None
        return False


class NoteWatch:
    """Pinion's Aria drops notes that must land on the bar.

    A note falls straight down at a steady speed, so two looks at it tell
    where and when it arrives.
    """
    def __init__(self, width, height, reel=1.):
        span = round(track_width(width,height,reel))
        self.span,self.scale = span,span/829
        # Just above the bar, a note's middle counts as arrived.
        self.goal = round(height*.835)
        self.roi = ((width-span)//2,round(height*.08),(width+span)//2,self.goal+round(40*self.scale))
        self.speed = self.usual = .6*height
        self.seen = []

    def see(self, image, now):
        """Return the falling notes as (place on the track, seconds left)."""
        gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
        small = cv.resize(gray,None,fx=1/3,fy=1/3,interpolation=cv.INTER_AREA).astype(np.float32)
        small -= cv.GaussianBlur(small,(0,0),5)
        found = []
        for name in ('notes','note'):
            art = cv.resize(prompts()[name],None,fx=self.scale/3,fy=self.scale/3,interpolation=cv.INTER_AREA)
            art = art-cv.GaussianBlur(art,(0,0),5)
            height,width = art.shape
            match = cv.matchTemplate(small,art,cv.TM_CCOEFF_NORMED)
            # An even background matches anything by chance; a note on a light one is faint.
            bright = cv.dilate(small,np.ones((height,width),np.uint8),anchor=(0,0))
            match[bright[:match.shape[0],:match.shape[1]]<12] = -1
            for _ in range(3):
                _,score,_,(x,y) = cv.minMaxLoc(match)
                if score<.7:
                    break
                match[max(0,y-height//2):y+height//2,max(0,x-width//2):x+width//2] = -1
                x,y = 3*(x+width/2),3*(y+height/2)
                if all(abs(x-a)>3*width or abs(y-b)>2*height for a,b in found):
                    found.append((x,y))
        seen = []
        for x,y in found:
            top,start = y,now
            for a,b,then,first,began in self.seen:
                if abs(x-a)<10 and now-then<.4 and y>=b:
                    top,start = first,began
                    if now-start>.15:
                        # Measured over the whole fall so far.
                        self.speed = max(.4*self.usual,min(2.5*self.usual,(y-top)/(now-start)))
            seen.append((x,y,now,top,start))
        self.seen = seen
        return self.coming(now)

    def coming(self, now):
        waits = [(x/self.span,(self.goal-self.roi[1]-y)/self.speed-(now-then)) for x,y,then,_,_ in self.seen]
        return [note for note in waits if note[1]>-.05]
