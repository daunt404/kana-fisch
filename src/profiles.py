# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Offline rod catalogue and visual measurements from public reel galleries."""
import json
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

import cv2 as cv
import numpy as np

from shape import BarShape


CATALOG = json.loads(Path(__file__).with_name('rod_catalog.json').read_text(encoding='utf8'))
PREFIX = 'Wiki · '
NOTES = {
    'Milk Rod': 'The bar is a spoon. Its bowl and handle are matched.',
    'Tranquility Rod': 'Four-lane rhythm game. The horizontal reel tracker cannot play it.',
    'Remembrance': 'Follows the white fish. The dark one costs progress and is ignored.',
    'D.R.E.D.': 'Keeps the bar between both fish while they fit on it.',
    'Dreambreaker': 'Controls invert at 40% progress. Select this rod by name so steering can switch.',
    'Ancient Idol Rod': 'Progress can reverse during the curse. Watch the bar closely.',
    'Tryhard Rod': 'Needs positive Control bonuses to make the bar visible.',
    'Record Breaker': 'Special timing prompts still need your input.',
    'MiguRod': 'Counterattacks still need your input.',
    'Steampunk Rod': 'Release the kinetic meter manually.',
    'Oppressor': 'Moves the bar to where the ball lands and parries it. Minigames has a switch for that.',
    'Black Fairy': 'Times the knife by itself. Minigames has a switch for that.',
    'Stellarwave Melody': 'Handle the star prompts manually.',
    'Maelstrom': 'Tracks the horizontal bar only. Charge timing is manual.',
    'Snowman Rod': 'Tracks the horizontal bar only. Charge timing is manual.',
    'Xorcist': 'Use the secondary action manually.',
    'Requiem': 'Clicks are kept at least 0.28 s apart, since quicker ones snap the line.',
    "Pinion's Aria": 'Catches the falling notes, then returns to the fish. Minigames has a switch for that.',
    'Verdant Oath': 'Keeps the fish on the green part. Its wooden sides cost progress.',
}


def wiki_page(name):
    return 'https://fischipedia.org/wiki/'+quote(name.replace(' ','_'), safe=":'-")


def rod_name(selection):
    if selection.startswith(PREFIX) and selection[len(PREFIX):] in CATALOG:
        return selection[len(PREFIX):]


def profile_type(name):
    if name=='Tranquility Rod':
        return 'Rhythm'
    spec = CATALOG[name]
    if name in reel_art() and spec['custom']:
        return 'Gallery'
    return 'Custom · scan' if spec['custom'] else 'Standard'


def base_fraction(name):
    # Only a tie-breaker. Enchants, bait and temporary effects change width.
    return max(0.,min(1.,.30+CATALOG[name]['control']))


def row_edges(frame,start,span):
    # A one-dimensional edge histogram preserves the spacing of the
    # horizontal rims even as the bar and marker slide sideways.
    margin = round(.06*span)
    strip = frame[:,start+margin:start+span-margin:4]
    gradient = cv.absdiff(strip[2:],strip[:-2]).max(axis=2)
    return np.minimum(gradient,65).mean(axis=1).astype(np.float32)[:,None]


zoom = 1


def shown_at(size):
    """Match the pictures' sharpness to a window drawn this large, 1 being 1920 wide."""
    global zoom
    size = min(1,size)
    if size!=zoom:
        zoom = size
        for cached in (reel_art,icons,scaled_art,markers,lookalikes):
            cached.cache_clear()


def soften(patch):
    # A small window loses fine detail, and enlarging it doesn't bring it back.
    return patch if zoom==1 else cv.GaussianBlur(patch,(0,0),.45/zoom,borderType=cv.BORDER_REPLICATE)


@lru_cache(maxsize=1)
def reel_art():
    """Every known look of each reel: its marker and both ends of its bar."""
    art = {}
    with np.load(Path(__file__).with_name('reel-art.npz')) as data:
        for i,name in enumerate(data['names']):
            art.setdefault(str(name),[]).append(tuple(soften(data[f'{part}{i}']) for part in 'mlr'))
    return art


@lru_cache(maxsize=1)
def icons():
    """The picture that travels above the marker, for reels that show one."""
    with np.load(Path(__file__).with_name('reel-art.npz')) as data:
        return {str(name):soften(data[f'i{i}']) for i,name in enumerate(data['names']) if f'i{i}' in data}


@lru_cache(maxsize=256)
def scaled_art(name,span):
    if span==780:
        return reel_art()[name]
    scale = span/780
    def fit(patch):
        # Odd widths keep a marker centered on one column.
        odd = patch.shape[1]%2
        width = max(4,2*round((patch.shape[1]-odd)*scale/2))+odd
        height = max(4,2*round(patch.shape[0]*scale/2))
        return cv.resize(patch,(width,height),interpolation=cv.INTER_AREA)
    return [tuple(map(fit,look)) for look in reel_art()[name]]


def scaled_width(width,span):
    return max(4,2*round((width-1)*span/1560))+1


@lru_cache(maxsize=256)
def markers(name,span):
    """The different appearances of the fish marker, without repeats."""
    unique = []
    for marker,_,_ in scaled_art(name,span):
        if not any(np.array_equal(marker,other) for other in unique):
            unique.append(marker)
            # The outline of a marker is see-through on some backgrounds.
            trim = round(marker.shape[1]*.18)
            if marker.shape[1]==scaled_width(11,span):
                unique.append(marker[:,trim:-trim])
            elif zoom<1 and marker.shape[1]<=scaled_width(7,span):
                # In a small window the edges of a thin line are washed out.
                unique.append(marker[:,1:-1])
    return unique


def strongest(image):
    """The largest of the three colors of each pixel."""
    blue,green,red = cv.split(image)
    return cv.max(cv.max(blue,green),red)


def lines(image):
    """One row for each color of each line, so that every column is a vector."""
    return np.float32(image).transpose(0,2,1).reshape(-1,image.shape[1])


class Line:
    """Compares patches with every place along a strip as high as they are."""
    def __init__(self,strip,pad=0):
        self.pad = pad
        self.columns = lines(cv.copyMakeBorder(strip,0,0,pad,pad,cv.BORDER_REPLICATE) if pad else strip)
        squares = np.einsum('ij,ij->j',self.columns,self.columns)
        self.energy = np.concatenate(([0.],np.cumsum(squares,dtype=np.float64)))
        self.patch = None

    def errors(self,patch,first,last,before,count):
        """Root mean square difference of these columns of a patch, whose first one
        is `before` columns left of the place."""
        if patch is not self.patch:
            # Good for all parts of the same patch.
            self.patch,self.product = patch,patch.T@self.columns
        wide,start = last-first,self.pad-before
        down,across = self.product.strides
        shared = np.lib.stride_tricks.as_strided(self.product[first:,start:],(wide,count),(down+across,across)).sum(axis=0)
        piece = patch[:,first:last]
        square = (self.energy[start+wide:start+wide+count]-self.energy[start:start+count]
                  -2.*shared+(piece*piece).sum(dtype=np.float64))
        return np.sqrt(np.maximum(square/piece.size,0)).astype(np.float32)


def color_error(area,patch):
    """Root mean square color difference at every position of a patch.

    Every other row is enough. Positions are two rows apart.
    """
    area,patch = area[::2].copy(),patch[::2].copy()
    if len(area)==len(patch):
        # Positions along one line only. Multiplying matrices is twice as fast then.
        wide = patch.shape[1]
        return Line(area).errors(lines(patch),0,wide,0,area.shape[1]-wide+1)[None]
    square = cv.matchTemplate(area,patch,cv.TM_SQDIFF)/patch.size
    return np.sqrt(np.maximum(square,0))


traits = {}


def end_traits(outside,patch):
    """What doesn't change about the drawing of an end: whether it is too faint, whether
    it is more than a plain fill, and its columns for comparing."""
    known = traits.get(id(patch))
    if known and known[0] is patch:
        return known[1]
    blank = patch[:,:1] if outside=='left' else patch[:,-1:]
    faint = np.sqrt(np.mean((patch.astype(np.float32)-blank)**2))<9
    width,reach = patch.shape[1],patch.shape[1]//3
    inside = patch[:,reach:] if outside=='left' else patch[:,:width-reach]
    inside = inside.astype(np.float32)
    shift = max(1,reach//2)
    unique = np.sqrt(np.mean((inside[:,shift:]-inside[:,:-shift])**2))>10
    if len(traits)>600:
        traits.clear()
    traits[id(patch)] = patch,(faint,unique,lines(patch[::2]))
    return traits[id(patch)][1]


def black(marker):
    return np.sqrt(np.mean(marker.astype(np.float32)**2))<10


def visible_only(errors,area,marker):
    """In a dark place everything matches a black marker.

    It is only there if something lighter lies on both sides of it.
    """
    if not black(marker):
        return errors
    light = cv.reduce(strongest(area),0,cv.REDUCE_AVG,dtype=cv.CV_64F)[0]
    wide,places = marker.shape[1],np.arange(errors.shape[1])
    left,right = light[np.maximum(0,places-3)],light[np.minimum(len(light)-1,places+wide+2)]
    return np.where(np.minimum(left,right)>20,errors,99.)


def lit_error(area,patch,light):
    """The color error if up to a third of the light behind shines through.

    Solves for the share that fits best, and charges a little for it.
    """
    area,patch = area[::2].astype(np.float32),patch[::2].astype(np.float32)
    square = cv.matchTemplate(area,patch,cv.TM_SQDIFF)
    rows,columns = square.shape
    def total(values):
        size = patch.shape[1::-1]
        return cv.boxFilter(values,-1,size,anchor=(0,0),normalize=False)[:rows,:columns]
    own,ink = (patch**2).sum(),patch.sum(axis=(0,1))
    shared = (total(cv.transform(area**2,np.ones((1,3))))+own-square)/2
    toward = (total(area)*light).sum(axis=2)-light@ink-shared+own
    whole = len(patch)*patch.shape[1]*(light**2).sum(axis=2)-2*light@ink+own
    share = np.clip(toward/np.maximum(whole,1),0,.33)
    square = square-2*share*toward+share**2*whole
    return np.sqrt(np.maximum(square,0)/patch.size)+20*share


def scenery(strip,y,span):
    """The light behind each column, seen just above and below the reel.

    None if it is too dark to change the look of anything.
    """
    near,far = round(.045*span),round(.058*span)
    if y-far<0 or y+far>len(strip):
        return None
    # The icon of the fish covers one side.
    above,below = (cv.reduce(rows,0,cv.REDUCE_AVG) for rows in (strip[y-far:y-near],strip[y+near:y+far]))
    # Taking out too much would paint a dark line along the edge of a shadow.
    light = cv.erode(cv.max(above,below),np.ones((1,31))).astype(np.float32)
    return light if light.max()>=150 else None


class Gallery:
    """Match a reel by its real artwork: the marker and the two ends of the bar.

    The bar stretches with Control, but its ends keep their look. Matching
    them works for transparent, dark and patterned bars alike.
    """
    # Color error allowed for the scenery that shines through the reel.
    LIMIT = 24
    VAGUE = 20   # Not enough to start with.
    # Below this error the drawn ends of the bar are beyond doubt. The spoon of
    # the Milk Rod has no upright ends, so its drawing is all there is.
    SURE = {'Milk Rod':20}

    def __init__(self,name):
        self.name = name
        self.expected = base_fraction(name)
        visual = CATALOG[name].get('visual')
        self.rims = np.array(visual['rims'],np.float32)[:,None] if visual else None
        self.width = None
        self.left = None
        self.fish = None
        self.when = 0.   # The last look.
        self.daylight = True   # Whether scenery may shine through the marker.
        self.look = 0
        self.nudge = self.turn = self.lost = 0
        self.error = self.bar_error = None
        # Losing a perfect catch or a note changes the width of these at once.
        self.shape = BarShape(name=='Verdant Oath',4 if name in ('Castbound',"Pinion's Aria") else 15)
        self.held = False   # The marker is covered and its place assumed.
        self.drift = 0   # How far the fish moves from one look to the next.
        self.doubt = None   # An unlikely match and how often it came back.
        self.drop = 0   # Rows between the track's center and the marker's.

    def row(self,frame,start,y,span):
        if self.rims is None:
            return None
        radius = round(.042*span)
        shift = round(.035*span)
        top,bottom = y-radius-shift-1,y+radius+shift+2
        if top<0 or bottom>len(frame):
            return None
        edges = row_edges(frame[top:bottom],start,span)
        pattern = cv.resize(self.rims,(1,radius*2+1))
        scores = cv.matchTemplate(edges,pattern,cv.TM_CCOEFF_NORMED)[:,0]
        peak = int(scores.argmax())
        if scores[peak]>.63:
            return y+peak-shift

    def find_marker(self,strip,y,width,slack,span=None):
        """Return the marker's column, row and color error."""
        span = span or width
        tall = max(len(m) for m in markers(self.name,span))//2+slack+1
        top = max(0,y-tall)
        area = strip[top:y+tall]
        found = self.match_marker(area,y-top,width,slack,span)
        # Daylight shines through some markers and their gaps. Allow for it if
        # nothing fits well, but not in rows the reel hardly ever visits.
        poor = not found or self.fish is None and found[2]>self.VAGUE
        light = scenery(strip,y,span) if poor and self.daylight and slack<=.01*span else None
        if light is not None:
            lit = self.match_marker(area,y-top,width,slack,span,light)
            # It must stick out of the track and block the daylight there.
            near,far = round(.028*span),round(.033*span)
            def blocks(rows):
                return (abs(rows-light[0,lit[0]]).max(axis=1)>25).mean()>=.5
            if (lit and lit[2]<(8 if self.fish is None else 12)
                    and blocks(area[lit[1]-far:lit[1]-near,lit[0]]) and blocks(area[lit[1]+near:lit[1]+far,lit[0]])):
                # Never beyond doubt: daylight also fills the gaps between teeth.
                found = *lit[:2],max(8.,lit[2])
        return found and (found[0],top+found[1],found[2])

    def match_marker(self,strip,y,width,slack,span,light=None):
        best = None
        for marker in markers(self.name,span):
            if light is not None:
                # Beyond the track daylight fills every gap in the drawing.
                spare = max(0,len(marker)//2-round(.026*span))
                marker = marker[spare:len(marker)-spare]
            height,thick = marker.shape[:2]
            detailed = thick>.018*span
            # The error skips every other row. That blurs a marker with small
            # details, which needs a look at the rows in between as well.
            for nudge in (0,1) if detailed else (0,):
                top = y-height//2-slack+nudge
                if top<0 or y+height//2+slack+nudge>len(strip):
                    return best
                padded = cv.copyMakeBorder(strip[top:y+height//2+slack+nudge],0,0,thick//2,thick//2,cv.BORDER_REPLICATE)
                errors = color_error(padded,marker) if light is None else lit_error(padded,marker,light)
                errors = visible_only(errors,padded,marker)
                columns = errors.min(axis=0)
                x = int(columns.argmin())
                # It must stand out from everything else along the track.
                away = columns[abs(np.arange(width)-x)>thick*2]
                if columns[x]>self.LIMIT or not len(away) or columns[x]>.72*np.percentile(away,5)+1:
                    continue
                error = float(columns[x])
                if detailed and error<.4*np.percentile(away,5):
                    error = min(error,7.)   # Too detailed to be anything else.
                if best is None or error<best[2]:
                    best = x,y-slack+nudge+2*int(errors[:,x].argmin()),error
        return best

    def find_icon(self,strip,y,span):
        """The icon rides well above the bar, clear of anything biting it."""
        icon = icons().get(self.name)
        if icon is None:
            return None
        scale = span/780
        if scale!=1:
            icon = cv.resize(icon,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
        height,width = icon.shape[:2]
        slack,reach = 3,round(.08*span)
        top = y-round(101*scale)-slack
        left = self.fish-width//2-reach
        lo = max(0,left)
        area = strip[max(0,top):top+height+2*slack,lo:max(lo,self.fish+width//2+reach+1)]
        if top<0 or area.shape[0]<height or area.shape[1]<width+8:
            return None
        mask = (icon[:,:,3]>127).astype(np.uint8)
        square = cv.matchTemplate(area,icon[:,:,:3],cv.TM_SQDIFF,mask=cv.merge([mask]*3))
        errors = np.sqrt(np.maximum(square.min(axis=0),0)/(3*mask.sum()))
        x = int(errors.argmin())
        if errors[x]>30:
            return None
        return lo+x+width//2

    def uncovered_marker(self,strip,y,span):
        """Find a partly covered marker by the pixels still in view."""
        # A black core could be anywhere in the dark, so go by its outline.
        shown = [m for m in markers(self.name,span) if not black(m)]
        if not shown:
            return None
        marker = shown[-1].astype(np.int16)
        height,thick = marker.shape[:2]
        top = y-height//2
        if top<0 or top+height>len(strip):
            return None
        icon = self.find_icon(strip,y,span)
        if icon is not None:
            return icon,y,12.
        def search(lo,hi,shifts,enough):
            lo,hi = max(0,lo-thick//2),min(span,hi+thick//2+1)
            best = None
            for shift in shifts:
                if hi-lo<2*thick or top+shift<0 or top+shift+height>len(strip):
                    continue
                area = strip[top+shift:top+shift+height:2,lo:hi].astype(np.int16)
                windows = np.lib.stride_tricks.sliding_window_view(area,thick,axis=1)
                close = np.abs(windows-marker[::2].transpose(0,2,1)[:,None])<tolerance
                clear = close[:,:,0] & close[:,:,1] & close[:,:,2]
                shown = clear.mean(axis=(0,2))
                shown -= .15*np.minimum(1,abs(np.arange(len(shown))+lo+thick//2-self.fish)/reach)
                i = int(shown.argmax())
                away = shown[abs(np.arange(len(shown))-i)>thick]
                if best is None or shown[i]>best[0]+.02:
                    best = shown[i],i+lo+thick//2,shift,away.max() if len(away) else 0
            if best and best[0]>=max(enough,best[3]+(.04 if wide else .12)):
                return best[1],y+best[2],12.
        reach = round(.08*span)
        # Only a wide marker is distinctive enough to look for everywhere.
        wide = thick>.018*span
        tolerance = 40 if wide else 26
        found = search(self.fish-reach,self.fish+reach,[self.drop+n for n in ((0,-1,1,-2,2,-3,3,-5,5,7,9) if wide else (0,-1,1,-2,2,-3,3))],.30)
        return found or (search(0,span,(self.drop,self.drop-2,self.drop+2),.36) if wide else None)

    def pair(self,strip,y,span,fish,width):
        """D.R.E.D. has two fish and pays most with both on the bar."""
        second = 'D.R.E.D. (second fish)'
        if self.name!='D.R.E.D.' or second not in reel_art():
            return fish
        self.name = second
        found = self.find_marker(strip,y,span,3)
        self.name = 'D.R.E.D.'
        if found and abs(found[0]-fish)<width*.95:
            return (found[0]+fish)/2
        return fish

    def line(self,strip,y,span):
        found = self.find_marker(strip,y,span,max(3,round(.008*span)))
        return found and found[0]

    def end_errors(self,line,patch,outside,span,fish):
        """Error of one bar end at every column, reading around the marker."""
        faint,unique,columns_of_patch = end_traits(outside,patch)
        # Some ends fade into the track and cannot be told apart from it.
        if faint:
            return None
        width = patch.shape[1]
        reach = width//3
        half = markers(self.name,span)[0].shape[1]//2+2
        columns = np.arange(span+1)
        def errors(before,after):
            """Compare columns from `before` outside the end to `after` inside."""
            if outside=='left':
                first,last = reach-before,reach+after
            else:
                first,last = width-reach-after,width-reach+before
                before,after = after,before
            hidden = (fish+half>columns-before)&(fish-half<columns+after)
            return np.where(hidden,np.inf,line.errors(columns_of_patch,first,last,before,span+1))
        # Many tracks have a pattern that stays put while the bar slides over
        # it. The bar's own columns then count for more than the surroundings.
        whole = errors(reach,width-reach)
        # A plain fill looks alike everywhere, so it needs a rim of the track.
        own = errors(0 if unique else max(1,reach//4),width-reach)+7
        part = errors(reach,max(3,round(width*.6)-reach))+1
        return np.minimum(np.minimum(whole,own),part)

    def candidates(self,errors):
        if errors is None:
            return []
        limit = min(self.LIMIT,.62*float(np.median(errors[np.isfinite(errors)])))
        errors,found = errors.copy(),[]
        for _ in range(5):
            x = int(errors.argmin())
            if errors[x]>limit:
                break
            found.append((float(errors[x]),x))
            errors[max(0,x-4):x+5] = np.inf
        return found

    def bounds(self,strip,y,span,fish):
        """Measure the bar in whichever look fits it best right now."""
        best = None
        known = self.width
        looks = [(i,look) for i,look in enumerate(scaled_art(self.name,span))
                 if not i or not np.array_equal(look[1],scaled_art(self.name,span)[i-1][1])]
        # Start with the look that fit last time.
        for i,(_,first,last) in sorted(looks,key=lambda item:item[0]!=self.look):
            self.width = known
            bar = self.pair_ends(strip,y,span,fish,first,last)
            if bar and (best is None or self.error<best[0]):
                best = self.error,self.width,bar,i
                if self.error<9:
                    break
        self.width = known
        bar = None
        if best:
            self.error,self.width,bar,self.look = best
        self.left = bar[0] if bar else None
        return bar

    def pair_ends(self,strip,y,span,fish,first,last):
        half = len(first)//2
        if y<half or y+half>len(strip):
            return None
        band = strip[y-half:y-half+len(first)]
        line = Line(band[::2],max(first.shape[1],last.shape[1]))
        left_errors = self.end_errors(line,first,'left',span,fish)
        right_errors = self.end_errors(line,last,'right',span,fish)
        lefts,rights = self.candidates(left_errors),self.candidates(right_errors)
        options = []
        width = self.width
        if not width and abs(fish-span/2)<span*.012:
            # A reel opens with the bar in the middle, which gives its width
            # away even if only one end is clear.
            middle = [2*abs(span/2-x) for _,x in lefts[:1]+rights[:1]]
            width = round(middle[0]) if middle and .05*span<=middle[0]<=.985*span else None
        for a,x in lefts:
            for b,z in rights:
                if not .05*span<=z-x<=.985*span:
                    continue
                if width:
                    change = abs(z-x-width)
                    penalty = min(30,.8*change)+(4 if change>span*.008 else 0)
                else:
                    penalty = 12*abs((z-x)/span-self.expected)
                options.append((a+b+penalty,x,z,(a+b)/2))
        if width:
            # The marker or an effect may hide one end. The other end and the
            # known width still place the bar.
            def expect(errors,x):
                if not -4<=x<=span+4:
                    return None
                if errors is None:
                    return 14.
                x = min(span,max(0,x))
                nearby = float(errors[max(0,x-2):x+3].min())
                return 14. if np.isinf(nearby) else min(30.,nearby)
            for a,x in lefts:
                b = expect(right_errors,x+width)
                if b is not None:
                    options.append((a+b,x,x+width,(a+b)/2))
            for b,z in rights:
                a = expect(left_errors,z-width)
                if a is not None:
                    options.append((a+b,z-width,z,(a+b)/2))
        if not options:
            return None
        if self.left is not None:
            # Between equal matches, the bar is where it was a moment ago.
            options = [(cost+min(8,.05*abs(x-self.left)),x,z,error) for cost,x,z,error in options]
        cost,x,z,self.error = min(options)
        if cost>2*self.LIMIT:
            return None
        self.width = z-x
        return max(0,x),min(span,z)

    def measure(self,frame,start,y,span,art=False):
        if start<0 or start+span>frame.shape[1] or min(y,len(frame)-y)<span*.04:
            return None
        strip = frame[:,start:start+span]
        slack = max(3,round(.008*span))
        # Leave no such freedom while choosing between all designs.
        self.daylight = not art
        now = time.perf_counter()
        leap = .02+.6*min(.045,now-self.when)
        self.when = now
        found = None
        if self.fish is not None:
            # Look around its last position before searching the whole track.
            reach = round(.2*span)
            lo = max(0,min(span-2*reach,self.fish-reach))
            found = self.find_marker(strip[:,lo:lo+2*reach],y,2*reach,slack,span)
            found = found and (found[0]+lo,*found[1:])
            if found and found[2]>=8:
                # A so-so match may be a dark gap in an effect. Ask the icon.
                icon = self.find_icon(strip,found[1],span)
                if icon is not None and abs(icon-found[0])>.01*span:
                    found = icon,found[1],12.
            found = found or self.uncovered_marker(strip,y,span)
        # The estimated row can be off while the reel shakes or slides in.
        for rows in (slack,round(.03*span)):
            found = found or self.find_marker(strip,y,span,rows)
        if (found and self.fish is not None and found[2]>=8
                and abs(found[0]-self.fish)>span*(leap+.015*self.lost)):
            # A so-so match far away is something else, such as the gap
            # between two teeth. A clean one is the fish after a real jump,
            # and so is one that keeps showing up at the same place.
            again = self.doubt and abs(found[0]-self.doubt[0])<.02*span
            self.doubt = found[0],self.doubt[1]+1 if again else 1
            if self.doubt[1]<10:
                found = None
        else:
            self.doubt = None
        # Too vague to start with, unless the bar matches its drawing.
        vague = self.fish is None and found and found[2]>self.VAGUE
        self.held = found is None
        if found is None:
            self.lost += 1
            if self.lost>20:
                self.fish = None
            if art or self.fish is None or self.lost>12:
                return None
            # An effect covers the marker. The bar still shows, so keep
            # steering toward where the fish was a moment ago.
            self.drift *= .97
            found = max(0,min(span-1,round(self.fish+self.drift))),y+self.drop,12.
        else:
            step = 0 if self.fish is None else found[0]-self.fish
            if abs(step)<.03*span:
                self.drift += .3*(step/(self.lost+1)-self.drift)
            self.lost = 0
        self.fish = found[0]
        fish,row,error = found
        if error<8:
            self.drop = row-y
        drawn = self.drawn(strip,row,span,fish)
        known = self.shape.width
        if drawn and (art or drawn[0]<self.SURE.get(self.name,8) and
                      (not known or abs(drawn[1][1]-drawn[1][0]-known)<=.03*span)):
            self.bar_error,(left,right),row = drawn
            self.shape.matched(left,right)
            self.error = (self.bar_error+error)/2
        elif art:
            return None
        else:
            if vague:
                self.fish = None
                return None
            # The game has recolored the bar, or an effect covers it.
            hint = drawn and (drawn[1],max(0,min(1,(14-drawn[0])/5)))
            bar = self.shape.locate(strip,row,span,fish,markers(self.name,span)[0].shape[1],self.expected,hint)
            if not bar:
                return None
            left,right,row = bar
            self.error = error
        return start+left,start+right,start+self.pair(strip,row,span,fish,right-left),row,span,start

    def drawn(self,strip,row,span,fish):
        """Match the ends of the bar as (error, bar, row)."""
        # A plain marker cannot tell the exact row, but a patterned bar needs it.
        best = None
        state = self.width,self.left,self.look
        self.turn += 1
        nudges = sorted((-1,0,1),key=lambda n:abs(n-self.nudge))
        if self.turn>3 and self.turn%16:
            nudges = nudges[:1]   # The offset is settled. Check it now and then.
        for nudge in nudges:
            self.width,self.left,self.look = state
            bar = self.bounds(strip,row+nudge,span,fish)
            if bar and (best is None or self.error<best[0]):
                best = self.error,bar,(self.width,self.left,self.look),nudge
                if self.error<6:
                    break
        self.width,self.left,self.look = best[2] if best else state
        if best:
            self.nudge = best[3]
            return best[0],best[1],row+self.nudge


@lru_cache(maxsize=1)
def designs():
    return tuple(name for name in reel_art() if name in CATALOG)


def center_errors(frame,span):
    """How well each design's marker fits near the middle, where reels open.

    Yields None between designs, and the sorted list at the end.
    """
    height,width = frame.shape[:2]
    y,x = round(height*.585),width//2
    slack,reach = round(.018*span),round(.06*span)
    found = []
    for name in designs():
        yield
        # The solid core alone is enough to shortlist a design.
        known = markers(name,span)
        thin = min(m.shape[1] for m in known)
        for marker in [m for m in known if m.shape[1]==thin]:
            tall,wide = marker.shape[:2]
            top,left = y-tall//2-slack,x-wide//2-reach
            if top<0 or left<0 or top+tall+2*slack>height:
                continue
            area = frame[top:top+tall+2*slack,left:left+wide+2*reach]
            errors = visible_only(color_error(area,marker),area,marker)
            error,_,(_,row),_ = cv.minMaxLoc(errors)
            found.append((error,name,y-slack+2*row))
    yield sorted(found)


@lru_cache(maxsize=1)
def lookalikes():
    """Designs with the standard marker and white bar. Only their track differs."""
    marker,first,last = reel_art()['Flimsy Rod'][0]
    middle = marker.shape[1]//2
    def same(a,b):
        return np.sqrt(np.mean((a.astype(np.float32)-b)**2))<12
    return {name for name in designs() for m,a,b in reel_art()[name][:1]
            if same(m[:,m.shape[1]//2-2:m.shape[1]//2+3],marker[:,middle-2:middle+3])
            and same(a[:,10:],first[:,10:]) and same(b[:,:14],last[:,:14])}


def identify_gallery(frame,spans,turn=0,others=6):
    """Measure the reel with every design whose marker fits. The best artwork wins."""
    found = None
    for found in identify_steps(frame,spans,turn,others):
        pass
    return found


def identify_steps(frame,spans,turn=0,others=6):
    """The same in small steps, since it takes a slow PC up to a second.

    Yields None after each step and the answer at the very end.
    """
    best = None
    y = round(frame.shape[0]*.585)
    for span in dict.fromkeys(spans):
        start = (frame.shape[1]-span)//2
        if start<0 or span<350:
            continue
        common = Gallery('Flimsy Rod')
        if common.measure(frame,start,y,span,True) and common.error<2.5:
            yield None   # Clearly the common reel. No design could beat it.
            return
        # Many designs share a marker, so this list can be long. It is empty
        # while no reel is on screen, which keeps waiting for a bite cheap.
        for near in center_errors(frame,span):
            yield None
        likely = [(name,row) for error,name,row in near[:18] if error<Gallery.LIMIT]
        # The fish may already be elsewhere. Search the whole track for a
        # few designs at a time, so that no frame takes long.
        names = designs()
        likely += [(names[(turn*others+i)%len(names)],y) for i in range(others)]
        for name,row in dict.fromkeys(likely):
            yield None
            gallery = Gallery(name)
            result = gallery.measure(frame,start,row,span,True)
            if result and name in lookalikes() and gallery.bar_error>=6:
                result = None
            if not result or gallery.error>=16:
                continue
            # A bar can be wider than the rod's own Control allows, thanks to
            # bait and enchants, but hardly ever much narrower.
            narrow = max(0,gallery.expected-(result[1]-result[0])/span)
            score = gallery.error+10*narrow
            if best is None or score<best[0]:
                best = score,result,gallery,(y,round(span*.041),span),(start,row,span)
    if best is None:
        yield None
        return
    _,result,gallery,geometry,place = best
    # Many rods share the standard white bar. Don't name one of them for it.
    plain = Gallery('Flimsy Rod')
    if gallery.name=='Flimsy Rod' or plain.measure(frame,*place,True) and plain.error<=gallery.error+1:
        yield None
        return
    if gallery.expected-(result[1]-result[0])/geometry[2]>.1:
        # Far too narrow, so it may be half of the bar. Go by the bar's ends.
        whole = Gallery(gallery.name)
        ends = whole.measure(frame,*place)
        if ends and whole.shape.score and ends[1]-ends[0]>result[1]-result[0]:
            gallery,result = whole,ends
    yield gallery,geometry,result
