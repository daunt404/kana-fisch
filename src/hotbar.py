# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Check Fisch's numbered hotbar before toggling the rod in slot 1."""
import numpy as np
import cv2 as cv
from collections import deque
from functools import lru_cache
from itertools import chain
from pathlib import Path

from tracker import prompts

# Seconds to wait for a readable hotbar before casting without that check.
UNREADABLE_LIMIT = 4


def strip(height):
    """How many rows from the bottom of the window hold the largest slots."""
    return min(height,200)


def find_slots(steps):
    """Where the equal, evenly spaced and centred slots on one line may be: the center of the first,
    their distance and how many, given how much the color changes between the line's pixels."""
    # Look for level stretches of any color: the narrow gaps between slots
    # show the scenery, which can be as white or dark as the borders.
    level = np.zeros(len(steps)+2,bool)
    level[1:-1] = steps<=3
    runs = np.flatnonzero(level[1:]!=level[:-1]).reshape(-1,2)
    lengths = runs[:,1]-runs[:,0]
    runs = runs[(lengths>=25) & (lengths<190)]
    if len(runs)<2:
        return
    lengths = runs[:,1]-runs[:,0]
    paired = (runs[1:,0]-runs[:-1,1]<=np.maximum(8,lengths[1:]//12)) & (abs(np.diff(lengths))<=4)
    centers = runs.mean(axis=1)+.5
    gaps = np.diff(centers)
    # Stripes in the scenery are as evenly spaced, and can outnumber the slots.
    left = paired & (gaps>=37.5)
    while left.any():
        pitch = round(float(np.median(gaps[left])))
        near = paired & (abs(gaps-pitch)<=2)
        if not (near & left).any():   # Between two kinds.
            pitch = round(float(gaps[left][0]))
            near = paired & (abs(gaps-pitch)<=2)
        left &= ~near
        chains = np.flatnonzero(np.diff(np.r_[False,near,False])).reshape(-1,2)
        every = centers[np.r_[near,False] | np.r_[False,near]]
        for some in [every]+[centers[a:b+1] for a,b in chains if len(chains)>1]:
            found = centred(some,pitch,len(steps)+1)
            if found:
                yield found


def centred(centers, pitch, width):
    """The first center, the distance and the number of slots if these can be the hotbar's."""
    # A selected slot at either end can blend into white scenery. The bar is
    # centred, so one missing slot shows up as half a slot of imbalance.
    missing = round((centers[0]+centers[-1]-width)/pitch)
    if missing not in (-1,0,1) or abs(centers[0]+centers[-1]-width-missing*pitch)>5:
        return
    # The slots stand on whole pixels, but their distance need not be whole.
    order = np.round((centers-centers[0])/pitch)
    exact = (centers[-1]-centers[0])/order[-1]
    if abs(exact-pitch)<.2:
        exact = pitch
    first = np.median(centers-exact*order)-exact*(missing==1)
    count = round((centers[-1]-first)/pitch)+1+(missing==-1)
    if count>=3:
        return first,pitch,count


def framed(image, x, y, size):
    """Whether a selected slot's thin bright line, which may be fading, stands near this place."""
    area = image[y-size+1:y+1:3,max(0,x-size//3):x+size//2].min(axis=2)
    # What at least four fifths of each column reach.
    line = np.partition(area,len(area)//5,axis=0)[len(area)//5].astype(np.int16)
    return bool((line[2:-2]-np.maximum(line[:-4],line[4:])>=45).any())


def lined(slot, pad):
    """Whether the bottom line differs from what is above, unlike in mere scenery."""
    line,inside = slot[-1,pad:-pad].astype(np.int16),slot[-5,pad:-pad]
    return (abs(line-inside).max(axis=1)>3).mean()>.5


def read_slot(image):
    """Find the first numbered slot and return its selection state and pixels."""
    # The bar can grow or shrink as tools come and go. Lines inside the slots
    # still show them when the scenery hides the gaps in the bottom border.
    width = image.shape[1]
    # Slots and all that belongs to them grow together. The largest end 7 rows
    # above the bottom.
    rows = image[-14:]
    steps = cv.absdiff(rows[:,1:],rows[:,:-1]).max(axis=2)
    tried = set()
    for first,pitch,count in chain.from_iterable(map(find_slots,steps[::-1])):
        # One line may show only the middle slots, so try the widest bar first.
        # The gap between two slots is wider where the game shows everything larger.
        for k in range(max(0,(10-count)//2),-1,-1):
            for size in range(pitch-1,pitch-max(4,pitch//26),-1):
                x = round(first-k*pitch-size/2)
                wide = count+2*k
                place = x,size,pitch,wide
                if place in tried or x<pitch-size or x+wide*pitch>width or pitch>len(image):
                    continue
                tried.add(place)
                found = read_first(image,steps,*place)
                if found:
                    return found
    return None,None


def read_first(image, steps, x, size, pitch, count):
    """The state and pixels of slot 1 if it is in this place."""
    height = len(image)
    # Require the number and three matching borders. During transitions
    # the hotbar may be covered, faded out or completely hidden.
    pad,thin = max(3,pitch//10),max(1,pitch//50)
    smooth = (steps[:,x+pad:x+size-pad-1]<=16).mean(axis=1)>=.8
    for y in np.flatnonzero(smooth)[::-1]+height-len(steps):
        if y<max(height-max(9,pitch//14),size-1):
            break
        slot = image[y-size+1:y+1,x:x+size]
        if not lined(slot,pad):
            continue
        borders = np.stack((slot[pad:-pad:thin,0],slot[pad:-pad:thin,-1],slot[-1,pad:-pad:thin])).astype(np.int16)
        color = np.median(borders,axis=(0,1))
        left,right,base = (abs(borders-color).max(axis=2)<=8).mean(axis=1)
        if base<=.9 or min(left,right)<=.8 or np.ptp(color)>12:
            continue
        # Compare with the other slots, at most one of which is selected.
        others = image[y,x+pitch:x+count*pitch].reshape(count-1,pitch,3)[:,pad:-pad:thin]
        plain = min(np.median(others,axis=1),key=sum)
        if plain.max()>=110:
            continue
        selected = bool(color.min()>=225)
        if not selected:
            # A bright line just inside means these borders are really the
            # scenery, and one just outside that they are the slot's inside.
            inner = slot[pad:-pad,[1,2,-3,-2]].min(axis=2)>=225
            columns = x+np.arange(count)[:,None]*pitch+np.arange(size-pitch,0)
            gaps = (image[y-size+1+pad:y+1-pad:thin,columns].min(axis=3)>=200).mean(axis=0)>.8
            gaps[1,-1] = False   # Slot 2 may stand a pixel closer.
            outer = gaps[:2].any(axis=0) & ~gaps[2:].any(axis=0)
            if (abs(color-plain).max()>12 or inner.mean(axis=0).max()>.8 or outer.any()
                    or framed(image,x,y,size)):
                continue
        # Another slot beyond the last one means this is only the middle
        # of a bar whose first slots are covered.
        beyond = image[y-size+1:y+1,x+count*pitch:x+count*pitch+size].astype(np.int16)
        if beyond.shape==slot.shape and beyond.std()>6:
            edge = beyond[-1,pad:-pad]
            alike = (abs(edge-plain).max(axis=1)<=8).mean()>.8 or (edge>=225).mean()>.8
            if alike and lined(beyond,pad):
                continue
        # Slot 1 has a vertical stroke. A partially covered row beginning
        # at slot 2 must never trigger a toggle.
        digit = slot[2:pitch//5+1,2:pitch//5].min(axis=2)
        # It can be drawn paler, spread over two columns.
        stroke = (digit>max(115,np.median(digit)+40)) & (digit<240)
        if stroke.sum(axis=0).max()>=max(4,pitch//11+pitch//80):
            return selected,slot


def rod_equipped(image):
    """True for selected, False for unselected, None for an unreadable slot."""
    return read_slot(image)[0]


@lru_cache(maxsize=1)
def black_fairy_name():
    return cv.imread(str(Path(__file__).with_name('black-fairy-name.png')),cv.IMREAD_GRAYSCALE)


def identify_rod(slot):
    # The rod name is in white beneath the colored enchantment and title.
    # Match the name, so the same title on another rod can't trigger this.
    name = black_fairy_name()
    if name is None:
        return None
    label = slot[slot.shape[0]//3:-3,2:-2].min(axis=2)
    scale = 68 / slot.shape[1]
    label = cv.resize(label,None,fx=scale,fy=scale)
    mask = np.uint8(label>155)*255
    if mask.shape[0]>=name.shape[0] and mask.shape[1]>=name.shape[1]:
        scores = cv.matchTemplate(mask,name,cv.TM_CCOEFF_NORMED)
        if scores.max()>=.78:
            return 'Black Fairy'
    # Where everything is larger, a longer title pushes it onto two lines.
    label = slot[slot.shape[0]//3:-3,2:-2].min(axis=2).astype(np.float32)
    label = cv.resize(label,None,fx=84/slot.shape[1],fy=84/slot.shape[1])
    if all(cv.matchTemplate(label,prompts()[word],cv.TM_CCOEFF_NORMED).max()>=.75 for word in ('black','fairy')):
        return 'Black Fairy'


def detail(gray):
    """The thin lines and letters, without the brightness around them."""
    return cv.subtract(gray,cv.blur(gray,(5,5)),dtype=cv.CV_16S)


class HotbarMemory:
    """How this player's hotbar looks, learned from their own screen, so no font matters.

    It is the detail that stayed the same in the pictures before a reel and
    is missing during it.
    """
    def __init__(self):
        self.pictures = deque(maxlen=6)
        self.bands = []
        self.fresh = False

    def see(self, strip, now):
        """A picture while no reel is up."""
        self.fresh = False
        if isinstance(strip,np.ndarray):   # The tests' stand-in camera takes no real pictures.
            self.pictures.append((now,cv.cvtColor(strip,cv.COLOR_BGR2GRAY)))

    def learn(self, strip, noticed):
        """A picture of a reel first noticed at `noticed`. One success per reel."""
        # The game hides the hotbar shortly before a reel.
        idle = [detail(gray) for then,gray in self.pictures if then<noticed-1]
        if self.fresh or len(idle)<2:
            return
        # Only the few pixels with detail, which makes all this quick.
        spots = np.flatnonzero(abs(idle[0])>=30)
        first = idle[0].ravel()[spots].astype(np.float32)
        size = abs(first)
        keep = np.ones(len(spots),bool)
        for other in idle[1:]:
            keep &= abs(other.ravel()[spots]-first)<=.4*size
        # Scenery seen through the slots only gets stronger when they go.
        reel = detail(cv.cvtColor(strip,cv.COLOR_BGR2GRAY))
        keep &= reel.ravel()[spots]*np.sign(first)<.35*size
        spots,first = spots[keep],first[keep]
        if len(spots)<1000:
            return
        # New items can move the slots, but not the lettering above them. So
        # each level band counts for itself.
        bands = []
        height,width = reel.shape
        for bottom in range(height,0,-40):
            low,high = np.searchsorted(spots,(max(0,bottom-40)*width,bottom*width))
            if high-low>=200:
                values = first[low:high]-first[low:high].mean()
                bands.append((spots[low:high],values/np.linalg.norm(values)))
        if bands:
            self.bands,self.fresh = bands,True

    def back(self, strip):
        """Whether the learned hotbar shows. Measured: under .2 during reels, over .9 without."""
        if not self.bands:
            return False
        now = detail(cv.cvtColor(strip,cv.COLOR_BGR2GRAY)).ravel()
        for where,values in self.bands:
            seen = now.take(where).astype(np.float32)
            seen -= seen.mean()
            if values@seen>.6*np.linalg.norm(seen):
                return True
        return False


class RodGuard:
    def __init__(self, verified=False):
        self.next_check = 0
        self.retry_at = 0
        self.attempts = 0
        self.missing = 0
        self.unread_since = None
        self.status = None
        self.verified = verified
        self.rod_name = None
        self.slot_visible = False
        self.unrecognized = 0

    def check(self, now, capture, press):
        if now < self.next_check:
            return self.status
        self.next_check = now + .10
        selected,slot = read_slot(capture.grab())
        if selected and self.verified:
            self.next_check = now + .20   # All is well. Look less often.
        self.slot_visible = slot is not None
        if slot is not None:
            self.unread_since = None
        elif self.unread_since is None:
            self.unread_since = now
        if slot is not None:
            name = identify_rod(slot)
            # Keep the last name across single obscured frames. Confirm a
            # changed label before discarding the prior reading.
            self.unrecognized = 0 if name else self.unrecognized+1
            if name or self.unrecognized>=3:
                self.rod_name = name
        if selected is True:
            self.attempts = self.missing = 0
            self.retry_at = 0
            self.verified = True
            self.status = None
        elif selected is None:
            self.missing = 0
            # A hidden hotbar is normal during fishing. Never toggle blind,
            # but fish on if the slots stay unreadable.
            unread = now-self.unread_since>=UNREADABLE_LIMIT
            self.status = None if self.verified or unread else 'Waiting for slot 1'
        else:
            self.missing += 1
            self.status = 'Checking rod'
            if self.missing >= 3 and now >= self.retry_at:
                self.verified = False
                if self.attempts >= 3:
                    raise InterruptedError('Could not equip slot 1. Check the hotbar and start again.')
                if press():
                    self.attempts += 1
                    self.retry_at = now + 1.5
                    self.missing = 0
                    self.status = 'Equipping rod'
        return self.status
