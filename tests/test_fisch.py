# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Offline checks. These tests never move the real mouse or capture the desktop."""
import email
import io
import json
import math
import subprocess
import sys
import tempfile
import threading
import unittest
from collections import deque
from contextlib import suppress
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from zipfile import ZipFile

import numpy as np

from paths import SRC
import changes
import desktop
import fisch
import updater
import problem
from fishing import Fishing, Settings
from hook import HookMeter, NoteWatch, ReelCue, ReelPresence, ReelSize
from hotbar import RodGuard, identify_rod, read_slot, rod_equipped
from judgement import LINE, SoulJudgement, knife_marker
from oppressor import OppressorReel, Parry
import oppressor
from scanner import ScanSession
from tracker import (Caption, Controller, Reading, ShakeFinder, Tracker, encode, find_shake, navigated,
                     profile_from_frame)
from scanner import track_width
from profiles import CATALOG, Gallery, PREFIX, base_fraction, profile_type, rod_name, reel_art


def footage():
    path = Path(__file__).with_name('footage.npz')
    if not path.exists():
        raise unittest.SkipTest('footage.npz is not public: it holds pictures from videos.')
    return path


def picture(data):
    import cv2 as cv
    return cv.imdecode(data,cv.IMREAD_COLOR)


def clicks(api):
    """The button events sent, without the nudges that move the cursor."""
    events = [call.args[0] for call in api.mouse_event.call_args_list]
    return [event for event in events if event!=desktop.con.MOUSEEVENTF_MOVE]


def track_button(api):
    """Report the left button as Windows would after each sent event."""
    def state(key):
        events = clicks(api)
        held = bool(events) and events[-1]==desktop.con.MOUSEEVENTF_LEFTDOWN
        return -0x8000 if key==desktop.con.VK_LBUTTON and held else 0
    api.GetAsyncKeyState.side_effect = state


class EquipmentTests(unittest.TestCase):
    def test_judgement_reads_the_line_on_any_scenery(self):
        import cv2 as cv
        line = cv.resize(LINE,(10,106),interpolation=cv.INTER_NEAREST)
        for scenery in (0,50,150,235,255):
            view = np.full((280,540,3),scenery,np.uint8)
            # The keycap on its diamond, eight pixels right of the lane center.
            cv.fillPoly(view,[np.array([(222,228),(286,168),(350,228),(286,288)])],(20,30,40))
            view[219:237,250:322] = 230
            for offset in (-200,-20,0,20,200):
                frame = view.copy()
                x = 286+offset
                frame[70:176,x-5:x+5] = line
                for scale in (1.25,2,2.75):
                    resized = cv.resize(frame,None,fx=scale/2,fy=scale/2,interpolation=cv.INTER_AREA)
                    padded = cv.copyMakeBorder(resized,10,10,10,10,cv.BORDER_CONSTANT)
                    marker = knife_marker(padded,270*scale/2+10,213*scale+10,390*scale)
                    self.assertIsNotNone(marker,(scenery,offset,scale))
                    self.assertAlmostEqual(marker,offset,delta=4)
            self.assertIsNone(knife_marker(view,270,426,780))
            # Another key has another width.
            for wide in (13,30,40):
                frame = view.copy()
                frame[215:240,240:330] = (20,30,40)
                frame[219:239,286-wide:286+wide] = 230
                frame[70:176,301:311] = line
                self.assertAlmostEqual(knife_marker(frame,270,426,780),20,delta=4)

    def test_minigames_press_later_or_earlier_to_taste(self):
        for look in (.016,.05):
            for later in (-.15,.06,.15):
                timing,reel = SoulJudgement(later),Mock()
                pressed = []
                for seen in np.arange(0,1.3,look):
                    due = timing.due(seen,355*(seen-.65))
                    if due and due-seen<1.5*look:
                        timing.fired = True
                        pressed.append(due)
                self.assertEqual(len(pressed),1,(look,later))
                self.assertAlmostEqual(pressed[0],.65+later,delta=.03)
            for later in (-.1,.1):
                parry = Parry(later)
                for now in np.arange(0,2.6,look):
                    reel.target = (200,None) if 1<=now<2.6 else None
                    parry.look(reel,now,look)
                    due = parry.due(now,.055)
                    if due and due-.055-now<look:
                        break
                self.assertAlmostEqual(due,2.46+later,delta=.03)
        # Taste in steering doesn't move the press on a fast PC. A slow one goes by what it measured.
        for brake in (0,190,350):
            controller = Controller(brake)
            controller.pace = .016
            self.assertEqual(controller.lead,.02)
            controller.pace = .03
            self.assertLess(controller.lead,.05)
            controller.pace,controller.late,controller.timed = .05,.06,2
            self.assertEqual(controller.lead,controller.delay)

    def test_presses_the_players_special_key(self):
        for name,code in desktop.SPECIAL.items():
            with patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui:
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 7
                api.GetAsyncKeyState.return_value = 0
                mouse = desktop.Mouse(7,threading.Event())
                self.assertTrue(mouse.special_action(name))
                sent = [call.args[0] for call in (api.keybd_event if code else api.mouse_event).call_args_list]
                self.assertEqual(sent,[code]*2 if code else [desktop.con.MOUSEEVENTF_RIGHTDOWN,desktop.con.MOUSEEVENTF_RIGHTUP])
                self.assertFalse((api.mouse_event if code else api.keybd_event).called)
                # Not while the player holds it.
                api.GetAsyncKeyState.return_value = -0x8000
                self.assertFalse(mouse.special_action(name))

    # Real pictures of the Oppressor from three videos: the bar, the needle, and the landing mark
    # with how far its brackets are apart. The bar is lit, dark, red after a miss or behind the mark.
    OPPRESSOR = (((335,583),621,(365,60)),((467,820),421,None),((165,517),302,None),((364,698),474,(518,54)),
                 ((347,629),281,None),((235,550),286,(537,91)),((322,637),479,None))

    def test_oppressor_is_read_in_real_pictures(self):
        with np.load(footage()) as data:
            pictures = [picture(data[f'o{i}']) for i in range(len(self.OPPRESSOR))]
        for image,(bar,fish,mark) in zip(pictures,self.OPPRESSOR):
            frame = np.zeros((302,1920,3),np.uint8)
            y = 60 if mark!=(537,91) and fish!=479 else 70
            frame[y:y+len(image),480:1480] = image
            reel = OppressorReel()
            reel.widths.extend([bar[1]-bar[0]]*3)   # Known from the looks before.
            self.assertGreater(oppressor.guitar(frame),0)
            left,right,needle,_,span,start = reel.locate(frame,0)
            self.assertEqual(span,780)
            self.assertAlmostEqual(start,570,delta=2)
            self.assertAlmostEqual(left-480,bar[0],delta=6)
            self.assertAlmostEqual(right-480,bar[1],delta=6)
            self.assertAlmostEqual(needle-480,fish,delta=3)
            if mark:
                self.assertAlmostEqual(reel.target[0]+start-480,mark[0],delta=3)
                self.assertAlmostEqual(reel.target[1],mark[1],delta=6)
            else:
                self.assertIsNone(reel.target)
        self.assertEqual(oppressor.guitar(np.full((302,1920,3),90,np.uint8)),0)

    def test_parry_is_timed_by_the_mark_and_then_by_the_ball(self):
        for look in (.016,.05):
            for flight,apex in ((1.4,628),(.72,628)):
                parry,reel = Parry(),Mock()
                hits,ball = [],None
                for now in np.arange(0,4,look):
                    apart = np.interp(now-1,parry.CLOSING[1][::-1],parry.CLOSING[0][::-1])
                    reel.target = (200,144 if now<1.43 else apart) if 1<=now<2.6 and not hits else None
                    parry.look(reel,now,look)
                    if hits:
                        age = (now-hits[0]-.10)/flight
                        sky = np.full((840,780,3),120,np.uint8)
                        sky[300:460,60:220] = 10   # Dark scenery.
                        if 0<age<1:
                            place = round(200+400*age),round(800-4*apex*age*(1-age))
                            problem.cv.circle(sky,place,62,(15,15,15),-1)
                        parry.follow(sky,now,1,0,800)
                    due = parry.due(now,.055)
                    if due and due-.055-now<look and not (hits and parry.landing is None):
                        parry.clicked(due)
                        hits.append(due)
                        if len(hits)==1:
                            (place,wait,spare), = parry.notes(now,130)
                            self.assertLess(abs(place-200/780)+spare,130/780)
                self.assertEqual(len(hits),2,(look,flight))
                self.assertTrue(2.36<hits[0]<2.56)
                self.assertTrue(.04<hits[0]+.10+flight-hits[1]<.17)
                self.assertAlmostEqual(parry.landing[1],600,delta=25)

    def test_second_parry_of_a_real_flight(self):
        # Read from a video of the live game, 30 pictures a second. The ball landed 1.47 s after the hit.
        flight = ((142,-312),(150,-344),(158,-368),(174,-400),(182,-440),(190,-480),(198,-512),(198,-536),(206,-544),
                  (222,-576),(222,-592),(230,-608),(246,-616),(262,-632),(270,-640),(278,-640),(294,-640),(294,-640),
                  (310,-632),(318,-624),(326,-616),(342,-592),(358,-568),(366,-544),(382,-512),(382,-496),(390,-472),
                  (398,-432),(406,-384),(422,-344),(430,-304),(430,-288),(438,-248),(454,-200),(462,-176),(478,-64))
        for every in (1,2):
            parry,clicks = Parry(),[]
            parry.hit = 0,88,1
            for i,ball in list(enumerate(flight))[::every]:
                now = .244+i*.0334
                parry.balls = lambda _:[(a/8-.5,b/8+99.5) for a,b in (ball,(614,-128),(334,-472),(150,-472))]
                parry.follow(np.zeros((840,780,3),np.uint8),now,1,0,800)
                due = parry.due(now,.02)
                if due and due-.02-now<max(.03,.05*every):
                    clicks.append(max(due,now+.02))
                    parry.clicked(clicks[-1])
            self.assertEqual(len(clicks),1,clicks)   # None while it still flies.
            self.assertTrue(.07<1.47-clicks[0]<.17,clicks)

    def test_bar_is_there_when_a_ball_lands(self):
        # The fish pulls it far away, and it arrives there with a lot of speed.
        for start,due in ((.83,1.2),(.83,1.6),(.5,1.0),(.17,1.4)):
            controller,center,speed = Controller(100),start,0.
            gaps = []
            for step in range(130):
                now = step/60
                reading = Reading(round((center-.15)*780),round((center+.15)*780),.12*780,20,780,0,'Oppressor')
                held = controller.step(reading,now,((.6,due-now,.05),) if now<due+.1 else ())
                speed += 1.95*(1 if held else -1)/60
                center += speed/60
                if not .15<=center<=.85:
                    center,speed = min(.85,max(.15,center)),-.35*speed
                if due<=now<due+.1:
                    gaps.append(abs(center-.6))
            self.assertLess(max(gaps),.13,(start,due))

    def test_soul_judgement_foretells_the_crossing_once(self):
        for look in (.016,.042,.09):
            for direction in (-1,1):
                timing = SoulJudgement()
                self.assertIsNone(timing.due(0,None))
                for prompt in (1,6):
                    found = []
                    for seen in np.arange(prompt,prompt+1.2,look):
                        marker = direction*355*(seen-prompt-.6)
                        # One reading is far off, another one is missing.
                        k = round((seen-prompt)/look)
                        found.append(timing.due(seen,None if k==4 else marker+(90 if k==5 else 0)))
                    known = [due for due in found if due]
                    self.assertGreater(len(known),2)
                    for due in known:
                        self.assertAlmostEqual(due,prompt+.6,delta=.01)
                    self.assertIsNone(found[-1])
                # Only the first click counts until the prompt is gone.
                for seen in (11,11.04,11.08):
                    due = timing.due(seen,direction*355*(seen-11.3))
                self.assertIsNotNone(due)
                timing.fired = True
                self.assertIsNone(timing.due(11.12,direction*355*-.18))
        still = SoulJudgement()
        self.assertFalse(any(still.due(k*.04,-60) for k in range(20)))

    @staticmethod
    def slots(selected=0,count=9):
        image = np.full((150,1920,3),128,np.uint8)
        for index in range(count):
            x = (1920-69*count+1)//2 + 69*index
            value = 255 if selected == index+1 else 30
            image[-70:-2,x:x+68] = value
            image[-69:-3,x+1:x+67] = 48
            image[-70,x:x+2] = image[-3,x:x+2] = 128
            image[-70,x+66:x+68] = image[-3,x+66:x+68] = 128
            if not index:
                image[-65:-57,x+8] = 199
        return image

    def test_slot_selection_and_hidden_hotbar(self):
        for count in (3,8,9,10):
            for selected in (0,1,3):
                self.assertIs(rod_equipped(self.slots(selected,count)),selected==1)
        hidden = self.slots(1)
        hidden[:,640:730] = 30
        self.assertIsNone(rod_equipped(hidden))
        self.assertIsNone(rod_equipped(np.zeros_like(hidden)))

    def test_slots_are_read_in_any_light(self):
        import cv2 as cv
        idle = cv.imread(str(Path(__file__).with_name('idle-hotbar.png')))[-150:]
        for scenery in (0,30,100,160,235,252,255):
            for border in (30,34):
                for selected in (0,1,3,9):
                    image = np.full((150,1920,3),scenery,np.uint8)
                    for k in range(9):
                        x = 650+69*k
                        slot = image[80:148,x:x+68]
                        slot[1:-1,1:-1] = idle[81:147,x-429:x-363]
                        value = 255 if selected==k+1 else border
                        slot[0,1:-1] = slot[-1,1:-1] = slot[1:-1,0] = slot[1:-1,-1] = value
                    with self.subTest(scenery=scenery,border=border,selected=selected):
                        self.assertIs(rod_equipped(image),selected==1)
                        # Slot 1 covered by the same scenery leaves slot 2 first.
                        image[:,:719] = scenery
                        self.assertIsNone(rod_equipped(image))

    def test_slots_are_read_in_front_of_stripes(self):
        """A striped circle around some fish has more evenly spaced edges than the hotbar has slots."""
        import cv2 as cv
        idle = cv.imread(str(Path(__file__).with_name('idle-hotbar.png')))[-150:]
        rows,columns = np.mgrid[:150,:1920]
        for color in ((89,18,111),(40,220,240),(230,220,50),(240,240,240),(60,200,60),(30,20,200)):
            for pitch in (24,31,52,70,110,138):
                for slant in (-.5,0,.2):
                    stripe = (columns-slant*rows+pitch/3)%pitch<pitch/2
                    for selected in (1,0):
                        image = np.where(stripe[...,None],color,(74,34,31)).astype(np.uint8)
                        for k in range(9):
                            x = 650+69*k
                            slot = image[80:148,x:x+68]
                            slot[1:-1,1:-1] = cv.addWeighted(slot[1:-1,1:-1],.3,idle[81:147,x-429:x-363],.7,0)
                            value = 255 if selected and not k else 30
                            slot[0,1:-1] = slot[-1,1:-1] = slot[1:-1,0] = slot[1:-1,-1] = value
                        with self.subTest(color=color,pitch=pitch,slant=slant,selected=selected):
                            self.assertIs(rod_equipped(image),bool(selected))
                        image[80:148,650:718] = np.where(stripe[80:148,650:718,None],color,(74,34,31))
                        with self.subTest(color=color,pitch=pitch,slant=slant,covered=selected):
                            self.assertIsNone(rod_equipped(image))

    def test_small_laptop_slots_are_read(self):
        import cv2 as cv
        idle = cv.imread(str(Path(__file__).with_name('idle-hotbar.png')))[-150:]
        for pitch in (46,49,58,60):
            for selected in (0,1,3):
                image = np.full((150,1366,3),100,np.uint8)
                first = (1366-9*pitch)//2
                for k in range(9):
                    slot = image[149-pitch:148,first+k*pitch:first+(k+1)*pitch-1]
                    slot[:] = 255 if selected==k+1 else 32
                    slot[1:-1,1:-1] = cv.resize(idle[81:147,221+69*k:287+69*k],(pitch-3,pitch-3),interpolation=cv.INTER_AREA)
                self.assertIs(rod_equipped(image),selected==1,(pitch,selected))
                image[:,:first+pitch] = 100
                self.assertIsNone(rod_equipped(image),(pitch,selected))

    def test_slots_with_wider_gaps_are_read_at_125_percent(self):
        """There the macro never knew whether the rod was in hand."""
        with np.load(footage()) as data:
            inside = picture(data['i0'])
        for scenery in ((0,0,0),(22,34,46),(100,100,100),(255,255,255)):
            for selected in (0,1,3):
                image = np.full((150,1920,3),scenery,np.uint8)
                for k in range(9):
                    slot = image[63:147,573+86*k:657+86*k]
                    slot[:] = 255 if selected==k+1 else 29
                    slot[1:-1,1:-1] = inside[:,86*k:86*k+82]
                    if 2<=k<=7 and selected!=k+1:
                        # A favourite's yellow border fades towards the bottom.
                        shade = np.linspace(1,0,84)[:,None]
                        slot[:,0] = slot[:,-1] = np.array((90,170,175))*shade+29*(1-shade)
                        slot[0] = 90,170,175
                self.assertIs(rod_equipped(image),selected==1,(scenery,selected))
                if sum(scenery)<300:
                    # Its name takes two lines there.
                    self.assertEqual(identify_rod(read_slot(image)[1]),'Black Fairy')

    def test_a_rod_in_hand_is_never_put_away_by_a_misreading(self):
        """On black, a grid a few pixels off passed for an unselected slot."""
        image = self.slots(1)
        image[(image==128).all(axis=2)] = 0
        for shift in (3,5,-3):
            with patch('hotbar.find_slots',return_value=[(684.+shift,69,9)]):
                self.assertIsNot(rod_equipped(image),False,shift)

    def test_unreadable_slots_do_not_stop_fishing(self):
        guard,cycle,press = RodGuard(),Fishing(Settings(),0),MagicMock()
        capture = MagicMock()
        capture.grab.return_value = np.full((150,1920,3),255,np.uint8)
        modes = [cycle.step(i*.1,None,rod_status=guard.check(i*.1,capture,press)) or cycle.mode
                 for i in range(80)]
        self.assertEqual(modes[30],'Ready')
        self.assertIn(True,modes)
        press.assert_not_called()

    def test_no_blind_toggle_or_key_spam(self):
        guard = RodGuard()
        events = []
        with patch.object(desktop,'Capture') as capture:
            for i,slot in enumerate([None,1,1,0,0,None,0,0,1,0,0,0,0,0,0,1]):
                capture.grab.return_value = self.slots(slot) if slot is not None else np.zeros_like(self.slots())
                guard.check(i*.12,capture,lambda:events.append(i) or True)
            # While the rod is in hand every second check is enough, so it skips the one after that.
            self.assertEqual(events,[12])
            self.assertIsNone(guard.status)
            capture.grab.return_value = self.slots()
            with self.assertRaises(InterruptedError):
                for i in range(30,100):
                    guard.check(i*.12,capture,lambda:events.append(i) or True)
            self.assertEqual(len(events),4)

    def test_equip_on_start_and_after_loss_during_wait(self):
        for preview,enabled,expected in ((False,True,2),(True,True,0),(False,False,0)):
            with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
                  patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
                  patch.object(desktop,'Capture') as capture, patch.object(desktop,'Tracker') as tracker,
                  patch.object(desktop.CatchNotice,'visible',return_value=False),
                  patch.object(desktop.Caption,'visible',return_value=False)):
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
                api.GetAsyncKeyState.return_value = 0
                tracker.return_value.locate.return_value = None
                stop = threading.Event()
                now = 0.
                events = []
                def advance(delay):
                    nonlocal now
                    now += max(.01,delay)
                    if now>2.8:
                        stop.set()
                off,on = self.slots(8),self.slots(1)
                capture.return_value.__enter__.return_value.grab.side_effect = (
                    lambda:off if now<.48 or 1.15<now<1.65 else on)
                def report(state,*_):
                    if state=='Casting' and (not events or events[-1]!='cast'):
                        events.append('cast')
                api.keybd_event.side_effect = lambda key,code,flags,extra:events.append((key,flags))
                with (patch.object(desktop.time,'perf_counter',side_effect=lambda:now),
                      patch.object(stop,'wait',side_effect=advance)):
                    desktop.run(99,Settings(cast_ms=120,shake=False,auto_equip=enabled),
                                None,preview,stop,report)
                if expected:
                    self.assertEqual(events,[(49,0),(49,desktop.con.KEYEVENTF_KEYUP),'cast']*expected)
                else:
                    api.keybd_event.assert_not_called()

    def test_equip_checks_focus_and_always_releases_key(self):
        stop = threading.Event()
        mouse = desktop.Mouse(99,stop)
        with patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui:
            api.GetAsyncKeyState.return_value = 0
            gui.GetForegroundWindow.return_value = 42
            with self.assertRaises(InterruptedError):
                mouse.equip((1,1))
            api.keybd_event.assert_not_called()
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            with patch.object(stop,'wait',side_effect=InterruptedError), self.assertRaises(InterruptedError):
                mouse.equip((1,1))
            self.assertEqual([call.args[2] for call in api.keybd_event.call_args_list],
                             [0,desktop.con.KEYEVENTF_KEYUP])


class ProfileTests(unittest.TestCase):
    @staticmethod
    def reel(name,left,width,fish,look=0,off=False):
        """Assemble a reel from its real pieces."""
        marker,first,last = reel_art()[name][look]
        frame = np.full((285,1920,3),(120,150,165),np.uint8)
        lane = frame[153:181]
        lane[:,570:left] = first[:,:1]
        lane[:,left+width:1350] = last[:,-1:]
        reach = 8
        lane[:,left-reach:left+16] = first
        lane[:,left+16:left+width-16] = (first[:,-1:].astype(int)+last[:,:1])//2
        lane[:,left+width-16:left+width+reach] = last
        if off:
            lane[:,left:left+width] = (48,43,86)
        half = marker.shape[1]//2
        frame[141:193,fish-half:fish+half+1] = marker
        return frame

    def test_automatic_reselects_on_a_new_reel(self):
        t = Tracker((1920,1017))
        for name in ('Cerebra','Fabulous Rod','Rod of the Singularity'):
            for step in range(4):
                frame = self.reel(name,800+step*4,320,960+step*3)
                result = t.locate(frame)
                self.assertEqual(result.profile_name,name)
                self.assertAlmostEqual(result.width,320,delta=2)
                self.assertAlmostEqual(result.fish,960+step*3,delta=1)
            for _ in range(5):
                self.assertIsNone(t.locate(np.zeros_like(frame)))

    def test_every_design_is_tracked_by_name_and_automatically(self):
        for name in reel_art():
            if name not in CATALOG or name=='D.R.E.D.':
                continue
            for config in ({'rod':name},None):
                if config is None and name=='Flimsy Rod':
                    continue
                with self.subTest(rod=name,automatic=config is None):
                    t = Tracker((1920,1017),config)
                    # The reel opens in the middle. Then the fish swims away.
                    for left,fish in ((790,960),(790,960),(790,960),(770,985),(745,1010),(720,1030)):
                        result = t.locate(self.reel(name,left,340,fish))
                    self.assertIsNotNone(result)
                    self.assertAlmostEqual(result.fish,fish,delta=3)
                    self.assertAlmostEqual(result.center,left+170,delta=6)

    def test_bar_is_followed_after_it_changes_color(self):
        for name in ('Frostbane Rod','Polaris Serenade','Nates Blade','Tiki Rod'):
            with self.subTest(rod=name):
                t = Tracker((1920,1017),{'rod':name})
                for _ in range(3):
                    t.locate(self.reel(name,800,320,960))
                for left,fish in ((760,1090),(720,1130),(690,1150)):
                    result = t.locate(self.reel(name,left,320,fish,off=True))
                    self.assertIsNotNone(result)
                    self.assertAlmostEqual(result.center,left+160,delta=6)
                    self.assertAlmostEqual(result.fish,fish,delta=2)

    def test_two_fish_are_kept_between(self):
        t = Tracker((1920,1017),{'rod':'D.R.E.D.'})
        frame = self.reel('D.R.E.D.',760,400,900)
        second = reel_art()['D.R.E.D. (second fish)'][0][0]
        frame[141:193,1097:1104] = second
        self.assertAlmostEqual(t.locate(frame).fish,1000,delta=2)

    def test_automatic_uses_matching_manual_sample_at_its_window_size(self):
        frame = np.full((1017,1920,3),155,np.uint8)
        frame[852:884,570:1350] = (85,78,75)
        frame[848:888,800:1060] = 241
        frame[836:900,966:974] = (211,71,45)
        saved = profile_from_frame(frame,(570,852,1350,884),(800,848,1060,888),(966,836,974,900))
        config = {'automatic':{'custom':saved}}
        self.assertFalse(Tracker((1280,800),config).manual)
        t = Tracker((1920,1017),config)
        result = t.locate(frame[701:986])
        self.assertEqual(result.profile_name,'custom')
        self.assertEqual((result.fish,result.center),(969.5,930))
        self.assertAlmostEqual(result.y,167,delta=1)

    def test_catalog_resolves_every_rod(self):
        self.assertEqual(len(CATALOG),293)
        for name,spec in CATALOG.items():
            self.assertEqual(rod_name(PREFIX+name),name)
            self.assertTrue(0<=base_fraction(name)<=1)
            t = Tracker((1920,1017),{'rod':name})
            self.assertEqual(t.scanner.rod,name)
            if profile_type(name)=='Gallery':
                self.assertIn(name,reel_art())
        self.assertIsNone(rod_name('Automatic'))
        self.assertIsNone(rod_name('my calibration'))

    def test_named_scans_do_not_leak_into_other_rods(self):
        scan = dict(rod='Flimsy Rod',size=[1920,1017],y=167,height=30,span=780,color=[91,75,67])
        for name,expected in [('Flimsy Rod',[scan]),('Steady Rod',[])]:
            t = Tracker((1920,1017),{'rod':name},scans=[scan])
            self.assertEqual(t.scanner.saved,expected)
        self.assertEqual(Tracker((1920,1017),scans=[scan]).scanner.saved,[scan])

    def test_gallery_tracks_live_width_not_wiki_base_width(self):
        for width in (100,230,357):
            gallery = Gallery('Fabulous Rod')
            left = 960-width//2
            result = gallery.measure(self.reel('Fabulous Rod',left,width,960),570,167,780)
            self.assertAlmostEqual(result[0],left,delta=1)
            self.assertAlmostEqual(result[1],left+width,delta=1)
            self.assertAlmostEqual(result[2],960,delta=1)
            self.assertIsNone(Gallery('Fabulous Rod').measure(np.zeros((285,1920,3),np.uint8),570,167,780))

    def test_gallery_profiles_ignore_catch_text(self):
        import cv2 as cv
        from pathlib import Path
        scene = np.zeros((1017,1920,3),np.uint8)
        for i in range(1,5):
            scene[570:952,480:1440] = cv.imread(str(Path(__file__).with_name(f'catch-{i}.jpg')))
            for name,profile in CATALOG.items():
                if name in reel_art():
                    tracker = Tracker((1920,1017),{'rod':name})
                    self.assertIsNone(tracker.locate(scene[701:986]),name)


class EffectTests(unittest.TestCase):
    @staticmethod
    def scene(i,effect=None):
        import cv2 as cv
        frame = np.full((1017,1920,3),155,np.uint8)
        dx,dy = int(9*math.sin(1.7*i)),int(10*math.sin(i))
        center,y = 930+2*i+dx,868+dy
        fish = 964+3*i+dx
        frame[y-16:y+16,570+dx:1350+dx] = (85,78,75)
        frame[y-20:y+20,center-95:center+95] = 241
        frame[y-32:y+32,fish-4:fish+4] = (91,75,67)
        if effect=='slash':
            cv.line(frame,(fish-35,y-57),(fish+35,y+10),(92,201,245),20)
        elif effect:
            x = center-95 if effect=='edge' else fish
            cv.ellipse(frame,(x,y),(51,43),0,0,360,(163,95,60),-1)
            cv.ellipse(frame,(x,y+23),(39,14),0,0,360,(224,216,220),-1)
            cv.circle(frame,(x+25,y-8),6,(252,255,254),-1)
        return frame,center,fish-.5

    def test_shaking_reel_through_flash_and_companion(self):
        manual = profile_from_frame(self.scene(0)[0],(572,853,1350,886),
                                    (835,848,1025,888),(960,836,968,900))
        for config in (None,manual,{'automatic':{'test':manual}}):
            for effect in ('slash','body','edge'):
                with self.subTest(effect=effect,manual=bool(config)):
                    t = Tracker((1920,1017),config)
                    x,y,r,b = t.roi
                    cycle = Fishing(Settings(cast=False),0)
                    for i in range(13):
                        covered = 4<=i<11
                        frame,center,fish = self.scene(i,effect if covered else None)
                        with patch('time.perf_counter',return_value=i/80):
                            reading = t.locate(frame[y:b,x:r])
                        self.assertIsNotNone(reading)
                        self.assertAlmostEqual(x+reading.center,center,delta=4)
                        self.assertAlmostEqual(x+reading.fish,fish,delta=8)
                        self.assertAlmostEqual(reading.width,190,delta=5)
                        if not covered:
                            self.assertFalse(reading.estimated)
                        cycle.step(i/80,reading)
                        if i:
                            self.assertEqual(cycle.mode,'Reeling')

    @staticmethod
    def companion_scene(i,teeth):
        """The shark swims behind the reel, or its teeth close over the bar."""
        frame = np.full((285,1920,3),(150,175,205),np.uint8)
        shark = 1250-9*i
        if not teeth:
            frame[100:230,shark:shark+280] = (130,85,50)
        center = round(930+150*math.sin(i*.05))
        fish = round(945+170*math.sin(i*.05+.25))
        frame[151:183,570:1350] = (85,78,75)
        frame[147:187,center-117:center+117] = 241
        frame[135:199,fish-4:fish+4] = (91,75,67)
        if teeth and i>=12:
            for k,x in enumerate(range(center-105,center+100,29)):
                rows = slice(118,160) if k%2 else slice(173,215)
                frame[rows,x-1:x+19] = (150,130,115)
                frame[rows,x+1:x+17] = (250,240,232)
        return frame,center,fish-.5

    def test_companion_behind_or_biting_never_stops_tracking(self):
        for config in (None,{'rod':'Flimsy Rod'}):
            for teeth in (False,True):
                with self.subTest(teeth=teeth,rod=bool(config)):
                    t = Tracker((1920,1017),config)
                    for i in range(110):
                        frame,center,fish = self.companion_scene(i,teeth)
                        with patch('time.perf_counter',return_value=i/60):
                            reading = t.locate(frame)
                        self.assertIsNotNone(reading,i)
                        self.assertAlmostEqual(reading.center,center,delta=8)
                        self.assertAlmostEqual(reading.fish,fish,delta=14)

    def test_assumed_width_does_not_feed_on_itself(self):
        from occlusion import Occlusion
        effects = Occlusion()
        effects.width,effects.trend = 40.,-3.
        for _ in range(200):
            reading = effects.settle(Reading(300,340,335,40,780,0))
            effects.assumed = True
            effects.learn_width(reading)
        self.assertGreaterEqual(effects.width,.012*780)

    def test_hidden_target_expires_and_never_starts_or_trains_a_reel(self):
        t = Tracker((1920,1017))
        cycle = Fishing(Settings(cast=False),0)
        for i in range(4):
            with patch('time.perf_counter',return_value=i*.015):
                reading = t.locate(self.scene(i)[0][701:986])
            cycle.step(i*.015,reading)
        frame = self.scene(4,'body')[0][701:986]
        with patch('time.perf_counter',return_value=.06):
            estimate = t.locate(frame)
        self.assertTrue(estimate.estimated)
        cycle.step(.06,estimate)
        self.assertAlmostEqual(cycle.last_seen,.045)
        scan = ScanSession()
        self.assertIsNone(scan.observe({'color':[1,2,3]},estimate))
        self.assertFalse(scan.samples)
        fresh = Fishing(Settings(cast=False),0)
        for now in (.07,.08):
            self.assertFalse(fresh.step(now,estimate))
            self.assertIsNone(fresh.last_seen)
        with patch('time.perf_counter',return_value=1.4):
            self.assertTrue(t.locate(frame).estimated)
        with patch('time.perf_counter',return_value=1.6):
            self.assertIsNone(t.locate(np.zeros_like(frame)))
        cycle.step(1.6,None,reel_present=True)
        self.assertEqual(cycle.mode,'Finding bar')
        with patch('time.perf_counter',return_value=1.62):
            reading = t.locate(self.scene(5)[0][701:986])
        self.assertFalse(reading.estimated)
        cycle.step(1.62,reading)
        self.assertEqual(cycle.mode,'Reeling')
        self.assertFalse(cycle.step(1.64,estimate,caught=True))
        self.assertEqual(cycle.mode,'Caught')


class TrackingTests(unittest.TestCase):
    def test_real_reels_are_followed_through_every_change(self):
        """Pictures of real reels: dimmed, shrinking, flashing and slashed bars.

        The bars were checked by eye. Clips skip several frames, so between two
        pictures the bar moves further than it ever does while playing.
        """
        with np.load(footage()) as data:
            for named in (True,False):
                # Castbound and Pinion's Aria are only recognized as they open.
                clip,tracker = None,None
                for i,(rod,when,bar,fish) in enumerate(zip(data['rods'],data['times'],data['bars'],data['fish'])):
                    if clip!=rod or when<before:
                        clip = rod
                        tracker = Tracker((1920,1017),{'rod':str(rod)} if named else None)
                    before = when
                    if not named and rod in ('Castbound',"Pinion's Aria"):
                        continue
                    frame = np.zeros((285,1920,3),np.uint8)
                    frame[95:240,540:1380] = picture(data[f'p{i}'])
                    with patch('time.perf_counter',return_value=when):
                        reading = tracker.locate(frame)
                    where = i,str(rod),named
                    self.assertIsNotNone(reading,where)
                    self.assertAlmostEqual(reading.center,float(bar.mean()),delta=14,msg=where)
                    self.assertAlmostEqual(reading.fish,float(fish),delta=12,msg=where)

    def test_real_reels_are_followed_on_laptop_screens(self):
        import cv2 as cv
        with np.load(footage()) as data:
            frames = [picture(data[f'p{i}']) for i in range(len(data['rods']))]
            looks = list(zip(data['rods'],data['times'],data['bars'],data['fish'],frames))
        seen,missed = {},[]
        for width,height in ((1280,720),(1280,657),(1366,768),(1366,705),(1600,900),(1600,837)):
            zoom = track_width(width,height)/780
            clip = None
            for i,(rod,when,bar,fish,view) in enumerate(looks):
                if clip!=rod or when<before:
                    clip,tracker = rod,Tracker((width,height),{'rod':str(rod)})
                    cue = ReelCue(width,height,str(rod))
                before = when
                frame = np.zeros((285,1920,3),np.uint8)
                frame[95:240,540:1380] = view
                small = cv.resize(frame,None,fx=zoom,fy=zoom,interpolation=cv.INTER_AREA)
                left,top,right,bottom = tracker.roi
                screen = np.zeros((bottom-top,width,3),np.uint8)
                y,x = round((bottom-top)*.585)-round(167*zoom),(width-small.shape[1])//2
                part = small[max(0,-y):,max(0,-x):][:bottom-top-max(0,y),:width]
                screen[max(0,y):max(0,y)+len(part),max(0,x):max(0,x)+part.shape[1]] = part
                seen[width,height,str(rod)] = seen.get((width,height,str(rod)),False) or cue.confirm(screen)
                with patch('time.perf_counter',return_value=when):
                    reading = tracker.locate(screen)
                where = i,str(rod),width,height
                if (reading is None or abs((reading.center-width/2)/zoom-float(bar.mean())+960)>14
                        or abs((reading.fish-width/2)/zoom-float(fish)+960)>12):
                    missed.append(where)
        # The clips skip pictures, which can cost a single one at a sudden jump.
        self.assertLessEqual(len(missed),6,missed)
        self.assertEqual([key for key,hooked in seen.items() if not hooked],[])

    def test_reel_is_followed_in_glaring_daylight(self):
        """White scenery shines through the track, the marker and a dimmed bar."""
        def draw(left,fish,share):
            frame = np.full((285,1920,3),252,np.uint8)
            def paint(rows,columns,color,light):
                frame[rows,columns] = np.array(color)*(1-light)+252*light
            paint(slice(151,183),slice(570,1350),(30,27,25),.4)
            on = left<=fish<=left+234
            paint(slice(147,187),slice(left,left+234),(241,)*3 if on else (48,43,86),.1 if on else .7)
            # A panel within the bar has ends of its own.
            paint(slice(147,187),slice(left+76,left+158),(200,)*3 if on else (90,80,95),.1 if on else .7)
            paint(slice(135,199),slice(fish-5,fish+6),(224,213,206),share)
            paint(slice(135,199),slice(fish-3,fish+4),(91,75,67),share)
            return frame
        for config in ({'rod':'Flimsy Rod'},None):
            for share in (0,.2):
                tracker = Tracker((1920,1017),config)
                for i in range(40):
                    left,fish = 843+2*max(0,i-25),960+7*max(0,i-6)
                    reading = tracker.locate(draw(left,fish,share))
                    where = config,share,i
                    self.assertIsNotNone(reading,where)
                    self.assertAlmostEqual(reading.fish,fish,delta=2,msg=where)
                    self.assertAlmostEqual(reading.width,234,delta=6,msg=where)
                    self.assertAlmostEqual(reading.center,left+117,delta=4,msg=where)

    def test_shake_button_is_found_on_any_background(self):
        import cv2 as cv
        with np.load(footage()) as data:
            for i in range(4):
                for height in (1080,720):
                    for shade in (30,120,235):
                        scale = height/1080
                        scene = np.full((height,round(1920*scale),3),shade,np.uint8)
                        scene[scene.shape[0]//2::7] -= 12
                        button = picture(data[f's{i}'])
                        button = cv.resize(button,None,fx=scale,fy=scale)
                        side = len(button)
                        top,left = round(400*scale),round(900*scale)
                        self.assertIsNone(find_shake(scene))
                        scene[top:top+side,left:left+side] = button
                        found = find_shake(scene)
                        self.assertIsNotNone(found,(i,height,shade))
                        self.assertAlmostEqual(found[0],left+side/2,delta=6)
                        self.assertAlmostEqual(found[1],top+side/2,delta=6)
                        # Looking for a few sizes at a time gets there as well.
                        finder = ShakeFinder()
                        self.assertTrue(any(finder.find(scene) for _ in range(6)))

    def test_selected_shake_is_recognized_even_under_text(self):
        import cv2 as cv
        with np.load(footage()) as data:
            for name,ringed in (('k0',True),('k1',True),('k2',True),('k3',True),('s1',False),('s2',False)):
                for height in (1080,1017,720):
                    # These were taken in a window of 1017 lines, the others of 1080.
                    scale = height/(1017 if name[0]=='k' else 1080)
                    scene = np.full((height,height*16//9,3),70,np.uint8)
                    art = cv.resize(picture(data[name]),None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
                    scene[300:300+len(art),500:500+len(art)] = art
                    finder = ShakeFinder()
                    self.assertIsNone(finder.find(np.full_like(scene,70)))
                    found = next(filter(None,(finder.find(scene) for _ in range(4))),None)
                    self.assertIsNotNone(found,(name,height))
                    for value,wanted in zip(found,(500+len(art)/2,300+len(art)/2)):
                        self.assertAlmostEqual(value,wanted,delta=8)
                    self.assertIs(navigated(scene,found,finder.size or 1),ringed,(name,height))

    def test_reel_in_a_pitch_black_place(self):
        """Black markers of other rods matched the dark and took over."""
        from profiles import identify_gallery
        with np.load(footage()) as data:
            for name,bar,fish in (('d0',(832,1124),959),('d1',(866,1158),1076)):
                frame = np.zeros((285,1920,3),np.uint8)
                frame[:,540:1380] = picture(data[name])
                for turn in range(12):
                    self.assertIsNone(identify_gallery(frame,[780],turn),(name,turn))
                tracker = Tracker((1920,1017),{'automatic':{}})
                for _ in range(60):
                    reading = tracker.locate(frame)
                    self.assertIsNotNone(reading,name)
                    for value,wanted in zip((reading.left,reading.right,reading.fish),(*bar,fish)):
                        self.assertAlmostEqual(value,wanted,delta=4)

    def test_hotbar_text_shows_that_no_reel_is_up(self):
        with np.load(footage()) as data:
            # On black, and on snow where the game's text is 1.25 times as large.
            for name,height in (('h0',1017),('h1',1080)):
                scene = np.zeros((height,1920,3),np.uint8)
                scene[-150:,800:1120] = picture(data[name])
                text = Caption('open',1920,height)
                x,y,right,bottom = text.roi
                self.assertTrue(text.visible(scene[y:bottom,x:right]),name)
                lure = Caption('lure',1920,height)
                lure.like(text)
                self.assertLess(max(lure.scales)/text.scales[0],1.13)
                self.assertGreaterEqual(min(lure.scales)/text.scales[0],.9)
            reel = np.zeros((1017,1920,3),np.uint8)
            reel[701:986,540:1380] = picture(data['d0'])
            text = Caption('open',1920,1017)
            x,y,right,bottom = text.roi
            self.assertFalse(text.visible(reel[y:bottom,x:right]))

    def test_black_fairy_starts_at_once_in_the_dark(self):
        """Darkness hides one end of the guitar and the progress line."""
        import cv2 as cv
        from blade import guitar
        with np.load(footage()) as data:
            scene = np.zeros((1080,1920,3),np.uint8)
            scene[745:1047,480:1440] = picture(data['b0'])
            for height in (1080,720):
                view = cv.resize(scene,(1920*height//1080,height),interpolation=cv.INTER_AREA)
                for rod in (None,'Black Fairy'):
                    cue = ReelCue(view.shape[1],height,rod)
                    x,y,right,bottom = cue.roi
                    self.assertTrue(cue.confirm(view[y:bottom,x:right]),(height,rod))
                tracker = Tracker((view.shape[1],height),{'automatic':{}},[])
                x,y,right,bottom = tracker.roi
                reading = tracker.locate(view[y:bottom,x:right])
                self.assertAlmostEqual(reading.fish,view.shape[1]/2,delta=4)
            frame = np.zeros((285,1920,3),np.uint8)
            frame[:,540:1380] = picture(data['d0'])
            self.assertFalse(guitar(frame),"another rod's reel")

    @staticmethod
    def drawn(frame, size):
        """The same window for a player whose reel alone is this much larger."""
        import cv2 as cv
        height,width = frame.shape[:2]
        return cv.warpAffine(frame,np.float32([[size,0,width/2*(1-size)],[0,size,.854*height*(1-size)]]),
                             (width,height),flags=cv.INTER_AREA if size<1 else cv.INTER_CUBIC)

    def test_a_reel_of_any_size_is_measured_and_read(self):
        with np.load(footage()) as data:
            guitar = np.zeros((1080,1920,3),np.uint8)
            guitar[745:1047,480:1440] = picture(data['b0'])
            plain = np.zeros((1017,1920,3),np.uint8)
            plain[701:986,540:1380] = picture(data['d0'])
        for name,window,fish in (('guitar',guitar,960),('plain',plain,959)):
            height = len(window)
            for size in (.65,.8,1.,1.25,1.5):
                view,measure = self.drawn(window,size),ReelSize()
                found = [measure.look(view[int(height*.69):int(height*.97)]) for _ in range(12)]
                self.assertIsNotNone(found[-1],(name,size))
                self.assertAlmostEqual(found[-1]/size,1,delta=.02,msg=(name,size))
                tracker = Tracker((1920,height),{'automatic':{}},[],found[-1])
                _,top,_,bottom = tracker.roi
                for _ in range(2):
                    reading = tracker.locate(view[top:bottom])
                self.assertIsNotNone(reading,(name,size))
                self.assertAlmostEqual((reading.fish-960)/size,fish-960,delta=5,msg=(name,size))

    def test_a_resized_window_or_another_reel_size_does_not_stop_fishing(self):
        sizes,windows = {},iter([(0,0,1920,1080)]*2+[(0,0,1600,900)]*9)
        seen = []
        def play(*args):
            seen.append(args[-1])
            if len(seen)==1:
                raise desktop.Resized
            return 'done'
        stop = threading.Event()
        with (patch.object(desktop,'geometry',side_effect=lambda _:next(windows)),
              patch.object(desktop,'play',side_effect=play),patch.object(stop,'wait')):
            self.assertEqual(desktop.run(1,Settings(),None,True,stop,None,sizes=sizes),'done')
        self.assertEqual(seen,[True,False])

    def test_lure_progress_tells_waiting_from_a_reel(self):
        import cv2 as cv
        with np.load(footage()) as data:
            for name,expected in (('l0',True),('l1',True),('l2',True),('g0',False),('g1',False)):
                art = picture(data[name])
                scene = np.zeros((1017,1920,3),np.uint8)
                if expected:
                    scene[701:1017,560:1360] = art
                else:
                    scene[701:1003,500:1420] = art
                for height in (1017,1080,720):
                    view = cv.resize(scene,(round(1920*height/1017),height),interpolation=cv.INTER_AREA)
                    label = Caption('lure',view.shape[1],height)
                    x,y,right,bottom = label.roi
                    self.assertIs(label.visible(view[y:bottom,x:right]),expected,(name,height))
            for name in ('lure','open'):
                self.assertFalse(Caption(name,1920,1017).visible(np.full((81,230,3),90,np.uint8)))

    def test_navigation_only_presses_enter_until_shake_is_gone(self):
        nav = desktop.Navigation
        def play(on, ring='selected', works=True, hidden=()):
            """Five buttons. The game selects each new one while navigation is on."""
            game = dict(on=on,selected=on,presses=0,now=0.,wrong=0,clicks=0)
            sent = []
            def key(code,position,flags,_):
                if flags & desktop.con.KEYEVENTF_KEYUP:
                    return
                sent.append((code,position))
                if sent[-1]==nav.SWITCH:
                    # It opens on some other button, never on a SHAKE that is there already.
                    game['on'],game['selected'] = not game['on'],False
                elif game['on'] and not game['selected']:
                    game['wrong'] += 1
                elif game['on'] and works and game['now']-game['shown']>.3:
                    game['presses'] += 1
            with (patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
                  patch.object(desktop.time,'sleep')):
                gui.GetForegroundWindow.return_value = 5
                api.GetAsyncKeyState.return_value = 0
                api.keybd_event.side_effect = key
                steps = nav(5)
                for i in range(5):
                    game['shown'],game['selected'] = game['now'],game['on']
                    done = game['presses']+game['clicks']
                    while game['presses']+game['clicks']==done:
                        # It grows during its first moments.
                        grow = min(20,int((game['now']-game['shown'])*100))
                        place = 300+200*(i%2)+grow,400+150*(i%3)-grow
                        seen = dict(selected=game['selected'],always=True,never=False)[ring]
                        if not steps.time_to_look(game['now']):
                            pass
                        elif i in hidden:
                            # As the fishing loop does when it finds no SHAKE.
                            steps.next_look = game['now']+steps.LOOK
                        elif not steps.press(place,seen,game['now']):
                            game['clicks'] += 1
                        steps.pressing = game['now']<steps.until
                        steps.burst()
                        game['now'] += .1
                        self.assertLess(game['now'],60)
                api.GetAsyncKeyState.return_value = -0x8000
                count = len(sent)
                steps.pressing = True
                steps.burst()
                self.assertEqual(len(sent),count,'no keys while Alt is held')
            # Anything else, like Down, walks while navigation is off.
            self.assertLessEqual(set(sent),{nav.SWITCH,nav.ENTER})
            return game,sent.count(nav.SWITCH)
        # On already: nothing but Enter, also when the ring looks different.
        for ring in ('selected','always','never'):
            game,switches = play(True,ring)
            self.assertEqual((game['presses'],game['clicks'],switches),(5,0,0),ring)
        # The first cast needs a sighting, so nothing else gets pressed. The
        # next ones start by themselves, with every SHAKE under a message.
        with (patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
              patch.object(desktop.time,'sleep')):
            gui.GetForegroundWindow.return_value = 5
            api.GetAsyncKeyState.return_value = 0
            steps = nav(5)
            steps.expect(0)
            self.assertLess(steps.until,0)
            self.assertTrue(steps.press((300,400),True,1))
            steps.rest()
            self.assertLess(steps.until,5,'not while casting')
            steps.expect(10)
            self.assertGreater(steps.until,10)
            self.assertFalse(steps.time_to_look(10))
            self.assertTrue(steps.time_to_look(10+steps.LOOK))
            # Once Enter fails, it waits for a sighting again.
            steps.press((300,400),True,20)
            self.assertFalse(steps.press((300,400),True,25))
            steps.expect(30)
            self.assertLess(steps.until,30)
        # Text over some of the buttons doesn't stop it.
        game,switches = play(True,hidden=(1,2,3,4))
        self.assertEqual((game['presses'],game['clicks'],switches),(5,0,0))
        # Off: switched on once and left on. The mouse takes only that first button.
        for ring in ('selected','always','never'):
            game,switches = play(False,ring)
            self.assertEqual((game['presses'],game['clicks'],switches,game['wrong']),(4,1,1,0),ring)
            self.assertTrue(game['on'])
        # Never works: the mouse does it, without switching back and forth.
        game,switches = play(True,works=False)
        self.assertEqual((game['clicks'],switches),(5,1))

    def test_enter_keeps_its_own_pace(self):
        import time
        sent = []
        with patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui:
            gui.GetForegroundWindow.return_value = 5
            api.GetAsyncKeyState.return_value = 0
            api.keybd_event.side_effect = lambda code,position,flags,_:flags or sent.append(time.perf_counter())
            with desktop.Navigation(5,.08,3) as steps:
                time.sleep(.15)
                self.assertEqual(sent,[],'nothing to press yet')
                steps.pressing = True
                time.sleep(.7)
                steps.pressing = False
                time.sleep(.05)
                count = len(sent)
                time.sleep(.2)
                self.assertEqual(len(sent),count)
        # Three quick ones, a wait, three quick ones.
        self.assertGreaterEqual(count,6)
        gaps = np.diff(sent)
        self.assertLess(np.median(gaps),.07)
        self.assertGreaterEqual(max(gaps),.08)

    def test_shake_is_pressed_by_the_chosen_method(self):
        import time
        down,enter = desktop.con.MOUSEEVENTF_LEFTDOWN,desktop.Navigation.ENTER
        sleep = time.sleep
        for method,used,unused in (('Navigation',enter,down),('Mouse',down,enter)):
            clock,log = [0.],[]
            with (patch.object(desktop,'gui') as gui, patch.object(desktop,'win32api') as api,
                  patch.object(desktop.CatchNotice,'visible',return_value=False),
                  patch.object(desktop.HookMeter,'confirm',return_value=False),
                  patch.object(desktop.ReelCue,'confirm',return_value=False),
                  patch.object(desktop,'rod_equipped',return_value=None),
                  patch.object(desktop.ShakeFinder,'find',return_value=(300,200)),
                  patch.object(desktop.Caption,'visible',return_value=False),
                  patch.object(desktop,'navigated',return_value=True),
                  patch.object(desktop,'Capture'), patch.object(desktop,'Tracker'),
                  patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0])):
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
                gui.IsIconic.return_value = False
                gui.ClientToScreen.return_value = (0,0)
                gui.GetClientRect.return_value = (0,0,1280,720)
                api.GetAsyncKeyState.return_value = 0
                api.GetCursorPos.return_value = (300,200)
                api.keybd_event.side_effect = lambda code,position,flags,_:flags or log.append((code,position))
                api.mouse_event.side_effect = lambda flag,*_:log.append(flag)
                stop = threading.Event()
                def advance(delay):
                    sleep(.004)
                    clock[0] += max(.01,delay)
                    if clock[0]>1.2:
                        stop.set()
                with patch.object(stop,'wait',side_effect=advance):
                    desktop.run(99,Settings(cast=False,auto_equip=False,shake_method=method,enter_ms=10),
                                None,False,stop,lambda *_:None)
            self.assertGreater(log.count(used),1,method)
            self.assertNotIn(unused,log,method)

    def test_shake_click_really_moves_the_cursor(self):
        """Roblox overlooks a cursor that was only placed on a button."""
        with patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui:
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 5
            desktop.Mouse(5,threading.Event()).move((400,300))
        (x,y), = api.SetCursorPos.call_args.args
        flag,dx,dy = api.mouse_event.call_args.args[:3]
        self.assertEqual(flag,desktop.con.MOUSEEVENTF_MOVE)
        self.assertNotEqual((dx,dy),(0,0))
        self.assertEqual((x+dx,y+dy),(400,300))

    def test_falling_notes_are_timed(self):
        watch = NoteWatch(2050,1080)
        x,top,right,bottom = watch.roi
        with np.load(footage()) as data:
            for i in range(3):
                watch.seen = []
                note = picture(data[f'n{i}'])
                place,last = 400,None
                for k in range(12):
                    now = k/20
                    sky = np.full((bottom-top,right-x,3),(24,14,16),np.uint8)
                    y = 40+round(650*now)
                    sky[y:y+140,place-70:place+70] = note
                    found = watch.see(sky,now)
                    self.assertEqual(len(found),1,(i,k))
                    self.assertAlmostEqual(found[0][0],place/watch.span,delta=.01)
                due = now+(watch.goal-top-(y+70))/650
                self.assertAlmostEqual(now+found[0][1],due,delta=.06)
            self.assertEqual(watch.see(np.full((bottom-top,right-x,3),40,np.uint8),9.),[])

    def test_catch_notice_and_notes_are_read_on_bright_scenery(self):
        import cv2 as cv
        notice = desktop.CatchNotice(1920,1017)
        text = notice.text
        height,width = text.shape
        rows,cols = np.mgrid[:193,:902]
        for light,dark in ((255,255),(255,190),(240,150),(255,0)):
            wall = np.where((rows//40+cols//40)%2,light,dark).astype(np.float32)
            self.assertFalse(notice.visible(cv.cvtColor(wall.astype(np.uint8),cv.COLOR_GRAY2BGR)))
            # White on white leaves only the outline to read, here still fading in.
            spot = wall[80:80+height,300:300+width]
            spot += np.where(text>0,(255-spot)*text/156,spot*text/129)*.5
            wall = wall.astype(np.uint8)
            self.assertTrue(notice.visible(cv.cvtColor(wall,cv.COLOR_GRAY2BGR)),(light,dark))
        watch = NoteWatch(2050,1080)
        x,top,right,bottom = watch.roi
        with np.load(footage()) as data:
            for i in range(3):
                for shade in (120,175):
                    watch.seen = []
                    sky = np.full((bottom-top,right-x,3),shade,np.uint8)
                    self.assertEqual(watch.see(sky,0),[])
                    sky[200:340,330:470] = np.maximum(sky[200:340,330:470],picture(data[f'n{i}']))
                    self.assertEqual(len(watch.see(sky,0)),1,(i,shade))

    def test_shared_design_with_outlined_marker_and_changing_width(self):
        frame = np.full((1017,1920,3),155,np.uint8)
        def draw(width):
            frame[848:888] = 155
            frame[852:884,570:1350] = (55,45,35)
            frame[848:888,960-width//2:960+width//2] = 241
            frame[836:900,954:966] = (224,213,206)
            frame[836:900,956:964] = (91,75,67)
        draw(292)
        manual = profile_from_frame(frame,(570,852,1350,884),(814,848,1106,888),(953,834,967,902))
        draw(18)
        narrow = profile_from_frame(frame,(570,852,1350,884),(951,848,969,888),(953,834,967,902))
        legacy = dict(narrow,bar=[848,encode(frame[848:888,951:969])])
        scan = dict(y=167,height=30,span=780,color=[91,75,67])
        for config in (manual,narrow,legacy,{'automatic':{'shared':manual}},None,{'rod':'Flimsy Rod'}):
            t = Tracker((1920,1017),config,[scan])
            x,y,r,b = t.roi
            for width in (18,36,292,64,530,770,24):
                draw(width)
                reading = t.locate(frame[y:b,x:r])
                self.assertIsNotNone(reading,(width,config is None))
                self.assertEqual(reading.width,width)
                self.assertEqual(reading.center+x,960)
                self.assertFalse(reading.estimated)

    def test_low_control_bar_crossings(self):
        for width in (18,24,32,36,56):
            t = Tracker((1920,1017))
            for delta in (0,1,5,8,12,15,24,50,-12,-6,0):
                frame = np.full((285,1920,3),150,np.uint8)
                frame[151:183,570:1350] = [85,78,75]
                frame[147:187,960-width//2:960+width//2] = 241
                frame[135:199,956+delta:964+delta] = [91,75,67]
                reading = t.locate(frame)
                self.assertIsNotNone(reading)
                self.assertAlmostEqual(reading.width,width,delta=7)
                self.assertAlmostEqual(reading.center,960,delta=4)
                self.assertEqual(reading.profile_name,'Shared reel')

    @staticmethod
    def play(rod,half,fish,seconds=12,pull=1.5,delay=3,brake=190,snap=0.):
        """Steer a bar that moves like the game's. Clicks take a few frames to show."""
        c = Controller(brake)
        center,speed,queue,down = .5,0.,[False]*delay,False
        offsets,clicks,last = [],[],-9.
        for i in range(int(seconds*60)):
            now = i/60
            target = fish(now)
            x = 570+780*center
            wide = 780*(half(now) if callable(half) else half)
            queue.append(c.step(Reading(round(x-wide),round(x+wide),570+780*target,167,780,570,rod),now))
            held = queue.pop(0)
            if held!=down:
                clicks.append(now-last)
                last,down = now,held
            speed += (pull if held else -pull)/60
            center += speed/60
            low = wide/780
            if not low<=center<=1-low:
                center,speed = min(1-low,max(low,center)),-.35*speed
            if i>90:
                offsets.append(abs(target-center))
        return np.array(offsets),clicks[1:]

    @staticmethod
    def wander(now):
        return .5+.25*math.sin(1.1*now)+.06*math.sin(3*now)

    def test_live_lead_changes_braking_during_an_approach(self):
        def approach(lead):
            c = Controller(90)
            for i in range(14):
                if i==13:
                    c.brake_ms = lead
                x = 200+5*i
                hold = c.step(Reading(x-18,x+18,330,50,600),i/60)
            return hold
        self.assertTrue(approach(20))
        self.assertFalse(approach(500))

    def test_narrow_bars_stay_on_the_fish(self):
        for half in (.05,.075,.2):
            for lead in (100,190,250):
                offsets,_ = self.play('',half,self.wander,brake=lead)
                self.assertGreater(np.mean(offsets<=half),.97,(half,lead))

    def test_shrinking_bar_keeps_the_fish(self):
        offsets,_ = self.play('Ruinous Oath',lambda t:max(.075,.19-.015*t),self.wander)
        self.assertLess(np.percentile(offsets,98),.075)

    def test_a_stronger_pull_is_learned(self):
        for pull in (1.1,2.6):
            offsets,_ = self.play('',.1,self.wander,seconds=20,pull=pull)
            self.assertGreater(np.mean(offsets<=.1),.95,pull)

    def test_requiem_is_never_clicked_too_quickly(self):
        """It snaps the line at once, so even losing sight must not hurry it."""
        offsets,clicks = self.play('Requiem',.215,self.wander,seconds=25)
        self.assertGreaterEqual(min(clicks),.27)
        self.assertGreater(len(clicks)/25,1.5)
        self.assertGreater(np.mean(offsets<=.215),.9)
        c = Controller(190)
        self.assertTrue(c.step(Reading(570,900,1300,167,780,570,'Requiem'),1.))
        self.assertTrue(c.release(1.1))
        self.assertFalse(c.release(1.3))

    def test_notes_are_caught_on_the_way(self):
        c = Controller(190)
        center,speed,held,caught = .3,0.,False,[]
        for i in range(60*14):
            now = i/60
            # Every two seconds a note lands far from the fish.
            wait = 2-now%2
            place = .8 if int(now/2)%2 else .55
            reading = Reading(round(570+780*(center-.15)),round(570+780*(center+.15)),570+780*.3,167,780,570,"Pinion's Aria")
            held = c.step(reading,now,[(place,wait)] if wait<1.2 else ())
            speed += (2.6 if held else -2.6)/60
            center += speed/60
            if not .15<=center<=.85:
                center,speed = min(.85,max(.15,center)),-.35*speed
            if wait<1/60:
                caught.append(abs(center-place)<=.15)
        self.assertGreaterEqual(np.mean(caught),.99)

    def test_shake_search_ignores_old_catch_notifications(self):
        import cv2 as cv
        from pathlib import Path
        scan = dict(y=167,height=30,span=780,color=[91,75,67])
        tracker = Tracker((1920,1017),scans=[scan])
        scene = np.zeros((1017,1920,3),np.uint8)
        for i in range(1,5):
            scene[570:952,480:1440] = cv.imread(str(Path(__file__).with_name(f'catch-{i}.jpg')))
            self.assertIsNone(tracker.locate(scene[701:986]))

    def test_shake_tracks_both_walls_without_learning_false_motion(self):
        frame = np.full((1017,1920,3),155,np.uint8)
        def draw(dx,dy,fish):
            frame[800:945] = 155
            frame[852+dy:884+dy,570+dx:1350+dx] = (85,78,75)
            frame[848+dy:888+dy,800+dx:1060+dx] = 241
            frame[836+dy:900+dy,fish-4+dx:fish+4+dx] = (91,75,67)
        draw(0,0,970)
        manual = profile_from_frame(frame,(570,852,1350,884),(800,848,1060,888),(966,836,974,900))
        scan = dict(y=167,height=30,span=780,color=[91,75,67])
        for t in (Tracker((1920,1017)),Tracker((1920,1017),scans=[scan]),Tracker((1920,1017),manual)):
            x,y,r,b = t.roi
            cycle = Fishing(Settings(cast=False),0)
            session = ScanSession()
            for i in range(16):
                dx,dy = (21,-19) if i%2 else (-22,20)
                fish = 970 if i<14 else 1100
                draw(dx,dy,fish)
                reading = t.locate(frame[y:b,x:r])
                self.assertIsNotNone(reading)
                self.assertEqual(reading.lane_start+x,570+dx)
                self.assertEqual(reading.center+x,930+dx)
                self.assertAlmostEqual(reading.fish+x,fish-.5+dx,delta=1)
                self.assertAlmostEqual(reading.y+y,868+dy,delta=2)
                self.assertEqual(cycle.step(i/60,reading),i>0)
                if not t.profile:
                    learned = session.observe(t.scanner.signature,reading)
                    self.assertEqual(learned is not None,i>=14)

    def test_blade_reel_moves_and_loses_marker(self):
        from blade import patterns
        p = patterns()
        t = Tracker((1920,1017))
        for dx,dy,bar,fish in [(0,0,0,0),(-25,19,-55,50),(25,-20,89,325),
                               (-20,10,65,367),(0,0,0,None)]:
            frame = np.full((285,1920,3),160,np.uint8)
            x,y = 960+dx,167+dy
            frame[y-26:y+26,x-390:x+390] = 19
            frame[y-30:y+30,x-426:x-382] = p['left'][:,:,None]
            frame[y-24:y+24,x+346:x+398] = p['right'][:,:,None]
            left,right = x+bar-147,x+bar+147
            frame[y-20:y+20,left:right] = 85
            frame[y-18:y+18,left+3:right-3] = 39
            if fish is not None:
                frame[y-54:y+34,x+fish-9:x+fish+9] = p['blade'][:,:,None]
            value = t.locate(frame)
            if fish is None:
                self.assertIsNone(value)
                continue
            self.assertIsNotNone(value)
            self.assertEqual((value.y,value.fish,value.lane_start),(y,x+fish,x-390))
            self.assertEqual(value.lane,780)
            self.assertAlmostEqual(value.center,x+bar,delta=2)
            self.assertAlmostEqual(value.width,294,delta=3)
        # Several missed frames used to discard the locked scale in
        # Automatic while the fishing loop was still on the same reel.
        for _ in range(6):
            t.locate(np.zeros_like(frame))
        self.assertEqual(t.scanner.blade.scale,1.)

    def test_blade_bar_over_the_guitar_head_is_still_followed(self):
        from blade import BladeReel
        reel = BladeReel()
        with np.load(footage()) as data:
            for name,bar,fish in (('g0',(921,1215),1102),('g0',(921,1215),1102),('g1',(1052,1346),1037)):
                frame = np.zeros((302,1920,3),np.uint8)
                frame[:,500:1420] = picture(data[name])
                reading = reel.locate(frame)
                self.assertIsNotNone(reading,name)
                for value,wanted in zip(reading[:3],(*bar,fish)):
                    self.assertAlmostEqual(value,wanted,delta=5)
        # Without the reel nothing is left to follow.
        self.assertIsNone(reel.locate(np.zeros_like(frame)))

    def test_blade_uses_visible_grip_and_jewel_when_shark_covers_reel(self):
        from blade import BladeReel, match, patterns
        p = patterns()
        reel = BladeReel()
        x,y = 960,167
        frame = np.full((285,1920,3),160,np.uint8)
        frame[y-26:y+26,x-390:x+390] = 19
        frame[y-30:y+30,x-426:x-382] = p['left'][:,:,None]
        frame[y-24:y+24,x+346:x+398] = p['right'][:,:,None]
        def draw(center,fish):
            f = frame.copy()
            f[y-20:y+20,center-146:center+146] = 85
            f[y-18:y+18,center-143:center+143] = 39
            f[y-18:y+13,center-26:center+26] = p['grip'][:,:,None]
            f[y-54:y+34,fish-9:fish+9] = p['blade'][:,:,None]
            f[y-159:y-104,fish-16:fish+16] = p['jewel'][:,:,None]
            return f
        initial = reel.locate(draw(x-100,x+30))
        self.assertIsNotNone(initial)
        self.assertIsNotNone(reel.bar_width)
        covered = draw(x-45,x+100)
        covered[y-56:y+36,x+86:x+114] = (232,166,81)
        for top in (y-25,y+13):
            for column in range(x-195,x+100,24):
                covered[top:top+11,column:column+14] = 242
        with patch('blade.outline',return_value=None):
            reading = reel.locate(covered)
        self.assertIsNotNone(reading)
        self.assertEqual(reading[4:],(780,570))
        self.assertAlmostEqual((reading[0]+reading[1])/2,x-45,delta=3)
        self.assertAlmostEqual(reading[2],x+100,delta=3)
        self.assertTrue(reel.inferred_width)
        # The grip may be covered from the very first frame of the reel.
        def hide_grip(gray,template,*args):
            if template.shape==p['grip'].shape:
                return 0,0,0
            return match(gray,template,*args)
        reel = BladeReel()
        with patch('blade.match',side_effect=hide_grip):
            for _ in range(2):
                self.assertIsNotNone(reel.locate(draw(x-100,x+30)))
        with patch('blade.outline',return_value=None):
            reading = reel.locate(covered)
        self.assertIsNotNone(reading)
        self.assertAlmostEqual(reading[1]-reading[0],292,delta=3)
        self.assertTrue(reel.inferred_width)

    def test_decoys_at_both_walls_and_above_and_below_reel(self):
        frame = np.full((1017,1920,3),155,np.uint8)
        lane = (570,852,1350,884)
        for ink in ((91,75,67),(209,193,232)):
            def draw(fish):
                frame[:] = 155
                frame[852:884,570:1350] = (85,78,75)
                frame[848:888,800:1060] = 241
                if fish is not None:
                    frame[836:900,fish-4:fish+4] = ink

            draw(970)
            manual = profile_from_frame(frame,lane,(800,848,1060,888),(966,836,974,900))
            scan = dict(y=167,height=30,span=780,color=list(ink))
            for tracker in (Tracker((1920,1017)),Tracker((1920,1017),scans=[scan]),
                            Tracker((1920,1017),manual)):
                x,y,r,b = tracker.roi
                for fish in (970,1100,577,1343,None,820):
                    draw(fish)
                    # Wider, perfectly matching stripes just beyond the walls,
                    # plus a bright bar and matching markers on unrelated rows.
                    frame[836:900,558:570] = frame[836:900,1350:1362] = ink
                    frame[852:884,485:550] = frame[852:884,1370:1435] = 241
                    frame[751:791,640:1050] = frame[917:957,630:1020] = 241
                    frame[738:804,902:914] = frame[904:970,813:825] = ink
                    if fish is None:
                        # The same colour confined to the moving fill is too short.
                        frame[848:888,900:908] = ink
                    result = tracker.locate(frame[y:b,x:r])
                    if fish is None:
                        self.assertTrue(result is None or result.estimated)
                        continue
                    self.assertIsNotNone(result)
                    self.assertEqual((x+result.left,x+result.right),(800,1060))
                    self.assertAlmostEqual(x+result.fish,fish-.5,delta=1)
                    self.assertEqual(result.lane,780)

    def test_lost_reel_does_not_switch_to_another_row(self):
        frame = np.full((285,1920,3),155,np.uint8)
        tracker = Tracker((1920,1017))
        cycle = Fishing(Settings(cast=False),0)
        frame[151:183,570:1350] = (85,78,75)
        frame[147:187,800:1060] = 241
        frame[135:199,970:978] = (91,75,67)
        cycle.step(0,tracker.locate(frame))
        self.assertTrue(cycle.step(.02,tracker.locate(frame)))
        frame[:] = 155
        frame[102:130,770:990] = 241
        frame[88:144,940:948] = (91,75,67)
        for now in (.04,.06,.08):
            reading = tracker.locate(frame)
            self.assertIsNone(reading)
            self.assertFalse(cycle.step(now,reading))
            self.assertEqual(cycle.mode,'Finding bar')

    def test_moving_gradient_measures_whole_bar(self):
        frame = np.full((800,1280,3),155,np.uint8)
        def draw(left,width,fish,phase):
            frame[650:700] = 155
            frame[663:685,380:900] = (52,42,30)
            y,x = np.indices((28,width))
            hue = 2*np.pi*(phase+x/width+y*phase/28)
            frame[660:688,left:left+width] = np.stack(
                [143+100*np.sin(hue+angle) for angle in (0,2,4)],axis=2)
            frame[652:696,fish-3:fish+3] = (91,75,67)

        draw(500,220,640,0)
        profile = profile_from_frame(frame,(380,663,900,685),(500,660,720,688),(637,652,643,696))
        for saved in (None,profile):
            tracker = Tracker((1280,800),saved)
            x,y,r,b = tracker.roi
            for i in range(40):
                left,width,fish = 460+i*3,260-i,590+i*4
                draw(left,width,fish,i/40)
                result = tracker.locate(frame[y:b,x:r])
                self.assertIsNotNone(result)
                self.assertAlmostEqual(result.width,width,delta=5)
                self.assertAlmostEqual(result.center+x,left+width/2,delta=3)
                self.assertAlmostEqual(result.fish+x,fish,delta=2)

    def test_manual_profile_uses_live_width_even_when_template_fits(self):
        frame = np.zeros((160,920,3),np.uint8)

        def draw(left,width,fish,miss=False):
            frame[:] = (45,39,32)
            frame[50:90,left:left+width] = (50,53,93) if miss else (220,234,241)
            frame[38:102,fish-4:fish+4] = (91,75,67)

        draw(360,180,450)
        profile = profile_from_frame(frame,(70,50,850,90),(360,50,540,90),(446,38,454,102))
        tracker = Tracker((920,160),profile)
        x,y,r,b = tracker.roi
        # Resize from either end, shrink below half size, and change fill
        # while the marker is outside the control bar.
        for left,width,fish,miss in [(360,180,450,False),(360,456,450,False),
                                     (70,470,450,False),(385,70,429,False),
                                     (420,430,320,True),(420,250,530,False)]:
            draw(left,width,fish,miss)
            result = tracker.locate(frame[y:b,x:r])
            self.assertIsNotNone(result)
            self.assertEqual(result.width,width)
            self.assertEqual(result.center+x,left+width/2)

    def test_off_bar_recovery_with_padded_marker_and_changed_fill(self):
        # The saved rectangle includes part of the white bar around the
        # line. Outside the bar that same area contains dark track pixels.
        frame = np.full((800,1280,3),30,np.uint8)
        def draw(fish):
            # Background seams above and below compete with the lane edges.
            frame[650:700] = [140,155,177]
            frame[662:686,360:920] = [85,78,75]
            frame[660:688,550:730] = 241 if 550 <= fish < 730 else [48,43,86]
            frame[652:696,fish-3:fish+3] = [91,75,67]

        draw(640)
        profile = profile_from_frame(frame,(360,660,920,688),(550,660,730,688),(635,652,645,696))
        for saved in (profile,None):
            tracker = Tracker((1280,800),saved)
            x,y,r,b = tracker.roi
            cycle = Fishing(Settings(cast=False),0)
            for i,fish in enumerate([640,640,729,736,865,734,640,549,408,546,640]):
                draw(fish)
                reading = tracker.locate(frame[y:b,x:r])
                self.assertIsNotNone(reading)
                self.assertAlmostEqual(reading.fish+x,fish,delta=2)
                self.assertAlmostEqual(reading.center+x,640,delta=5)
                hold = cycle.step(i*.025,reading)
                if i:
                    self.assertEqual(cycle.mode,'Reeling')
                if fish in (865,408):
                    self.assertEqual(hold,fish>640)
            frame[:] = 30
            self.assertIsNone(tracker.locate(frame[y:b,x:r]))

    def test_scan_new_designs_without_input(self):
        def draw(left, fish, width, fill, ink):
            frame = np.full((285,1920,3),[135,158,174],np.uint8)
            frame[151:183,571:1349] = (85,78,75)
            frame[147:187,left:left+width] = fill
            frame[135:199,fish-4:fish+4] = ink
            return frame

        frames = [draw(720+i*3,860-i,180,(47,129,60),(215,80,24)) for i in range(15)]
        with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
              patch.object(desktop.HookMeter,'confirm',return_value=True),
              patch.object(desktop,'Capture') as capture,
              patch.object(desktop,'win32api') as api):
            meter_capture = MagicMock()
            bar_capture = MagicMock()
            hook_roi = desktop.HookMeter(1920,1017).roi
            capture.side_effect = lambda roi,hwnd: meter_capture if roi==hook_roi else bar_capture
            bar_capture.__enter__.return_value.grab.side_effect = frames
            api.GetAsyncKeyState.return_value = 0
            saved = desktop.run(1,Settings(),None,False,threading.Event(),lambda *_:None,scanning=True)
            api.mouse_event.assert_not_called()
            api.SetCursorPos.assert_not_called()
        self.assertEqual(saved['color'],[215,80,24])
        tracker = Tracker((1920,1017), scans=[saved])
        session = ScanSession()
        for _ in range(15):
            reading = tracker.locate(frames[0])
            self.assertIsNone(session.observe(tracker.scanner.signature,reading))
        # Same window, previously unseen colours, moving and expanding bar.
        tracker = Tracker((1920,1017), scans=[saved])
        for i in range(25):
            frame = draw(700+i*3,824-i,210+i*4,(103,29,187),(50,240,143))
            reading = tracker.locate(frame)
            self.assertAlmostEqual(reading.left,700+i*3,delta=3)
            self.assertAlmostEqual(reading.width,210+i*4,delta=4)
            self.assertAlmostEqual(reading.fish,824-i,delta=2)
        self.assertIsNone(tracker.locate(np.zeros_like(frame)))

    def test_fabulous_rod_boost_and_loss(self):
        frame = np.zeros((150,920,3),np.uint8)

        def draw(left,width,colour,offset=0):
            frame[:] = (92,84,80)
            frame[50+offset:90+offset,left:left+width] = colour
            frame[54+offset:86+offset,left+width-42:left+width-14] = (155,146,166)
            frame[38+offset:102+offset,456:464] = (209,193,232)
            frame[62+offset:74+offset,456:464] = (255,194,251)

        draw(330,232,(247,230,250))
        profile = profile_from_frame(frame,(70,50,850,90),(330,50,562,90),(453,36,467,104))
        tracker = Tracker((920,150),profile)
        x,y,r,b = tracker.roi
        for left,width,colour,offset in [(330,232,(247,230,250),22),
                                         (240,402,(245,167,217),0),
                                         (350,90,(247,230,250),0),
                                         (80,232,(54,53,92),0)]:
            draw(left,width,colour,offset)
            result = tracker.locate(frame[y:b,x:r])
            self.assertEqual((result.left+x,result.width,result.fish+x),(left,width,459.5))

    def test_crossing(self):
        frame = np.full((800,1280,3), 25, np.uint8)
        for color in [(242,242,242), (180,60,220), (35,230,160), (110,85,12)]:
            def draw(left, fish):
                frame[650:700] = 25
                frame[663:685,380:900] = (70,62,55)
                frame[660:688,left:left+150] = color
                frame[652:696,fish:fish+6] = (91,75,68)

            draw(500,555)
            profile = profile_from_frame(frame,(380,660,900,688),(500,660,650,688),(555,652,561,696))
            for p in ([profile,None] if max(color)>200 else [profile]):
                tracker = Tracker((1280,800),p)
                x,y,r,b = tracker.roi
                for step in range(0,360,4):
                    left, fish = 385+step, 880-step
                    draw(left,fish)
                    reading = tracker.locate(frame[y:b,x:r])
                    self.assertIsNotNone(reading)
                    self.assertAlmostEqual(reading.fish+x,fish+2.5,delta=1)
                    self.assertAlmostEqual(reading.center+x,left+75,delta=3)
                frame[:]=40
                self.assertIsNone(tracker.locate(frame[y:b,x:r]))

    def test_clicks_last_long_enough_for_the_game_to_see(self):
        cycle = Fishing(Settings(cast=False),0)
        states = []
        for i in range(300):
            # A resting bar with the fish on its center invites rapid tapping.
            reading = Reading(300,500,400+(i%2)*2-1,40,780,0)
            states.append(cycle.step(i/64,reading))
        changes = [i for i in range(1,300) if states[i]!=states[i-1]]
        self.assertGreater(len(changes),10)
        self.assertGreaterEqual(min(b-a for a,b in zip(changes[1:],changes[2:]))/64,.030)

    def test_missed_click_is_sent_again(self):
        """The game polls at 60 fps and loses the very first press."""
        for side in (1,-1):
            cycle = Fishing(Settings(cast=False),0)
            center,speed,game,sent,lost = 390.,0.,side<0,side<0,False
            for i in range(200):
                fish = 390+side*300
                down = cycle.step(i/64,Reading(round(center)-100,round(center)+100,fish,40,780,0))
                if down!=sent:
                    sent = down
                    if lost:
                        game = down
                    lost = True
                speed = (speed+(4500 if game else -4500)/64)*.97
                center += speed/64
                if not 100<=center<=680:
                    center,speed = min(680,max(100,center)),0
            self.assertLess(abs(center-fish),125,side)

    def test_swapped_controls_are_noticed(self):
        for can_invert in (True,False):
            cycle = Fishing(Settings(cast=False),0)
            cycle.controller.can_invert = can_invert
            center,speed,inside = 390.,0.,[]
            for i in range(64*8):
                fish = 390+170*math.sin(i/64*1.3)
                down = cycle.step(i/64,Reading(round(center)-90,round(center)+90,fish,40,780,0))
                swapped = i>64*3
                speed = (speed+(4500 if down!=swapped else -4500)/64)*.97
                center += speed/64
                if not 90<=center<=690:
                    center,speed = min(690,max(90,center)),0
                if i>64*5:
                    inside.append(abs(center-fish)<90)
            self.assertEqual(np.mean(inside)>.9,can_invert)

    def test_loss_recovery_and_recast(self):
        cycle = Fishing(Settings(),0)
        self.assertTrue(cycle.step(.5,None))
        self.assertFalse(cycle.step(1.2,None))
        right = Reading(10,60,70,30,400)
        self.assertFalse(cycle.step(2,right))
        self.assertTrue(cycle.step(2.02,right))
        self.assertFalse(cycle.step(2.05,None))
        self.assertTrue(cycle.step(2.12,right))
        self.assertFalse(cycle.step(3.1,None))
        self.assertFalse(cycle.step(4.5,None))
        self.assertTrue(cycle.step(5.4,None))
        self.assertEqual(cycle.reels,1)

    def test_recast_and_fresh_reel_while_notice_is_visible(self):
        cycle = Fishing(Settings(reset_ms=550,cast_ms=125),0)
        right = Reading(10,60,70,30,400)
        cycle.step(.05,right)
        self.assertTrue(cycle.step(.07,right))
        for t in (.1,.15,.64):
            self.assertFalse(cycle.step(t,right,caught=True))
            self.assertFalse(cycle.can_track)
            self.assertIsNone(cycle.last_seen)
        self.assertEqual(cycle.reels,1)
        self.assertTrue(cycle.step(.65,right,caught=True))
        self.assertEqual(cycle.mode,'Casting')
        self.assertTrue(cycle.step(.76,right,caught=True))
        self.assertFalse(cycle.step(.78,right,caught=True))
        self.assertEqual(cycle.mode,'Waiting')
        self.assertFalse(cycle.step(.9,right,caught=True))
        self.assertTrue(cycle.step(.92,right,caught=True))
        cycle.step(1,right,caught=False)
        self.assertTrue(cycle.step(1.1,right,caught=True))
        self.assertEqual(cycle.mode,'Reeling')
        cycle.step(1.2,right,caught=False)
        cycle.step(1.5,right,caught=False)
        self.assertFalse(cycle.step(2,right,caught=True))
        self.assertEqual(cycle.reels,2)

    def test_hidden_reel_waits_for_hotbar_return_before_recasting(self):
        cycle = Fishing(Settings(reset_ms=250),0)
        presence = ReelPresence()
        frame = np.zeros((80,600,3),np.uint8)
        reading = Reading(210,340,355,40,400,100,"Nates Blade")
        presence.saw_idle_slots = True
        for now in (.1,.13):
            cycle.step(now,reading)
            presence.observe(frame,reading,False)
        for now,meter in ((.4,True),(1.4,True),(2.8,False),(9.,False),(12.,False)):
            self.assertFalse(cycle.step(now,None,reel_present=presence.still_hooked(frame,meter,False)))
            self.assertEqual(cycle.mode,'Finding bar')
            self.assertEqual(cycle.reels,0)
        self.assertTrue(cycle.step(12.05,reading))
        self.assertEqual(cycle.mode,'Reeling')
        for now in (12.10,12.2,12.8):
            self.assertFalse(cycle.step(now,None,reel_present=presence.still_hooked(frame,False,True)))
            self.assertEqual(cycle.mode,'Finding bar')
        self.assertFalse(cycle.step(13.,None,reel_present=presence.still_hooked(frame,False,True)))
        self.assertEqual(cycle.mode,'Resetting')
        self.assertTrue(cycle.step(13.3,None))

    def test_hidden_reel_recasts_after_the_time_limit(self):
        cycle = Fishing(Settings(wait_s=5,reset_ms=250),0)
        reading = Reading(210,340,355,40,400,100)
        cycle.step(.1,reading)
        cycle.step(.13,reading)
        cycle.step(40,None,reel_present=None)
        self.assertEqual(cycle.mode,'Finding bar')
        cycle.step(41,None,reel_present=None)
        self.assertEqual(cycle.mode,'Resetting')

    def test_reel_edges_are_independent_of_the_moving_bar(self):
        rng = np.random.default_rng(10)
        frame = np.full((100,600,3),60,np.uint8)
        for x in (100,500):
            frame[29:51,x-11:x+11] = rng.integers(10,170,(22,22,1),dtype=np.uint8)
        presence = ReelPresence()
        presence.observe(frame,Reading(210,330,290,40,400,100,"Nates Blade"),True)
        frame[25:66,120:480] = 220
        self.assertTrue(presence.still_hooked(frame,False,True))
        self.assertEqual(presence.position,(40,100,400))
        self.assertFalse(presence.still_hooked(np.zeros_like(frame),False,True))

    def test_casts_when_lettering_resembles_the_progress_meter(self):
        import cv2 as cv
        from pathlib import Path
        scene = np.full((1017,1920,3),(150,175,205),np.uint8)
        scene[863:1017,430:1490] = cv.imread(str(Path(__file__).with_name('idle-hotbar.png')))
        meter = HookMeter(1920,1017)
        x,y,r,b = meter.roi
        self.assertTrue(meter.visible(scene[y:b,x:r]),'The picture no longer reproduces the mix-up.')
        def view(roi,_):
            left,top,right,bottom = roi
            capture = MagicMock(x=left,y=top)
            capture.__enter__.return_value = capture
            capture.grab.return_value = scene[top:bottom,left:right]
            return capture
        for auto_equip in (True,False):
            clock,states,stop = [0.],[],threading.Event()
            def advance(delay):
                clock[0] += max(.012,delay)
                if clock[0]>2:
                    stop.set()
            with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
                  patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
                  patch.object(desktop,'Capture',side_effect=view),
                  patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0]),
                  patch.object(stop,'wait',side_effect=advance)):
                track_button(api)
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
                desktop.run(99,Settings(cast_ms=125,auto_equip=auto_equip),None,False,stop,
                            lambda state,*_:states.append(state))
            self.assertIn('Casting',states)

    def test_false_meter_cannot_block_casting_forever(self):
        cycle = Fishing(Settings(),0)
        modes = set()
        for i in range(700):
            cycle.step(i/100,None,reel_present=True)
            modes.add(cycle.mode)
        self.assertIn('Casting',modes)

    def test_zero_delay_releases_before_recasting(self):
        cycle = Fishing(Settings(reset_ms=0),0)
        right = Reading(10,60,70,30,400)
        cycle.step(.05,right)
        self.assertTrue(cycle.step(.07,right))
        self.assertFalse(cycle.step(.1,None,caught=True))
        self.assertTrue(cycle.step(.12,None,caught=True))
        self.assertEqual(cycle.mode,'Casting')

    def test_catch_releases_mouse_then_recasts_and_tracks_next_fish(self):
        import cv2 as cv
        from pathlib import Path
        message = cv.imread(str(Path(__file__).with_name('catch-3.jpg')))
        scene = np.zeros((1017,1920,3),np.uint8)
        scene[570:952,480:1440] = message
        x,y,r,b = desktop.CatchNotice(1920,1017).roi
        guides, reports = [], []
        with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
              patch.object(desktop.HookMeter,'confirm',side_effect=lambda *_:clock[0]<.2 or clock[0]>=1.4),
              patch.object(desktop,'win32api') as api,
              patch.object(desktop,'gui') as gui,
              patch.object(desktop,'Capture') as capture,
              patch.object(desktop,'Tracker') as tracker):
            track_button(api)
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            first = Reading(10,60,70,30,400)
            second = Reading(200,260,180,30,400)
            blank = np.zeros_like(scene[y:b,x:r])
            clock = [0.]
            def grab():
                # Keep the original catch on screen through the entire next cast.
                return scene[y:b,x:r] if clock[0] >= .2 else blank
            def locate(_):
                if clock[0] < .2:
                    return first
                return second if clock[0] >= 1.4 else None
            tracker.return_value.locate.side_effect = locate
            tracker.return_value.blade = tracker.return_value.oppressor = tracker.return_value.migu = None
            capture.return_value.__enter__.return_value.grab.side_effect = grab
            stop = threading.Event()
            def report(*args):
                reports.append(args)
                if args[1] == second:
                    stop.set()
            def advance(delay):
                clock[0] += max(.01,delay)
                if clock[0] > 2:
                    stop.set()
            with (patch.object(desktop.time,'perf_counter',side_effect=lambda:clock[0]),
                  patch.object(stop,'wait',side_effect=advance)):
                desktop.run(99,Settings(cast_ms=125,reset_ms=550,shake=False),
                            None,False,stop,report,guide=guides.append)
            down,up = desktop.con.MOUSEEVENTF_LEFTDOWN,desktop.con.MOUSEEVENTF_LEFTUP
            self.assertEqual(clicks(api),[down,up,down,up])
            self.assertIsNone(guides[0])
            self.assertEqual(guides[-1][-1],second)
            self.assertTrue(any(g and g[-1] == first for g in guides))
            self.assertTrue(any(g is None for g in guides[2:-1]))
            states = [report[0] for report in reports]
            caught = states.index('Caught')
            self.assertLess(caught,states.index('Casting'))
            self.assertLess(states.index('Casting'),states.index('Waiting'))
            self.assertTrue(all(report[1] is None for report in reports[caught:-1]))
            self.assertEqual(reports[-1][:2],('Reeling',second))

    def test_focus_loss_releases_button_and_preview_sends_nothing(self):
        for preview in [False,True]:
            with (patch.object(desktop,'gui') as gui,
                  patch.object(desktop,'win32api') as api,
                  patch.object(desktop.CatchNotice,'visible',return_value=False),
                  patch.object(desktop.HookMeter,'confirm',return_value=True),
                  patch.object(desktop.Caption,'visible',return_value=False),
                  patch.object(desktop,'rod_equipped',return_value=None),
                  patch.object(desktop,'Capture'),
                  patch.object(desktop,'Tracker') as tracker):
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
                gui.IsIconic.side_effect = [False,False,False,True]
                gui.ClientToScreen.return_value = (0,0)
                gui.GetClientRect.return_value = (0,0,1280,720)
                track_button(api)
                tracker.return_value.locate.return_value = Reading(10,60,70,30,400)
                with self.assertRaises(InterruptedError):
                    desktop.run(99,Settings(),None,preview,threading.Event(),lambda *_:None)
                self.assertEqual(clicks(api), [] if preview else
                    [desktop.con.MOUSEEVENTF_LEFTDOWN, desktop.con.MOUSEEVENTF_LEFTUP])
                if preview:
                    api.SetCursorPos.assert_not_called()
                    api.mouse_event.assert_not_called()

    def test_the_catch_text_is_rarely_looked_for_while_nothing_can_be_caught(self):
        # It once cost a third as much as the search for SHAKE.
        for known,shown,least,most in ((True,False,9,14),(True,True,22,34),(False,False,22,34)):
            stop,now,looks = threading.Event(),0.,[]
            def visible(notice, image):
                notice.known = 1. if known else None
                looks.append(now)
                return shown
            def advance(delay):
                nonlocal now
                now += max(.01,delay)
                if now>3:
                    stop.set()
            with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
                  patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
                  patch.object(desktop,'Capture'), patch.object(desktop,'Tracker') as tracker,
                  patch.object(desktop.CatchNotice,'visible',visible),
                  patch.object(desktop.HookMeter,'confirm',return_value=False),
                  patch.object(desktop.ReelCue,'confirm',return_value=False),
                  patch.object(desktop,'rod_equipped',return_value=None),
                  patch.object(desktop.Caption,'visible',return_value=True),
                  patch.object(desktop.time,'perf_counter',side_effect=lambda:now),
                  patch.object(stop,'wait',side_effect=advance)):
                gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
                api.GetAsyncKeyState.return_value = 0
                tracker.return_value.locate.return_value = None
                desktop.run(99,Settings(cast=False,shake=False,auto_equip=False),None,False,stop,lambda *_:None)
            self.assertTrue(least<=len(looks)<=most,(known,shown,len(looks)))

    def test_the_minigames_tab_has_every_switch(self):
        defaults = Settings()
        switches = {key for key,*_ in fisch.MINIGAMES}
        self.assertEqual(switches,{'soul_judgement','parry','falling_notes','dodge','counterattack','lullaby'})
        self.assertTrue(all(getattr(defaults,key) is True for key in switches))
        self.assertEqual({key:name for key,(name,*_) in fisch.PRESS_LATER.items()},
                         dict(soul_judgement='soul_ms',parry='parry_ms',counterattack='counter_ms',lullaby='lullaby_ms'))
        self.assertTrue(all(getattr(defaults,name)==0 for name,*_ in fisch.PRESS_LATER.values()))

    def test_each_minigame_has_its_own_switch(self):
        parts = dict(soul_judgement='SoulJudgement',parry='Parry',falling_notes='NoteWatch')
        for off in (None,*parts):
            stop,seen = threading.Event(),[]
            def report(*_):
                seen.append(1)
                if len(seen)>6:
                    stop.set()
            settings = Settings(cast=False,shake=False,auto_equip=False,**({off:False} if off else {}))
            with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
                  patch.object(desktop,'win32api') as api, patch.object(desktop,'gui') as gui,
                  patch.object(desktop,'Capture') as capture,
                  patch.object(desktop.CatchNotice,'visible',return_value=False),
                  patch.object(desktop.Caption,'visible',return_value=False),
                  patch.object(desktop.HookMeter,'visible',return_value=True),
                  patch.object(desktop,'rod_equipped',return_value=None),
                  patch.object(desktop,'SoulJudgement') as knife, patch.object(desktop,'Parry') as parry,
                  patch.object(desktop.NoteWatch,'see') as notes, patch.object(desktop,'Tracker') as tracker):
                api.GetAsyncKeyState.return_value = 0
                api.GetCursorPos.return_value = (0,0)
                gui.WindowFromPoint.return_value = 99
                capture.return_value.__enter__.return_value.grab.return_value = np.zeros((300,1920,3),np.uint8)
                tracker.return_value.blade = tracker.return_value.oppressor = tracker.return_value.migu = None
                tracker.return_value.locate.return_value = Reading(800,1000,900.,150,780,570,"Pinion's Aria")
                with suppress(InterruptedError):
                    desktop.run(99,settings,None,False,stop,report)
            used = dict(soul_judgement=knife.called,parry=parry.called,falling_notes=notes.called)
            self.assertEqual(used,{name:name!=off for name in parts},off)

    def test_the_same_picture_is_not_read_twice(self):
        with np.load(footage()) as data:
            frame = np.zeros((285,1920,3),np.uint8)
            frame[:,540:1380] = picture(data['d0'])
        tracker = Tracker((1920,1017),{'automatic':{}})
        for _ in range(70):
            reading = tracker.locate(frame.copy())
        with patch.object(tracker,'read',side_effect=AssertionError):
            self.assertEqual(tracker.locate(frame.copy()),reading)
        other = frame.copy()
        other[100,900] += 60
        with patch.object(tracker,'read',return_value=None) as read:
            self.assertIsNone(tracker.locate(other))
        read.assert_called_once()

    def test_hold_resumes_after_the_player_clicks(self):
        down,up = desktop.con.MOUSEEVENTF_LEFTDOWN,desktop.con.MOUSEEVENTF_LEFTUP
        with patch.object(desktop,'gui') as gui, patch.object(desktop,'win32api') as api:
            gui.GetForegroundWindow.return_value = gui.WindowFromPoint.return_value = 99
            track_button(api)
            mouse = desktop.Mouse(99,threading.Event())
            mouse.set(True)
            mouse.set(True)
            # A physical click ends with the button up, cancelling our hold.
            api.GetAsyncKeyState.side_effect = lambda _:0
            mouse.set(True)
            track_button(api)
            mouse.set(True)
            mouse.set(False)
            mouse.set(False)
            self.assertEqual(clicks(api),[down,down,up])

    def test_bar_search_starts_only_after_progress_meter(self):
        stop = threading.Event()
        hooks = desktop.HookMeter(1920,1017)
        x,y,r,b = hooks.roi
        clear = np.full((b-y,r-x,3),125,np.uint8)
        meter = clear.copy()
        cx = meter.shape[1]//2
        meter[55:69,cx-210:cx+210] = 35
        meter[58:66,cx-210:cx+210] = 8
        meter[59:65,cx-210:cx-168] = (44,120,73)
        self.assertFalse(hooks.visible(clear))
        self.assertTrue(hooks.visible(meter))

        frames = iter((clear,clear,meter,clear,meter,meter))
        with (patch.object(desktop,'geometry',return_value=(0,0,1920,1017)),
              patch.object(desktop,'win32api') as api,
              patch.object(desktop,'Capture') as capture,
              patch.object(desktop.CatchNotice,'visible',return_value=False),
              # Its picture would have the wrong size here.
              patch.object(desktop.Caption,'visible',return_value=False),
              patch.object(desktop,'Tracker') as tracker):
            api.GetAsyncKeyState.return_value = 0
            api.GetCursorPos.return_value = (0,0)
            reading = Reading(100,200,190,35,400)
            n = 0
            def grab():
                nonlocal n
                n += 1
                return next(frames)
            def locate(_):
                self.assertEqual(n,6)
                if tracker.return_value.locate.call_count==3:
                    stop.set()
                return reading
            tracker.return_value.locate.side_effect = locate
            meter_capture = MagicMock()
            frame_capture = MagicMock()
            frame_capture.__enter__.return_value.grab.return_value = np.zeros((285,1920,3),np.uint8)
            capture.side_effect = lambda roi,hwnd: meter_capture if roi==hooks.roi else frame_capture
            meter_capture.__enter__.return_value.grab.side_effect = grab
            desktop.run(99,Settings(cast=False,shake=False),None,True,stop,lambda *_:None)
            self.assertEqual(tracker.return_value.locate.call_count,3)

    def test_game_is_photographed_from_the_screen_when_its_window_is_blank(self):
        scene = np.random.default_rng(1).integers(0,255,(54,96,3),np.uint8)
        blank = np.full_like(scene,253)
        self.addCleanup(setattr,desktop.Capture,'from_screen',False)
        with (patch.object(desktop,'geometry',return_value=(5,7,96,54)),
              patch.object(desktop.Capture,'__enter__',lambda self:self),
              patch.object(desktop.Capture,'__exit__',lambda *_:None)):
            for window,screen,expected in ((scene,scene,False),(blank,scene,True),
                                           (scene[::-1],scene,True),(scene,blank,False)):
                with patch.object(desktop.Capture,'grab',lambda self:screen if self.game else window):
                    desktop.choose_view(99)
                    self.assertIs(desktop.Capture.from_screen,expected)
            with patch.object(desktop.Capture,'grab',lambda _:blank),self.assertRaises(ValueError):
                desktop.choose_view(99)
            # An old picture can look much like the live one.
            live = [scene//12+100,scene//12+101]
            with patch.object(desktop.Capture,'grab',
                              lambda self:live.pop() if self.game else scene//12+100):
                desktop.choose_view(99)
            self.assertTrue(desktop.Capture.from_screen)

    def test_one_fast_screen_picture_serves_every_region(self):
        import duplicate
        scene = np.random.default_rng(2).integers(0,255,(60,80,4),np.uint8)
        view = MagicMock(left=100,top=0,size=(60,80),image=scene,fresh=99.)
        slow = MagicMock(spec=duplicate.Slow,left=100,top=0,size=(60,80),image=scene)
        clock = [10.]
        with (patch.object(duplicate,'Duplicate',return_value=view) as opened,
              patch.object(duplicate.Slow,'__new__',return_value=slow),
              patch.object(duplicate.win32api,'MonitorFromPoint',return_value=7),
              patch.object(duplicate.time,'monotonic',side_effect=lambda:clock[0])):
            screen = duplicate.Screen()
            screen.enter()
            np.testing.assert_array_equal(screen.grab(110,20,(30,10)),scene[20:30,10:40])
            screen.grab(100,0,(80,60))
            opened.assert_called_once_with(7)
            self.assertIsNone(screen.grab(170,20,(30,10)),'partly on another monitor')
            # Lost to a change of screen mode: BitBlt fills in, then it is opened again.
            view.refresh.side_effect = OSError
            self.assertIsNone(screen.grab(110,20,(30,10)))
            self.assertIsNotNone(screen.grab(110,20,(30,10)))
            self.assertIs(screen.view,slow)
            view.refresh.side_effect = None
            clock[0] += 2
            self.assertIsNotNone(screen.grab(110,20,(30,10)))
            self.assertIs(screen.view,view)
            self.assertEqual(opened.call_count,2)
            screen.leave()
            self.assertIsNone(screen.view)
            self.assertEqual(view.close.call_count,2)

    def test_a_slow_screen_is_photographed_once_a_look(self):
        """Each picture can take 25 ms on a laptop, and one look reads four regions."""
        import duplicate
        slow = MagicMock(spec=duplicate.Slow,left=0,top=0,size=(60,80),image=np.zeros((60,80,4),np.uint8))
        clock = [10.]
        with (patch.object(duplicate,'Duplicate',side_effect=OSError('refused')) as tried,
              patch.object(duplicate.Slow,'__new__',return_value=slow),
              patch.object(duplicate.win32api,'MonitorFromPoint',return_value=7),
              patch.object(duplicate.time,'monotonic',side_effect=lambda:clock[0])):
            screen = duplicate.Screen()
            screen.enter()
            for _ in range(400):
                screen.look()
                for y in (0,20,40,50):
                    self.assertIsNotNone(screen.grab(0,y,(80,10)))
                clock[0] += .05
            self.assertLessEqual(slow.refresh.call_count,400)
            self.assertLessEqual(tried.call_count,4,'each failed try can cost half a second')
            self.assertEqual(screen.trouble,'refused')
            screen.leave()

    def test_late_clicks_of_a_slow_laptop_are_learned(self):
        course = lambda now: .5+.25*math.sin(1.1*now)
        def play(late, brake=100):
            c,center,speed,held,sent = Controller(brake),.5,0.,False,[]
            past = []
            for i in range(240*12):
                now = i/240
                while sent and sent[0][0]<=now:
                    held = sent.pop(0)[1]
                speed += (1.5 if held else -1.5)/240
                center += speed/240
                if not .1<=center<=.9:
                    center,speed = min(.9,max(.1,center)),-.35*speed
                past.append((center,course(now)))
                if i%11==0:
                    place,fish = past[max(0,i-7)]
                    down = c.step(Reading(round(570+780*(place-.1)),round(570+780*(place+.1)),570+780*fish,
                                          167,780,570),now)
                    sent.append((now+.025+late,down))
            return c.late,c.lead
        self.assertLessEqual(play(0)[0],.03)
        self.assertGreaterEqual(play(.1)[0],.06)
        for late in (.03,.1):
            leads = [play(late,brake)[1] for brake in (0,100,190,350)]
            self.assertLess(max(leads)-min(leads),.045,'Brake lead has no say in single clicks')
        cycle = Fishing(Settings(),0)
        cycle.controller.late = .09
        cycle.last_seen = 1.
        cycle.end_reel(2.)
        self.assertEqual(cycle.controller.late,.09,'known for the next reel')

    def test_windows_11_pictures_that_stand_still_or_change_colour_are_dropped(self):
        import duplicate
        old = np.full((64,80,4),60,np.uint8)
        moved = old.copy()
        moved[20:40] = 200
        for name,now_shown,fresh,used in (('still scene',old,10.,'fast'),('stopped',moved,10.,'slow'),
                                          ('other colours',old+40,99.,'slow')):
            with self.subTest(name):
                view = MagicMock(left=0,top=0,size=(64,80),image=old,fresh=fresh)
                slow = MagicMock(spec=duplicate.Slow,left=0,top=0,size=(64,80),image=now_shown)
                slow.image = old if name=='stopped' else now_shown
                clock = [10.]
                with (patch.object(duplicate,'Duplicate',return_value=view),
                      patch.object(duplicate.Slow,'__new__',return_value=slow),
                      patch.object(duplicate.win32api,'MonitorFromPoint',return_value=7),
                      patch.object(duplicate.time,'monotonic',side_effect=lambda:clock[0])):
                    screen = duplicate.Screen()
                    screen.enter()
                    for _ in range(6):
                        screen.grab(0,0,(80,64))
                        slow.image = now_shown
                        clock[0] += .3
                    self.assertIs(screen.view,view if used=='fast' else slow)
                    screen.leave()

    def test_a_window_that_goes_dark_while_fishing_is_seen_on_the_screen(self):
        self.addCleanup(setattr,desktop.Capture,'from_screen',False)
        rng,watch = np.random.default_rng(3),desktop.ViewWatch()
        full = MagicMock()
        def switch(_):
            desktop.Capture.from_screen = True
        with patch.object(desktop,'choose_view',side_effect=switch) as choose:
            for i in range(10):
                full.grab.return_value = rng.integers(0,255,(108,192,3),np.uint8)
                watch.check(i*.5,99,full)
            choose.assert_not_called()
            watch.check(5.,99,full)
            choose.assert_called_once_with(99)
        with (patch.object(desktop.Bitmap,'__enter__'),patch.object(desktop.Bitmap,'__exit__'),
              patch.object(desktop,'gui') as gui,patch.object(desktop,'fast_screen') as screen):
            gui.ClientToScreen.return_value = 5,6
            screen.grab.side_effect = lambda x,y,size,copy:copy(np.zeros((10,20,4),np.uint8))
            desktop.Capture.from_screen = False
            capture = desktop.Capture((5,6,25,16),99)
            self.assertEqual(capture.game,0)
            desktop.Capture.from_screen = True
            self.assertEqual(capture.grab().shape,(10,20,3))
            screen.enter.assert_called_once_with()

    def test_windows_lets_us_refuse_power_saving(self):
        code = ('import ctypes,desktop; desktop.full_speed(); k=ctypes.windll.kernel32; '
                's=(ctypes.c_ulong*3)(1,1,0); p=ctypes.c_void_p(-1); '
                'print(k.SetProcessInformation(p,4,s,12),k.GetPriorityClass(p))')
        done = subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,
                              cwd=SRC)
        self.assertEqual(done.stdout.split(),['1',str(0x8000)],done.stderr)

    def test_steering_keeps_up_on_a_slow_laptop(self):
        """Nine looks a second, each click sent when its picture is long out of date."""
        c,center,speed,held = Controller(100),.5,0.,False
        past,clicks,offsets,due,following = [],[],[],None,0.
        for i in range(240*20):
            now = i/240
            if clicks and clicks[0][0]<=now:
                held = clicks.pop(0)[1]
            speed += (1.5 if held else -1.5)/240
            center += speed/240
            if not .10<=center<=.90:
                center,speed = min(.90,max(.10,center)),-.35*speed
            past.append((center,self.wander(now)))
            if due is None and now>=following:
                place,fish = past[max(0,len(past)-8)]
                due = now+.09,now,Reading(round(570+780*(place-.10)),round(570+780*(place+.10)),570+780*fish,
                                         167,780,570)
                following = now+.11
            if due and now>=due[0]:
                clicks.append((now+.03,c.step(due[2],now,seen=due[1])))
                due = None
            if now>1.5:
                offsets.append(abs(self.wander(now)-center))
        self.assertGreater(np.mean(np.array(offsets)<=.10),.9)

    def test_windows_accepts_our_display_scale_setting(self):
        # Without it, positions are wrong when a laptop and its second screen differ in scale.
        code = ('import ctypes,desktop; desktop.dpi_aware(); aware=ctypes.c_int(); '
                'ctypes.windll.shcore.GetProcessDpiAwareness(None,ctypes.byref(aware)); print(aware.value)')
        done = subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,
                              cwd=SRC)
        self.assertEqual(done.stdout.strip(),'2',done.stderr)

    def test_hotkeys_from_the_settings_file(self):
        f8,f4 = fisch.keys.VK_F8,fisch.keys.VK_F4
        nothing = dict(start=f8,preview=None,scan=None,arrows=None,appraise=f4)
        self.assertEqual(fisch.read_hotkeys(None),nothing,'only Start and Appraising have a key at first')
        self.assertEqual(fisch.read_hotkeys(dict(start=None,preview=ord('P'))),
                         dict(start=None,preview=ord('P'),scan=None,arrows=None,appraise=f4))
        # The same key twice, a reserved one and nonsense.
        self.assertEqual(fisch.read_hotkeys(dict(start=65,preview=65,scan='x',arrows=fisch.keys.VK_F10)),
                         dict(start=65,preview=None,scan=None,arrows=None,appraise=f4))
        self.assertEqual([fisch.key_name(k) for k in (f8,None,fisch.keys.VK_LEFT,fisch.keys.VK_NUMPAD4)],
                         ['F8','None','Left','Num 4'])

    def test_appraising_gets_its_new_key_once(self):
        # Before 1.0.16 it had none, and the settings file says so for everyone.
        f4 = fisch.keys.VK_F4
        def key(seen,**saved):
            return fisch.read_hotkeys(dict(saved),seen)['appraise']
        for seen in (None,'1.0.13','1.0.15'):
            self.assertEqual(key(seen,appraise=None),f4)
        self.assertIsNone(key('1.0.16',appraise=None),'removed by the player')
        self.assertEqual(key('1.0.15',appraise=ord('K')),ord('K'))
        self.assertIsNone(key('1.0.15',start=f4,appraise=None),'the player uses F4 for something else')

    def key_app(self,**hotkeys):
        app = fisch.App.__new__(fisch.App)
        for name in ('root','status','overlay','start_button','view_button','scan_button','appraise_button',
                     'arrows_box','report_button','picker','key_help','odds','tabs'):
            setattr(app,name,Mock())
        app.key_buttons,app.hotkeys = {},fisch.read_hotkeys(hotkeys)
        app.worker = app.armed = app.binding = None
        return app

    def test_the_stop_button_names_the_appraising_key(self):
        for hotkeys,stop in (({},'Stop    F4'),(dict(appraise=ord('K')),'Stop    K'),(dict(appraise=None),'Stop    F10')):
            app = self.key_app(**hotkeys)
            app.armed = 1.
            app.show_hotkeys()
            self.assertEqual(app.appraise_button.config.call_args.kwargs['text'],stop)
            app.armed = None
            app.show_hotkeys()
            self.assertTrue(app.appraise_button.config.call_args.kwargs['text'].startswith('Start appraising'))

    def test_closing_a_window_with_alt_f4_does_not_start_appraising(self):
        for alt in (True,False):
            app = self.key_app()
            app.root.grab_current.return_value = None
            app.previous_keys,app.next_shield,app.toggle = set(),float('inf'),Mock(side_effect=StopIteration)
            down = {fisch.keys.VK_F4}|({fisch.keys.VK_MENU} if alt else set())
            with (patch.object(fisch.win32api,'GetAsyncKeyState',side_effect=lambda k:0x8000 if k in down else 0),
                  patch.object(desktop,'game_window',return_value=1)):
                try:
                    app.update()
                except (StopIteration,AttributeError):
                    pass   # The rest of the window is not there.
            self.assertEqual(app.toggle.call_count,0 if alt else 1)

    def test_window_reopens_where_it_was_left(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(fisch,'PLACE',Path(folder)/'new'/'window.json'):
            root = MagicMock()
            root.winfo_reqwidth.return_value = 550
            def reopen(monitors):
                root.geometry.reset_mock()
                def monitor(point, flags):
                    return any(a<=point[0]<c and b<=point[1]<d for a,b,c,d in monitors) or None
                with patch.object(fisch.win32api,'MonitorFromPoint',side_effect=monitor):
                    fisch.restore_place(root)
                return [call.args[0] for call in root.geometry.call_args_list]
            one,two,left = (0,0,1920,1080),(1920,0,3840,1080),(-1920,0,0,1080)
            self.assertEqual(reopen([one]),[],'nothing saved yet')
            root.state.return_value = 'normal'
            root.winfo_x.return_value,root.winfo_y.return_value = 2300,140
            fisch.remember_place(root)
            self.assertEqual(reopen([one,two]),['+2300+140'])
            self.assertEqual(reopen([one]),[],'the second monitor is gone')
            # Closing it minimized keeps the last real place.
            root.state.return_value = 'iconic'
            root.winfo_x.return_value = -32000
            fisch.remember_place(root)
            self.assertEqual(reopen([one,two]),['+2300+140'])
            root.state.return_value = 'normal'
            root.winfo_x.return_value = -1500
            fisch.remember_place(root)
            self.assertEqual(reopen([one,left]),['+-1500+140'])
            fisch.PLACE.write_text('broken')
            self.assertEqual(reopen([one]),[])

    def test_a_covered_picture_is_not_drawn(self):
        canvas = Mock()
        canvas.winfo_rootx.return_value = canvas.winfo_rooty.return_value = 100
        canvas.winfo_width.return_value,canvas.winfo_height.return_value,canvas.winfo_id.return_value = 400,100,7
        for shows,seen in ((lambda x:False,False),(lambda x:True,True),(lambda x:x>450,True)):
            with patch.object(fisch.gui,'WindowFromPoint',side_effect=lambda p:7 if shows(p[0]) else 8):
                self.assertEqual(fisch.App.in_sight(canvas),seen)

    def test_a_slow_pc_starts_at_the_first_sighting(self):
        for eager,looks in ((False,2),(True,1)):
            meter = HookMeter(1920,1080)
            with patch.object(meter,'visible',return_value=True):
                self.assertEqual([meter.confirm(None,eager) for _ in range(2)].index(True)+1,looks)
            cue = ReelCue(1920,1080)
            left,top,right,bottom = cue.roi
            frame = np.zeros((bottom-top,right-left,3),np.uint8)
            with patch.object(cue,'matches_art',return_value=True):
                self.assertEqual([cue.confirm(frame,eager) for _ in range(2)].index(True)+1,looks)

    def test_problem_report_holds_pictures_and_states(self):
        scene = np.random.default_rng(1).integers(0,255,(54,96,3),np.uint8)
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(problem,'app_folder',return_value=Path(folder)),
              patch.object(problem,'facts',return_value={'version':'x'}),
              patch.object(desktop,'geometry',return_value=(5,7,96,54)),
              patch.object(desktop.Capture,'__enter__',lambda self:self),
              patch.object(desktop.Capture,'__exit__',lambda *_:None),
              patch.object(desktop.Capture,'grab',lambda _:scene)):
            recorder = problem.Recorder(99,threading.Event())
            recorder.note('Reeling',Reading(1,9,5.,3,20.),None,60,0,False)
            recorder.save('Roblox looks blank.')
            with ZipFile(Path(folder)/'kana report.zip') as report:
                names = report.namelist()
                states = json.loads(report.read('states.json'))
        self.assertEqual({name.split('-')[-1] for name in names if name.endswith('.jpg')},
                         {'screen.jpg','window.jpg'})
        self.assertIn('facts.json',names)
        self.assertEqual(states['end'],'Roblox looks blank.')
        self.assertEqual(states['states'][0][1],'Reeling')

    def test_a_failed_appraisal_keeps_what_was_seen_and_read(self):
        scene = np.random.default_rng(1).integers(0,255,(54,96,3),np.uint8)
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(problem,'app_folder',return_value=Path(folder)),
              patch.object(problem,'facts',side_effect=RuntimeError('gone'))):
            path = problem.save_appraisal(99,[(1.5,scene),(2.5,scene)],[(2.4,'read',[0,0,9,9],['Mullet'])],{'method':'x'},'Stopped to be safe')
            with ZipFile(path) as report:
                names,states = report.namelist(),json.loads(report.read('states.json'))
        self.assertEqual([name for name in names if name.endswith('.jpg')],['000-001.5-look.jpg','001-002.5-look.jpg'])
        self.assertEqual((states['end'],states['method'],states['log'][0][3]),('Stopped to be safe','x',['Mullet']))

    def test_report_is_sent_and_shrinks_to_fit(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(problem,'LIMIT',9000):
            path = Path(folder)/'kana report.zip'
            with ZipFile(path,'w') as report:
                report.writestr('facts.json','{}')
                for number in range(16):
                    report.writestr(f'{number:03d}-00.5-screen.jpg',np.random.default_rng(number).bytes(1000))
            full = path.read_bytes()
            sent = []
            def opened(request,timeout):
                sent.append(request)
                return io.BytesIO(b'{"id":"1"}')
            with patch.object(problem,'urlopen',opened), patch.object(problem,'WEBHOOK','https://example.com/kana'):
                problem.send(path,'late "click" @everyone\nmia')
            self.assertEqual(path.read_bytes(),full)
        kind = sent[0].get_header('Content-type')
        parts = email.message_from_bytes(b'Content-Type: '+kind.encode()+b'\r\n\r\n'+sent[0].data).get_payload()
        message = json.loads(parts[0].get_payload())
        self.assertIn('late "click" @everyone\nmia',message['content'])
        self.assertEqual(message['allowed_mentions'],{'parse':[]})
        packed = parts[1].get_payload(decode=True)
        self.assertLess(len(packed),9000)
        with ZipFile(io.BytesIO(packed)) as report:
            self.assertIsNone(report.testzip())
            self.assertIn('facts.json',report.namelist())
            self.assertEqual(len(report.namelist()),7)

    def test_every_code_file_credits_kana(self):
        for path in (*SRC.glob('*.py'),*Path(__file__).parent.glob('*.py'),SRC/'KanaUpdate.cs',SRC.parent/'Start Fisch.cmd'):
            if path.name=='report_link.py':
                continue   # Never published.
            code = path.read_text(encoding='utf-8')
            self.assertIn('made by kana (daunt404)','\n'.join(code.split('\n')[:2]),path.name)
            self.assertNotRegex(code,r'api/webhooks/\d',path.name)

    def test_without_the_private_link_a_report_stays_on_the_pc(self):
        app = Mock()
        with patch.object(fisch,'WEBHOOK',None), patch.object(fisch,'SendReport') as ask:
            fisch.App.send_report(app,Path('kana report.zip'))
        ask.assert_not_called()
        self.assertIn('kana report.zip',app.status.config.call_args.kwargs['text'])

    def test_changes_since_the_last_version_are_shown(self):
        self.assertIn(updater.VERSION,changes.CHANGES,'Describe this version in changes.py.')
        with patch.dict(changes.CHANGES,{'1.0.10':('c',),'1.0.9':('b',),'1.0.2':('a',)},clear=True):
            self.assertEqual(changes.since('1.0.2'),[('1.0.10',('c',)),('1.0.9',('b',))])
            self.assertEqual(changes.since('1.0.10'),[])
            self.assertEqual(len(changes.since(None)),3)

    def test_update_check_at_the_start_stays_out_of_the_way(self):
        app = fisch.App.__new__(fisch.App)
        app.root,app.status,app.update_button,app.update = Mock(),Mock(),Mock(),Mock()
        app.root.grab_current.return_value = None
        app.update_messages = deque()
        app.worker = app.armed = app.found = None
        app.updating = app.closed = app.appraising = False
        feed = Mock()
        with (patch.object(fisch,'UpdateFeed',return_value=feed), patch.object(fisch.sys,'frozen',True,create=True),
              patch.object(Path,'read_text',return_value='https://x'), patch.object(fisch,'messagebox') as box,
              patch.object(fisch.threading,'Thread',lambda target,daemon:Mock(start=target))):
            box.askyesno.return_value = False
            feed.check.side_effect = OSError('no internet')
            app.check_updates(True)
            feed.check.side_effect = None
            feed.check.return_value = '1.0.0',[]
            app.check_updates(True)
            self.assertFalse(app.update_messages or box.mock_calls or app.status.mock_calls or app.updating)
            feed.check.return_value = '9.0.0',[Mock(size=1)]
            app.check_updates(True)
            app.root.tk.call.return_value = '.'
            app.worker = Mock()
            app.poll()
            app.worker,app.root.tk.call.return_value = None,''
            app.poll()
            box.askyesno.assert_not_called()   # While fishing or behind another window.
            app.root.tk.call.return_value = '.'
            app.poll()
            app.poll()
            box.askyesno.assert_called_once()
            self.assertFalse(app.updating)

    def test_only_what_the_player_made_can_be_removed(self):
        app = fisch.App.__new__(fisch.App)
        app.root,app.picker,app.profile,app.save,app.refresh_profiles = Mock(),Mock(),Mock(),Mock(),Mock()
        app.profile.get.return_value = 'mine'
        app.worker = app.armed = None
        app.profiles = {'mine':{},'other':{}}
        rod = fisch.PREFIX+'Remembrance'
        app.scans = [{'y':1},{'y':2,'rod':'Remembrance'}]
        self.assertEqual(app.own_scans(fisch.PREFIX+'Oppressor'),[])
        with patch.object(fisch,'messagebox') as box:
            box.askyesno.return_value = False
            app.selected = lambda:'mine'
            app.remove_selected()
            self.assertIn('mine',app.profiles)
            box.askyesno.return_value = True
            app.remove_selected()
            self.assertEqual(list(app.profiles),['other'])
            app.profile.set.assert_called_once_with(fisch.AUTO)
            app.selected = lambda:rod
            app.remove_selected()
            self.assertEqual((app.scans,list(app.profiles)),([{'y':1}],['other']))
            app.selected = lambda:fisch.AUTO
            app.remove_selected()
            self.assertEqual(app.scans,[])

    def test_report_leaves_only_when_the_player_agrees(self):
        app = fisch.App.__new__(fisch.App)
        app.root,app.status,app.notify = Mock(),Mock(),Mock()
        app.update_messages = deque()
        path = Path('kana report.zip')
        with (patch.object(fisch,'WEBHOOK','https://example.com/kana'), patch.object(fisch,'SendReport') as ask,
              patch.object(fisch,'send') as send,
              patch.object(fisch.threading,'Thread',lambda target,daemon:Mock(start=target)),
              patch.object(fisch.os,'startfile') as folder):
            ask.return_value.note = None
            app.send_report(path)
            send.assert_not_called()
            ask.return_value.note = ''
            app.send_report(path)
            send.assert_called_once_with(path,'')
            app.update_result(*app.update_messages.popleft())
            folder.assert_not_called()
            send.side_effect = OSError('no internet')
            app.send_report(path)
            app.update_result(*app.update_messages.popleft())
            folder.assert_called_once_with(path.parent)

    def test_hook_cues_for_meters_without_outlines(self):
        meter = HookMeter(1920,1017)
        image = np.full((110,520,3),130,np.uint8)
        image[53:60,50:470] = 38
        self.assertFalse(meter.visible(image))
        image[53:60,50:118] = (90,190,200)
        self.assertTrue(meter.visible(image))

        cue = ReelCue(1920,1017)
        def reel(fish):
            frame = np.full((285,1920,3),135,np.uint8)
            frame[151:183,570:1350] = (85,78,75)
            frame[147:187,730:1015] = 241
            frame[135:199,fish-4:fish+4] = (91,75,67)
            return frame
        for _ in range(5):
            self.assertFalse(cue.confirm(reel(1050)))
        self.assertFalse(cue.confirm(reel(1054)))
        self.assertTrue(cue.confirm(reel(1058)))
        cue.reset()
        self.assertFalse(cue.confirm(reel(1058)))

if __name__ == '__main__':
    unittest.main()
