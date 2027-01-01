# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""The game's parts in sizes that no saved picture shows."""
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

from paths import SRC
import blade
import hotbar
import oppressor
from hotbar import identify_rod, read_slot, rod_equipped, strip
from test_fisch import footage, picture
from tracker import Caption, CatchNotice, ShakeFinder, navigated


def bar(width, pitch, gap, border, selected, scenery, exact=None):
    """The friend's nine slots at another size, with clean borders."""
    with np.load(footage()) as data:
        inside = picture(data['i0'])
    image = np.full((strip(1080),width,3),scenery,np.uint8)
    exact = exact or pitch
    size,low = pitch-gap,len(image)-max(1,round(pitch/29))
    for k in range(9):
        x = int((width-9*exact+gap)/2+k*exact+.5)
        slot = image[low-size:low,x:x+size]
        slot[:] = 255 if selected==k+1 else 30
        if 2<=k<=7 and selected!=k+1:
            shade = np.linspace(1,0,size)[:,None,None]
            slot[:] = np.array((90,170,175))*shade+30*(1-shade)
        inner = size-2*border
        slot[border:-border,border:-border] = cv.resize(
            inside[:,86*k:86*k+82],(inner,inner),interpolation=cv.INTER_AREA if inner<82 else cv.INTER_CUBIC)
    return image


def scenes():
    """Pictures with the texts at size 1, and a reel without them, as 1920x1017."""
    with np.load(footage()) as data:
        found = {}
        for name,key,(y,x) in (('open','h0',(867,800)),('lure','l0',(701,560)),('reel','d0',(701,540))):
            part = picture(data[key])
            found[name] = scene = np.zeros((1017,1920,3),np.uint8)
            scene[y:y+len(part),x:x+part.shape[1]] = part
    return found


def window(scene, size, width, height, bottom=0):
    """The middle of the scene at this size in another window, on its lower edge or above it."""
    part = cv.resize(scene[:,560:1360],None,fx=size,fy=size,
                     interpolation=cv.INTER_AREA if size<1 else cv.INTER_LINEAR)
    part = part[-height+bottom:,max(0,(part.shape[1]-width+1)//2):][:,:width]
    image = np.zeros((height,width,3),np.uint8)
    x = (width-part.shape[1])//2
    image[height-bottom-len(part):height-bottom,x:x+part.shape[1]] = part
    return image


def look(text, image, times=6):
    x,y,right,bottom = text.roi
    return any(text.visible(image[y:bottom,x:right]) for _ in range(times))


class SizeTests(unittest.TestCase):
    def test_slots_of_any_size_are_read(self):
        for pitch,gap,border,width in ((40,1,1,1280),(52,1,1,1366),(69,1,1,1920),(86,2,1,2560),(100,2,2,1920),
                                       (125,3,2,3440),(150,4,2,1920),(180,5,3,3840)):
            for scenery in (0,(22,34,46),100,255):
                for selected in (0,1,3,9):
                    image = bar(width,pitch,gap,border,selected,scenery)
                    with self.subTest(pitch=pitch,scenery=scenery,selected=selected):
                        self.assertIs(rod_equipped(image),selected==1)

    def test_a_distance_that_is_not_whole_is_read(self):
        for exact in (69.25,86.25,103.5):
            for selected in (0,1):
                self.assertIs(rod_equipped(bar(1920,int(exact),2,1,selected,40,exact)),selected==1,exact)

    def test_large_rod_in_hand_never_reads_as_put_away(self):
        """Neither faded, nor on a grid a few pixels off, nor with slot 1 covered."""
        for pitch,gap,border in ((69,1,1),(86,2,2),(150,4,2),(180,5,3)):
            for scenery in (0,30,100,255):
                image = bar(1920,pitch,gap,border,1,scenery)
                empty = np.full_like(image,scenery)
                for shown in (.3,.5,.7,.9):
                    self.assertIsNot(rod_equipped(cv.addWeighted(image,shown,empty,1-shown,0)),False,(pitch,scenery,shown))
                first = (1920-8*pitch)/2
                for shift in (-6,-4,-3,-2,-1,1,2,3,4,6):
                    with patch('hotbar.find_slots',return_value=[(first+shift,pitch,9)]):
                        self.assertIsNot(rod_equipped(image),False,(pitch,scenery,shift))
                image[:,:round(first+pitch/2)] = scenery
                self.assertIsNone(rod_equipped(image),(pitch,scenery))

    def test_plain_scenery_below_large_slots_is_no_hotbar(self):
        """A reel's artwork over it once passed for the number of a slot that wasn't there."""
        image = np.full((200,2560,3),60,np.uint8)
        x = 1024
        image[55:75,x+20:x+22] = 200
        steps = cv.absdiff(image[-14:,1:],image[-14:,:-1]).max(axis=2)
        self.assertIsNone(hotbar.read_first(image,steps,x,152,155,3))

    def test_the_rod_is_known_at_any_size(self):
        for pitch in (69,86,112,150,180):
            self.assertEqual(identify_rod(read_slot(bar(1920,pitch,2,1,1,0))[1]),'Black Fairy',pitch)

    def test_strip_is_no_taller_than_the_window(self):
        self.assertEqual((strip(120),strip(1080)),(120,200))

    def test_texts_of_any_size_are_found(self):
        views = scenes()
        for name in ('open','lure'):
            for size in (.6,.71,.85,1.,1.17,1.25,1.42,1.7,2.1,2.5):
                for width,height in ((1280,720),(1920,1017),(2560,1080),(3440,1440)):
                    if size*230>height*.6:
                        continue
                    text = Caption(name,width,height)
                    with self.subTest(name=name,size=size,window=(width,height)):
                        self.assertIsNone(text.known)
                        image = window(views[name],size,width,height)
                        self.assertTrue(look(text,image))
                        self.assertAlmostEqual(text.known/size,1,delta=.09 if name=='lure' else .02)
                        self.assertTrue(look(text,image,1))
                        self.assertTrue(look(Caption(name,width,height,text.known),image,1))
                        self.assertFalse(look(text,window(views['reel'],size,width,height),1))

    def test_larger_lure_text_may_keep_its_height_in_the_window(self):
        scene = scenes()['lure']
        for size in (.7,1.25,1.8,2.4):
            # Its middle is .18 of the height above the bottom at size 1.
            image = window(scene[:1017],size,1920,1080,0)
            image = np.roll(image,round(182*size-.18*1080),axis=0)
            self.assertTrue(look(Caption('lure',1920,1080),image),size)

    def test_a_reel_shows_neither_text(self):
        reel = scenes()['reel']
        for size in (.7,1.,1.5):
            image = window(reel,size,1920,1017)
            for name in ('open','lure'):
                self.assertFalse(look(Caption(name,1920,1017),image,15),(name,size))

    def test_a_wrong_known_size_is_corrected(self):
        image = window(scenes()['open'],1.25,1920,1080)
        text = Caption('open',1920,1080,.8)
        self.assertEqual(text.known,.8)
        self.assertFalse(look(text,image,50))
        self.assertTrue(look(text,image,620))
        self.assertAlmostEqual(text.known,1.25,delta=.02)


WINDOWS = (1280,720),(1920,1017),(2560,1080),(3440,1440),(3840,2160)


def enlarge(image, scale):
    return cv.resize(image,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA if scale<1 else cv.INTER_CUBIC)


def with_button(data, name, size, width, height):
    """A window with this button, and the button's place."""
    scene = np.full((height,width,3),70,np.uint8)
    # The k pictures come from a window of 1017 lines, the others from 1080.
    art = enlarge(picture(data[name]),size*height/(1017 if name[0]=='k' else 1080))
    x,y = (width-len(art))//2,(height-len(art))//2
    if y<0:
        art,x,y = art[-y:-y+height,-y:-y+height],x-y,0
    scene[y:y+len(art),x:x+len(art)] = art
    return scene,(width//2,height//2)


class QuickLookTests(unittest.TestCase):
    """What a slow PC needs not do."""
    def test_scenery_gets_no_close_look_for_the_special_reels(self):
        # This runs in every look between the bite and the reel.
        clouds = np.random.default_rng(4).integers(0,255,(20,180,3),np.uint8)
        views = cv.resize(clouds,(1920,285),interpolation=cv.INTER_CUBIC),scenes()['open'][701:986]
        for reader in (blade,oppressor):
            with patch.object(blade.cv,'matchTemplate',wraps=cv.matchTemplate) as compare:
                for view in views:
                    self.assertEqual(reader.guitar(view),0)
                pixels = [call.args[1].size for call in compare.call_args_list]
                self.assertGreater(len(pixels),0)
                self.assertLess(max(pixels),1200,reader.__name__)   # The pieces themselves have 2000 to 3900.

    def test_a_known_hotbar_text_is_compared_once(self):
        scene = scenes()['open']
        text = Caption('open',1920,1017,1.)
        x,y,right,bottom = text.roi
        self.assertTrue(text.visible(scene[y:bottom,x:right]))
        with patch.object(blade.cv,'matchTemplate',wraps=cv.matchTemplate) as compare:
            self.assertTrue(text.visible(scene[y:bottom,x:right]))
            self.assertLessEqual(compare.call_count,2)   # The text, and whether there is anything at all.


class UISizeTests(unittest.TestCase):
    def test_catch_notice_is_read_at_any_size(self):
        with np.load(SRC/'catch-notice.npz') as data:
            text = data['text'].astype(np.float32)
        for width,height in WINDOWS:
            for size in (.6,.77,1.25,1.72,2.5):
                notice = CatchNotice(width,height)
                left,top,right,bottom = notice.roi
                scene = np.full((bottom-top,right-left),90,np.float32)
                scene[::9] = 120
                view = lambda: cv.cvtColor(scene.astype(np.uint8),cv.COLOR_GRAY2BGR)
                for _ in range(10):
                    self.assertFalse(notice.visible(view()))
                words = enlarge(text,size)
                y,x = len(scene)-len(words)-10,int(scene.shape[1]*.35)
                scene[y:y+len(words),x:x+words.shape[1]] += words
                where = width,height,size
                self.assertTrue(any(notice.visible(view()) for _ in range(5)),where)
                self.assertAlmostEqual(notice.known/size,1,delta=.02,msg=where)
                self.assertTrue(notice.visible(view()),where)
                self.assertTrue(CatchNotice(width,height,notice.known).visible(view()),where)
                # A size from another setup must not get in the way.
                wrong = CatchNotice(width,height,1.5)
                self.assertTrue(any(wrong.visible(view()) for _ in range(20)),where)

    def test_shake_is_found_at_any_size(self):
        with np.load(footage()) as data:
            for width,height in WINDOWS:
                for size in (.55,.7,1.25,1.7,2.4):
                    for name in ('s2','k0'):
                        where = width,height,size,name
                        scene,place = with_button(data,name,size,width,height)
                        finder = ShakeFinder()
                        found = next(filter(None,(finder.find(scene) for _ in range(6))),None)
                        self.assertIsNotNone(found,where)
                        for value,wanted in zip(found,place):
                            self.assertAlmostEqual(value,wanted,delta=8*max(1,size*height/1080),msg=where)
                        self.assertIs(navigated(scene,found,finder.size),name=='k0',where)
                        self.assertIsNotNone(ShakeFinder(finder.size).find(scene),where)

    def test_searching_uses_the_same_memory_again(self):
        # Windows hands out large pieces slowly, which cost more than the search itself.
        with np.load(footage()) as data:
            scenes = [with_button(data,name,1.25,1920,1017)[0] for name in ('s2','k0')]
        scenes.append(np.random.default_rng(1).integers(0,255,scenes[0].shape,np.uint8))
        finder = ShakeFinder(1.25)
        for turn in range(4):
            finder.turn = turn
            finder.find(scenes[2])
        tracemalloc.start()
        try:
            finder.turn,finder.size = 0,1.25
            before = tracemalloc.get_traced_memory()[0]
            finder.find(scenes[2])
            self.assertLess(tracemalloc.get_traced_memory()[1]-before,1.9e6)   # It was 5.4e6.
        finally:
            tracemalloc.stop()
        # And nothing of the last picture stays in it.
        for turn in range(12):
            finder.turn,finder.size = turn,1.25
            fresh = ShakeFinder(1.25)
            fresh.turn = turn
            scene = scenes[turn%3]
            self.assertEqual(finder.find(scene),fresh.find(scene),turn)

    def test_ring_is_found_under_text_at_the_size_last_seen(self):
        with np.load(footage()) as data:
            for width,height in ((1920,1080),(3440,1440)):
                for size in (1.25,1.6):
                    scene,place = with_button(data,'k3',size,width,height)
                    finder = ShakeFinder()
                    self.assertTrue(any(finder.find(scene) for _ in range(6)))
                    scene,place = with_button(data,'k0',size,width,height)
                    (x,y),tall = place,round(.02*size*height)
                    # Text hides the word.
                    scene[y-tall:y+tall,x-width//8:x+width//8] = 200
                    self.assertIsNone(ShakeFinder().match(scene))
                    found = next(filter(None,(finder.find(scene) for _ in range(4))),None)
                    self.assertIsNotNone(found,(height,size))
                    for value,wanted in zip(found,place):
                        self.assertAlmostEqual(value,wanted,delta=12,msg=(height,size))
                    self.assertTrue(navigated(scene,found,finder.size))


if __name__=='__main__':
    unittest.main()
