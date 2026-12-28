# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""What is new in each version, newest first, for the window after an update."""
from updater import version_key

CHANGES = {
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
