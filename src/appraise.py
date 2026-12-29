# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Appraise the fish in hand until it has a chosen mutation.

Everything is found by reading the game's own text, so sizes don't matter.
Every try costs C$ and replaces the fish's mutation, so when a text can't be
read the macro stops rather than guesses.

Seen in the live game: the name changes .4 to .9 s after paying, and the
Appraiser's menu is back a second later, partly covering it. A note at the
lower right says "Appraised" with the OLD name, and below it what is new:
"Mutation Changed ↑ Mosaic", "Became Shiny". It lasts longer than a try.
"""
from collections import deque
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import cycle, islice
import re
import time
import unicodedata

import cv2 as cv
import numpy as np
import win32api
import win32con as con
import win32gui as gui

import words

INVENTORY,NPC = 'Inventory (gamepass)','Appraiser (NPC)'
# From fischipedia.org, December 2026: the chance of each try in percent and how
# many times the value it makes the fish worth. None where the wiki has no number.
ALWAYS = (('Shiny',1,1.85),('Sparkling',1,1.85),('Big',None,None),('Giant',None,None),
    ('Petrified',.065,8),('Gusty',.109,7.5),('Mourned',.022,7.5),('Shrouded',.022,7),('Bioluminescent',.435,6),
    ('Fallen',.043,6),('Abyssal',.109,5.5),('Mythical',.022,5.5),('Spirit',.033,5.2),('Greedy',.033,5),
    ('Boreal',.043,4),('Crimson',.065,4),('Entrenched',.217,4),('Vined',.087,3.5),('Fossilized',.087,3.3),
    ('Hexed',.326,3),('Scorched',.196,3),('Honey',.065,2.6),('Alpha',.1,2.5),('Lunar',.435,2.5),('Midas',.065,2.5),
    ('Electric',.326,2.1),('Coral',.109,1.8),('Silver',.326,1.8),('Glossy',.543,1.6),('Albino',.652,1.5),
    ('Darkened',.652,1.5),('Frozen',.217,1.5),('Mosaic',.217,1.5),('Negative',.652,1.3),('Translucent',.435,1.3),
    ('Amber',.174,1.2),('Poisoned',.109,.9),('Decayed',.109,.45))
# Only while their event runs.
EVENT = (('Super-Tanned',.000217,10),("Jack-o'",.004,9.5),('Popsicle',.022,8.16),('Birthday',.022,8),
    ('Jingle Bell',.022,8),('Paradise',.002,8),('Liberty',.011,7.42),('Eldritch',.013,7),('Sweet',.022,7),
    ('Tropical',.002,7),('Summer',.022,6.2),('Lucky Gold',.043,6.14),('Beached',.002,6),('Doomed',.022,6),
    ('Eerie',.043,6),('Frightful',.043,6),('Gravy',.022,6),('Grim',.022,6),('Spooky',.043,6),('Vile',.022,6),
    ('Gingerbread',.022,5),('Merry',.022,5),('Peppermint',.022,5),('Thankful',.022,5),('Pumpkin',.065,4),
    ('Minty',.107,3.2),('Awesome',.022,3),('Ghastly',.022,3),('Sinister',.022,2.9),('New Years',.056,2.6),
    ('Webbed',.043,2.5),('Festive',.312,2.4),('Jolly',.409,2.2),('Beachy',.043,2),('Tanned',.002,1.5),
    ('Corn',.000217,1.02))
NAMES = tuple(row[0] for row in ALWAYS+EVENT)
PARTS = [part for name in NAMES for part in name.split()]

# Key and position. The first opens the inventory, the other talks to the NPC.
KEYS = {INVENTORY:(0xC0,0x29),NPC:(ord('E'),0x12)}
ENTER = 0x0D,0x1C
# Where these texts can stand, as parts of the window: left, top, right, bottom.
AREAS = {NPC:(.2,.1,1,.9),'fish':(.36,.34,.64,.7),'around':(.2,.22,.8,.8),'note':(.7,.58,1,.88)}
# How to read each: enlargement and whether for colored letters. What one misses, another reads. Dark names on a tile
# only show once cut out, and so do all others while bright scenery shines through it.
MENU = (None,False),(2,False),(None,True)
TILE = (4,True),(6,True),(4,words.Outlined(.8,56))
# Letters of one size are read well at some enlargements and not at others, so these take turns.
LABEL = (None,words.Outlined(.8,42)),(None,words.Outlined(.7,42)),(5,True),(None,words.Outlined(.75,63)),(None,words.Outlined(.85,52))
NOTE = (2,False),(3,True)
# The note where both fail, as in front of snow. Its letters are 19 pixels tall in every window.
WHITE = 42/19,words.Outlined(.88,42)
# Words of the Appraiser's menu, which can stand over the name.
TALK = "can you appraise appraising again this fish tell price how sell who are does work nevermind there anything " \
       "else help with come whenever".split()
# Rows of his menu that only show before he appraised, and those that can show after it too.
FIRST = 'Can you tell me the price of this','Who are you','Can you tell me how to sell a fish'
LATER = "How does 'appraising' work","Isn't this just the same as normal Appraisal",'Nevermind','Forget it'
# Seconds: until the new name surely shows, without anything to click before the
# key is pressed again, and before giving up.
SETTLE,REOPEN,PATIENCE = 1.4,2.5,8
# So many payments in a row without any change mean that nothing is really paid.
IDLE = 5
# The inventory's Confirm: seconds from when it shows until it is pressed, seconds its box may stay open after that, and
# how many presses may be lost in a row.
PAUSE,CLOSING,LOST = .3,1.2,3
# About how long reading the note takes, at least.
READING = .06
# With the cursor over it the chat opens, which reaches about this far from the left.
CHAT = 490
WEIGHT = re.compile(r'\d\W*[kt]\W?[gq9]?\W*$',re.I)
SAFE,LOOK = 'Stopped to be safe: ',' Look at what the fish has now before you go on.'
HOTBAR = ' Put it in one of the nine slots at the bottom, where its name can be read best.'


def plain(text):
    text = ''.join(c for c in unicodedata.normalize('NFKD',text.lower()) if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]','',text)


@lru_cache(maxsize=20000)
def resemblance(a, b):
    """From 0 to 1. The same few words come up in every picture."""
    return SequenceMatcher(None,plain(a),plain(b)).ratio()


def around(box):
    left,top,right,bottom = zip(*box)
    return min(left),min(top),max(right),max(bottom)


def find(lines, phrase, least=.8):
    """The box of the words that resemble this phrase most, or None."""
    best,found = least,None
    count = len(phrase.split())
    for line in lines:
        for first in range(len(line.words)):
            for last in range(first+1,min(len(line.words),first+count+1)+1):
                part = line.words[first:last]
                score = resemblance(''.join(w.text for w in part),phrase)
                if score>=best and (score>best or found is None):
                    best,found = score,around([w.box for w in part])
    return found


def asked(lines):
    """The line that names a price, and that price, such as 1,139 in "That'll cost 1,139 C$"."""
    for line in lines:
        # The letters C$ often come out as other ones, so go by the words in front.
        match = re.search(r'(cos\w?|for|again|run ya)(\W*)(\d[\d,.]*)([KMB]?)',line.text,re.I)
        if match:
            word,between,digits,unit = match.groups()
            if word.lower()=='again' and not re.search(r'[\[({]',between) and re.match(r'1\d',digits):
                digits = digits[1:]   # The bracket came out as a 1.
            if unit and digits.count('.')<2:
                return line,round(float(digits.replace(',',''))*{'K':1e3,'M':1e6,'B':1e9}[unit.upper()])
            return line,int(re.sub(r'\D','',digits))
    return None,None


def middle(box):
    return (box[0]+box[2])//2,(box[1]+box[3])//2


def appraise_button(lines):
    """The point of the button above the inventory. Chat or a tooltip can cover its text, but it keeps its place."""
    # "Appraise this fish", which the Appraiser offers, resembles it too.
    button = find(lines,'Appraise Fish',.88)
    if button:
        return middle(button)
    beside = find(lines,'Enchant Rod',.85)
    if beside:
        (x,y),last = middle(beside),find(lines,'Sell All',.85)
        # The three are equally far apart.
        apart = middle(last)[0]-x if last and abs(middle(last)[1]-y)<20 else 0
        return x-(apart if 100<apart<250 else 145),y


def opened(lines):
    """The box of any text that only stands in or beside an open inventory."""
    return next(filter(None,(find(lines,text,.85) for text in ('Stacks','Enchant Rod','Sort By','Favourites','Fishables'))),None)


def menu_rows(lines):
    """The Appraiser's row that appraises, and the boxes of the others below it."""
    others = [box for box in (find(lines,text) for text in (*FIRST,*LATER)) if box]
    if others:
        # The player's own words float above the menu for a while, and one can be the same as this row.
        rows = [box for line in lines for box in (find([line],'Can you appraise it again'),find([line],'Can you appraise this fish')) if box]
        rows = [row for row in rows if any(row[1]<box[1] for box in others)]
        if rows:
            return max(rows,key=lambda box:box[1]),others
    return None,others


def next_click(lines, method):
    """What to click now: its name and the point. None while there is nothing."""
    if method==INVENTORY:
        confirm = find(lines,'Confirm')
        if confirm:
            # Selling and enchanting ask in the same box.
            return ('confirm',middle(confirm)) if find(lines,'Appraise for') else None
        button = appraise_button(lines)
        return button and ('open',button)
    # The player's own words float around as well, so only trust whole menus.
    row,others = menu_rows(lines)
    if others:
        if row:
            fish = find(lines,'this fish')
            first = any(find(lines,text) for text in FIRST)
            return 'ask' if first or fish and fish[1]<row[3] and fish[3]>row[1] else 'again',middle(row)
        return
    question,_ = asked(lines)
    if question:
        for line in lines:
            # Short, on a busy picture: it also comes out as eyes!" or Ye III.
            letters = re.sub('[^a-z]','',line.text.lower())
            if ('ye' in letters or alike(letters,['Deal'])>.8) and len(letters)<7 and line.words[0].box[1]>question.words[0].box[3]:
                return 'yes',middle(max((w.box for w in line.words),key=lambda box:box[2]-box[0]))


def inventory_part(image):
    """Where the inventory is. It keeps its size in pixels in a small window, so there it takes a larger part.
    On some PCs it is a quarter larger."""
    height,width = image.shape[:2]
    side = max(round(.3*width),430)
    return [max(0,width//2-side),max(0,min(round(.4*height),height-590)),min(width,width//2+side),round(.97*height)]


def held_slot(image):
    """The picture of the held item in the hotbar or inventory, or None. Its frame is white."""
    left,top,right,_ = inventory_part(image)
    area = image[top+60:,left:right]
    blue,green,red = cv.split(area)
    ink = cv.min(cv.min(blue,green),red)   # Six times as fast as area.min(axis=2).
    white,bars = np.uint8(ink>=200),0
    for wide,high in ((25,1),(1,25)):
        line = cv.morphologyEx(white,cv.MORPH_OPEN,np.ones((high,wide),np.uint8))
        # The star of a favourite and other text can cross the frame and leave gaps.
        bars |= cv.morphologyEx(line,cv.MORPH_CLOSE,np.ones((31 if high>1 else 1,31 if wide>1 else 1),np.uint8))
    _,_,shapes,_ = cv.connectedComponentsWithStats(np.uint8(bars==0),connectivity=4)
    for x,y,w,h,size in shapes[1:].tolist():
        if not 36<=w<190 or abs(w-h)>max(4,w//12) or size<.93*w*h or min(x,y)<1 or x+w>=area.shape[1]:
            continue
        sides = sorted(line.mean() for line in (white[y+2:y+h-2,x-1],white[y+2:y+h-2,x+w],white[y-1,x+2:x+w-2],
                                                white[min(y+h,len(white)-1),x+2:x+w-2]))
        # Bright scenery between the items of the hotbar looks like a frame too, but there each has its own dark edge inside.
        inside = ink[y+6:y+h-6,x:x+w].astype(int)
        edge = np.median(np.minimum(inside[:,2]-inside[:,0],inside[:,-3]-inside[:,-1]))
        if sides[1]>.8 and edge<10:
            return area[y+2:y+h-2,x+2:x+w-2]


def heavier(before, now):
    """Whether the weight at the lower right of these pictures of the held fish differs. It is too small to read."""
    if before is None or now is None or before.shape!=now.shape:
        return False
    size = len(now)
    return (cv.absdiff(before,now)[-size*17//62:,size//3:].min(axis=2)>50).sum()>5


def alike(word, names):
    """How much this word, or the best of these words, resembles the closest of these names, from 0 to 1."""
    found = [word] if isinstance(word,str) else word
    return max((resemblance(w,name) for w in found for name in names),default=0)


def name_parts(text):
    """The known mutations in a fish's label, and the words left over."""
    names,rest = read_name(text)
    return set(names),list(rest)


@lru_cache(maxsize=500)
def read_name(text):
    text = ''.join(c for c in unicodedata.normalize('NFKD',text) if not unicodedata.combining(c))
    # A busy picture tears letters off a word, as in "S . my".
    text = re.sub(r'\b([A-Za-z]{1,2})\W+(?=[A-Za-z]{1,2}\b)',r'\1',text)
    # Without the slot's number and the weight.
    rest = [w for w in re.split(r"[^\w'’-]+",text) if len(plain(w))>2 and not re.search(r'\d|^.?kg$',w,re.I)
            and alike(w,TALK)<max(.75,alike(w,PARTS))]
    found = set()
    while True:
        name = words.closest(' '.join(rest),NAMES)
        if not name:
            return found,rest
        found.add(name)
        size,first = min((last-first,first) for first in range(len(rest)) for last in range(first+1,len(rest)+1)
                         if words.closest(' '.join(rest[first:last]),NAMES)==name)
        del rest[first:first+size]


def label_lines(lines, width, fish=()):
    """The lines of the label above the fish in hand, from the top, and whether they look complete.

    Every line of it is centered on the others, unlike any other text. Its first one, "kana (@daunt404)", is left out.
    From further away neither that one nor the weight can be read. Then only the fish's own name tells, if it is known,
    and that it stands in the middle of the window.
    """
    def middle(line):
        return (line.box[0]+line.box[2])/2
    best,center,gap = [],width/2,False
    for anchor in lines:
        heavy = WEIGHT.search(anchor.text)
        named = [w for w in anchor.text.split() if len(plain(w))>2 and alike(w,fish)>=.6]
        named = fish and len(named)>=min(2,len(fish)) and abs(middle(anchor)-width/2)<anchor.box[3]-anchor.box[1]
        if not heavy and '@' not in anchor.text and not named:
            continue
        heavy = heavy or '@' not in anchor.text
        x,y,tall = middle(anchor),anchor.box[1],max(8,anchor.box[3]-anchor.box[1])
        # With a word missing, a line is off the center by half of that word.
        near = [line for line in lines if abs(middle(line)-x)<4*tall and line.box[0]-tall<x<line.box[2]+4*tall
                and (-7*tall<line.box[1]-y<=0 if heavy else 0<=line.box[1]-y<7*tall)]
        # Far off the center only counts if a mutation is in it: the long one next to it was not read.
        near += [line for line in lines if line not in near and abs(middle(line)-x)<6*tall and alike(line.text.split(),PARTS)>=.6
                 and any(abs(line.box[1]-other.box[1])<1.6*tall for other in near)]
        near.sort(key=lambda line:line.box[1])
        names = [k for k,line in enumerate(near) if '@' in line.text or re.search(r'\([^)]*\)\W*$',line.text)]
        hidden = False
        if names:
            author,near = near[names[-1]],near[names[-1]+1:]
            # It stands right above the first row, so where there is room for one more, that one was not read.
            hidden = bool(near) and near[0].box[1]+near[0].box[3]-author.box[1]-author.box[3]>5.2*(near[0].box[3]-near[0].box[1])
        else:
            # The line above the names may be the player's own, badly read.
            near = [line for line in near[:-3] if alike(line.text.split(),PARTS)>=.6]+near[-3:]
        ends = [k for k,line in enumerate(near) if WEIGHT.search(line.text)]
        near = near[:ends[0]+1] if ends else near
        if len(near)>1 and (not best or (abs(x-width/2),-len(near))<(abs(center-width/2),-len(best))):
            best,center,size,gap = near,x,tall,hidden
    return best,bool(best) and not gap and all(abs(middle(line)-center)<max(.6*size,.04*(line.box[2]-line.box[0])) for line in best)


def unread(image, lines, tall):
    """Whether letters show in or above these lines of the label that are in none of their words."""
    x = sum(line.box[0]+line.box[2] for line in lines)/2/len(lines)
    left,top = max(0,round(x-14*tall)),max(0,round(lines[0].box[1]-2.8*tall))
    part = image[top:round(lines[-1].box[3]+.2*tall),left:round(x+14*tall)]
    scale = 42/tall
    cut,letters = words.cut_out(part,scale,LABEL[0][1]),0
    for light in (60,110):
        _,parts,sizes,_ = cv.connectedComponentsWithStats(np.uint8(cut>light))
        fits = (sizes[:,3]<=46)&(sizes[:,2]<=60)&(sizes[:,4]>=8)
        fits[0] = False
        letters |= np.uint8(fits[parts])
    letters = cv.morphologyEx(letters,cv.MORPH_CLOSE,np.ones((5,15),np.uint8))
    for line in lines:
        for word in line.words:
            a,b,c,d = [round((side-start)*scale) for side,start in zip(word.box,(left,top,left,top))]
            letters[max(0,b-8):max(0,d+8),max(0,a-12):max(0,c+12)] = 0
    _,_,sizes,_ = cv.connectedComponentsWithStats(letters)
    found = [(a/scale+left,b/scale+top,(a+w)/scale+left,(b+h)/scale+top) for a,b,w,h,_ in sizes[1:] if w>=36 and h>=14]
    for line in lines:
        start,_,end,_ = line.box
        beside = [(a,c) for a,b,c,d in found if abs(b+d-line.box[1]-line.box[3])<.9*tall and max(a-end,start-c)<1.2*tall]
        others = [other.box[0]+other.box[2] for other in lines if other is not line]
        center = sum(others)/len(others)
        off = abs(start+end-center)
        # Every line is centered, so what would push this one aside is scenery.
        if any(a<end and c>start or abs(min(a,start)+max(c,end)-center)<off for a,c in [*beside,(min([a for a,_ in beside]+[end]),max([c for _,c in beside]+[start]))]):
            return True
    above = [(b+d)/2 for a,b,c,d in found if d<lines[0].box[1]+.3*tall and a<x+tall and c>x-tall]
    # The first row above the read ones is the player's name, unless there is one more.
    return bool(above) and max(above)-min(above)>.7*tall


class Appraiser:
    """`look` gives a picture of the whole window, `click` and `tap` act on the game, `wait` passes the time."""
    def __init__(self, look, click, tap, wait, wanted, method, tries=None, report=lambda text:None,
                 read=words.read, clock=time.monotonic, pause=PAUSE):
        self.look,self.click,self.tap,self.wait = look,click,tap,wait
        self.read,self.clock,self.report = read,clock,report
        self.wanted,self.method,self.limit,self.pause = set(wanted),method,tries,pause
        self.tries = self.spent = self.idle = 0
        self.fish = None   # The words of its own name.
        self.place = None   # Where the label above it was,
        self.tall = None   # and how large, which depends on how far the camera is away.
        self.misses = 0
        self.complete = True   # Whether no word of the label seems to be missing.
        self.slot = None   # The picture of it in the hotbar or inventory,
        self.texts = []   # and what was read there.
        self.state = set(),set()   # Its mutations and what its weight was read as.
        self.log = deque(maxlen=150)   # What was read and clicked, for a report.
        self.rows = None   # Of the Appraiser's menu: where they start, the height of their middle and how far they are apart.
        self.said = None   # Where his words are.
        self.button = None   # Where Appraise Fish is,
        self.opened = None   # and when it was clicked before the last result was read.
        self.enter = True   # Whether Enter presses the inventory's Confirm. If it fails before it ever worked, no longer.
        self.proven = False   # Whether it did.
        self.before = None   # When the last one was paid.
        self.coin = 'C$'
        self.ways = cycle(MENU)
        self.looks = cycle(LABEL)
        self.sizes = cycle((1,.65,1.5))
        self.area = 'fish'   # Where to look for it. In vain in one place means the other next.

    def lines(self, image, area, scale=None, colored=False):
        """The text in this part of the window, in the window's own pixels."""
        left,top,right,bottom = area
        if isinstance(colored,words.Outlined):
            scale = scale or colored.tall/(self.tall or .0207*len(image)*next(self.sizes))
        elif scale:
            # A larger window has larger letters.
            scale = max(1,scale*min(1,1080/len(image)))
        def moved(box):
            return box[0]+left,box[1]+top,box[2]+left,box[3]+top
        found = [words.Line(line.text,moved(line.box),[words.Word(w.text,moved(w.box)) for w in line.words])
                 for line in self.read(image[top:bottom,left:right],scale,colored)]
        self.remember('read',[*map(int,area)],[line.text for line in found][:40])
        return found

    def remember(self, *what):
        self.log.append((round(self.clock(),2),*what))

    def part(self, image, name):
        if name==INVENTORY:
            return inventory_part(image)
        if name=='again' and self.rows:   # The Appraiser's menu after the first time. It stays where it was.
            left,center,apart = self.rows
            return [max(0,left-2*apart),max(0,round(center-2.2*apart)),min(image.shape[1],left+18*apart),round(center+2.2*apart)]
        if name=='again':
            return [round(width/2+part*height) for width,height,part in
                    ((image.shape[1],len(image),-.03),(0,len(image),.46),(image.shape[1],len(image),.42),(0,len(image),.58))]
        height,width = image.shape[:2]
        return [round(part*side) for part,side in zip(AREAS[name],(width,height)*2)]

    def own(self, word):
        """Whether this word belongs to the fish's own name. More letters may be a mutation read as part of it."""
        return any(alike(word,[name])>=(.55 if len(plain(name))>4 else .75) and len(plain(word))<=len(plain(name))+2
                   for name in [*self.fish,*map(''.join,zip(self.fish,self.fish[1:]))])

    def riddle(self, texts):
        """Whether a word before the fish's own name stays unexplained. Dark letters come out as such."""
        found,known = [],set().union(*(name_parts(text)[0] for text in texts))
        for text in texts:
            parts = [plain(w) for w in text.split()]
            own = next((k for k,w in enumerate(parts) if len(w)>2 and self.own(w)),len(parts))
            # What another way of reading made a name of is explained.
            found.append([w for w in parts[:own] if len(w)>2 and w.isalpha() and
                          alike(w,known)<max(.5,alike(w,self.wanted-known)) and
                          (alike(w,NAMES)<.7 or .5<=alike(w,self.wanted-known) and alike(w,NAMES)<.9)])
        # A mutation that is not in the list reads the same each time.
        return any(alike(w,self.wanted)>=.5 or not any(alike(w,others)>=.85 for j,others in enumerate(found) if j!=k)
                   for k,some in enumerate(found) for w in some)

    def label(self, image):
        """The texts that name the fish in hand, each read in another way, and their place."""
        last,self.slot = self.slot,held_slot(image)
        slot,self.complete = self.slot,True
        if slot is not None:
            # An equal picture says the same again.
            if self.texts and last is not None and last.shape==slot.shape and cv.absdiff(last,slot).max()<=3:
                self.complete = not self.fish or not self.riddle(self.texts)
                return self.texts,None
            grow = 62/len(slot)
            self.texts = [' '.join(line.text for line in self.read(slot,scale*grow,way)) for scale,way in TILE]
            self.remember('held fish',slot.shape[:2],self.texts)
            self.complete = not self.fish or not self.riddle(self.texts)
            return self.texts,None
        if self.method==INVENTORY:
            return [],None   # The label above the fish is under the inventory, with other fish on top.
        texts,places = [],[]
        self.complete = False
        # Close up a look costs little, so take two.
        for way in islice(self.looks,2 if self.place else 1):
            lines,whole = label_lines(self.lines(image,self.place or self.part(image,self.area),*way),image.shape[1],self.fish or ())
            texts.append(' '.join(line.text for line in lines))
            places += [line.box for line in lines]
            if lines:
                # The names of mutations are as large as the weight or larger, the one of the fish is the largest.
                self.tall = min(.05*len(image),max(9,sorted(line.box[3]-line.box[1] for line in lines)[(len(lines)-1)//2]))
            self.complete |= whole and not unread(image,lines,self.tall)
        return texts,places and around(places)

    def name(self, image):
        """The mutations and weights read now, whether the whole name could be made out, and whether
        something looks like a wanted one with a letter wrong."""
        texts,place = self.label(image)
        parts = [name_parts(text) for text in texts]
        rest = [w for _,others in parts for w in others]
        found = {name for names,_ in parts for name in names}
        # Two words read as one.
        found |= {name for name in self.wanted if len(plain(name))>4 and any(plain(name) in plain(w) for w in rest)}
        weights = set(re.findall(r'(\d[\d.,]*)\s*[kt]',' '.join(texts),re.I))
        near = [w for w in rest if alike(w,self.wanted-found)>=.75]
        # Any other known one with a letter wrong is no riddle.
        parts = [[w for w in others if w in near or alike(w,NAMES)<.75] for _,others in parts]
        if self.fish is None:
            fish = [w for others in parts for w in others]
            if not fish:
                self.area = 'around' if self.area=='fish' else 'fish'
            return found,weights,fish,near
        # So is a name that is not in the list, if it reads the same twice and is unlike any wanted one.
        def strange(w):
            return alike(w,self.wanted)<.5 and sum(alike(w,others)>=.85 for others in parts)>1
        clear = any(any(map(self.own,others)) and all(self.own(w) or strange(w) for w in others) for others in parts)
        self.misses = 0 if clear else self.misses+1
        if clear and place:
            height,width = image.shape[:2]
            x,y = (place[0]+place[2])//2,(place[1]+place[3])//2
            side = max(width//11,(place[2]-place[0])//2+width//50)
            self.place = max(0,x-side),max(0,y-height//12),min(width,x+side),min(height,y+height//15)
        elif not clear and not self.place:
            self.area,self.tall = 'around' if self.area=='fish' else 'fish',None
        elif self.misses>1:   # One way of reading it may just not have worked.
            self.place = self.tall = None
        return found,weights,clear and self.complete,near

    def meet(self):
        """Read the fish for the first time. Its own name is what stays the same."""
        fish,found,weights = [],set(),set()
        for turn in range(6):
            names,heavy,rest,near = self.name(self.look())
            if near and turn<5:
                self.wait(.15)
                continue
            found |= names
            weights |= heavy
            # Every way of reading it counts, since each may lose other letters.
            fish = list(dict.fromkeys(fish+rest))
            if fish and turn>1:
                break
            self.wait(.15)
        if not fish:
            raise InterruptedError('Hold the fish. It has a white frame then, which was not found in the inventory. '
                                   'Search for the fish so that it shows there, or put it in one of the nine slots below.'
                                   if self.method==INVENTORY else 'Hold the fish you want to appraise.'+HOTBAR)
        self.fish = fish
        if near and not found&self.wanted:
            raise InterruptedError(f'Stopped to be safe: "{near[0]}" in its name looks like one you want.')
        self.state = found,weights
        return found

    def note(self, image):
        """What the note at the lower right says is new: the known names, and what was read of any other.
        And whether it can be read, which its line about the weight tells."""
        names,riddles,readable = set(),{},False
        for scale,colored in (*NOTE,WHITE):
            if readable and colored is WHITE[1]:
                break
            for line in self.lines(image,self.part(image,'note'),scale,colored):
                readable |= alike(line.text[:16],['Weight Appraised','Weight Depressed'])>=.8
                if alike(line.text[:6],['Became'])<.7 and alike(line.text[:16],['Mutation Changed'])<.8:
                    continue
                row = next((y for y in riddles if abs(y-line.box[1])<8),line.box[1])
                if riddles.get(row)=='':
                    continue
                texts = [re.sub(r'^\W*(became|mut\w*\W*\w*)','',line.text,flags=re.I)]
                if row not in riddles:
                    texts += self.closer(image,line)
                found = set().union(*(name_parts(text)[0] for text in texts))
                found |= {name for name in self.wanted if len(plain(name))>4 and
                          any(plain(name) in plain(text) for text in [line.text,*texts])}
                names |= found
                read = [w for text in texts for w in text.split() if alike(w,['Mutation','Changed','Became'])<.7]
                # One that is surely not wanted is no riddle.
                sure = found or alike(read,NAMES)>=.7 and alike(read,self.wanted)<.5
                riddles[row] = '' if sure else riddles.get(row,'')+' '+' '.join(read)
        return names,[text for text in riddles.values() if text],readable

    def closer(self, image, line):
        """The name at the end of this line of the note. Dark ones only stand out by how colorful they are."""
        left,top,right,bottom = line.box
        for word in line.words:
            if alike(word.text[:7],['Changed','Became'])>=.6:
                right = word.box[0]+round((word.box[2]-word.box[0])*min(1,7/len(word.text)))
        part = image[max(0,top-5):bottom+6,right+2:]
        if not part.size:
            return []
        colorful = np.uint8(np.minimum((part.max(axis=2).astype(int)-part.min(axis=2))*4,255))
        return [' '.join(found.text for found in self.read(picture,scale,False))
                for picture,scale in ((colorful,3),(colorful,4),(part,4))]

    def done(self, found):
        hits = found&self.wanted
        if hits:
            names = ' '.join(name for name in NAMES if name in hits)
            if not self.tries:
                return f'This fish already is {names}.'
            return f'Got {names} after {self.summary()}.'

    def summary(self):
        cost = f', {self.spent:,} {self.coin}' if self.spent else ''
        return f'{self.tries} {"try" if self.tries==1 else "tries"}{cost}'

    def result(self, start):
        """Wait for the new name. Seeing a wanted one anywhere is enough.

        Going on needs two good looks at the whole name, or one at the note. The note says nothing about the size,
        and before it is late enough it may still be the last one. `start` is when it was paid.
        """
        before,clear,slot = self.state,0,self.slot
        seen,near,skip = set(),[],.7
        early,hasty = [],self.button and (not self.limit or self.tries<self.limit)
        self.opened = None
        size = self.wanted&{'Big','Giant'}   # Only the name tells.
        # In the inventory a change shows by itself. Only the same weight again looks like none.
        settle = SETTLE if self.method==NPC else 2.2
        # Nothing is ever new sooner.
        self.wait(max(0,start+(.7 if self.method==NPC else .3)-self.clock()))
        while True:
            if self.opened and not early:
                # These pictures did not tell enough, and the box covers the fish.
                self.cancel()
            image,passed = early.pop(0) if early else self.look(),self.clock()-start
            if hasty and passed>.4 and heavier(slot,held_slot(image)):
                # The fish has changed. Only Confirm pays, so open its box now and read these pictures meanwhile.
                hasty = False
                self.wait(.03)
                early = [self.look()]
                self.click(self.button)
                self.opened = self.clock()
            # The Appraiser offers the next one half a second after the new name shows, so the note is new by then.
            # His menu covers the name.
            back = self.method==NPC and passed>=1.1 and next_click(self.lines(image,self.part(image,'again'),*next(self.ways)),NPC)
            if back and clear<2 and passed>=(2.5 if size else 4):
                # A slow PC had no time to read the name before his menu covered it, or it could not be read behind it.
                self.leave()
                image,passed,back = self.look(),self.clock()-start,None
            found = set()
            # Once the new name was read, the note is enough.
            if not back and not (self.method==NPC and seen and passed<SETTLE and not size):
                found,weights,whole,near = self.name(image)
                # These two have always stayed, so without them a line was probably missed.
                whole = whole and (passed>=PATIENCE/2 or before[0]&{'Shiny','Sparkling'}<=found)
                # A look at the old name with a word missed is no change, and neither is 1.3 read as 3.
                changed = passed>.4 and heavier(slot,self.slot) or bool(weights and before[1]) and not any(
                    a.endswith(b) or b.endswith(a) for a in weights for b in before[1])
                if changed or passed>=(.85 if self.method==NPC else settle-.4):
                    seen |= found
                clear = clear+1 if whole and not near and (changed or passed>=settle) else 0
            # The note is slow to read, and nothing new before this.
            late = back or passed>=PATIENCE/2 or self.method==INVENTORY and (changed or passed>=settle-.4)
            # With the next box open already, the note is read before that is paid.
            new,riddles,readable = self.note(image) if late and not self.opened else (set(),[],False)
            if (found|new)&self.wanted:
                if self.opened:
                    self.cancel()
                return found|new
            noted = readable and not near and (back or passed>=settle+.6) and not size
            if ((noted or clear>1) and not self.missed(riddles,seen)
                    and late):
                self.idle = 0 if changed or seen!=before[0] or not weights and self.slot is None else self.idle+1
                # What was not seen may still be there.
                self.state = seen if whole else seen|before[0],weights
                return seen|new
            if passed>=PATIENCE:
                raise InterruptedError(self.unsure())
            if self.method==NPC and not back and skip<=passed<2.5:
                # A click on what he says, once the name has changed, spares half a second of him saying it.
                self.click(self.speech(image))
                skip = passed+.25
            self.wait(.03)

    def speech(self, image):
        """Where the Appraiser's words are."""
        return self.said or round(image.shape[1]/2+.047*len(image)),round(.377*len(image))

    def unsure(self):
        """Why the result of the last payment is unknown."""
        if self.slot is not None:
            return SAFE+"the held fish was found, but not all of its name could be read."+LOOK
        if self.place:
            return SAFE+'the name above the fish was found, but not all of it could be read.'+LOOK+HOTBAR
        return SAFE+'the held fish was not found any more.'+LOOK+HOTBAR

    def missed(self, riddles, seen):
        """Whether the note tells of a new one that the name did not show."""
        return any(alike(text.split(),seen)<.5 for text in riddles)

    def learn(self, image, lines):
        """Remember where the rows of his menu are. That depends on where the player stands and looks."""
        row,others = menu_rows(lines)
        heights = sorted(middle(box)[1] for box in (row,*others))
        tall = row[3]-row[1]
        apart = min((b-a for a,b in zip(heights,heights[1:]) if b-a>.6*tall),default=round(.028*len(image)))
        last = find(lines,'Nevermind') or find(lines,'Forget it')
        center = (middle(row)[1]+middle(last)[1])//2 if last else round(.522*len(image))
        self.rows = row[0],center,apart

    def answer(self, step):
        """The point of Yes, the first of two rows. It can be impossible to read, or come out as one with the row below."""
        left,center,apart = self.rows
        y = center-apart//2
        if not step:
            return left+round(1.4*apart),y
        return step[1][0],min(max(step[1][1],y-apart),y+apart//3)

    def last_look(self, image):
        """Before each payment. The note's last lines take a moment to show."""
        for _ in range(5):
            new,riddles,_ = self.note(image)
            if new&self.wanted or not self.missed(riddles,self.state[0]):
                return self.done(new)
            self.wait(.1)
            image = self.look()
        if self.method==INVENTORY:
            self.cancel()
        raise InterruptedError(SAFE+'the note at the lower right names something that could not be read.'+LOOK)

    def box(self, image, button):
        """The part of the window where the question of the inventory shows, below its button."""
        center = image.shape[1]//2
        return center-190,button[1]+90,center+190,button[1]+330

    def cancel(self):
        """Close the box of the inventory without paying."""
        self.opened,start = None,self.clock()
        while self.clock()-start<1:
            image = self.look()
            button = find(self.lines(image,self.box(image,self.button),None,False),'Cancel')
            if button:
                self.click(middle(button),self.button if self.button[0]>CHAT else None)
                self.wait(.1)
                return
            self.wait(.03)

    def took(self, button):
        """Whether the game took the press of Confirm, which closes its box."""
        start,gone = self.clock(),0
        while gone<2:
            image = self.look()
            lines = self.lines(image,self.box(image,button) if button else self.part(image,INVENTORY),None,False)
            gone = 0 if any(find(lines,text) for text in ('Confirm','Cancel','Appraise for')) else gone+1
            if not gone and self.clock()-start>=CLOSING:
                return False
            if gone<2:
                self.wait(.03)
        return True

    def paid(self, cost, start):
        self.tries += 1
        self.spent += cost or 0
        found = self.result(start)
        pace = f'   /   {start-self.before:.1f} s' if self.before else ''
        self.before = start
        self.report(f'{self.summary()}   /   {" ".join(n for n in NAMES if n in found) or "no mutation"}{pace}')
        if self.idle>=IDLE:
            raise InterruptedError('The fish does not change. Do you have enough C$?')
        return self.done(found)

    def run(self):
        """Appraise until it is there. Returns how it ended."""
        self.report('Reading the fish')
        # The Appraiser's menu covers the name. The inventory shows it only once open.
        if self.method==NPC:
            self.leave()
        ended = self.method==NPC and self.done(self.meet())
        since,tapped,last,button,clicked = self.clock(),False,None,None,-9
        shown_at,lost = None,0   # Where Confirm is since when, and how many presses of it the game did not take.
        while not ended:
            image = self.look()
            # After the first time it is known where to look, which is much faster.
            again = self.method==NPC and self.tries and self.clock()-since<(1.5 if last=='yes' else REOPEN)
            part = self.part(image,'again' if again else self.method)
            asking = self.method==INVENTORY and self.tries and button and last=='open' and self.clock()-clicked<.7+self.pause
            if asking:
                part = self.box(image,button)
            if self.method==INVENTORY and self.tries and button and last=='confirm' and self.slot is not None:
                lines,step = [],('open',button)
            else:
                lines = self.lines(image,part,*((None,False) if asking else next(self.ways)))
                step = next_click(lines,self.method)
            if step and step[0]=='yes' and last not in ('ask','again','yes'):
                step = None   # Someone else's question.
            question = self.rows and last in ('ask','yes') and (find(lines,"Sure! That'll cost") or next(
                (line.box for line in lines if re.search(r"cost? [\d,.]+|run ya|happening",line.text,re.I)),None))
            if question or self.rows and step and step[0]=='yes':
                if question:
                    self.said = middle(question)
                if not step:
                    self.wait(.6)   # It shows a moment after the question.
                step = 'yes',self.answer(step)
            shown = self.method==INVENTORY and opened(lines)
            stacks = shown and find(lines,'Stacks')
            if not step and (stacks or shown and button):
                # In a small window the chat can cover the button's text. It is at the left of the list, which is
                # in the middle and 660 pixels wide if there is room.
                width = image.shape[1]
                step = 'open',button or (round(width/2-min(264,.303*width)),(stacks[1]+stacks[3])//2-43)
            if step and not self.fish:
                if step[0]=='open':
                    ended = self.done(self.meet())
                    continue
                step = None
            if not step:
                waited = self.clock()-since
                # One look can miss a menu that is open. The key would close the inventory then.
                if not tapped and not shown and waited>=(REOPEN if self.tries else .5 if self.method==INVENTORY else 0):
                    self.tap(KEYS[self.method])
                    tapped = True
                    self.wait(.8)
                elif waited>=PATIENCE:
                    raise InterruptedError(
                        'The inventory is open, but its Appraise Fish button was not found. This needs the Appraise Anywhere '
                        'gamepass. If the chat or a description covers the button, close it.' if shown else
                        'Appraise Fish was not found. This needs the Appraise Anywhere gamepass and a fish in hand. '
                        'If the chat covers the button, close the chat.'
                        if self.method==INVENTORY else 'The Appraiser did not answer. Stand next to him with the fish in hand.')
                else:
                    self.wait(.03 if self.tries else .1)
                continue
            name,point = step
            if self.limit and self.tries>=self.limit:
                return f'Stopped after {self.summary()}. Not found yet.'
            entered = name=='confirm' and self.enter and button and button[0]>CHAT
            if name=='confirm':
                # A press just when it shows can be lost, and one while it still moves goes beside it.
                if not shown_at or max(abs(shown_at[0][0]-point[0]),abs(shown_at[0][1]-point[1]))>8:
                    shown_at = point,self.clock()
                rest = self.pause-self.clock()+shown_at[1]
                if entered:
                    # Enter needs no place, so the note is read during the wait, as late as possible.
                    self.wait(max(0,rest-READING))
                    image = self.look()
                elif rest>0:
                    self.wait(rest)
                    continue
            if (self.tries or lost) and name in ('again','confirm'):
                # The game may have taken a press after all and only kept its box open.
                found = lost and (self.name(image)[0]|self.note(image)[0])&self.wanted
                self.tries += bool(found)
                ended = self.done(found) if found else self.last_look(image)
                if ended:
                    if name=='confirm' and button:
                        self.cancel()
                    break
            if name in ('ask','again'):
                self.learn(image,lines)
            if self.method==NPC and any(find(lines,text) for text in ('Forget it','Not happening',"That'll run ya")):
                self.coin = 'S$'   # The Shady Appraiser has his own.
            last,cost = name,asked(lines)[1]
            self.remember('click',name,point,cost)
            # In a small window the cursor has to leave the button, or the chat opens over it.
            if entered:
                rest = self.pause-self.clock()+shown_at[1]
                if rest>0:
                    self.wait(rest)
                self.tap(ENTER)
            else:
                # Back to where the next click goes. Over a fish the cursor would open a description. Between the search
                # and the X the chat does not open.
                self.click(point,(button if button[0]>CHAT else (button[0]+450,button[1]+44)) if name=='confirm' and button
                           else self.speech(image) if name in ('yes','again') else None)
            clicked = self.clock()
            if name=='confirm':
                if not entered:
                    shown_at = None
                if not self.took(button):
                    self.enter = self.enter and (self.proven or not entered)
                    lost,last,since = lost+1,'open',self.clock()   # So it looks for the box again.
                    self.remember('confirm still there',lost)
                    if lost>=LOST:
                        raise InterruptedError(f'Confirm was pressed {LOST} times, but its box stayed open. '
                                               'Set a longer wait before Confirm in the Appraising tab.')
                    continue
                shown_at,lost = None,0
            if name=='open':
                button = self.button = point
            if name in ('yes','confirm','again'):
                # "Again" pays at once. Should he ask first after all, this waits in vain and the loop goes on.
                ended = self.paid(cost,clicked)
                if entered:
                    self.proven |= not self.idle
                    self.enter = self.proven   # It may have pressed Cancel.
                since,tapped = self.clock(),False
                if self.opened:
                    last,clicked = 'open',self.opened
            elif self.clock()-since>=PATIENCE:
                raise InterruptedError('The game does not react to the click. Is a fish in your hand?')
            else:
                self.wait(.05 if self.tries else .3)
        return ended

    def leave(self):
        """Close the Appraiser's menu if it is still open, since it covers the name."""
        image = self.look()
        for way in MENU:
            lines = self.lines(image,self.part(image,NPC),*way)
            box = find(lines,'Nevermind') or find(lines,'Forget it')
            if box:
                self.click(middle(box))
                self.wait(1.5)
                return


def run(hwnd, stop, wanted, method, tries, report, keep=None, pause=PAUSE):
    """Appraise in the real game until the end, a problem or F10. No `tries` means until it is there.
    After a problem `keep` gets the pictures and what was read in them."""
    import desktop   # Not needed to read about mutations, and it loads the whole macro.
    if not words.available():
        raise RuntimeError('Windows can not read text here. Add English under Settings > Time & Language > Language.')
    desktop.choose_view(hwnd)
    x,y,w,h = desktop.geometry(hwnd)
    mouse = desktop.Mouse(hwnd,stop)

    def wait(seconds):
        if stop.wait(seconds) or win32api.GetAsyncKeyState(con.VK_F10) & 0x8000:
            raise InterruptedError('Stopped')

    def click(point, after=None):
        place = desktop.geometry(hwnd)
        if place[2:]!=(w,h):
            raise InterruptedError('Stopped because the window changed its size.')
        spot,old = (place[0]+point[0],place[1]+point[1]),win32api.GetCursorPos()
        mouse.move(spot)
        # The game has to notice the cursor first.
        wait(.1 if max(map(abs,(old[0]-spot[0],old[1]-spot[1])))>5 else .03)
        mouse.check(spot)
        mouse.set(True)
        try:
            stop.wait(.05)
        finally:
            mouse.set(False)
        if after:
            wait(.05)
            mouse.move((place[0]+after[0],place[1]+after[1]))

    def tap(key):
        if gui.GetForegroundWindow()!=hwnd or any(win32api.GetAsyncKeyState(k) & 0x8000 for k in
                (con.VK_CONTROL,con.VK_SHIFT,con.VK_MENU,con.VK_LWIN,con.VK_RWIN)):
            raise InterruptedError('Stopped')
        win32api.keybd_event(*key,0,0)
        stop.wait(.05)
        win32api.keybd_event(*key,con.KEYEVENTF_KEYUP,0)

    with desktop.Capture((0,0,w,h),hwnd) as view:
        pictures = deque(maxlen=5)

        def look():
            wait(0)
            desktop.geometry(hwnd)   # Stops when Roblox is no longer in front.
            desktop.fast_screen.look()
            image,now = view.grab(),time.monotonic()
            # The last one of each second.
            if len(pictures)>1 and now-pictures[-2][0]<1:
                pictures.pop()
            pictures.append((now,image))
            return image
        appraiser = Appraiser(look,click,tap,wait,wanted,method,tries,report,pause=pause)
        try:
            return appraiser.run()
        except Exception as error:
            if keep and str(error)!='Stopped' and not stop.is_set():
                start = pictures[0][0] if pictures else 0
                state = dict(method=method,wanted=sorted(appraiser.wanted),tries=appraiser.tries,fish=appraiser.fish,
                             known=[sorted(part) for part in appraiser.state],rows=appraiser.rows,label=appraiser.place,
                             letters=appraiser.tall,slot=None if appraiser.slot is None else appraiser.slot.shape,start=start)
                try:
                    keep(hwnd,[(when-start,image) for when,image in pictures],appraiser.log,state,str(error))
                except OSError:
                    pass   # The message matters more than the report.
            if not isinstance(error,InterruptedError):
                raise
            raise InterruptedError(f'{error} ({appraiser.summary()})' if appraiser.tries else str(error)) from error
