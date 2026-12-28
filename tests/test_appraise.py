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
            found += [('kana (@daunt404)',380,440),(name,400,470),(weight,460,500)]
        if self.paid:
            if self.now>=self.due:
                found += [('Appraised '+self.before,710,600),('Weight Appraised 0.1kg',760,630)]
                if self.gained:
                    found.append((self.gained,760,660))
        if self.now<self.back or self.screen=='closed':
            return found
        if self.method==A.INVENTORY:
            return found+{'menu':[('Appraise Fish Enchant Rod Sell All X',300,400)],
                          'ask':[('Appraise for 1,058C$',400,540),('Cancel Confirm',400,590)]}[self.screen]
        question = 'Can you appraise it again? [149 C$]' if self.paid else 'Can you appraise this fish?'
        return found+{'menu':[('Is there anything else I can help you with?',300,200),(f'1. ["{question}"]',500,386),
                              ('2. ["How does \'appraising\' work?"]',500,416),('3. ["Nevermind."]',500,446)],
                      'ask':[("Sure! That'll cost 149 C$. Ready?",300,200),('1. ["Yes!"]',500,396),('2. ["No"]',500,426)]
                      }[self.screen]

    def look(self):
        image = PLACES.copy()
        if self.method==A.INVENTORY and self.screen=='menu':
            cv.rectangle(image,(400,680),(470,750),(255,255,255),1)
            # Another name looks different.
            cv.putText(image,self.shown(),(405,700),cv.FONT_HERSHEY_PLAIN,.6,(200,200,200))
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
                        elif word.text in ('Appraise','Fish') and self.screen=='menu':
                            self.screen = 'ask'
                    elif 'Yes' in word.text:
                        self.pay()
                    elif 'Nevermind' in word.text:
                        self.screen = 'closed'
                    elif y==386 and self.screen=='menu':
                        if self.paid:
                            self.pay()
                        else:
                            self.screen = 'ask'
                    return
        raise AssertionError(f'clicked beside everything: {point}')

    def tap(self, key):
        self.keys.append(key)
        if self.screen=='closed':
            self.screen = 'menu'

    def wait(self, seconds):
        self.now += max(seconds,.01)+.1   # Reading takes time too.

    def play(self, wanted, tries=20):
        self.player = A.Appraiser(self.look,self.click,self.tap,self.wait,wanted,self.method,tries,
                                  read=self.read,clock=lambda:self.now)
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
                self.assertEqual(point[1],round(.508*HEIGHT))
                game.pay()
            else:
                game.screen = 'ask'
        game.click = click
        self.assertIn('Got Midas after 1 try, 149',game.play({'Midas'}))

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
            names,_,whole,near = player.name(self.window('label_'+name,760,500))
            self.assertEqual((names,whole,near),({'Sparkling','Alpha',found},True,[]))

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


if __name__=='__main__':
    unittest.main()
