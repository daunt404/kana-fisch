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
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import cycle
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
# Where these texts can stand, as parts of the window: left, top, right, bottom.
AREAS = {NPC:(.2,.1,1,.9),'fish':(.36,.34,.64,.7),'note':(.7,.58,1,.88)}
# How to read each: enlargement and whether for colored letters. What one misses, another reads.
MENU = (None,False),(2,False),(None,True)
TILE = (4,True),(6,True),(4,None)
# Letters of one size are read well at some enlargements and not at others, so these take turns.
LABEL = ((2.5,True),(5,True)),((6,True),(2,False))
NOTE = (2,False),(3,True)
# Words of the Appraiser's menu, which can stand over the name.
TALK = "can you appraise appraising again this fish tell price how sell who are does work nevermind there anything " \
       "else help with come whenever".split()
# Seconds: until the new name surely shows, without anything to click before the
# key is pressed again, and before giving up.
SETTLE,REOPEN,PATIENCE = 1.4,2.5,8
# So many payments in a row without any change mean that nothing is really paid.
IDLE = 5
UNREAD = ('Stopped to be safe: could not read what the fish has now. Look at it, and turn the camera to something dark '
          'before you go on.')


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
        match = re.search(r'(cos\w?|for|again)(\W*)(\d[\d,.]*)([KMB]?)',line.text,re.I)
        if match:
            word,between,digits,unit = match.groups()
            if word.lower()=='again' and not re.search(r'[\[({]',between) and re.match(r'1\d',digits):
                digits = digits[1:]   # The bracket came out as a 1.
            if unit and digits.count('.')<2:
                return line,round(float(digits.replace(',',''))*{'K':1e3,'M':1e6,'B':1e9}[unit.upper()])
            return line,int(re.sub(r'\D','',digits))
    return None,None


def next_click(lines, method):
    """What to click now: its name and the point. None while there is nothing."""
    def middle(box):
        return (box[0]+box[2])//2,(box[1]+box[3])//2
    if method==INVENTORY:
        confirm = find(lines,'Confirm')
        if confirm:
            # Selling and enchanting ask in the same box.
            return ('confirm',middle(confirm)) if find(lines,'Appraise for') else None
        button = find(lines,'Appraise Fish',.85)
        return button and ('open',middle(button))
    # The player's own words float around as well, so only trust whole menus.
    first = [box for box in (find(lines,text) for text in ('Can you tell me the price of this','Who are you',
             'Can you tell me how to sell a fish')) if box]
    others = first+[box for box in (find(lines,"How does 'appraising' work"),find(lines,'Nevermind')) if box]
    if others:
        row = find(lines,'Can you appraise it again') or find(lines,'Can you appraise this fish')
        if row and any(row[1]<box[1] for box in others):
            fish = find(lines,'this fish')
            return 'ask' if first or fish and fish[1]<row[3] and fish[3]>row[1] else 'again',middle(row)
        return
    question,_ = asked(lines)
    if question:
        for line in lines:
            # Short, on a busy picture: it also comes out as eyes!" or Ye III.
            letters = re.sub('[^a-z]','',line.text.lower())
            if 'ye' in letters and len(letters)<7 and line.words[0].box[1]>question.words[0].box[3]:
                return 'yes',middle(max((w.box for w in line.words),key=lambda box:box[2]-box[0]))


def inventory_part(image):
    """Where the inventory is. It keeps its size in pixels in a small window, so there it takes a larger part."""
    height,width = image.shape[:2]
    side = max(round(.3*width),345)
    return [max(0,width//2-side),max(0,min(round(.4*height),height-470)),min(width,width//2+side),round(.97*height)]


def held_slot(image):
    """The picture of the held item in the hotbar or inventory, or None. Its frame is white."""
    left,top,right,_ = inventory_part(image)
    area = image[top+60:,left:right]
    white = cv.inRange(area,(225,225,225),(255,255,255))
    # The scroll bar can touch the frame.
    white &= ~cv.morphologyEx(white,cv.MORPH_OPEN,np.ones((9,9),np.uint8))
    lines = [cv.morphologyEx(white,cv.MORPH_OPEN,np.ones(shape,np.uint8)) for shape in ((25,1),(1,25))]
    # Other text can cross the frame and leave gaps.
    frame = cv.dilate(cv.copyMakeBorder(lines[0]|lines[1],7,7,7,7,cv.BORDER_CONSTANT),np.ones((15,15),np.uint8))
    shapes,_ = cv.findContours(frame,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
    for shape in shapes:
        x,y,w,h = cv.boundingRect(shape)
        w,h = w-14,h-14
        if not 38<=w<190 or abs(w-h)>max(4,w//12):
            continue
        slot = white[y:y+h,x:x+w]
        # The star of a favourite covers part of the top line.
        sides = sorted(line.max(axis=axis).mean()/255 for line,axis in
                       ((slot[:,:3],1),(slot[:,-3:],1),(slot[:3],0),(slot[-3:],0)))
        if sides[1]>.8:
            return area[y+3:y+h-3,x+3:x+w-3]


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


def under_author(lines):
    """The lines of the label above the fish in hand, without its first one, "kana (@daunt404)"."""
    for line in sorted(lines,key=lambda line:-line.box[1]):
        if re.search(r'[(@]|\d{3}',line.text):
            return [other for other in lines if other.box[1]>line.box[1]+3]
    return lines


class Appraiser:
    """`look` gives a picture of the whole window, `click` and `tap` act on the game, `wait` passes the time."""
    def __init__(self, look, click, tap, wait, wanted, method, tries=None, report=lambda text:None,
                 read=words.read, clock=time.monotonic):
        self.look,self.click,self.tap,self.wait = look,click,tap,wait
        self.read,self.clock,self.report = read,clock,report
        self.wanted,self.method,self.limit = set(wanted),method,tries
        self.tries = self.spent = self.idle = 0
        self.fish = None   # The words of its own name.
        self.place = None   # Where the label above it was.
        self.slot = None   # The picture of it in the hotbar or inventory,
        self.texts = []   # and what was read there.
        self.state = set(),set()   # Its mutations and what its weight was read as.
        self.ways = cycle(MENU)
        self.looks = cycle(LABEL)

    def lines(self, image, area, scale=None, colored=False):
        """The text in this part of the window, in the window's own pixels."""
        left,top,right,bottom = area
        if scale:
            # A larger window has larger letters.
            scale = max(1,scale*min(1,1080/len(image)))
        def moved(box):
            return box[0]+left,box[1]+top,box[2]+left,box[3]+top
        return [words.Line(line.text,moved(line.box),[words.Word(w.text,moved(w.box)) for w in line.words])
                for line in self.read(image[top:bottom,left:right],scale,colored)]

    def part(self, image, name):
        if name==INVENTORY:
            return inventory_part(image)
        if name=='again':   # The Appraiser's menu after the first time.
            return [round(width/2+part*height) for width,height,part in
                    ((image.shape[1],len(image),-.03),(0,len(image),.46),(image.shape[1],len(image),.42),(0,len(image),.58))]
        height,width = image.shape[:2]
        return [round(part*side) for part,side in zip(AREAS[name],(width,height)*2)]

    def own(self, word):
        """Whether this word belongs to the fish's own name. More letters may be a mutation read as part of it."""
        return any(alike(word,[name])>=.55 and len(plain(word))<=len(plain(name))+2
                   for name in [*self.fish,*map(''.join,zip(self.fish,self.fish[1:]))])

    def label(self, image):
        """The texts that name the fish in hand, each read in another way, and their place."""
        last,self.slot = self.slot,held_slot(image)
        slot = self.slot
        if slot is not None:
            # It has nothing behind it, so an equal picture says the same again.
            if self.texts and last is not None and last.shape==slot.shape and cv.absdiff(last,slot).max()<=3:
                return self.texts,None
            # Dark names on the dark tile only show when brightened.
            bright = np.uint8(np.minimum(slot.max(axis=2)*(255/90),255))
            grow = 62/len(slot)
            self.texts = [' '.join(line.text for line in self.read(bright if way is None else slot,scale*grow,way is not False))
                          for scale,way in TILE]
            return self.texts,None
        if self.method==INVENTORY:
            return [],None   # The label above the fish is under the inventory, with other fish on top.
        texts,places = [],[]
        for scale,colored in next(self.looks):
            lines = under_author(self.lines(image,self.place or self.part(image,'fish'),scale,colored))
            texts.append(' '.join(line.text for line in lines))
            places += [line.box for line in lines if re.search(r'\d\s*[kt]',line.text,re.I)
                       or self.fish and any(map(self.own,line.text.split()))]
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
            return found,weights,[w for others in parts for w in others],near
        clear = any(others and all(map(self.own,others)) for others in parts)
        if clear and place:
            height,width = image.shape[:2]
            x,y = (place[0]+place[2])//2,(place[1]+place[3])//2
            self.place = max(0,x-width//11),max(0,y-height//12),min(width,x+width//11),min(height,y+height//15)
        elif not clear:
            self.place = None
        return found,weights,clear,near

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
            raise InterruptedError('Hold the fish, and search for it in the inventory so that it shows there.'
                                   if self.method==INVENTORY else
                                   'Hold the fish you want to appraise, and turn the camera so its name can be read.')
        self.fish = fish
        if near and not found&self.wanted:
            raise InterruptedError(f'Stopped to be safe: "{near[0]}" in its name looks like one you want.')
        self.state = found,weights
        return found

    def note(self, image):
        """What the note at the lower right says is new: the known names, and what was read of any other.
        And whether it can be read, which its line about the weight tells."""
        names,riddles,readable = set(),{},False
        for scale,colored in NOTE:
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
        cost = f', {self.spent:,} C$' if self.spent else ''
        return f'{self.tries} {"try" if self.tries==1 else "tries"}{cost}'

    def result(self):
        """Wait for the new name. Seeing a wanted one anywhere is enough.

        Going on needs two good looks at the whole name, or one at the note. The note says nothing about the size,
        and before it is late enough it may still be the last one.
        """
        start,before,clear,slot = self.clock(),self.state,0,self.slot
        seen,near,skip = set(),[],.7
        size = self.wanted&{'Big','Giant'}   # Only the name tells.
        # In the inventory a change shows by itself. Only the same weight again looks like none.
        settle = SETTLE if self.method==NPC else 2.2
        self.wait(.7 if self.method==NPC else .3)   # Nothing is ever new sooner.
        while True:
            image,passed = self.look(),self.clock()-start
            # The Appraiser offers the next one half a second after the new name shows, so the note is new by then.
            # His menu covers the name.
            back = self.method==NPC and passed>=1.1 and next_click(self.lines(image,self.part(image,'again')),NPC)
            if back and size and clear<2 and passed>=2.5:
                # A slow PC had no time to read the name before his menu covered it.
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
            new,riddles,readable = self.note(image) if late else (set(),[],False)
            if (found|new)&self.wanted:
                return found|new
            noted = readable and not near and (back or passed>=settle+.6) and not size
            if ((noted or clear>1) and not self.missed(riddles,seen)
                    and late):
                self.idle = 0 if changed or seen!=before[0] or not weights and self.slot is None else self.idle+1
                # What was not seen may still be there.
                self.state = seen if whole else seen|before[0],weights
                return seen|new
            if passed>=PATIENCE:
                raise InterruptedError(UNREAD)
            if self.method==NPC and not back and skip<=passed<2.5:
                # A click on what he says, once the name has changed, spares half a second of him saying it.
                self.click(self.speech(image))
                skip = passed+.25
            self.wait(.03)

    def speech(self, image):
        """Where the Appraiser's words are."""
        return round(image.shape[1]/2+.047*len(image)),round(.377*len(image))

    def missed(self, riddles, seen):
        """Whether the note tells of a new one that the name did not show."""
        return any(alike(text.split(),seen)<.5 for text in riddles)

    def last_look(self, image):
        """Before each payment. The note's last lines take a moment to show."""
        new,riddles,_ = self.note(image)
        if not new&self.wanted and self.missed(riddles,self.state[0]):
            raise InterruptedError(UNREAD)
        return self.done(new)

    def paid(self, cost):
        self.tries += 1
        self.spent += cost or 0
        found = self.result()
        self.report(f'{self.summary()}   /   {" ".join(n for n in NAMES if n in found) or "no mutation"}')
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
        since,tapped,last,button,yes,clicked = self.clock(),False,None,None,None,-9
        while not ended:
            image = self.look()
            # After the first time it is known where to look, which is much faster.
            again = self.method==NPC and self.tries and (last!='yes' or self.clock()-since<1.5)
            part = self.part(image,'again' if again else self.method)
            asking = self.method==INVENTORY and self.tries and button and last=='open' and self.clock()-clicked<1
            if asking:
                part = image.shape[1]//2-150,button[1]+100,image.shape[1]//2+150,button[1]+270
            if self.method==INVENTORY and self.tries and button and last=='confirm' and self.slot is not None:
                lines,step = [],('open',button)
            else:
                lines = self.lines(image,part,*((None,False) if asking else next(self.ways)))
                step = next_click(lines,self.method)
            if step and step[0]=='yes' and last not in ('ask','again','yes'):
                step = None   # Someone else's question.
            if yes and last in ('ask','yes') and (step and step[0]=='yes' or
                                                  not step and find(lines,"Sure! That'll cost")):
                # The rows are always around the same height. This one can be impossible to read, or come out as
                # one with the row below. It shows a moment after the question.
                if not step:
                    self.wait(.6)
                step = 'yes',(0,yes)
            shown = self.method==INVENTORY and find(lines,'Stacks')
            if not step and shown:
                # In a small window the chat can cover the button's text. It is at the left of the list, which is
                # in the middle and 660 pixels wide if there is room.
                width = image.shape[1]
                step = 'open',button or (round(width/2-min(264,.303*width)),(shown[1]+shown[3])//2-43)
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
                        'Appraise Fish was not found. This needs the Appraise Anywhere gamepass and a fish in hand. '
                        'If the chat covers the button, close the chat.'
                        if self.method==INVENTORY else 'The Appraiser did not answer. Stand next to him with the fish in hand.')
                else:
                    self.wait(.03 if self.tries else .1)
                continue
            name,point = step
            if self.method==NPC:
                # Only the text itself takes clicks. All rows start at the same place.
                point = round(image.shape[1]/2+.047*len(image)),point[1]
            if self.limit and self.tries>=self.limit:
                return f'Stopped after {self.summary()}. Not found yet.'
            if self.tries and name in ('again','confirm'):
                ended = self.last_look(image)
                if ended:
                    break
            if name=='ask':
                yes = round(.508*len(image))
            last,cost = name,asked(lines)[1]
            # Over a fish the cursor would open a description, and over the button it can open the chat. Between the
            # search and the X it does neither.
            self.click(point,(button[0]+450,button[1]+44) if name=='confirm' and button else
                       self.speech(image) if name in ('yes','again') else None)
            clicked = self.clock()
            if name=='open':
                button = point
            if name in ('yes','confirm','again'):
                # "Again" pays at once. Should he ask first after all, this waits in vain and the loop goes on.
                ended = self.paid(cost)
                since,tapped = self.clock(),False
            elif self.clock()-since>=PATIENCE:
                raise InterruptedError('The game does not react to the click. Is a fish in your hand?')
            else:
                self.wait(.05 if self.tries else .3)
        return ended

    def leave(self):
        """Close the Appraiser's menu if it is still open, since it covers the name."""
        image = self.look()
        for way in MENU:
            box = find(self.lines(image,self.part(image,NPC),*way),'Nevermind')
            if box:
                self.click((round(image.shape[1]/2+.047*len(image)),(box[1]+box[3])//2))
                self.wait(1.5)
                return


def run(hwnd, stop, wanted, method, tries, report):
    """Appraise in the real game until the end, a problem or F10. No `tries` means until it is there."""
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
        def look():
            wait(0)
            desktop.geometry(hwnd)   # Stops when Roblox is no longer in front.
            desktop.fast_screen.look()
            return view.grab()
        appraiser = Appraiser(look,click,tap,wait,wanted,method,tries,report)
        try:
            return appraiser.run()
        except InterruptedError as error:
            raise InterruptedError(f'{error} ({appraiser.summary()})' if appraiser.tries else str(error)) from error
