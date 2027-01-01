# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""What is new in each version, newest first, for the window after an update."""
from updater import version_key

CHANGES = {
    '1.1.1': (
        'Castbound: follows its bar while it shrinks, grows back and fades, in the default and the Christmas look.',
        'Remembrance: reads its bar in both modes, and keeps the dark fish out of it where the white one allows that.',
        'The rod is found and equipped in front of wide stripes, such as the circle around some fish, in any color.',
    ),
    '1.1.0': (
        'Lullaby: follows its reel and presses only while the metronome is on a mark, in all six modes. '
        'Choose the mode in Fisch with Q. The Minigames tab has a switch. Only with its normal look, not with skins.',
    ),
    '1.0.16': (
        'Appraising starts and stops with F4, unless you chose another key. The Stop button now shows that key. '
        'Change or remove it in the Settings tab.',
        'Lighter on slow laptops: less work while looking for SHAKE, when a reel starts and while reeling.',
    ),
    '1.0.15': (
        'MiguRod: follows its reel in the default, Golden, Makhroing, Boukar, Chroma, Baguette '
        "and Mankind's Demise skins.",
        'MiguRod: dodges the slashes and presses the counterattack. The Minigames tab has a switch for each.',
        'Appraising: reads the fish in bright and colorful places, such as snow, and from more distances.',
        "Appraising at the Appraiser works wherever you stand next to him, also at the Drowned and the Shady Appraiser, "
        'who takes S$.',
        'Appraising from the inventory works next to the Appraiser, and no longer closes an inventory that is open.',
        'Appraising from the inventory: presses Enter for Confirm, or clicks it if Enter does nothing, and you choose '
        'how long it waits before that. A press the game does not take is repeated and no longer counts as a try, and the cursor goes straight back to Appraise Fish.',
        'Appraising from the inventory is faster: it clicks Appraise Fish as soon as the fish has changed, and names '
        'it does not know no longer hold it up. The tab shows how many seconds each try takes.',
        'Appraising says why it stopped. Report a problem can then send what it saw.',
    ),
    '1.0.14': (
        'Oppressor: the second parry no longer comes too early.',
        'Soul Judgement and Parry no longer depend on Brake lead on slow laptops either.',
    ),
    '1.0.13': (
        'New Appraising tab: appraises the fish in your hand until it gets a mutation you chose, '
        'from the inventory (gamepass) or at the Appraiser. It can have its own hotkey.',
        'New Settings tab with the hotkeys. The macro now looks for updates by itself when it opens, '
        'which you can switch off there.',
        'Profiles you made and scans you saved can be removed in the Profiles tab.',
        'Slow laptops: notices a reel sooner, and draws no picture in its window while the game covers it.',
        'Casts again sooner after a catch if your Roblox uses another font.',
        'Soul Judgement no longer presses early when Brake lead is high.',
        'Minigames tab: choose how much later or earlier Soul Judgement and Parry press, '
        'and which key they use if you changed the Special Action Keybind in Fisch.',
        'After an update, this window shows what has changed.',
    ),
    '1.0.12': (
        'Uses far less processor power, which leaves more for the game on weak laptops.',
        'Oppressor: follows its reel correctly and parries the ball.',
        'New Minigames tab with a switch each for Soul Judgement, Parry and Falling notes.',
        'Report a problem can send the report to kana for you.',
    ),
}


def since(version):
    """The changes after this version. Before 1.0.13 the macro did not note which one it was (None)."""
    return [(new,items) for new,items in CHANGES.items() if version is None or version_key(new)>version_key(version)]
