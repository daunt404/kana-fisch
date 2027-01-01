# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Discover a horizontal reel by geometry, without rod names or artwork."""
import time

import cv2 as cv
import numpy as np
from blade import BladeReel
from castbound import CastboundReel
from lullaby import LullabyReel
from migu import MiguReel
from oppressor import OppressorReel
from remembrance import RemembranceReel
from shape import BarShape
from profiles import CATALOG, Gallery, base_fraction, identify_steps, reel_art


# The track's width in the frames that arrive here. The tracker resizes the
# screen to it, so one set of measurements fits every window.
SPAN = 780


def track_width(width,height,reel=1.):
    """How wide Fisch draws the reel in a window of this size, for a player who sees it `reel` times as large."""
    return min(width*780/1920,height*.779)*reel


def reel_roi(width,height,reel=1.):
    """The part of the window that holds the reel. A larger one needs more room around its middle."""
    grow = max(1.,reel)-1
    return 0,int(height*(.69-.164*grow)),width,min(height,int(height*(.97+.116*grow)))


def difference(a, b):
    blue, green, red = cv.split(cv.absdiff(a, b))
    return cv.max(cv.max(blue, green), red)


def line_core(strip, color, previous=None):
    """Locate a narrow solid line independently of the fill behind it."""
    rgb = np.asarray(color, dtype=int)
    for tolerance in (5, 15):
        mask = cv.inRange(strip, np.maximum(rgb-tolerance,0).astype('uint8'),
                          np.minimum(rgb+tolerance,255).astype('uint8'))
        support = mask.mean(axis=0)/255
        # A matching patch on the catch bar alone is too short. Check
        # both tips, allowing a slash effect to hide the middle.
        tip = max(1,len(strip)//5)
        ends = np.minimum(mask[:tip].mean(axis=0),mask[-tip:].mean(axis=0))/255
        hits = np.flatnonzero((support >= .57) & (ends >= .50))
        if not len(hits):
            continue
        groups = np.split(hits, np.flatnonzero(np.diff(hits)>1)+1)
        # A cropped sliver against the rim may belong to an adjacent object.
        positions = []
        for group in groups:
            at_wall = group[0]==0 or group[-1]==strip.shape[1]-1
            if at_wall and len(group)<max(2,len(strip)*.05):
                continue
            if len(group) <= max(3,len(strip)*.32):
                positions.append((int(group[0])+int(group[-1]))/2)
        if len(positions)==1:
            return positions[0]
        if positions:
            if previous is None:
                return None
            return min(positions,key=lambda x:abs(x-previous))
    return None


def find_lane(frame,reach=.25):
    # The long upper and lower edges of the track share a centre. The
    # control bar can be taller than the track, so allow multiple edge pairs.
    height, width = frame.shape[:2]
    mid = width//2
    half = int(width*reach)
    crop = frame[:, mid-half:mid+half:3]
    edge = difference(crop[2:], crop[:-2])
    strength = (edge > 13).mean(axis=1)
    peaks = np.flatnonzero((strength > .22) &
                           (strength >= cv.dilate(strength, np.ones((5,1),np.uint8)).ravel()))
    peaks = peaks[np.argsort(-strength[peaks])[:16]]
    pairs = []
    for top in peaks:
        for bottom in peaks:
            h = int(bottom-top)
            y = int((top+bottom)//2+1)
            if not max(9,height*.055) <= h <= height*.21 or not height*.36 <= y <= height*.78:
                continue
            shared = (edge[top] > 13) & (edge[bottom] > 13)
            if shared.mean() < .19:
                continue
            # Ignore scattered scene edges outside the centred lane.
            if cv.boxFilter(shared.astype(np.float32)[None,:], -1, (max(9,h),1)).max() < .80:
                continue
            # Short isolated edges beyond the track must not widen the
            # search area. One long side suffices when the bar hides the other.
            hits = np.flatnonzero(shared)
            runs = np.split(hits,np.flatnonzero(np.diff(hits)>max(3,h//6))+1)
            runs = sorted(runs,key=len,reverse=True)
            bounds = np.concatenate([run for run in runs[:2] if len(run)>=min(h*.7,len(runs[0])*.25)])
            span = int(6*max(len(shared)/2-bounds.min(),bounds.max()+1-len(shared)/2))
            inferred = not 12*h <= span <= 32*h
            if inferred:
                span = 24*h
            # A long background seam can pair with one track edge. Prefer
            # the actual track's proportions over that taller false lane.
            score = shared.mean() - abs(y/height-.58)*.24 - abs(span/h-24)*.006 - .12*inferred
            base = mid-half
            pairs.append((score,y,h,min(width-4,span),
                          base+3*int(bounds.min()),base+3*int(bounds.max())+3))
    if not pairs:
        return None
    _,y,h,span,left,right = max(pairs)
    # On a shaking first frame the lane need not be centred. Refine the
    # downsampled endpoints only when both have full vertical edges.
    if right-left>=12*h and abs((left+right)/2-mid)<h*.9:
        def refine(x):
            patch = frame[y-h//3:y+h//3,x-3:x+1]
            edge = (difference(patch[:,1:],patch[:,:-1])>13).mean(axis=0)
            if edge.max()>=.65:
                return x-2+int(edge.argmax())
        a,b = refine(left),refine(right)
        if a is not None and b is not None:
            return y,h,b-a,a
    return y,h,span,(width-span)//2


def follow_lane(frame,y,h,span,start=None):
    """Register the track using paired rims, never the moving marker."""
    height,width = frame.shape[:2]
    if start is None:
        start = (width-span)//2
    radius = round(h*.85)
    top = max(0,y-h//2-radius-3)
    bottom = min(height,y+h//2+radius+4)
    if start<0 or bottom-top<h+4:
        return None
    crop = frame[top:bottom,start:start+span:4]
    # A gradual shading change behind the catch notification can span
    # four rows. Both rims also need a sharp transition inside that band.
    jumps = difference(crop[1:],crop[:-1])
    sharp = cv.dilate(jumps,np.ones((4,1),np.uint8))[2:-1]
    edges = (difference(crop[4:],crop[:-4])>13) & (sharp>12)
    paired = (edges[h:] & edges[:-h]).mean(axis=1)
    rows = np.arange(len(paired))+top+2+h//2
    # Large shifts need longer matching rims so the lettering below a
    # vanished reel can't become a new track during the recast.
    paired[abs(rows-y)>radius] = 0
    paired[(abs(rows-y)>h*.4) & (paired<.38)] = 0
    if not len(paired) or paired.max()<.15:
        return None
    # Average the plateau around a sharp edge for sub-row rounding noise.
    peak = int(np.argmax(paired-.03*abs(rows-y)/h))
    near = (abs(rows-rows[peak])<=3) & (paired>=paired[peak]-.02)
    row = round(float(rows[near].mean()))

    # Both vertical walls must agree before shifting the horizontal crop.
    # A one-sided flash or the end of the moving fill cannot move the lane.
    radius = min(radius,start-1,width-start-span-1)
    if radius>0:
        def walls(x):
            patch = frame[row-h//3:row+h//3,x-radius-1:x+radius+1]
            return (difference(patch[:,1:],patch[:,:-1])>13).mean(axis=0)
        left,right = walls(start),walls(start+span)
        support = np.minimum(left,right)
        offsets = np.arange(-radius,radius+1)
        if support.max()>=.65:
            start += int(offsets[np.argmax(support-.1*abs(offsets)/h)])
        elif left.max()>=.65 and right.max()>=.65:
            # A hand-drawn lane may be a few pixels wider or narrower
            # than the two actual walls. Track their common movement.
            a,b = int(offsets[left.argmax()]),int(offsets[right.argmax()])
            if abs(a-b)<=max(3,h*.16):
                start += round((a+b)/2)
    return row,start


def follow_reel(frame,y,h,span,start=None):
    # A selection can include padding, and a wide bar hides the track's
    # thinner rims. Use the taller fill for vertical registration without
    # letting its moving ends become the new lane boundaries.
    rim = round(span*.041)
    if h>rim+3:
        position = follow_lane(frame,y,rim,span,start)
        if position:
            return position
    position = follow_lane(frame,y,h,span,start)
    if position and (h<=rim+3 or abs(position[0]-y)<=3):
        return position
    fill = follow_lane(frame,y,round(span*.051),span,start)
    if fill:
        return fill[0],(frame.shape[1]-span)//2 if start is None else start
    return position


def find_line(strip, h, prior=None):
    # A marker contrasts with both neighbours and extends above AND below
    # the moving bar. Ignore occasional particles across its centre.
    offset = max(3,round(.38*h))
    # Clamp neighbour samples at the track walls. Pixels beyond them
    # must never be evidence for or against a marker.
    padded = cv.copyMakeBorder(strip,0,0,offset,offset,cv.BORDER_REPLICATE | cv.BORDER_ISOLATED)
    a = difference(strip,padded[:,:-2*offset])
    b = difference(strip,padded[:,2*offset:])
    contrast = cv.min(a,b)
    gap = max(2,round(.34*h))
    support = (contrast > 15).mean(axis=0)
    ends = np.minimum((contrast[:gap]>13).mean(axis=0),
                      (contrast[-gap:]>13).mean(axis=0))
    score = support + ends*.7
    score[(support < .46) | (ends < .40)] = 0
    if prior:
        # A previously scanned line can be recognised through partial effects.
        for color in prior:
            rgb = np.array(color,dtype=int)
            match = cv.inRange(strip, np.maximum(rgb-16,0).astype('uint8'),
                               np.minimum(rgb+16,255).astype('uint8')).mean(axis=0)/255
            matched = (match>.45) & (support>.35) & (ends>.35)
            score[matched] = np.maximum(score[matched],support[matched]+match[matched])
    peak = int(score.argmax())
    if score[peak] < .79:
        return None
    low = high = peak
    while low and score[low-1] >= score[peak]*.69:
        low -= 1
    while high+1 < len(score) and score[high+1] >= score[peak]*.69:
        high += 1
    if high-low > h*.55:
        return None
    centre = (low+high)/2
    # Two straight sides distinguish the marker from scene texture and text.
    x = round(centre)
    delta = max(1,round(.055*h))
    side = difference(padded[:,2*delta:],padded[:,:-2*delta])
    strength = (side>12).mean(axis=0)
    x += offset
    if min(strength[x-offset:x-delta].max(),strength[x-delta:x+offset-delta].max()) < .45:
        return None
    return centre


def fill_bounds(mask,fish,gap):
    """Join the visible fill across a marker or arrow, regardless of rod Control."""
    support = mask.mean(axis=0) > .35
    if support.all():
        return None
    xs = np.flatnonzero(support)
    if len(xs)<5:
        return None
    best = None
    for group in np.split(xs,np.flatnonzero(np.diff(xs)>gap+1)+1):
        left,right = int(group[0]),int(group[-1])+1
        # On a narrow reel the line can obscure most of the bar. Count
        # only the exposed area when checking how solid the fill is.
        hidden = max(0,min(right,fish+gap*.22)-max(left,fish-gap*.22))
        if len(group)<max(5,.48*(right-left-hidden)):
            continue
        if 0 < left-fish <= gap*.18:
            left = round(fish)
        if 0 < fish-right <= gap*.18:
            right = round(fish)
        if right-left>=max(8,.012*mask.shape[1]) and (not best or len(group)>best[0]):
            best = len(group),left,right
    return best[1:] if best else None


def gradient_bounds(band,h,fish):
    """Find a changing fill between sharp boundaries without sampling a hue."""
    width = band.shape[1]
    # A gradient changes gradually between columns, unlike the outer edges.
    change = difference(band[:,1:],band[:,:-1])
    jumps = np.flatnonzero((change>15).mean(axis=0)>.72)+1
    if len(jumps)>width*.1:
        return None
    borders = [0]
    for x in jumps:
        if h*.19 < x < width-h*.19 and abs(x-fish) > .19*h:
            if x-borders[-1]>2:
                borders.append(int(x))
    if len(borders)==1:
        return None
    # Where the marker obscures a boundary, compare the neighbouring
    # columns to see whether they belong to different surfaces.
    i, pad = round(fish), max(3,round(h*.23))
    if 2*pad < i < width-2*pad and all(abs(i-x)>pad for x in borders):
        def column(x):
            return band[:,x:x+1]
        jump = difference(column(i-pad),column(i+pad))
        # Rapid hue changes inside the bar also create large differences.
        # Discount the colour drift measured on either side of the marker.
        drift = (difference(column(i-2*pad),column(i-pad)).astype(float)
                 + difference(column(i+pad),column(i+2*pad)))
        if (jump > 32+drift).mean()>.7:
            borders.append(i)
            borders.sort()
    borders.append(width)
    best = None
    for left,right in zip(borders,borders[1:]):
        if right-left < max(10,width*.015):
            continue
        region = band[:,left:right]
        # Require colour variation across much of the span. One marker or
        # a decorative arrow within a flat bar is not a gradient.
        step = max(1,region.shape[1]//5)
        across = difference(region[:,step:],region[:,:-step])
        down = difference(region[:len(region)//2],region[-(len(region)//2):])
        if max((across>32).mean(),(down>32).mean())<.6:
            continue
        if best is None or right-left > best[1]-best[0]:
            best = left,right
    return best


def find_bar(band,h,fish,previous=None,start=0,expected=None):
    # Compare columns on either side of each potential boundary. An arrow
    # inside the bar is usually too short to make a full-height edge.
    delta = max(1,round(h*.055))
    contrasts = difference(band[:,2*delta:],band[:,:-2*delta])
    edge = (contrasts > 13).mean(axis=0)
    candidates = np.flatnonzero(edge > .78)+delta
    if len(candidates)>band.shape[1]*.22:
        return None
    columns = band.mean(axis=0)
    borders = []
    for group in np.split(candidates,np.flatnonzero(np.diff(candidates)>delta*2)+1):
        if not len(group):
            continue
        # A close marker and bar edge can merge in the wide contrast
        # test. Resolve the separate transitions at pixel resolution.
        if group[-1]-group[0] >= 2*delta and group[0]-h < fish < group[-1]+h:
            lo,hi = int(group[0])-delta, int(group[-1])+delta
            changes = difference(band[:,lo+1:hi+1],band[:,lo:hi])
            jumps = np.flatnonzero((changes>13).mean(axis=0)>.78)+lo+1
            if len(jumps):
                borders.extend(int(x) for x in jumps if abs(x-fish)>.16*h)
                continue
        x = round((int(group[0])+int(group[-1])+1)/2)
        if abs(x-fish) > .16*h:
            borders.append(x)
    width = band.shape[1]
    borders = [x for x in borders if delta < x < width-delta]
    if len(borders)>24:
        return None
    # If the fish covers an edge, the surfaces immediately on its two
    # sides still differ. Avoid carrying an old bar width into this frame.
    i, gap = round(fish), max(3,round(h*.24))
    if gap <= i < width-gap and all(abs(i-x)>gap+1 for x in borders):
        if (difference(band[:,i-gap:i-gap+1],band[:,i+gap:i+gap+1])>16).mean()>.7:
            borders.append(i)
            borders.sort()
    borders = [0,*borders,width]
    best = None
    for left,right in zip(borders,borders[1:]):
        length = right-left
        if not max(8,.015*width) <= length < .99*width:
            continue
        # The lane continues on both sides of the bar. Test each candidate
        # against that shared background, even for a dark or tinted bar.
        margin = max(2,h//5)
        outside = []
        if left>margin*2:
            outside.append(columns[left-2*margin:left-margin].mean(axis=0))
        if width-right>margin*2:
            outside.append(columns[right+margin:right+2*margin].mean(axis=0))
        if not outside:
            continue
        bg = np.mean(outside,axis=0)
        sample = columns[margin:width-margin:3]
        track = (np.max(abs(sample-bg),axis=1)<25).mean()
        # On low-Control rods the marker can cover half the entire bar.
        # Measure the exposed fill, without treating the marker as track.
        inset = min(margin,max(1,length//12))
        positions = np.arange(left+inset,right-inset,1 if length<h*2 else 2)
        mid = columns[positions[abs(positions-fish)>.14*h]]
        if not len(mid):
            continue
        separation = np.max(abs(mid-bg),axis=1)
        if (separation>13).mean()<.62:
            continue
        if left==0 or right==width:
            # A tiny or partly hidden bar can leave two long matching
            # stretches of track. Neither stretch is a bar at the wall.
            far = columns[-2*margin:-margin] if left==0 else columns[margin:2*margin]
            if (np.max(abs(mid-far.mean(axis=0)),axis=1)<12).mean()>.8:
                continue
        score = track + .18*len(outside) + min(1,length/(h*3))*.2
        if expected is not None:
            score -= .30*abs(length/width-expected)
        if previous:
            score -= min(.85,abs((left+right)/2+start-previous.center)/width*3)
        if best is None or score > best[0]:
            best = score,left,right
    return best[1:] if best else None


class Scanner:
    def __init__(self, saved=(),rod=None):
        self.saved = [s for s in saved if s.get('kind')!='blade']
        self.rod = rod
        self.equipped_rod = None
        self.expected = base_fraction(rod) if rod else None
        self.gallery = None
        if rod in reel_art() and CATALOG[rod]['custom']:
            self.gallery = Gallery(rod)
        elif rod and not CATALOG[rod]['custom']:
            self.gallery = Gallery('Flimsy Rod')
            self.gallery.expected = self.expected
        self.gallery_seen = False
        self.matched_art = False
        self.sightings = 0   # Looks at which it surely was the common reel.
        self.search = None   # A running comparison with every design.
        self.plain = Gallery('Flimsy Rod')
        self.plain_hits = 0
        self.shape = BarShape()
        self.position = None
        self.blade = BladeReel()
        self.oppressor = OppressorReel()
        self.migu = MiguReel()
        self.lullaby = LullabyReel()
        self.castbound = CastboundReel()
        self.remembrance = RemembranceReel()
        self.lock = None
        self.signature = None
        self.checks = 0
        self.last_color = None
        self.detected = None
        self.misses = 0

    def locate(self,frame,previous=None):
        self.signature = None
        self.position = None
        self.matched_art = False
        result = self.locate_frame(frame,previous)
        if not self.rod:
            if result:
                self.misses = 0
                self.detected = self.match_name()
                self.expected = base_fraction(self.detected) if self.detected in CATALOG else None
            elif self.detected and self.blade.scale is None and not any(reel.found for reel in self.own.values()):
                self.misses += 1
                if self.misses>=4:
                    self.gallery = self.lock = self.last_color = self.detected = self.search = None
                    self.gallery_seen = False
                    self.expected = None
        return result

    @property
    def own(self):
        """The rods with their own reader."""
        return {'Oppressor':self.oppressor,'MiguRod':self.migu,'Lullaby':self.lullaby,'Castbound':self.castbound,
                'Remembrance':self.remembrance}

    def match_name(self):
        for rod,reel in self.own.items():
            if reel.found:
                return rod
        if self.blade.scale:
            return self.equipped_rod or 'Blade reel'
        if self.gallery and self.gallery is not self.plain:
            return self.gallery.name
        sig = self.signature
        names = {s['rod'] for s in self.saved if s.get('rod')
                 and abs(s['span']-sig['span'])<20 and abs(s['y']-sig['y'])<24
                 and max(abs(a-b) for a,b in zip(s['color'],sig['color']))<8}
        # Many rods share the same standard marker, even with different
        # control stats. Width alone must never assign a specific rod.
        if len(names)==1 and max(abs(a-b) for a,b in zip(sig['color'],[91,75,67]))>12:
            return next(iter(names))
        return 'Shared reel'

    def locate_frame(self,frame,previous):
        if self.rod=='Tranquility Rod':
            return None
        # The first frames show the reel sliding into place, where its artwork
        # does not match yet. Keep checking after a generic lock.
        self.checks += 1
        if (not self.rod and self.gallery is self.plain and self.plain_hits<10 and previous
                and self.common(frame,previous.left,previous.right,previous.fish,previous.y)):
            self.sightings += 1
            if self.sightings>=3:
                # Nothing else to look for. That leaves the time for steering.
                self.plain_hits,self.search = 10,None
        # Looking through every design takes several frames' worth of time, so
        # spread it out, and stop once the reel is clearly the standard one.
        due = self.checks%4==1 if self.checks<=60 or self.gallery is None else self.checks%30==0
        recheck = not self.rod and self.gallery in (None,self.plain) and self.plain_hits<10 and (due or self.search)
        # Rods with their own reader. Once one has found its reel, no other is asked.
        for rod,reel in self.own.items():
            # The Lullaby has to be known before the first press, so it is looked for every time at first.
            # The other two would pass for a common reel, and are as quick to look for.
            early = rod in ('Lullaby','Castbound','Remembrance') and self.checks<=60
            if not (reel.found or self.rod==rod or not self.rod and not self.blade.scale
                    and not any(r.found for r in self.own.values()) and (self.lock is None or recheck or early)):
                continue
            reading = reel.locate(frame,time.perf_counter())
            if reading:
                self.search = None
                self.matched_art = True
                _,_,fish,y,span,_ = reading
                self.signature = dict(y=y,height=round(span*.055),span=span,color=frame[y,round(fish)].astype(int).tolist())
            if reel.found:
                return reading
        if self.lock is None or self.rod=='Black Fairy' or recheck:
            # Halfway through a comparison this was asked already.
            blade = None if self.search and self.lock else self.blade.locate(frame)
            self.position = self.blade.position
            if blade:
                self.search = None
                _,_,fish,y,span,_ = blade
                color = frame[y,round(fish)].astype(int).tolist()
                self.signature = dict(kind='blade',y=y,height=round(span/19.5),span=span,color=color)
                return blade
            if self.blade.scale:
                return None
            if self.rod=='Black Fairy':
                return None
            if not self.rod:
                spans = [SPAN]
                spans.extend(s['span'] for s in self.saved)
                plain = self.gallery is None and not self.search and self.standard_reel(frame,spans)
                # Nothing moves in the first moment of a reel, so there is time
                # to compare all designs at once, unless it's surely the common one.
                patient = self.lock is None or bool(plain) and not self.common(frame,*plain)
                match,fresh,finished = self.compare(frame,spans,previous,patient)
                if finished and not match and self.gallery is self.plain:
                    self.plain_hits += 1
                if match and not fresh:
                    # The answer is about an earlier picture. Measure this one.
                    self.gallery,self.lock,_ = match
                    self.gallery_seen = True
                elif match:
                    self.gallery,self.lock,reading = match
                    self.gallery_seen = self.matched_art = True
                    _,_,fish,y,span,_ = reading
                    color = frame[y,round(fish)].astype(int).tolist()
                    self.signature = dict(y=y,height=self.lock[1],span=span,color=color)
                    return reading
        # Keep the search local through a missed frame. The fishing loop
        # starts a fresh tracker for the next reel.
        known = [(s['y'],s['height'],s['span']) for s in reversed(self.saved)]
        if not known and (self.gallery or self.rod and not CATALOG[self.rod]['custom']):
            known.append((round(len(frame)*.585),round(SPAN*.041),SPAN))
        anchors = [self.lock] if self.lock else known
        for geometry in anchors:
            position = follow_reel(frame,*geometry)
            if self.gallery:
                y,h,span = geometry
                start = position[1] if position else (frame.shape[1]-span)//2
                aligned = self.gallery.row(frame,start,y,span)
                if aligned is not None:
                    position = aligned,start
            if position:
                row,start = position
                result = self.measure(frame,*geometry,previous,row,start)
                if result:
                    self.lock = geometry
                return result
            if self.gallery:
                # Some illustrated tracks have no continuous pair of rims.
                y,h,span = geometry
                result = self.try_gallery(frame,(frame.shape[1]-span)//2,y,h,span)
                if result:
                    self.lock = geometry
                    return result
        geometry = find_lane(frame)
        if geometry is None:
            return None
        if anchors and not any(abs(geometry[0]-y) <= h*.65 for y,h,_ in anchors):
            return None
        self.last_color = None
        y,h,span,start = geometry
        result = self.measure(frame,y,h,span,previous,y,start)
        if result:
            # Anchor the search near the resting row even if the first
            # frame was already displaced by the shake.
            rest = round(frame.shape[0]*.58)
            self.lock = (rest if abs(y-rest)<h*.70 else y,h,span)
        return result

    def common(self,frame,left,right,fish,y,*_):
        """Whether the last reading shows the standard line on the plain white bar."""
        if self.plain.error is None or self.plain.error>=5 or not self.plain.shape.sure:
            return False
        # Above the arrow, on both sides of the line.
        row = frame[max(0,round(y)-15)]
        columns = np.arange(round(left)+8,round(right)-8)
        columns = columns[abs(columns-fish)>16]
        return len(columns)>20 and bool((abs(row[columns].astype(int)-241).max(axis=1)<=12).mean()>.9)

    def compare(self,frame,spans,previous,patient):
        """Go on comparing the designs for a moment. Steering can't wait for all.

        Returns the match, whether it is about this very picture, and whether
        the comparison has finished.
        """
        began = time.perf_counter()
        fresh = self.search is None
        if fresh:
            self.search = identify_steps(frame.copy(),spans,self.checks),previous and previous.fish
        steps,fish = self.search
        match = None
        for match in steps:
            if match:
                break
            if not patient and time.perf_counter()-began>.012:
                return None,False,False
        self.search = None
        if (match and fish is not None and self.gallery is self.plain
                and abs(match[2][2]-fish)>.1*match[2][4]):
            match = None   # The fish can't be in two places.
        return match,fresh,True

    def standard_reel(self,frame,spans):
        """Settle on the common reel, whose size on the screen is known."""
        height,width = frame.shape[:2]
        row,best = round(height*.585),None
        for span in dict.fromkeys(spans):
            if not 350<=span<=width:
                continue
            reel = Gallery('Flimsy Rod')
            found = reel.measure(frame,(width-span)//2,row,span)
            if found and reel.error<14:
                # Without a score the bar matched its drawing.
                clear = reel.shape.score or 5
                if best is None or clear>best[0]:
                    best = clear,reel,span,found
                known = self.shape.width
                if known and self.shape.sure and reel.shape.width and abs(reel.shape.width-known)<.05*span:
                    # Measured well before. The marker may hide an end now.
                    reel.shape.width,reel.shape.sure = known,True
        if best:
            _,self.plain,span,found = best
            self.gallery,self.gallery_seen = self.plain,True
            self.lock = row,round(span*.041),span
            return found

    def standard_marker(self,strip,y,span):
        """Most rods share one marker. Its exact look beats a search for lines."""
        self.plain.error = None
        if self.rod and CATALOG[self.rod]['custom'] or span<350:
            return None
        found = self.plain.find_marker(strip,y,span,max(3,round(.008*span)))
        if found:
            self.plain.error = found[2]
            exact = line_core(strip[y-round(.036*span):y+round(.036*span)],[91,75,67],found[0])
            return exact if exact is not None and abs(exact-found[0])<=2 else found[0]

    def try_gallery(self,frame,start,y,h,span):
        reading = self.gallery.measure(frame,start,y,span)
        if reading:
            self.matched_art = True
            color = frame[y,round(reading[2])].astype(int).tolist()
            self.signature = dict(y=y,height=h,span=span,color=color)
        return reading

    def measure(self,frame,anchor,h,span,previous,y,start):
        self.position = y,start
        stop = start+span
        radius = round(.94*h)
        if y<radius or y+radius>len(frame):
            return None
        if self.gallery:
            result = self.try_gallery(frame,start,y,h,span)
            if result:
                self.gallery_seen = True
                return result
            if self.gallery_seen or self.checks<=30:
                # Its marker is covered. A generic search would only find
                # other lines, such as the ornaments beside the reel. Use it
                # only for a skin that never matches the rod's own artwork.
                return None
        strip = frame[y-radius:y+radius,start:stop]
        prior = [s['color'] for s in self.saved if abs(s['y']-anchor)<5 and abs(s['height']-h)<5
                 and abs(s['span']-span)<h]
        if self.rod and not CATALOG[self.rod]['custom']:
            prior.append([91,75,67])
        # An off-bar marker can have almost no contrast against the lane.
        # Prefer the last confirmed marker colour while the same reel is up.
        last = previous.fish-start if previous else None
        fish = self.standard_marker(frame[:,start:stop],y,span)
        if fish is None and self.last_color is not None:
            fish = line_core(strip,self.last_color,last)
        if fish is None:
            fish = find_line(strip,h,prior)
        if fish is None:
            for color in prior:
                fish = line_core(strip,color,last)
                if fish is not None:
                    break
        if fish is None:
            return None
        half = round(h*.45)
        band = frame[y-half:y+half,start:stop]
        found = self.shape.locate(frame[:,start:stop],y,span,fish,round(11*span/780),
                                  .3 if self.expected is None else self.expected)
        if found:
            self.matched_art = True
            left,right,_ = found
            color = np.median(strip[:,round(fish)],axis=0).astype(int).tolist()
            self.last_color = self.last_color or color
            self.signature = dict(y=y,height=h,span=span,color=color)
            return start+left,start+right,start+fish,y,span,start
        # A standard reel has a light solid fill. Its outlined marker and
        # the arrows can both look like independent full-height edges.
        white = cv.inRange(band,(230,230,230),(252,252,252))
        bar = (fill_bounds(white>0,fish,max(5,round(h*1.1))) or
               gradient_bounds(band,h,fish) or find_bar(band,h,fish,previous,start,self.expected))
        if not bar:
            return None
        color = np.median(strip[:,round(fish)],axis=0).astype(int).tolist()
        if self.last_color is not None and previous:
            # A bright slash across the middle can dominate the median.
            # Retain the confirmed ink if both ends are still visible.
            core = strip[:,round(fish)].astype(int)
            visible = np.max(abs(core-self.last_color),axis=1)<=15
            tip = max(1,len(core)//5)
            if visible[:tip].mean()>.45 and visible[-tip:].mean()>.45:
                color = self.last_color
        self.last_color = color
        self.signature = dict(y=y,height=h,span=span,color=color)
        return start+bar[0],start+bar[1],start+fish,y,span,start


class ScanSession:
    """Only learn from a stable lane containing actual movement."""
    def __init__(self):
        self.samples = []

    def observe(self, signature, reading):
        if reading and reading.estimated:
            return None
        if not signature or not reading:
            self.samples.clear()
            return None
        if self.samples:
            previous = self.samples[-1][1]
            if not reading.consistent_with(previous):
                self.samples.clear()
        self.samples.append((signature,reading))
        self.samples = self.samples[-40:]
        if len(self.samples)<9:
            return None
        motion = np.ptp([(r.local_center,r.fish-(r.lane_start or 0)) for _,r in self.samples],axis=0)
        if motion.max()<max(4,reading.lane*.009):
            return None
        color = np.median([s['color'] for s,_ in self.samples],axis=0)
        row = round(float(np.median([r.y for _,r in self.samples])))
        return dict(signature,y=row,color=color.astype(int).tolist())
