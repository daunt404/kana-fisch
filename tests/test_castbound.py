# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Castbound's reel, whose bar shrinks, grows back and fades, behind a sword that hides its ends."""
from pathlib import Path
import unittest

import cv2 as cv
import numpy as np

import paths   # Finds the code.
from castbound import CastboundReel, drawings
from tracker import Tracker

HERE = Path(__file__).parent
# Checked by eye on the track of 780: bar, sword and the row of the track. An end behind the sword was worked out
# from the piece that marks the middle of the bar.
SEEN = {
    'default 2.37':((219,561),392,185), 'default 3.00':((219,561),392,167),
    'default 4.90':((219,522),380,167), 'default 5.43':((280,543),296,167),
    'default 6.20':((114,315),218,167), 'default 7.40':((101,218),150,167),
    'default 13.00':((248,500),360,167), 'default 14.50':((309,445),360,167),
    'default 22.60':((243,380),296,167), 'default 28.53':((17,171),350,165),
    'default 29.00':((157,273),322,167), 'default 29.80':((290,407),292,167),
    'default 30.40':((22,248),282,167), 'default 30.80':((10,328),346,167),
    'default 31.03':((39,378),376,167), 'default 33.27':((435,630),442,167),
    'default 34.00':((349,467),336,167), 'default 35.00':((239,356),268,166),
    'default 36.20':((109,334),194,165), 'default 36.60':((102,305),180,165),
    'Christmas 2.63':((219,562),392,186), 'Christmas 3.00':((219,562),392,168),
    'Christmas 5.00':((244,555),392,166), 'Christmas 5.60':((280,546),294,168),
    'Christmas 6.00':((281,405),242,167), 'Christmas 7.00':((54,171),154,167),
    'Christmas 7.30':((132,265),136,167), 'Christmas 8.00':((230,558),106,167),
    'Christmas 9.50':((13,277),238,167), 'Christmas 10.00':((179,306),324,167),
    'Christmas 10.60':((378,496),398,167), 'Christmas 12.50':((422,648),466,167),
    'Christmas 13.00':((459,580),426,167), 'Christmas 13.40':((349,428),404,167),
    'Christmas 20.00':((334,574),488,167), 'Christmas 21.60':((498,615),562,167),
}
# A faded bar shows little of itself. In front of wide white stripes a single picture of these doesn't tell.
UNCLEAR = {('default 36.20','white'),('default 36.60','white')}


def pictures():
    path = HERE/'castbound.npz'
    if not path.exists():
        raise unittest.SkipTest('castbound.npz is not public: it holds pictures from videos.')
    with np.load(path) as data:
        for name in SEEN:
            frame = np.full((285,1920,3),90,np.uint8)
            frame[29:,540:1380] = cv.imdecode(data[name],cv.IMREAD_COLOR)
            yield name,frame


def elsewhere(name, frame, scenery):
    """The same reel in front of other scenery, a third of which shines through the track."""
    (left,right),fish,row = SEEN[name]
    y,x = np.mgrid[:285,540:1380]   # The rest is never looked at.
    whole,frame = frame,frame[:,540:1380]
    there = np.broadcast_to(scenery(x,y)[...,None] if scenery(x,y).ndim==2 else scenery(x,y),frame.shape).astype(np.float32)
    here = np.median(frame[29:row-60],axis=(0,1))
    track = (abs(x-960)<=390)&(abs(y-row)<=15)
    moved = np.where(track[...,None],frame+.34*(there-here),there)
    solid = (x>=570+left-9)&(x<570+right+9)&(abs(y-row)<=20)
    faint = frame[row+10,round(30+(left+right)/2)+30 if abs((left+right)/2+30-fish)>20 else round(30+(left+right)/2)-30].max()<190
    if not (faint and name.startswith('default')):
        moved[solid] = frame[solid]
    sword,mask,_ = drawings()[name.split()[0]]
    places = [(slice(top,top+len(sword)),slice(30+fish-42,30+fish-42+sword.shape[1])) for top in range(row-118,row-98)]
    # Each slash pushes it down a little.
    place = min(places,key=lambda place:abs(frame[place].astype(int)-sword)[mask>0].mean())
    moved[place][mask>0] = frame[place][mask>0]
    whole = whole.copy()
    whole[:,540:1380] = moved.clip(0,255)
    return whole


def stripes(color, pitch, slant=.3):
    return lambda x,y: np.where(((x-slant*y)%pitch<pitch/2)[...,None],color,(74,34,31))


class ReelTests(unittest.TestCase):
    def check(self, name, frame, near=6):
        (left,right),fish,row = SEEN[name]
        found = CastboundReel().locate(frame,1.)
        self.assertIsNotNone(found)
        self.assertEqual(found[4:],(780,570))
        self.assertAlmostEqual(found[3],row,delta=3)
        self.assertAlmostEqual(found[2]-570,fish,delta=3)
        self.assertAlmostEqual(found[0]-570,left,delta=near)
        self.assertAlmostEqual(found[1]-570,right,delta=near)

    def test_every_width_of_both_skins(self):
        for name,frame in pictures():
            with self.subTest(name):
                self.check(name,frame)

    def test_dark_bright_and_striped_places(self):
        places = dict(dark=lambda x,y:np.full(x.shape,8),bright=lambda x,y:np.full(x.shape,250),
                      pink=stripes((89,18,111),31),yellow=stripes((40,220,240),80),white=stripes((240,240,240),52))
        for name,frame in pictures():
            for place,scenery in places.items():
                if (name,place) in UNCLEAR:
                    continue
                with self.subTest(name,place=place):
                    self.check(name,elsewhere(name,frame,scenery))

    def test_an_end_behind_the_sword_follows_from_the_other(self):
        frames = dict(pictures())
        for before,name in (('default 4.90','default 5.43'),('default 29.00','default 29.80'),
                            ('default 30.80','default 31.03'),('Christmas 7.00','Christmas 7.30')):
            reel = CastboundReel()
            reel.locate(frames[before],1.)
            left,right,fish,*_ = reel.locate(frames[name],1.1)
            with self.subTest(name):
                self.assertFalse(reel.guessed)
                # The width of the moment before, which shrinks by some 60 a second.
                self.assertAlmostEqual(left-570,SEEN[name][0][0],delta=45)
                self.assertAlmostEqual(right-570,SEEN[name][0][1],delta=45)
                self.assertAlmostEqual(fish-570,SEEN[name][1],delta=3)

    def test_a_covered_reel_is_only_guessed_for_a_moment(self):
        frame = dict(pictures())['default 3.00']
        reel,nothing = CastboundReel(),np.full_like(frame,90)
        seen = reel.locate(frame,1.)
        self.assertFalse(reel.guessed)
        self.assertEqual(reel.locate(nothing,1.2),seen)
        self.assertTrue(reel.guessed)
        self.assertIsNone(reel.locate(nothing,1.8))
        self.assertEqual(reel.locate(frame,2.),seen)

    def test_nothing_is_found_without_the_sword(self):
        y,x = np.mgrid[:285,:1920]
        for frame in (np.full((285,1920,3),90,np.uint8),np.full((285,1920,3),222,np.uint8),
                      np.random.default_rng(1).integers(0,255,(285,1920,3),np.uint8),
                      *(stripes(color,pitch)(x,y).astype(np.uint8) for color in ((89,18,111),(240,240,240)) for pitch in (31,80))):
            reel = CastboundReel()
            self.assertIsNone(reel.locate(frame,1.))
            self.assertFalse(reel.found)

    def test_automatic_recognizes_it_at_any_moment(self):
        for name,frame in pictures():
            with self.subTest(name):
                reading = Tracker((1920,1017)).locate(frame)
                self.assertIsNotNone(reading)
                self.assertEqual(reading.profile_name,'Castbound')
                self.assertAlmostEqual(reading.width,SEEN[name][0][1]-SEEN[name][0][0],delta=12)

    def test_other_windows(self):
        for name,frame in pictures():
            if float(name.split()[1])<2.9:
                continue   # Still sliding in.
            # The size of the window, the part the tracker takes of it, and how large the reel is drawn there.
            for width,height in ((1280,720),(1366,768),(1600,900),(2560,1440)):
                tracker = Tracker((width,height))
                left,top,right,bottom = tracker.roi
                shown = cv.resize(frame,None,fx=tracker.zoom,fy=tracker.zoom,interpolation=cv.INTER_AREA if tracker.zoom<1 else cv.INTER_LINEAR)
                image = np.full((bottom-top,right-left,3),90,np.uint8)
                # The track belongs in the middle and at .585 of the height.
                x,y = (right-left)//2-round(960*tracker.zoom),round((bottom-top)*.585)-round(167*tracker.zoom)
                source = shown[max(0,-y):,max(0,-x):][:bottom-top-max(0,y),:right-left-max(0,x)]
                image[max(0,y):max(0,y)+len(source),max(0,x):max(0,x)+source.shape[1]] = source
                with self.subTest(name,window=(width,height)):
                    reading = tracker.locate(image)
                    self.assertIsNotNone(reading)
                    self.assertEqual(reading.profile_name,'Castbound')
                    self.assertAlmostEqual(reading.width/tracker.zoom,SEEN[name][0][1]-SEEN[name][0][0],delta=14)
                    self.assertAlmostEqual(reading.fish/tracker.zoom-x/tracker.zoom-570,SEEN[name][1],delta=5)


if __name__=='__main__':
    unittest.main()
