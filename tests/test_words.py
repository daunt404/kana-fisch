# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
import unittest
from pathlib import Path

import cv2 as cv

import paths
import words

NAMES = ('Darkened Frozen Glossy Lunar Midas Mosaic Mythical Negative Silver Translucent Albino Electric '
         'Abyssal Hexed Ghastly Sinister Greedy Scorched Subspace Amber Fossilized Shiny Sparkling Big Giant').split()


class Closest(unittest.TestCase):
    def test_exact(self):
        for name in NAMES:
            self.assertEqual(words.closest(f'You just caught a {name} Tuna!',NAMES),name)

    def test_ocr_mistakes(self):
        for text,name in (('Translucen t Cod','Translucent'),('TRANSLUCENT','Translucent'),
                          ('F0ssi1ized','Fossilized'),('Rnythical','Mythical'),('Sparklinq','Sparkling'),
                          ('Sinlster','Sinister'),('Éiectric','Electric'),('M idas','Midas')):
            self.assertEqual(words.closest(text,NAMES),name,text)

    def test_unsure_is_none(self):
        for text in ('','Tuna','Mythic Cod','Amper','Bigger Gianter','Shinier','Frosted','Mid',
                     'Ambergris','Silverfish'):
            self.assertIsNone(words.closest(text,NAMES),text)

    def test_longest_and_ties(self):
        self.assertEqual(words.closest('Shiny Translucent Cod',NAMES),'Translucent')
        self.assertEqual(words.closest('Sun Scorched',['Scorched','Sun Scorched']),'Sun Scorched')
        self.assertIsNone(words.closest('Aurorb',['Aurora','Aurore']))
        self.assertIsNone(words.closest('Coreal',['Coral','Boreal']))
        self.assertIsNone(words.closest('Super-Tanned',['Tanned']))


@unittest.skipUnless(words.available(),'Windows has no OCR language')
class Read(unittest.TestCase):
    def test_picture(self):
        picture = cv.imread(str(Path(__file__).with_name('catch-3.jpg')))
        lines = words.read(picture[230:265,200:750],colored=True)
        self.assertIn('Sugar Cookie',' '.join(line.text for line in lines))
        left,top,right,bottom = lines[0].box
        self.assertTrue(0<=left<right<=550 and 0<=top<bottom<=35,lines[0].box)


if __name__=='__main__':
    unittest.main()
