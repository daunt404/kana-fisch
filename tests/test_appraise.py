# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Appraising, played against a small stand-in for the game. Nothing here touches the screen or the mouse."""
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

import paths
import appraise as A
import words

WIDTH,HEIGHT = 1000,800
# Each pixel tells where it is, so that the reader knows which part it gets.
PLACES = np.uint8(np.dstack([*np.mgrid[:HEIGHT,:WIDTH][::-1]//8,np.zeros((HEIGHT,WIDTH))]))


def line(text, x, y):
    """A line as the text reader gives it, ten pixels a letter."""
    found = []
    for word in text.split():
        found.append(words.Word(word,(x,y,x+10*len(word),y+20)))
        x += 10*(len(word)+1)
    return words.Line(text,A.around([w.box for w in found]),found)


class Game:
    """Shows menus, takes clicks and gives the fish the next name with each payment, `late` seconds after it."""
    # The Appraiser's words, where his rows start and how far they are apart.
    talk = ('Can you appraise this fish?','Can you appraise it again? [149 C$]',"How does 'appraising' work?",'Nevermind.',
            "Sure! That'll cost 149 C$. Ready?",'Yes!','No')
    left,first,gap = 500,386,30
    enter = None   # What Enter does while the inventory asks: None nothing, else the name of the button.
    side = 0   # How much further right the inventory's buttons are.

    def __init__(self, method, names, late=.8):
        self.method,self.names,self.late = method,list(names),late
        self.label = self.before = self.names.pop(0)
        self.screen = 'closed'
        self.now = self.paid = 0
        self.due = self.back = -9
        self.keys = []
        self.gained = ''

    def shown(self):
        return self.label if self.now>=self.due else self.before

    def rows(self):
        found = []
        if self.method==A.NPC:
            name,weight = self.shown().rsplit(' ',1)
            found += [(text,460-5*len(text),y) for text,y in (('kana (@daunt404)',440),(name,470),(weight,500))]
        if self.paid:
            if self.now>=self.due:
                found += [('Appraised '+self.before,710,600),('Weight Appraised 0.1kg',760,630)]
                if self.gained:
                    found.append((self.gained,760,660))
        if self.now<self.back or self.screen=='closed':
            return found
        if self.method==A.INVENTORY:
            return found+{'menu':[('Appraise Fish Enchant Rod Sell All X',300+self.side,400)],
                          'ask':[('Appraise for 1,058C$',400,540),('Cancel Confirm',400,590)]}[self.screen]
        ask,again,how,bye,cost,yes,no = self.talk
        said,rows = {'menu':('Is there anything else I can help you with?',[again if self.paid else ask,how,bye]),
                     'ask':(cost,[yes,no])}[self.screen]
        top = self.first+(3-len(rows))*self.gap//2
        return found+[(said,300,200)]+[(f'{k+1}. ["{row}"]',self.left,top+k*self.gap) for k,row in enumerate(rows)]

    def look(self):
        image = PLACES.copy()
        if self.method==A.INVENTORY and self.screen=='menu':
            cv.rectangle(image,(400,680),(470,750),(255,255,255),1)
            # Another name looks different.
            cv.putText(image,self.shown(),(405,700),cv.FONT_HERSHEY_PLAIN,.6,(200,200,200))
            cv.putText(image,self.shown().split()[-1],(430,744),cv.FONT_HERSHEY_PLAIN,1,(200,200,200))
        return image

    def read(self, image, scale=None, colored=False):
        if image.shape[1]<100:
            return [line(self.shown(),0,0)]
        left,top = (8*int(v) for v in image[0,0,:2])
        return [line(text,x-left,y-top) for text,x,y in self.rows()
                if left<=x<left+image.shape[1] and top<=y<top+len(image)]

    def pay(self):
        self.paid += 1
        self.before = self.shown()
        self.label = self.names.pop(0) if self.names else 'Mullet 9Kg'
        self.due,self.back = self.now+self.late,self.now+self.late+(.9 if self.method==A.NPC else 0)
        gained = A.name_parts(self.label)[0]-A.name_parts(self.before)[0]-{'Big','Giant'}
        self.gained = ' '.join(['Mutation Changed',*gained]) if gained else ''
        self.screen = 'menu'

    def click(self, point, after=None):
        if self.method==A.NPC and point[1]==round(.377*HEIGHT):
            return   # On what he says, to make him finish.
        for text,x,y in self.rows():
            # The NPC's rows are buttons as a whole.
            parts = line(text,x,y).words if self.method==A.INVENTORY else [words.Word(text,(x,y,x+10*len(text),y+20))]
            for word in parts:
                a,b,c,d = word.box
                if a<=point[0]<=c and b<=point[1]<=d:
                    if self.method==A.INVENTORY:
                        if word.text=='Confirm':
                            self.pay()
                        elif word.text=='Cancel':
                            self.screen = 'menu'
                        elif word.text in ('Appraise','Fish') and self.screen=='menu':
                            self.screen = 'ask'
                    elif self.talk[5] in word.text:
                        self.pay()
                    elif self.talk[3] in word.text:
                        self.screen = 'closed'
                    elif y==self.first and self.screen=='menu':
                        if self.paid:
                            self.pay()
                        else:
                            self.screen = 'ask'
                    return
        raise AssertionError(f'clicked beside everything: {point}')

    def tap(self, key):
        self.keys.append(key)
        if key==A.ENTER:
            if self.screen=='ask' and self.enter=='Confirm':
                self.pay()
            elif self.screen=='ask' and self.enter:
                self.screen = 'menu'
        elif self.screen=='closed':
            self.screen = 'menu'

    def wait(self, seconds):
        self.now += max(seconds,.01)+.1   # Reading takes time too.

    def play(self, wanted, tries=20, **more):
        self.player = A.Appraiser(self.look,self.click,self.tap,self.wait,wanted,self.method,tries,
                                  read=self.read,clock=lambda:self.now,**more)
        return self.player.run()


class AppraiseTests(unittest.TestCase):
    ways = A.INVENTORY,A.NPC

    def test_stops_at_the_wanted_mutation_and_not_before_or_after(self):
        for method in self.ways:
            with self.subTest(method=method):
                game = Game(method,['Mullet 1Kg','Frozen Mullet 2Kg','Mullet 3Kg','Shiny Mosaic Mullet 4Kg','Mullet 5Kg'])
                message = game.play({'Mosaic','Midas'})
                self.assertEqual(game.paid,3)
                self.assertIn('Got Mosaic after 3 tries',message)
                self.assertEqual(game.keys,[A.KEYS[method]])
                self.assertEqual(game.player.spent,3*(1058 if method==A.INVENTORY else 149))

    def test_waits_for_a_name_that_changes_late(self):
        for method in self.ways:
            game = Game(method,['Mullet 1Kg','Midas Mullet 2Kg','Mullet 3Kg'],late=1.3)
            self.assertIn('Got Midas',game.play({'Midas'}))
            self.assertEqual(game.paid,1)

    def test_never_pays_for_a_fish_that_has_it_already(self):
        for method in self.ways:
            game = Game(method,['Shiny Mullet 1Kg'])
            self.assertEqual(game.play({'Shiny'}),'This fish already is Shiny.')
            self.assertEqual(game.paid,0)

    def test_stops_after_the_most_tries(self):
        for method in self.ways:
            game = Game(method,[f'Mullet {k}Kg' for k in range(1,9)])
            self.assertIn('Stopped after 4 tries',game.play({'Midas'},4))
            self.assertEqual(game.paid,4)

    def test_goes_on_without_a_most(self):
        game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,31)]+['Midas Mullet 2Kg'])
        self.assertIn('Got Midas after 30 tries',game.play({'Midas'},None))

    def test_joined_or_nearly_wanted_words_never_cost_the_fish(self):
        for method in self.ways:
            game = Game(method,['Mullet 1Kg','MidasMullet 2Kg'])
            self.assertIn('Got Midas',game.play({'Midas'}))
            self.assertEqual(game.paid,1)
            for name in ('Hexod Mullet 1Kg','Mullet 1Kg'):
                game = Game(method,[name,'Hexod Mullet 2Kg'])
                with self.assertRaisesRegex(InterruptedError,'to be safe'):
                    game.play({'Hexed'})
                self.assertEqual(game.paid,name.startswith('Mullet'))

    def test_news_in_the_note_that_the_name_does_not_show_stops_it(self):
        for method in self.ways:
            game = Game(method,['Mullet 1Kg']+['Mullet 2Kg']*9)
            pay = game.pay
            def hidden():
                pay()
                game.gained = 'Mutation Changed'
            game.pay = hidden
            with self.assertRaisesRegex(InterruptedError,'to be safe'):
                game.play({'Midas'})
            self.assertEqual(game.paid,1)

    def test_a_very_late_name_is_seen_before_the_next_click(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Midas Mullet 2Kg','Mullet 3Kg'],late=2)
        self.assertIn('Got Midas after 1 try',game.play({'Midas'}))
        self.assertEqual(game.paid,1)

    def test_stops_when_nothing_changes(self):
        for method in self.ways:
            game = Game(method,['Mullet 1Kg']*500)
            with self.assertRaisesRegex(InterruptedError,'enough C'):
                game.play({'Midas'},400)
            self.assertLess(game.paid,8)

    def test_never_answers_a_question_it_did_not_ask(self):
        game = Game(A.NPC,['Mullet 1Kg'])
        game.screen = 'ask'
        with self.assertRaisesRegex(InterruptedError,'did not answer'):
            game.play({'Midas'})
        self.assertEqual(game.paid,0)

    def test_yes_is_found_without_reading_it(self):
        game = Game(A.NPC,['Mullet 1Kg','Midas Mullet 2Kg'])
        rows = game.rows
        def shown():
            return [(text.replace('Yes','#'),x,y) for text,x,y in rows()]
        game.rows = shown
        def click(point, after=None):
            if point[1]==round(.377*HEIGHT):
                return
            if game.screen=='ask':
                # Its row is from 401 to 421.
                self.assertTrue(401<point[1]<421 and 500<point[0]<600,point)
                game.pay()
            else:
                game.screen = 'ask'
        game.click = click
        self.assertIn('Got Midas after 1 try, 149',game.play({'Midas'}))

    def test_the_rows_may_start_anywhere_and_the_other_appraisers_talk_differently(self):
        # Where he talks depends on where the player stands and looks. Only a click on the text itself counts.
        for left,first,gap in ((620,380,24),(560,372,45),(440,390,30)):
            game = Game(A.NPC,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg'])
            game.left,game.first,game.gap = left,first,gap
            self.assertIn('Got Midas after 2 tries, 298 C$',game.play({'Midas'}))
        for talk in (('Can you appraise this fish?','Can you appraise it again? [149 C$]',"Isn't this just the same as normal Appraisal?",
                      'Nevermind.',"Sure! That'll cost 149 C$. Ready?",'Yes!','No'),
                     ('Can you appraise this fish..?','Can you appraise it again? [3 S$]',"Isn't this just the same as normal Appraisal?",
                      'Forget it.',"Sure, sure. That'll run ya 3 S$. We got a deal?",'Deal.','Not happening.')):
            game = Game(A.NPC,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg'])
            game.talk = talk
            self.assertIn('Got Midas after 2 tries, '+('6 S$' if 'Deal.' in talk else '298 C$'),game.play({'Midas'}))

    def test_his_words_repeated_above_the_menu_are_no_button(self):
        rows = [line('Can you appraise it again? [92 C$]',300,280),line('1. ["Can you appraise it again? [149 C$]"]',500,386),
                line('2. ["How does \'appraising\' work?"]',500,416),line('3. ["Nevermind."]',500,446)]
        name,(_,y) = A.next_click(rows,A.NPC)
        self.assertEqual((name,y),('again',396))
        self.assertIsNone(A.next_click(rows[:1],A.NPC))

    def test_the_button_is_told_from_the_appraiser_and_found_beside_the_others(self):
        # Next to the Appraiser both show at once.
        talk = [line('1. ["Can you appraise this fish?"]',500,100),line('2. ["Nevermind."]',500,130)]
        self.assertIsNone(A.next_click(talk,A.INVENTORY))
        buttons = [line('Appraise Fish',300,400),line('Enchant Rod',445,400),line('Sell All',600,400)]
        self.assertEqual(A.next_click(talk+buttons,A.INVENTORY),('open',(365,410)))
        # Chat or a tooltip covers it.
        name,(x,y) = A.next_click(talk+buttons[1:],A.INVENTORY)
        self.assertEqual((name,y),('open',410))
        self.assertTrue(300<x<430,x)

    def test_an_open_inventory_is_never_closed(self):
        # The count at the top is often a weight, as in 538.93T.
        game = Game(A.INVENTORY,['Mullet 1Kg'])
        game.screen = 'menu'
        game.rows = lambda:[('538.93T Search',300,440),('Sort By',150,440),('Favourites Fishables',800,440)]
        with self.assertRaisesRegex(InterruptedError,'open'):
            game.play({'Midas'})
        self.assertEqual((game.paid,game.keys),(0,[]))

    def test_a_name_beside_the_middle_is_searched_for(self):
        # Shift lock moves the character to the side, and long names start far from the middle.
        game = Game(A.NPC,['Shiny Sparkling Lunar Ruby Rasbora 1Kg','Shiny Sparkling Midas Ruby Rasbora 2Kg'])
        self.assertIn('Got Midas after 1 try',game.play({'Midas'}))

    def clicks(self, game):
        """The game, noting the time, the button and the place left to for each click."""
        plain,noted = game.click,[]
        def click(point, after=None):
            noted.append((game.now,'open' if point[1]<500 else 'confirm' if point[0]>470 else 'cancel',after))
            plain(point,after)
        game.click = click
        return noted

    def test_confirm_waits_as_long_as_chosen(self):
        for pause in (.05,.3,1.5,2):
            game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)])
            noted = self.clicks(game)
            self.assertIn('Stopped after 4 tries',game.play({'Midas'},4,pause=pause))
            self.assertEqual([name for _,name,_ in noted[:8]],['open','confirm']*4)
            gaps = [b[0]-a[0] for a,b in zip(noted,noted[1:])][::2]
            self.assertGreaterEqual(min(gaps),pause)
            # Nor much longer.
            self.assertLess(max(gaps),pause+1.3)

    def test_the_cursor_goes_back_to_appraise_fish(self):
        game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)])
        game.side = 250
        noted = self.clicks(game)
        game.play({'Midas'},2)
        places = [after for _,name,after in noted if name=='confirm']
        self.assertEqual(len(places),2)
        self.assertTrue(all(550<x<680 and 400<y<420 for x,y in places),places)

    def test_appraise_fish_is_clicked_as_soon_as_the_fish_changes(self):
        # Only Confirm pays, so the name can be read while the box opens.
        game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)],late=.9)
        noted,due = self.clicks(game),[]
        pay = game.pay
        def paying():
            pay()
            due.append(game.due)
        game.pay = paying
        self.assertIn('Stopped after 5 tries',game.play({'Midas'},5))
        opened = [when for when,name,_ in noted if name=='open'][1:]
        self.assertEqual(len(opened),4)
        self.assertLess(max(b-a for a,b in zip(due,opened)),.35)
        # Not once more after the last try.
        self.assertEqual(noted[-1][1],'confirm')

    def test_a_box_opened_too_early_is_closed_again(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Midas Mullet 2Kg','Mullet 3Kg'])
        noted = self.clicks(game)
        self.assertIn('Got Midas after 1 try',game.play({'Midas'}))
        self.assertEqual(([name for _,name,_ in noted],game.paid,game.screen),(['open','confirm','open','cancel'],1,'menu'))

    def test_a_name_it_does_not_know_does_not_hold_it_up(self):
        # Small is no mutation of the Appraiser's, and new ones come with every event.
        game = Game(A.INVENTORY,['Mullet 1Kg']+[f'Small Heavenly Mullet {k}Kg' for k in range(2,9)])
        self.assertIn('Stopped after 5 tries',game.play({'Midas'},5))
        self.assertLess(game.now,14)
        # But one that could be the wanted one does.
        game = Game(A.INVENTORY,['Mullet 1Kg','Midos Mullet 2Kg'])
        with self.assertRaisesRegex(InterruptedError,'to be safe'):
            game.play({'Midas'})
        self.assertEqual(game.paid,1)

    def test_enter_confirms_without_moving_the_cursor(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg','Mullet 4Kg'])
        game.side,game.enter = 250,'Confirm'
        noted = self.clicks(game)
        self.assertIn('Got Midas after 2 tries, 2,116',game.play({'Midas'}))
        self.assertEqual(([name for _,name,_ in noted],game.keys.count(A.ENTER)),(['open']*3+['cancel'],2))

    def test_reads_the_note_and_the_box_once_a_try_with_enter(self):
        # Reading is what takes the time. The note is read before each payment, so not after the last one as well.
        game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,12)])
        game.side,game.enter = 250,'Confirm'
        plain,parts = game.read,[]
        def read(image, scale=None, colored=False):
            lines = plain(image,scale,colored)
            parts.append('note' if any('Weight' in l.text for l in lines) and scale==A.NOTE[0][0]*1 else
                         'box' if game.screen=='ask' and any('Confirm' in l.text for l in lines) else '')
            return lines
        game.read = read
        self.assertIn('Stopped after 8 tries',game.play({'Midas'},8))
        # The last try has no next payment, and its note is read twice at most.
        self.assertLessEqual(parts.count('note'),8+1)
        self.assertLessEqual(parts.count('box'),8+1)

    def test_enter_waits_as_long_as_chosen(self):
        for pause in (.05,.3,1.5):
            game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)])
            game.side,game.enter = 250,'Confirm'
            seen,gaps,plain,tap = [],[],game.read,game.tap
            def read(*args):
                lines = plain(*args)
                if any('Confirm' in l.text for l in lines) and not seen:
                    seen.append(game.now)
                return lines
            def press(key):
                if key==A.ENTER:
                    gaps.append(game.now-seen.pop())
                tap(key)
            game.read,game.tap = read,press
            self.assertIn('Stopped after 4 tries',game.play({'Midas'},4,pause=pause))
            self.assertEqual(len(gaps),4)
            self.assertGreaterEqual(min(gaps),pause)
            self.assertLess(max(gaps),pause+.4)

    def test_what_only_the_note_tells_closes_the_box(self):
        # Nothing is paid, and no question stays open over a fish they want.
        for gained,result in (('Mutation Changed Midas','Got Midas after 1 try'),('Mutation Changed','to be safe')):
            game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)])
            game.side,game.enter = 250,'Confirm'
            pay = game.pay
            def hidden():
                pay()
                game.gained = gained
            game.pay = hidden
            try:
                message = game.play({'Midas'})
            except InterruptedError as error:
                message = str(error)
            self.assertIn(result,message)
            self.assertEqual((game.paid,game.screen),(1,'menu'))

    def test_a_note_that_is_not_all_there_yet_does_not_stop_it(self):
        game = Game(A.INVENTORY,['Mullet 1Kg']+[f'Frozen Mullet {k}Kg' for k in range(2,9)])
        game.side,game.enter = 250,'Confirm'
        plain = game.rows
        def rows():
            return [(text[:16] if text.startswith('Mutation') and game.now<game.due+.8 else text,x,y) for text,x,y in plain()]
        game.rows = rows
        pay = game.pay
        def paying():
            pay()
            game.gained = 'Mutation Changed Petrified'   # The name does not show it, so it stays a riddle until it can be read.
        game.pay = paying
        self.assertIn('Stopped after 3 tries',game.play({'Midas'},3))

    def test_one_lost_enter_does_not_end_enter_once_it_has_worked(self):
        game = Game(A.INVENTORY,[f'Mullet {k}Kg' for k in range(1,9)])
        game.side,game.enter = 250,'Confirm'
        noted,pay,presses = self.clicks(game),game.pay,[]
        def sometimes():
            presses.append(1)
            if len(presses)!=3:
                pay()
        game.pay = sometimes
        self.assertIn('Stopped after 5 tries',game.play({'Midas'},5))
        self.assertEqual((game.paid,len(presses)),(5,6))
        self.assertNotIn('confirm',[name for _,name,_ in noted])

    def test_clicks_confirm_once_enter_does_nothing(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg','Mullet 4Kg'])
        game.side = 250
        self.assertIn('Got Midas after 2 tries',game.play({'Midas'}))
        self.assertEqual((game.paid,game.keys.count(A.ENTER)),(2,1))

    def test_clicks_confirm_if_enter_presses_another_button(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg','Mullet 4Kg'])
        game.side,game.enter = 250,'Cancel'
        self.assertIn('Got Midas',game.play({'Midas'}))
        self.assertEqual((game.paid,game.keys.count(A.ENTER)),(2,1))

    def test_a_lost_press_of_confirm_is_repeated_and_not_counted(self):
        game = Game(A.INVENTORY,['Mullet 1Kg','Mullet 2Kg','Midas Mullet 3Kg','Mullet 4Kg'])
        pay,lost = game.pay,[1,3]
        presses = []
        def sometimes():
            presses.append(len(presses)+1)
            if presses[-1] not in lost:
                pay()
        game.pay = sometimes
        self.assertIn('Got Midas after 2 tries',game.play({'Midas'}))
        self.assertEqual((game.paid,len(presses)),(2,4))

    def test_a_confirm_that_never_works_is_no_try(self):
        game = Game(A.INVENTORY,['Mullet 1Kg'])
        game.pay = lambda:None
        with self.assertRaisesRegex(InterruptedError,'Confirm'):
            game.play({'Midas'})
        self.assertEqual((game.player.tries,game.player.spent),(0,0))

    def test_a_late_box_that_was_paid_is_not_paid_again(self):
        # The game took the press but shows its box for longer.
        game = Game(A.INVENTORY,['Mullet 1Kg','Midas Mullet 2Kg','Mullet 3Kg'])
        pay = game.pay
        def slow():
            pay()
            game.screen = 'ask'
        game.pay = slow
        self.assertIn('Midas',game.play({'Midas'}))
        self.assertEqual(game.paid,1)

    def test_remembers_what_it_read_and_clicked(self):
        # A friend's report shows it.
        game = Game(A.NPC,['Mullet 1Kg','Midas Mullet 2Kg'])
        game.play({'Midas'})
        kinds = {entry[1] for entry in game.player.log}
        self.assertTrue({'read','click'}<=kinds,kinds)
        self.assertTrue(any('Midas' in str(entry) for entry in game.player.log))

    def test_gives_up_without_the_button(self):
        game = Game(A.INVENTORY,['Mullet 1Kg'])
        game.tap = lambda key:game.keys.append(key)
        with self.assertRaisesRegex(InterruptedError,'gamepass'):
            game.play({'Midas'})
        self.assertEqual((game.paid,len(game.keys)),(0,1))

    def test_stops_with_empty_hands(self):
        for method in self.ways:
            game = Game(method,['Mullet 1Kg'])
            game.look = lambda:np.zeros((HEIGHT,WIDTH,3),np.uint8)
            game.read = lambda *_:[line('Appraise Fish',300,400)] if method==A.INVENTORY else []
            with self.assertRaisesRegex(InterruptedError,'Hold the fish'):
                game.play({'Midas'})
            self.assertEqual((game.paid,game.keys),(0,[]))

    def test_other_boxes_are_never_confirmed(self):
        lines = [line('Sell all for 900C$',400,560),line('Cancel Confirm',400,600)]
        self.assertIsNone(A.next_click(lines,A.INVENTORY))
        self.assertIsNone(A.next_click([line('Yes!',400,300)],A.NPC))
        self.assertIsNone(A.next_click([line('Can you appraise this fish?',400,300)],A.NPC))

    def test_prices(self):
        for text,cost in (('Appraise for 58C$',58),("Sure! That'll cost 1,139 C$. Ready?",1139),
                          ('["Can you appraise it again? [149 C$"]',149),('appraise it again? 1145 C$]',145),('Appraise for 1.2MC$',1200000),('Ready?',None)):
            self.assertEqual(A.asked([line(text,0,0)])[1],cost,text)

    def test_names_in_a_label(self):
        for text,found in (('Shiny Jingle Bell Ruby Rasbora 0.7Kg',{'Shiny','Jingle Bell'}),
                           ('4 Super-Tanned Mullet',{'Super-Tanned'}),('7 Mullet 1.26T',set()),
                           ('Shiny Sparkling Giant Glössy Mullet',{'Shiny','Sparkling','Giant','Glossy'})):
            self.assertEqual(A.name_parts(text)[0],found,text)
        self.assertEqual(len(set(A.NAMES)),len(A.NAMES))

    def test_the_label_is_what_stands_in_one_column(self):
        # Weights of 100 kg and more once passed for the player's own name, and lost the fish.
        def middle(text, y, x=500):
            return line(text,x-5*len(text),y)
        label = [middle('Shiny Vined',100),middle('Ancient Megalodon',125),middle('2711.3Kg',160)]
        for more in ([],[middle('kana (@daunt404)',78)]):
            for other in ([],[line('Lanternfish with Rod Of The Zenith (0/2)',20,126)],[middle('other (@someone)',90,720),
                          middle('Big Mullet',112,720)]):
                lines,whole = A.label_lines(more+label+other,1000)
                self.assertEqual([l.text for l in lines],['Shiny Vined','Ancient Megalodon','2711.3Kg'])
                self.assertTrue(whole)
        # A word is missing at the right, so the row is no longer in the middle.
        lines,whole = A.label_lines([line('Shiny',445,100),*label[1:]],1000)
        self.assertEqual((len(lines),whole),(3,False))
        self.assertEqual(A.label_lines([line('Zenith (0/2)',20,126)],1000),([],False))
        # A dark name between the player's and the fish's was not seen.
        self.assertFalse(A.label_lines([middle('kana (@daunt404)',68),*label[1:]],1000)[1])

    def test_from_far_away_only_the_name_of_the_fish_can_be_read(self):
        def middle(text, y, x=500):
            return line(text,x-5*len(text),y)
        label = [middle('Shiny Vined',100),middle('Rubber Ducky',125)]
        other = [middle('Rubber Ducky',90,300),middle('Is there anything else',300)]
        lines,whole = A.label_lines(label+other,1000,['Rubber','Ducky'])
        self.assertEqual(([l.text for l in lines],whole),(['Shiny Vined','Rubber Ducky'],True))
        self.assertEqual(A.label_lines(label+other,1000,['Red','Drum']),([],False))

    def test_a_torn_or_missing_word_is_no_whole_name(self):
        # It could be the one they want.
        self.assertEqual(A.name_parts('Shiny B • ig Mullet')[0],{'Shiny','Big'})
        self.assertEqual(A.name_parts('S . my Sparkling Mullet 1.1Kg'),({'Sparkling'},['Smy','Mullet']))
        game = Game(A.NPC,['Shiny Mullet 1Kg','Shiny Big Mullet 2Kg'])
        plain,misses = game.read,[4]
        def read(*args):
            lines = plain(*args)
            if game.paid and misses[0] and any('Big' in l.text for l in lines):
                misses[0] -= 1
                return [l if 'Big' not in l.text else line('Mullet',l.box[0],l.box[1]) for l in lines]
            return lines
        game.read = read
        self.assertIn('Got Big after 1 try',game.play({'Big'}))

    def test_a_slow_pc_closes_the_menu_to_read_the_size(self):
        # His menu is back before the name was read twice. The note never says Big.
        game = Game(A.NPC,['Shiny Mullet 1Kg','Shiny Mullet 2Kg','Mullet 3Kg','Big Mullet 4Kg','Mullet 5Kg'])
        plain = game.read
        def read(*args):
            game.now += .5
            return plain(*args)
        game.read = read
        self.assertIn('Got Big after 3 tries',game.play({'Big'}))

    def test_reads_an_unchanged_tile_once(self):
        # Reading is what weak laptops are slow at.
        game = Game(A.INVENTORY,['Mullet 1Kg']+[f'Mullet {k}Kg' for k in range(2,8)],late=1)
        plain,tiles = game.read,[]
        def read(image, *args):
            tiles.extend([image.shape]*(image.shape[1]<100))
            return plain(image,*args)
        game.read = read
        game.play({'Midas'},5)
        self.assertLessEqual(len(tiles),len(A.TILE)*7)

    def test_finds_the_held_item_in_front_of_bright_scenery(self):
        # Snow shines through between the items of the hotbar, so every one of them gets white lines around it.
        for bright in (20,150,235,255):
            image = np.full((1080,1920,3),bright,np.uint8)
            for k in range(9):
                x = 651+69*k
                cv.rectangle(image,(x,1010),(x+67,1077),(48,48,48),-1)
                cv.rectangle(image,(x,1010),(x+67,1077),(30,30,30),1)
            self.assertIsNone(A.held_slot(image),bright)
            for k in range(9):
                held,x = image.copy(),651+69*k
                cv.rectangle(held,(x,1010),(x+67,1077),(255,255,255),1)
                cv.putText(held,str(k),(x+10,1060),cv.FONT_HERSHEY_PLAIN,2,(200,0,0))
                slot = A.held_slot(held)
                self.assertIsNotNone(slot,(bright,k))
                self.assertTrue((slot==held[1013:1075,x+3:x+65]).all(),(bright,k))


@unittest.skipUnless(words.available(),'no text reader in this Windows')
class PictureTests(unittest.TestCase):
    """Pictures from the live game."""
    def setUp(self):
        with np.load(Path(__file__).with_name('appraise.npz')) as data:
            self.pictures = {name:cv.imdecode(data[name],1) for name in data.files}

    def window(self, name, x, y):
        image = np.zeros((1017,1920,3),np.uint8)
        picture = self.pictures[name]
        image[y:y+len(picture),x:x+picture.shape[1]] = picture
        return image

    def test_reads_the_name_above_the_fish(self):
        player = A.Appraiser(None,None,None,lambda _:None,{'Midas'},A.NPC)
        player.look = lambda:self.window('label_alpha',760,500)
        self.assertEqual(player.meet(),{'Sparkling','Alpha'})
        for name,found in (('spirit','Spirit'),('mosaic','Mosaic')):
            # Not every way of reading makes out every letter, so a look may say it is not sure.
            looks = [player.name(self.window('label_'+name,760,500)) for _ in range(4)]
            self.assertGreater(sum(whole and names=={'Sparkling','Alpha',found} for names,_,whole,_ in looks),1)
            self.assertFalse(any(whole and found not in names or near for names,_,whole,near in looks))

    def test_the_last_word_of_a_name_may_end_in_k(self):
        self.assertEqual(A.name_parts('Humpback Anglerfish 1.3Kg'),(set(),['Humpback','Anglerfish']))

    def test_reads_what_the_note_says_is_new(self):
        player = A.Appraiser(None,None,None,None,{'Midas'},A.NPC)
        names,lines,readable = player.note(self.window('note_removed',1300,680))
        self.assertEqual((names,lines,readable),(set(),[],True))   # The old name is no news.
        for name in ('mosaic','alpha'):
            # At other window sizes too, its name or that there is one.
            for size in (1440,1017,900,768,720):
                player.wanted = {name.title()}
                image = cv.resize(self.window('note_'+name,1300,680),None,fx=size/1017,fy=size/1017,
                                  interpolation=cv.INTER_AREA if size<1017 else cv.INTER_CUBIC)
                names,lines,readable = player.note(image)
                self.assertTrue((names or lines) and readable,(name,size))

    def test_reads_the_inventory(self):
        image = self.window('inventory',384,560)
        player = A.Appraiser(lambda:image,None,None,lambda _:None,{'Midas'},A.INVENTORY)
        name,(x,y) = A.next_click(player.lines(image,player.part(image,A.INVENTORY)),A.INVENTORY)
        self.assertEqual(name,'open')
        self.assertTrue(630<x<764 and 560<y<594,(x,y))
        # Of all those fish, only the one in hand counts.
        self.assertEqual(player.meet(),{'Sparkling','Alpha'})

    def test_a_slightly_other_weight_is_a_change(self):
        # Two tiles of the same fish, 1.4 and 1.3 kg.
        picture = self.pictures['inventory']
        heavy,light = (picture[y:y+62,x:x+62] for x,y in ((652+69*6+3-384,96),(652+3-384,165)))
        self.assertTrue(A.heavier(heavy,light))
        self.assertFalse(A.heavier(heavy,cv.convertScaleAbs(heavy,beta=8)))

    def test_finds_the_held_item_in_the_hotbar(self):
        slot = A.held_slot(cv.imread(str(Path(__file__).with_name('idle-hotbar.png'))))
        self.assertIn('Blade',' '.join(l.text for l in words.read(slot,300/len(slot))))


@unittest.skipUnless(words.available(),'no text reader in this Windows')
class OtherPlayersTests(unittest.TestCase):
    """Pictures from other players' videos: other places, distances, windows and layouts."""
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).with_name('appraise-others.npz')
        if not path.exists():
            raise unittest.SkipTest('appraise-others.npz is not public: it holds pictures from videos.')
        cls.pictures = []
        with np.load(path) as data:
            for key in data.files:
                name,size,place = key.split('|')
                (w,h),(x,y) = map(int,size.split('x')),map(int,place.split(','))
                image,part = np.zeros((h,w,3),np.uint8),cv.imdecode(data[key],1)
                image[y:y+len(part),x:x+part.shape[1]] = part
                cls.pictures.append((*(name+'--').split('-')[:3],image))

    def each(self, kind):
        return [picture[1:] for picture in self.pictures if picture[0]==kind]

    def player(self, method=A.NPC, wanted='Midas'):
        return A.Appraiser(None,None,None,lambda _:None,{wanted},method)

    def test_clicks_the_row_where_it_is(self):
        # `left` is where its text starts. The macro once clicked at a fixed place, left of some of these.
        for step,left,image in self.each('menu'):
            player = self.player()
            found = [A.next_click(player.lines(image,player.part(image,A.NPC),*way),A.NPC) for way in A.MENU]
            hits = [point for name,point in filter(None,found) if name==step]
            self.assertTrue(hits and len(hits)==len([f for f in found if f]),(step,left,found))
            self.assertTrue(all(int(left)<x<int(left)+500 for x,_ in hits),(left,hits))

    def test_reads_the_name_from_any_distance(self):
        for names,fish,image in self.each('label'):
            for name in names.split():
                player = self.player(wanted=name)
                player.fish = fish.split()
                self.assertTrue(any(name in player.name(image)[0] for _ in range(10)),(name,fish))
            # What one look misses must not let it pay on.
            player = self.player()
            player.fish = fish.split()
            for _ in range(10):
                found,_,whole,near = player.name(image)
                self.assertTrue(found or not whole or near,(names,fish))

    def test_reads_the_note_in_front_of_snow(self):
        for _,_,image in self.each('note'):
            self.assertEqual(self.player().note(image),(set(),[],True))

    def test_finds_the_button_in_larger_windows_and_beside_the_appraiser(self):
        for _,_,image in self.each('inventory'):
            player = self.player(A.INVENTORY)
            lines = player.lines(image,player.part(image,A.INVENTORY))
            name,(x,y) = A.next_click(lines,A.INVENTORY)
            height,width = image.shape[:2]
            # The left one of the three buttons, half a window's height from the top at least.
            self.assertTrue(name=='open' and width/2-330<x<width/2-195 and y>.6*height,(x,y,image.shape))
            self.assertTrue(A.opened(lines))

    def test_nothing_is_held_in_front_of_snow(self):
        for _,_,image in self.each('hotbar'):
            self.assertIsNone(A.held_slot(image))


if __name__=='__main__':
    unittest.main()
