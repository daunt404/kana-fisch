# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""MiguRod: its reel in every skin, the slashes and the counterattack."""
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

import cv2 as cv
import numpy as np

import paths   # Finds the code.
import desktop
from fishing import Settings
from hook import ReelCue, ReelSize
from migu import Counterattack, MiguReel, Slashes, counter_line, guitar
from tracker import Controller, Reading, Tracker

# What each picture shows, read by eye: skin, bar, fish and slash marks on the track of 780.
SEEN = {
    'chroma 6.23':('MiguRod',(437,590),628,(261,348,495)),
    'chroma 4.0':('MiguRod',(235,545),390,()),
    'nomast 4.5':('MiguRod',(308,461),237,(106,364,450)),
    'default 8':('MiguRod',(545,777),639,(141,248)),
    'default 24':('MiguRod',(2,328),135,(257,492,731)),
    'golden 16':('Golden MiguRod',(423,731),551,(334,)),
    'golden 43':('Golden MiguRod',(311,550),442,(333,)),
    'boukar 19.5':('Boukar',(142,374),154,(270,471,613)),
    'boukar 25':('Boukar',(2,234),433,()),
    'makhro 121.6':('Makhroing',(163,475),401,(571,)),
    'makhro 123':('Makhroing',(242,555),431,(164,294,571)),
    'dock 4':('Makhroing',(246,476),346,(474,)),
    'dock 14':('Makhroing',(303,536),601,(167,347,476)),
    'dock 16':('Makhroing',(537,770),622,()),
    'sand 7':('Makhroing',(466,777),478,(129,224,667)),
    'sand 8':('Makhroing',(260,572),448,(130,226,669)),
    'phone 0.5':("Mankind's Demise",(313,461),204,(46,362,585,693)),
    'phone 9':("Mankind's Demise",(97,158),137,()),
    'phone 12':("Mankind's Demise",(189,248),160,(517,666)),
    'phone 24':("Mankind's Demise",(545,571),516,()),
    'mankind 20':("Mankind's Demise",(162,490),223,(358,383,506)),
    'mankind 21.5':("Mankind's Demise",(2,329),183,(358,)),
}


# How far the white line of the counterattack is from the middle, on a track of 780.
METERS = {'chroma 7.6':-82,'chroma 29.97':166,'chroma 48.07':157,'chroma 48.2':53,'chroma 48.27':-4,'chroma 41.6':-122,
          'phone 4.0':-161,'chroma 6.0':None,'phone 9.0':None}


def stored():
    path = Path(__file__).with_name('migu.npz')
    if not path.exists():
        raise unittest.SkipTest('migu.npz is not public: it holds pictures from videos.')
    return path


def pictures():
    with np.load(stored()) as data:
        for name in SEEN:
            frame = np.full((302,1920,3),90,np.uint8)
            frame[:,455:1465] = cv.imdecode(data[name],cv.IMREAD_COLOR)
            yield name,frame


class ReelTests(unittest.TestCase):
    def test_every_skin_is_read_in_real_pictures(self):
        for name,frame in pictures():
            skin,bar,fish,marks = SEEN[name]
            with self.subTest(name):
                reel = MiguReel()
                self.assertGreater(guitar(frame),0)
                self.assertIsNotNone(reel.locate(frame,1.))
                self.assertEqual(reel.skin,skin)
                self.assertLessEqual(max(abs(a-b) for a,b in zip(reel.bar,bar)),8,reel.bar)
                self.assertLessEqual(abs(reel.fish-fish),4)
                self.assertEqual(len(reel.marks),len(marks),reel.marks)
                self.assertLessEqual(max((abs(x-b) for (x,_),b in zip(sorted(reel.marks),marks)),default=0),5,reel.marks)

    def test_a_track_of_the_same_color_is_not_enough(self):
        # Evil Pitchfork's is dark red like that of Mankind's Demise.
        frame = np.full((285,1920,3),(120,150,165),np.uint8)
        frame[153:181,570:1350] = (12,10,50)
        frame[147:187,790:1130] = 250
        frame[141:193,957:964] = (28,28,107)
        reel = MiguReel()
        self.assertIsNone(reel.locate(frame,1.))
        self.assertFalse(reel.found)

    def test_nothing_is_found_without_a_reel(self):
        frame = np.full((302,1920,3),90,np.uint8)
        self.assertEqual(guitar(frame),0)
        self.assertIsNone(MiguReel().locate(frame,1.))


class WiringTests(unittest.TestCase):
    def test_automatic_knows_the_rod_in_every_skin(self):
        for name,frame in pictures():
            with self.subTest(name):
                _,bar,fish,_ = SEEN[name]
                tracker = Tracker((1920,1080))
                reading = tracker.locate(frame)
                self.assertEqual(reading.profile_name,'MiguRod')
                self.assertAlmostEqual(reading.fish-reading.lane_start,fish,delta=4)
                self.assertAlmostEqual(reading.left-reading.lane_start,bar[0],delta=8)
                self.assertEqual(len(tracker.migu[0].marks),len(SEEN[name][3]))

    def test_the_reel_is_noticed_at_once(self):
        for name,frame in pictures():
            with self.subTest(name):
                for rod in (None,'MiguRod'):
                    self.assertTrue(ReelCue(1920,1080,rod).confirm(frame))

    def test_a_larger_reel_is_measured(self):
        frame = dict(pictures())['golden 16']
        for size in (1.,1.13,.9):
            sizes = ReelSize()
            # The middle of the reel stays where it is.
            middle = np.float32([[size,0,960*(1-size)],[0,size,176*(1-size)]])
            view = cv.warpAffine(frame,middle,(1920,302),borderMode=cv.BORDER_REPLICATE)
            found = next(filter(None,(sizes.look(view) for _ in range(12))),0)
            self.assertAlmostEqual(found,size,delta=.015)

    def loop(self, **settings):
        """Run the macro on an imitated counterattack: when it pressed, with the line in the middle at 1.5 s."""
        clock,pressed,stop = [0.],[],threading.Event()
        def wait(delay):
            clock[0] += max(.004,delay)
            if clock[0]>2.2:
                stop.set()
        def line(*_):
            return 780*(clock[0]-1.5) if 1.1<clock[0]<1.9 else None
        with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
              patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
              patch.object(desktop,'Capture') as capture,
              patch.object(desktop.CatchNotice,'visible',return_value=False),
              patch.object(desktop.Caption,'visible',return_value=False),
              patch.object(desktop.HookMeter,'visible',return_value=True),
              patch.object(desktop,'rod_equipped',return_value=None),
              patch.object(desktop,'counter_line',side_effect=line),
              patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0]),
              patch.object(stop,'wait',side_effect=wait),
              patch.object(desktop.Mouse,'special_action',side_effect=lambda *_:pressed.append(clock[0]) or True),
              patch.object(desktop,'Tracker') as tracker):
            api.GetAsyncKeyState.return_value = 0
            api.GetCursorPos.return_value = (0,0)
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            capture.return_value.__enter__.return_value.grab.return_value = np.zeros((300,1920,3),np.uint8)
            tracker.return_value.blade = tracker.return_value.oppressor = None
            tracker.return_value.profile = None
            tracker.return_value.zoom = 1.
            tracker.return_value.migu = Mock(marks=[],fish=330.),570,150
            tracker.return_value.locate.return_value = Reading(800,1000,900.,150,780,570,'MiguRod')
            desktop.run(99,Settings(cast=False,shake=False,auto_equip=False,**settings),
                        None,False,stop,lambda *_:None)
        return pressed

    def test_the_counterattack_is_pressed_once_in_the_middle(self):
        pressed = self.loop()
        self.assertEqual(len(pressed),1)
        self.assertAlmostEqual(pressed[0],1.5-.02,delta=.012)   # A click acts a moment later.
        later, = self.loop(counter_ms=60)
        self.assertAlmostEqual(later-pressed[0],.06,delta=.012)
        self.assertEqual(self.loop(counterattack=False),[])

    def test_the_slashes_reach_the_steering(self):
        step = desktop.Fishing.step
        for on in (True,False):
            avoided = []
            def spy(loop, *args, avoid=()):
                avoided.append(avoid)
                return step(loop,*args)
            with patch.object(desktop.Fishing,'step',spy), patch.object(desktop.Slashes,'coming',return_value=((.5,.3),)):
                self.loop(dodge=on)
            self.assertEqual(any(avoided),on)


class CounterTests(unittest.TestCase):
    def test_the_line_is_found_in_real_pictures(self):
        with np.load(stored()) as data:
            for name,place in METERS.items():
                with self.subTest(name):
                    view = cv.imdecode(data[f'meter {name}'],cv.IMREAD_COLOR)
                    lane = 868/776*780 if 'phone' in name else 780
                    found = counter_line(view,view.shape[1]/2,lane)
                    if place is None:
                        self.assertIsNone(found)
                    else:
                        self.assertAlmostEqual(found,place,delta=6)


    def test_the_middle_is_foretold_from_few_looks(self):
        # The line rests for a moment while the meter pops up, then crosses at the same speed every time.
        times,places = np.array([0,.05,.075,.10,.5,.6]),np.array([-275,-320,-310,-290,16,93])
        for pace in (.017,.05,.07):
            for start in np.arange(0,pace,.01):
                counter,said = Counterattack(),None
                for now in np.arange(start,.6,pace):
                    due = counter.due(5+now,float(np.interp(now,times,places)))
                    if due and due-5-now<.12:
                        said = due-5
                        break
                self.assertIsNotNone(said)
                self.assertAlmostEqual(said,.479,delta=.02)

    def test_a_line_from_the_right_and_a_faster_one(self):
        for speed in (-765,1000):
            counter = Counterattack(.03)
            for now in np.arange(0,.25,.017):
                due = counter.due(now,-280*np.sign(speed)+speed*now)
            self.assertAlmostEqual(due,280/abs(speed)+.03,delta=.012)

    def test_nothing_is_due_without_a_line(self):
        counter = Counterattack()
        self.assertIsNone(counter.due(0,None))
        self.assertIsNone(counter.due(.02,-200.))


def blink(age, period):
    """How white a mark is: it starts red and is white half a period later."""
    phase = age/period%1
    return 1-abs(2*phase-1)


class SlashTests(unittest.TestCase):
    def watch(self, slashes, x, born, ages, period):
        for age in ages:
            slashes.look([(x,blink(age,period))],born+age,.017)
        return dict((round(a*780),wait) for a,wait in slashes.coming(born+ages[-1]))

    def test_the_blinking_tells_when_a_slash_lands(self):
        # Measured on recordings: .90 s after the mark shows up with Mastery, and 1.9 s without.
        for period,lands in ((.30,.90),(.70,1.90)):
            for late in (0,.04):
                ages = late+np.arange(0,.25,.017)
                waits = self.watch(Slashes(),300,5.,ages,period)
                self.assertAlmostEqual(waits[300],lands-ages[-1],delta=.045)

    def test_a_mark_that_vanishes_lands_soon(self):
        slashes = Slashes()
        self.watch(slashes,300,5.,np.arange(0,1.70,.017),.70)
        for age in np.arange(1.70,1.76,.017):
            slashes.look([],5+age,.017)
        (_,wait), = slashes.coming(5+1.76)
        self.assertAlmostEqual(wait,.07,delta=.03)
        self.assertEqual(slashes.coming(5+2.1),())

    def test_a_single_odd_look_is_no_slash(self):
        slashes = Slashes()
        slashes.look([(300,.1)],5,.017)
        self.assertEqual(slashes.coming(5),())


def play(number, dodge=True, every=1, lag=3, width=155, mastery=True):
    """Let the macro steer an imitated bar through one of kana's own reels.

    The fish and the marks are the recorded ones. Returns the slashes taken and the share of time off the fish.
    No slash landed within 100 pixels of the fish, so only a wide bar has to leave its middle.
    Without Mastery the marks show up a second sooner, and the bar is pulled less.
    """
    with np.load(Path(__file__).with_name('migu-run.npz')) as data:
        fishes,marks = data[f'fish{number}'],data[f'marks{number}']
    period,lands = (.30,.90) if mastery else (.70,1.90)
    marks = [(x,born+.90-lands) for x,born in marks]
    pull = 2.25 if mastery else 1.5
    controller,slashes = Controller(160),Slashes()
    half = width/780/2
    begin = max(0,int(np.flatnonzero(abs(fishes.astype(int)-fishes[0])>5)[0])-(6 if mastery else 70))
    position,speed = .5,0.
    buttons,down,hits,off = [False]*lag,False,0,0
    for i in range(begin,len(fishes)):
        now = i/60
        if i%every==0:
            seen = [(x,blink(now-born,period)) for x,born in marks if born<=now<born+lands-.133]
            slashes.look(seen,now,every/60)
            reading = Reading(round((position-half)*780),round((position+half)*780),float(fishes[i]),20,780,0,'MiguRod')
            down = controller.step(reading,now,avoid=slashes.coming(now) if dodge else ())
        buttons.append(down)
        rate = pull if buttons.pop(0) else -pull
        speed += rate/60
        position += speed/60
        if not half<=position<=1-half:
            position,speed = min(1-half,max(half,position)),-.35*speed
        off += abs(fishes[i]/780-position)>half
        hits += sum(abs(x/780-position)<half for x,born in marks if 0<=now-born-lands<1/60)
    return hits,off/(len(fishes)-begin)


class DodgeTests(unittest.TestCase):
    def all(self, **how):
        """Slashes taken in all nine reels, and the usual share of time off the fish."""
        hits,off = zip(*(play(i,**how) for i in range(9)))
        return sum(hits),np.mean(off)

    def test_a_cut_bar_stays_on_the_fish(self):
        hits,off = self.all()
        self.assertEqual(hits,0)
        self.assertLess(off,self.all(dodge=False)[1]+.01)

    def test_a_wide_bar_dodges_what_it_can(self):
        # Marks on both sides of the fish can't all be dodged: two hits remain even for a player who knows them all.
        for mastery in (True,False):
            blind,_ = self.all(dodge=False,width=310,mastery=mastery)
            hits,off = self.all(width=310,mastery=mastery)
            self.assertGreater(blind,20)
            self.assertLessEqual(hits,8)
            self.assertLess(off,.15)

    def test_a_medium_bar_dodges_nearly_all(self):
        self.assertGreater(self.all(dodge=False,width=230)[0],4)
        self.assertLessEqual(self.all(width=230)[0],1)

    def test_slow_laptops_dodge_too(self):
        hits,_ = self.all(width=310,every=3)
        self.assertLessEqual(hits,8)


if __name__=='__main__':
    unittest.main()
