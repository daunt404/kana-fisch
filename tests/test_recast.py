# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""The hotbar learned from the player's own screen, for fonts we can't read."""
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

import paths
import desktop
from fishing import Settings
from hotbar import HotbarMemory
from test_fisch import track_button

# The middle of the bottom strip from a friend's report: p000, p001 idle, p002 to p016
# reels, apart from p006 and p014, which like p019 show the hotbar after one.
REELS,AFTER = ('p002','p003','p009','p012','p016','p017'),('p006','p014','p019')


def pictures():
    with np.load(Path(__file__).with_name('recast.npz')) as data:
        return {name:cv.cvtColor(cv.imdecode(data[name],0),cv.COLOR_GRAY2BGR) for name in data.files}


def learned(p):
    memory = HotbarMemory()
    memory.see(p['p000'],0)
    memory.see(p['p001'],.5)
    memory.learn(p['p002'],3)
    return memory


class MemoryTests(unittest.TestCase):
    def test_tells_the_hotbar_from_reels_it_never_saw(self):
        p = pictures()
        memory = learned(p)
        for name in ('p000','p001',*AFTER):
            self.assertTrue(memory.back(p[name]),name)
        for name in REELS:
            self.assertFalse(memory.back(p[name]),name)

    def test_pictures_just_before_the_reel_do_not_count(self):
        p = pictures()
        memory = HotbarMemory()
        memory.see(p['p000'],0)
        memory.see(p['p001'],2.5)
        memory.learn(p['p002'],3)
        self.assertFalse(memory.back(p['p000']))

    def test_nothing_is_learned_without_a_hotbar(self):
        p = pictures()
        memory = HotbarMemory()
        memory.see(p['p003'],0)
        memory.see(p['p003'],.5)
        memory.learn(p['p003'],3)
        self.assertFalse(memory.back(p['p003']))


class RoundTests(unittest.TestCase):
    def play(self):
        """A round: idle, a reel from 4 to 8 s, then the hotbar again. When is it over?"""
        p = pictures()
        def screen(strip):
            frame = np.zeros((761,1012,3),np.uint8)
            frame[-200:,150:860] = strip
            return frame
        idle,after = screen(p['p000']),screen(p['p006'])
        reels = [screen(p[name]) for name in ('p002','p003')]
        clock,states,stop = [10.],[],threading.Event()
        def now():
            return clock[0]-10
        def scene():
            return idle if now()<4 else reels[int(now()*2)%2] if now()<8 else after
        class View:
            from_screen = True   # no looking around for a frozen window
            def __init__(self,roi,*_):
                self.roi,(self.x,self.y) = roi,roi[:2]
            def __enter__(self):
                return self
            def __exit__(self,*_):
                pass
            def grab(self):
                left,top,right,bottom = self.roi
                return scene()[top:bottom,left:right].copy()
        def advance(delay):
            clock[0] += max(.012,delay)
            if now()>12:
                stop.set()
        # The cut-out pictures fool the look for a hook, so say when a reel begins.
        # As in the report, the busy scenery lets the slots be read only now and then.
        with (patch.object(desktop,'geometry',return_value=(0,0,1012,761)),
              patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
              patch.object(desktop,'Capture',View),
              patch.object(desktop.HookMeter,'confirm',side_effect=lambda *_:4<=now()<8),
              patch.object(desktop.ReelCue,'confirm',return_value=False),
              patch.object(desktop,'rod_equipped',side_effect=lambda _:True if now()<1 else None),
              patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0]),
              patch.object(stop,'wait',side_effect=advance)):
            track_button(api)
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            desktop.run(99,Settings(auto_equip=False,shake=False),None,False,stop,
                        lambda state,*_:states.append((now(),state)))
        self.assertTrue(any(state=='Reeling' for _,state in states),states)
        return next((t for t,state in states if t>=8 and state in ('Resetting','Caught','Casting')),None),states

    def test_the_end_of_a_reel_is_noticed_and_the_next_cast_follows(self):
        over,states = self.play()
        self.assertIsNotNone(over,states[-5:])
        self.assertLess(over,9.5)
        self.assertIn('Casting',[state for t,state in states if t>over])

    def test_without_it_the_macro_waits_on(self):
        with patch.object(desktop.HotbarMemory,'back',return_value=False):
            over,_ = self.play()
        self.assertIsNone(over)


if __name__=='__main__':
    unittest.main()
