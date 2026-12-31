# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""The Lullaby: its reel, the metronome and steering with presses that must be on a mark."""
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

import cv2 as cv
import numpy as np

import paths   # Finds the code.
import desktop
from fishing import Settings
from lullaby import LAYOUTS, LullabyReel, Metronome, swing
from tracker import Controller, Reading, Tracker

HERE = Path(__file__).parent
# Read by eye on the track of 780: bar, fish, angle of the hand and the marks. A layout of None can't be told from one picture.
SEEN = {
    'Strengthening 140':((98,684),390,1),'Strengthening 330':((15,633),388,10),'Strengthening 390':((2,640),388,-63),
    'Strengthening 440':((14,670),388,76),'Resistant 150':((97,684),390,12),'Resistant 300':((21,617),282,-69),
    'Resistant 390':((3,628),139,-68),'Resistant 480':((3,652),97,-66),'Prismatic 128':((98,684),390,66),
    'Prismatic 310':((40,643),426,-16),'Prismatic 352':((3,617),442,-72),'Prismatic 366':((14,634),423,30),
    'Prismatic 520':((3,665),391,56),'Quickening 300':((52,706),374,38),'Quickening 360':((5,677),340,52),
    'Quickening 420':((3,687),324,-30),'Quickening 500':((3,714),358,86),'Fortuitous 290':((53,663),365,18),
    'Fortuitous 330':((27,645),345,87),'Fortuitous 400':((33,675),324,-88),'Fortuitous 430':((18,669),320,38),
    'outside 80':((35,389),470,10),'outside 81':((38,416),571,-59),'outside 83':((37,446),509,-23),'outside 84':((4,430),462,-25),
    'outside 86':((3,433),391,-52),'night Serene 10':((152,630),390,-54),'night Serene 40':((152,630),390,-28),
    'night Serene 70':((8,497),422,53),'night Strengthening 10':((152,630),390,-76),'night Strengthening 40':((51,530),407,48),
    'night Strengthening 70':((21,516),492,-6),'night Quickening 10':((152,630),390,-19),'night Quickening 40':((43,522),408,61),
}
# In these it is still sliding in, or rests a little lower at first.
ROWS = {'Strengthening 140':171,'Prismatic 128':174,'night Serene 10':171,'night Serene 40':171,'night Serene 70':171}
MODES = {'Strengthening':'middle','Resistant':'ends and middle','Prismatic':'ends','Quickening':'left','Fortuitous':'right',
         'outside':'middle','night Serene':'ends','night Strengthening':'middle','night Quickening':'left'}


def pictures():
    path = HERE/'lullaby.npz'
    if not path.exists():
        raise unittest.SkipTest('lullaby.npz is not public: it holds pictures from videos.')
    with np.load(path) as data:
        for name in SEEN:
            frame = np.full((285,1920,3),90,np.uint8)
            frame[:,540:1380] = cv.imdecode(data[name],cv.IMREAD_COLOR)
            yield name,frame


def lit_differently(frame, light, row):
    """The same reel in another place: what is behind it as dark or as bright as can be."""
    y,x = np.mgrid[:285,:1920]
    reel = (abs(x-960)<394)&(abs(y-row)<23) | (np.hypot(x-960,y-row+9)<167)&(y<row) | (abs(x-960)<220)&(abs(y-row-50)<8)
    # The hand reaches out of the ring, and the fish line out of the track.
    reel |= (np.hypot(x-960,y-row+18)<215)&(y<row-8)&(frame.min(axis=2)>235) | (abs(y-row)<34)&(frame.max(axis=2)<100)
    return np.where(reel[:,:,None],frame,(frame*.08 if light=='dark' else 215+frame*.155).astype(np.uint8))


class ReelTests(unittest.TestCase):
    def check(self, name, frame):
        bar,fish,angle = SEEN[name]
        reel = LullabyReel()
        found = reel.locate(frame,1.)
        self.assertIsNotNone(found)
        left,right,at,row,span,start = found
        self.assertAlmostEqual(start,570,delta=2)
        self.assertAlmostEqual(row,ROWS.get(name,168),delta=2)
        self.assertAlmostEqual(left-start,bar[0],delta=8)
        self.assertAlmostEqual(right-start,bar[1],delta=8)
        self.assertAlmostEqual(at-start,fish,delta=5)
        if '366' not in name:   # There the ray covers the hand.
            self.assertIsNotNone(reel.hand)
            self.assertAlmostEqual(reel.hand[0],angle,delta=5)

    def test_real_pictures_by_day_and_night(self):
        for name,frame in pictures():
            with self.subTest(name):
                self.check(name,frame)

    def test_very_bright_and_very_dark_places(self):
        for name,frame in pictures():
            for light in ('dark','bright'):
                with self.subTest(name,light=light):
                    self.check(name,lit_differently(frame,light,ROWS.get(name,168)))

    def test_the_marks_of_each_mode(self):
        for name,frame in pictures():
            with self.subTest(name):
                reel = LullabyReel()
                reel.locate(frame,1.)
                mode = MODES[name.rsplit(' ',1)[0]]
                # The hand may cover the mark in a single picture. Then it must not be taken for another mode.
                self.assertIn(reel.layout,(mode,None))
        for mode,wanted in MODES.items():
            reel = LullabyReel()
            for i,(name,frame) in enumerate(pictures()):
                if name.rsplit(' ',1)[0]==mode:
                    reel.locate(frame,1+i*.05)
            self.assertEqual(reel.layout,wanted,mode)

    def test_nothing_is_found_without_the_moon(self):
        for frame in (np.full((285,1920,3),90,np.uint8),np.full((285,1920,3),222,np.uint8),
                      np.random.default_rng(1).integers(0,255,(285,1920,3),np.uint8)):
            reel = LullabyReel()
            self.assertIsNone(reel.locate(frame,1.))
            self.assertFalse(reel.found)


def recorded():
    """What the hand did in kana's recordings: (mode, times, angles, when each mark was lit)."""
    with np.load(HERE/'lullaby-run.npz') as data:
        for mode in ('Strengthening','Resistant','Prismatic','Quickening','Fortuitous'):
            times,angles,_ = data[mode].astype(float).T
            yield mode,times,angles,data[f'lit {mode}'].astype(float)


class MetronomeTests(unittest.TestCase):
    def follow(self, times, angles, layout, pace, start):
        """Look at the recorded hand this often: [(now, chances)]."""
        metronome,said = Metronome(),[]
        for now in np.arange(times[0]+start,times[-1],pace):
            i = np.searchsorted(times,now,side='right')-1
            metronome.look(times[i],(angles[i],10.),layout)
            said.append((now,metronome.chances(now)))
        return said

    def test_chances_are_while_the_marks_are_lit(self):
        for mode,times,angles,lit in recorded():
            for pace in (1/60,1/30,1/20):
                for start in (0,.011,.027,.2):
                    with self.subTest(mode,pace=round(1/pace),start=start):
                        said = self.follow(times,angles,MODES[mode],pace,start)
                        used = set()
                        for now,chances in said:
                            for first,last,_ in chances:
                                # What it does is decided at most this long before.
                                if first<now+.12 and lit[0,0]<last and first<lit[-1,1]:
                                    inside = (lit[:,0]-.015<first)&(last<lit[:,1]+.015)   # About as exact as the recording.
                                    self.assertTrue(inside.any(),(now,first,last,lit.round(3).tolist()))
                                    used.add(int(inside.argmax()))
                        possible = {i for i,(a,b) in enumerate(lit) if a>times[0]+1 and b<times[-1]-.1}
                        self.assertGreaterEqual(len(used&possible),.85*len(possible))

    def test_a_chance_leaves_room_on_slow_laptops(self):
        for mode,times,angles,_ in recorded():
            for now,chances in self.follow(times,angles,MODES[mode],1/20,0)[24:]:
                for first,last,_ in chances:
                    self.assertGreater(last-first,.070)

    def test_no_chances_without_the_hand(self):
        _,times,angles,_ = next(recorded())
        metronome = Metronome()
        for t,a in zip(times[:90],angles[:90]):
            metronome.look(t,(a,10.),'middle')
        self.assertTrue(metronome.chances(times[89]))
        self.assertEqual(metronome.chances(times[89]+.3),())

    def test_a_hand_that_jumps_is_followed_again(self):
        _,times,angles,_ = next(recorded())
        metronome = Metronome()
        for t,a in zip(times[:80],angles[:80]):
            metronome.look(t,(a,10.),'middle')
        after = times[79]+.02
        chances = []
        for t,a in zip(times[100:170],angles[100:170]):
            metronome.look(t-times[100]+after,(a,10.),'middle')
            chances = metronome.chances(t-times[100]+after)
        self.assertTrue(chances)
        phase,speed = metronome.motion
        self.assertLess(abs(metronome.off(t-times[100]+after,a)),8)

    def test_the_players_taste_moves_the_chances(self):
        _,times,angles,_ = next(recorded())
        first = []
        for later in (0,.03):
            metronome = Metronome(later)
            for t,a in zip(times[:90],angles[:90]):
                metronome.look(t,(a,10.),'middle')
            first.append(metronome.chances(times[89])[-1][0])
        self.assertAlmostEqual(first[1]-first[0],.03,delta=.001)


SWINGS = {'middle':1.57,'ends and middle':1.5,'ends':.833,'left':.80,'right':.79}


def play(number, layout, every=1, lag=3, width=430, seek=True, pull=1.5, plain=False, blind=None):
    """Steer an imitated bar after the fish of one of kana's own reels, with a metronome that swings on.

    Returns the hits, the misses, the presses beyond the first on one mark and the share of time off the fish.
    """
    with np.load(HERE/'migu-run.npz') as data:
        fishes = data[f'fish{number}']
    speed_of_hand,phase = 360/SWINGS[layout],37*number
    controller,metronome = Controller(160),Metronome()
    controller.seek = seek
    half,position,speed = width/780/2,.5,0.
    buttons,held,down,taken = [False]*lag,False,False,None
    hits = misses = twice = off = 0
    # The hand swings for a while before the fish moves, as in the game.
    for i in range(-90,len(fishes)):
        now,fish = 5+i/60,float(fishes[max(0,i)])
        if i%every==0:
            angle = float(swing(phase+speed_of_hand*now))
            covered = blind and blind[0]<now-5<blind[1]
            metronome.look(now,None if covered or abs(angle)>87 else (angle+1.5*np.sin(i*7.),10.),layout)
            reading = Reading(round((position-half)*780),round((position+half)*780),fish,20,780,0,'Lullaby')
            down = controller.step(reading,now) if plain else controller.step_on_marks(reading,now,metronome.chances(now))
        buttons.append(down)
        acts = buttons.pop(0)
        if acts and not held:
            # The press counts for the hand that the player sees a moment later.
            at = (phase+speed_of_hand*(now+.017))%360
            on = [m for m,before,after in LAYOUTS[layout] if before<=(at-m+180)%360-180<=after]
            visit = (on[0],round((phase+speed_of_hand*now-on[0])/360)) if on else None
            hits,misses,twice = hits+(on!=[] and visit!=taken),misses+(not on),twice+(on!=[] and visit==taken)
            taken = visit or taken
        held = acts
        if i<0:
            continue   # The bar rests until the fish starts.
        speed += (pull if acts else -pull)/60
        position += speed/60
        if not half<=position<=1-half:
            position,speed = min(1-half,max(half,position)),-.35*speed
        off += abs(fish/780-position)>half
    return hits,misses,twice,off/len(fishes),len(fishes)/60


class SteeringTests(unittest.TestCase):
    def all(self, layout, **how):
        """Hits and misses in ten seconds, double presses and the share of time off the fish, over all nine reels."""
        hits,misses,twice,off,seconds = np.array([play(i,layout,**how) for i in range(9)]).T
        return hits.sum()/seconds.sum()*10,int(misses.sum()),int(twice.sum()),float((off*seconds).sum()/seconds.sum())

    def test_every_press_lands_on_a_mark_in_every_mode(self):
        for layout in LAYOUTS:
            with self.subTest(layout):   # At 20 pictures a second, as on a slow laptop.
                hits,misses,twice,off = self.all(layout,every=3)
                self.assertEqual((misses,twice),(0,0))
                self.assertGreater(hits,9*len(LAYOUTS[layout])/SWINGS[layout])
                self.assertLess(off,.08)

    def test_a_fast_pc_does_it_too(self):
        for layout in LAYOUTS:
            with self.subTest(layout):
                for number in (0,4):
                    _,misses,twice,off,_ = play(number,layout)
                    self.assertEqual((misses,twice),(0,0))
                    self.assertLess(off,.16)

    def test_a_bar_as_wide_as_kanas_hardly_ever_loses_the_fish(self):
        for layout in LAYOUTS:
            hits,misses,_,off = self.all(layout,width=590,every=3)
            self.assertEqual(misses,0)
            self.assertLess(off,.02,layout)

    def test_ordinary_steering_would_miss_all_the_time(self):
        self.assertGreater(self.all('middle',plain=True,every=3)[1],50)

    def test_without_the_bonus_it_presses_less_but_never_beside_a_mark(self):
        hits,misses,_,off = self.all('ends',every=3)
        fewer,none,_,still = self.all('ends',every=3,seek=False)
        self.assertEqual((misses,none),(0,0))
        self.assertLess(fewer,.8*hits)
        self.assertLess(still,off+.03)

    def test_no_press_while_the_hand_is_covered(self):
        presses = []
        step = Controller.click
        def spy(controller, down, now):
            presses.append(now-5) if down else None
            step(controller,down,now)
        with patch.object(Controller,'click',spy):
            play(2,'ends',every=2,blind=(1.,2.5))
        self.assertFalse([p for p in presses if 1.3<p<2.5])
        self.assertTrue([p for p in presses if p>2.6])


class WiringTests(unittest.TestCase):
    def test_automatic_knows_the_rod_before_it_steers(self):
        for name,frame in pictures():
            with self.subTest(name):
                for profile in (None,{'rod':'Lullaby'}):
                    tracker = Tracker((1920,1017),profile)
                    reading = tracker.locate(frame)
                    self.assertEqual(reading.profile_name,'Lullaby')
                    self.assertAlmostEqual(reading.fish-reading.lane_start,SEEN[name][1],delta=6)
                    self.assertIsNotNone(tracker.lullaby)

    def test_smaller_windows(self):
        for name,frame in pictures():
            if name in ROWS:
                continue
            for size in ((1366,705),(1280,697)):
                with self.subTest(name,size=size):
                    zoom = min(size[0]*780/1920,size[1]*.779)/780
                    tracker = Tracker(size)
                    left,top,right,bottom = tracker.roi
                    place = np.float32([[zoom,0,size[0]/2-960*zoom],[0,zoom,(bottom-top)*.585-168*zoom]])
                    small = cv.warpAffine(frame,place,(right-left,bottom-top),flags=cv.INTER_AREA,borderValue=(90,90,90))
                    reading = tracker.locate(small)
                    self.assertEqual(reading.profile_name,'Lullaby')
                    self.assertAlmostEqual((reading.fish-reading.lane_start)/zoom,SEEN[name][1],delta=9)
                    if 'Prismatic 366'!=name:
                        self.assertAlmostEqual(tracker.lullaby[0].hand[0],SEEN[name][2],delta=6)

    def loop(self, covered=False, **settings):
        """Run the macro on an imitated reel: when the left button went down, on the clock and in degrees of the swing."""
        clock,pressed,stop = [0.],[],threading.Event()
        def wait(delay):
            clock[0] += max(.012,delay)
            if clock[0]>4:
                stop.set()
        def hand():
            return None if covered else (float(swing(432*clock[0])),10.)
        def locate(_):
            reel.hand = hand()
            fish = 960+120*np.sin(3*clock[0])
            return Reading(800,1100,float(fish),150,780,570,'Lullaby')
        reel = Mock(hand=None,layout='ends')
        with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
              patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
              patch.object(desktop,'Capture') as capture,
              patch.object(desktop.CatchNotice,'visible',return_value=False),
              patch.object(desktop.Caption,'visible',return_value=False),
              patch.object(desktop.HookMeter,'visible',return_value=True),
              patch.object(desktop,'rod_equipped',return_value=None),
              patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0]),
              patch.object(stop,'wait',side_effect=wait),
              patch.object(desktop.Mouse,'move'),
              patch.object(desktop,'Tracker') as tracker):
            def down(event, *_):
                if event==desktop.con.MOUSEEVENTF_LEFTDOWN:
                    pressed.append((clock[0],432*(clock[0]+.02)%360))
            api.mouse_event.side_effect = down
            api.GetAsyncKeyState.return_value = 0
            api.GetCursorPos.return_value = (0,0)
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            capture.return_value.__enter__.return_value.grab.return_value = np.zeros((300,1920,3),np.uint8)
            tracker.return_value.blade = tracker.return_value.oppressor = tracker.return_value.migu = None
            tracker.return_value.profile = None
            tracker.return_value.zoom = 1.
            tracker.return_value.lullaby = reel,570,150
            tracker.return_value.locate.side_effect = locate
            desktop.run(99,Settings(cast=False,shake=False,auto_equip=False,**settings),None,False,stop,lambda *_:None)
        return pressed

    def test_the_macro_presses_only_on_marks(self):
        pressed = self.loop()
        self.assertGreater(len(pressed),4)
        for at,phase in pressed:
            self.assertTrue(any(-44<=(phase-middle+180)%360-180<=27 for middle in (90,270)),(at,phase))
        self.assertEqual(self.loop(covered=True),[])

    def test_the_taste_and_the_switch_reach_the_steering(self):
        seen = []
        step = Controller.step_on_marks
        def spy(controller, *args):
            seen.append(controller.seek)
            return step(controller,*args)
        with patch.object(Controller,'step_on_marks',spy), patch.object(desktop,'Metronome',wraps=Metronome) as made:
            self.loop(lullaby=False,lullaby_ms=40)
        self.assertEqual(set(seen),{False})
        made.assert_called_with(.04)


if __name__=='__main__':
    unittest.main()
