# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Remembrance's reel in both modes: two fish, of which the dark one must stay out of the bar."""
from pathlib import Path
import unittest

import cv2 as cv
import numpy as np

import paths   # Finds the code.
from remembrance import RemembranceReel, aim
from tracker import Controller, Reading, Tracker

HERE = Path(__file__).parent
# Checked by eye on the track of 780: the ends of the bar, the white and the dark fish, and the row of the track.
# An end behind a line was worked out from the other one. The dark line is in front where both meet.
SEEN = {
    'Living 2.77':((310,470),390,235,140), 'Living 4.00':((310,470),390,235,136), 'Living 4.80':((309,468),390,244,136),
    'Living 5.67':((216,375),274,274,136), 'Living 6.60':((4,163),186,266,136), 'Living 8.00':((179,338),130,238,136),
    'Living 9.87':((463,622),112,220,136), 'Living 11.00':((28,187),102,202,136), 'Living 12.67':((98,257),219,216,136),
    'Living 13.03':((13,173),258,240,136), 'Living 14.00':((318,477),324,311,136), 'Living 14.43':((291,450),343,343,136),
    'Living 14.93':((284,443),357,382,136), 'Living 16.90':((298,458),372,456,136), 'Living 18.00':((311,470),380,541,136),
    'Living 19.80':((303,462),410,638,136), 'Departed 3.43':((310,470),390,235,143), 'Departed 4.50':((310,470),390,235,136),
    'Departed 5.67':((318,477),390,240,136), 'Departed 7.20':((143,302),404,314,136), 'Departed 7.97':((247,407),408,328,136),
    'Departed 9.50':((335,495),412,334,136), 'Departed 10.77':((310,469),412,334,136), 'Departed 12.20':((337,497),414,336,136),
    'Departed 13.00':((390,549),418,336,136),
}


def pictures():
    path = HERE/'remembrance.npz'
    if not path.exists():
        raise unittest.SkipTest('remembrance.npz is not public: it holds pictures from videos.')
    with np.load(path) as data:
        for name in SEEN:
            frame = np.full((285,1920,3),90,np.uint8)
            frame[29:,540:1380] = cv.imdecode(data[name],cv.IMREAD_COLOR)[:256]
            yield name,frame


def draw(mode, bar, white, dark, scenery, row=136):
    """The reel in front of any scenery. Measured: everything is solid, except the bar while the white fish is outside."""
    frame = scenery.astype(np.float32).copy()
    track,rim,fill = (116,58,(201,201,201)) if mode=='Living' else (38,157,(71,71,71))
    frame[row-15:row+15,570:1350] = track
    left,right = (570+x for x in bar)
    lit = bar[0]<=white<=bar[1]
    area = frame[row-21:row+23,left:right]
    area[:] = np.float32(fill if lit else (45,60,90))*(1 if lit else .75)+(0 if lit else .25*area)
    for edge in (slice(None),slice(0,2)),(slice(None),slice(-2,None)),(slice(0,2),slice(None)),(slice(-2,None),slice(None)):
        area[edge] = rim
    for x,color,around in ((white,255,111),(dark,0,142 if mode=='Living' else 89)):
        x += 570
        frame[row-32:row+32,x-6:x+6] = around
        frame[row-31:row+31,x-4:x+4] = color
    return frame.clip(0,255).astype(np.uint8)


def sceneries():
    y,x = np.mgrid[:285,:1920]
    yield 'dark',np.full((285,1920,3),4,np.uint8)
    yield 'bright',np.full((285,1920,3),252,np.uint8)
    # As gray as the track itself.
    yield 'gray of Living',np.full((285,1920,3),116,np.uint8)
    yield 'gray of Departed',np.full((285,1920,3),38,np.uint8)
    for pitch in (31,80):
        yield f'stripes {pitch}',np.where(((x-.3*y)%pitch<pitch/2)[...,None],(240,240,240),(18,10,9)).astype(np.uint8)
    yield 'noise',np.random.default_rng(1).integers(0,255,(285,1920,3),np.uint8)


class ReelTests(unittest.TestCase):
    def check(self, reel, found, bar, white, dark, row):
        self.assertIsNotNone(found)
        self.assertEqual(found[4:],(780,570))
        self.assertAlmostEqual(found[3],row,delta=3)
        self.assertAlmostEqual(reel.white,white,delta=4)
        self.assertAlmostEqual(reel.dark,dark,delta=3)
        self.assertAlmostEqual(found[0]-570,bar[0],delta=3)
        self.assertAlmostEqual(found[1]-570,bar[1],delta=3)

    def reel(self, mode='Living'):
        """One that has seen the reel open, and so knows how wide the bar is."""
        reel = RemembranceReel()
        self.assertIsNotNone(reel.locate(draw(mode,(310,470),390,235,next(sceneries())[1]),1.))
        return reel

    def test_both_modes_in_kanas_recordings(self):
        for name,frame in pictures():
            with self.subTest(name):
                reel = self.reel(name.split()[0])
                # Long enough after the opening for the fish to be anywhere.
                self.check(reel,reel.locate(frame,1.6),*SEEN[name])
                self.assertFalse(reel.guessed)

    def test_any_scenery(self):
        for name,scenery in sceneries():
            for mode in ('Living','Departed'):
                for bar,white,dark in (((310,470),390,235),((0,160),300,80),((620,780),700,640),((200,360),280,365),((400,560),410,404)):
                    with self.subTest(name,mode=mode,bar=bar):
                        reel = self.reel(mode)
                        self.check(reel,reel.locate(draw(mode,bar,white,dark,scenery),1.1),bar,white,dark,136)

    def test_it_is_found_as_it_slides_in(self):
        for row in (146,141,138):
            reel = RemembranceReel()
            self.check(reel,reel.locate(draw('Living',(310,470),390,235,next(sceneries())[1],row),1.),(310,470),390,235,row)

    def test_a_wider_bar(self):
        reel = RemembranceReel()
        nothing = next(sceneries())[1]
        reel.locate(draw('Departed',(260,520),390,235,nothing),1.)
        # The dark fish covers the left end now.
        self.check(reel,reel.locate(draw('Departed',(300,560),400,302,nothing),1.1),(300,560),400,302,136)

    def test_nothing_else_is_taken_for_it(self):
        for name,scenery in sceneries():
            with self.subTest(name):
                reel = RemembranceReel()
                self.assertIsNone(reel.locate(scenery,1.))
                self.assertFalse(reel.found)

    def test_a_covered_reel_is_only_guessed_for_a_moment(self):
        nothing = np.full((285,1920,3),90,np.uint8)
        frame = draw('Living',(310,470),390,235,nothing)
        reel = RemembranceReel()
        seen = reel.locate(frame,1.)
        self.assertEqual(reel.locate(nothing,1.2),seen)
        self.assertTrue(reel.guessed)
        self.assertIsNone(reel.locate(nothing,1.8))
        self.assertEqual(reel.locate(frame,2.),seen)
        self.assertFalse(reel.guessed)

    def test_automatic_and_by_name(self):
        for name,frame in pictures():
            if name in ('Living 6.60','Living 14.00','Living 16.90','Departed 7.97','Departed 9.50','Departed 12.20'):
                continue   # A line or the track's rim covers an end, so the first look can't know the width.
            for profile in (None,{'rod':'Remembrance'}):
                with self.subTest(name,profile=profile):
                    reading = Tracker((1920,1017),profile).locate(frame)
                    self.assertIsNotNone(reading)
                    self.assertEqual(reading.profile_name,'Remembrance')
                    self.assertAlmostEqual(reading.width,160,delta=4)

    def test_other_windows(self):
        for width,height in ((1280,720),(1366,768),(1600,900),(2560,1440)):
            tracker = Tracker((width,height))
            left,top,right,bottom = tracker.roi
            for mode in ('Living','Departed'):
                tracker = Tracker((width,height))
                shown = draw(mode,(310,470),390,235,np.full((285,1920,3),90,np.uint8))
                shown = cv.resize(shown,None,fx=tracker.zoom,fy=tracker.zoom,interpolation=cv.INTER_AREA if tracker.zoom<1 else cv.INTER_LINEAR)
                image = np.full((bottom-top,right-left,3),90,np.uint8)
                x,y = (right-left)//2-round(960*tracker.zoom),round((bottom-top)*.585)-round(167*tracker.zoom)
                source = shown[max(0,-y):,max(0,-x):][:bottom-top-max(0,y),:right-left-max(0,x)]
                image[max(0,y):max(0,y)+len(source),max(0,x):max(0,x)+source.shape[1]] = source
                with self.subTest(mode,window=(width,height)):
                    reading = tracker.locate(image)
                    self.assertIsNotNone(reading)
                    self.assertEqual(reading.profile_name,'Remembrance')
                    self.assertAlmostEqual(reading.width/tracker.zoom,160,delta=5)
                    self.assertAlmostEqual((reading.fish-x)/tracker.zoom-570,390,delta=4)


class AimTests(unittest.TestCase):
    """Where the middle of a bar of 160 should be."""
    def test_far_apart_the_white_fish_is_in_the_middle(self):
        self.assertEqual(aim(390,235,80,0),(390,0))
        self.assertEqual(aim(390,600,80,1),(390,0))

    def test_close_by_the_dark_fish_stays_out(self):
        for white,dark in ((400,340),(400,460),(400,330),(400,375)):
            place,_ = aim(white,dark,80,0)
            with self.subTest(white=white,dark=dark):
                self.assertLess(abs(place-white),80-5)
                self.assertGreater(abs(place-dark),80)

    def test_the_white_fish_is_never_given_up(self):
        for dark in range(300,500,3):
            for side in (-1,0,1):
                self.assertLess(abs(aim(400,dark,80,side)[0]-400),80-5)

    def test_it_changes_sides_only_once_while_they_cross(self):
        side,places = 0,[]
        for dark in (350,380,395,402,398,403,399,404,420,450):
            place,side = aim(400,dark,80,side)
            places.append(place>400)
        self.assertEqual(sum(a!=b for a,b in zip(places,places[1:])),1)

    def test_steering_keeps_the_dark_fish_out(self):
        """With the real steering: the dark fish comes up to the white one and stays there."""
        control,place,speed,side,late,both = Controller(160),.5,0.,0,[False]*3,0
        for i in range(600):
            now,dark = i/60,max(235,min(330,235+i*.5))
            target,side = aim(390,dark,80,side)
            late.append(control.step(Reading(round(place*780-80),round(place*780+80),target,136,780,0,'Remembrance'),now))
            speed += (1.5 if late.pop(0) else -1.5)/60
            place += speed/60
            self.assertLess(abs(place*780-390),80)
            both += abs(place*780-dark)<80
        self.assertLess(both,15)


if __name__=='__main__':
    unittest.main()
