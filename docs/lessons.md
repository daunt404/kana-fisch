# Lessons: what went wrong on real PCs

Each line was measured or reproduced unless it says guess. Add to it when a cause is proven.

## By symptom

| Symptom | Cause | Since |
|---|---|---|
| Nothing tracks, same resolution as kana's | Windows sends the game straight to the screen, so the window's own picture is blank or frozen. The macro falls back to pictures of the screen. | 1.0.3 |
| Tracks, but lags far behind | BitBlt of the screen waits for a frame: 9 looks a second. Desktop duplication gave 22 to 26. | 1.0.5 |
| Auto shake stops | The "Lure Progress" bar passed for a reel's meter | 1.0.6 |
| Wrong rod in dark places | Black markers match the darkness | 1.0.6 |
| Correct readings, but steering starts seconds late | The start check missed the reel, not the tracker | 1.0.8 |
| Stops casting after one fish | Larger hotbar with other gaps: slot 1 looked unselected, so the macro pressed 1 and put the rod away | 1.0.9 |
| Parts of the UI not found | Their sizes differ between PCs with equal windows. The Windows display scale is not why; that guess was wrong. | 1.0.10 |
| Knife clicked too early on a fast PC | The press came early by the steering's delay, which grows with Brake lead (78 ms at 190, before 1.0.11 about 15 ms) | 1.0.13 |
| Second parry missed (friend's report, not confirmed by them yet) | The same steering delay made it click .17 to .21 s before the landing where players click at .08 to .12, and the first guesses at a rising ball caused clicks in mid-air. The imitation hid it: it accepted clicks .3 s early | 1.0.14 |
| Knife clicked too late, or not at all | It clicked when it saw the line in the middle, and didn't see it on bright ground | 1.0.11 |
| Oppressor's bar misread | It had no reader of its own | 1.0.12 |
| Heavy on weak laptops | Library threads doubled the work | 1.0.12 |
| Waits up to 40 s after a catch | Another font in Roblox: neither the catch message nor the hotbar's text was read, and slot 1 only now and then, so the end of the reel went unnoticed | 1.0.13 |
| 1.0.4 can't update | That ZIP had an empty `update-source.txt`. The build now refuses that. | 1.0.5 |

## How to work

- Ask for a report before guessing. Play whole rounds with the pictures in it before naming a cause.
- A report shows the player fishing by hand for up to 60 seconds, never the macro's own clicks. `facts.json` describes the PC, `states.json` what was read. `cost` is the time per picture in ms.
- Check a rod in every state: fish outside the bar, slashes, a shrinking bar, not only its normal look.
- Measure processor time per look, not looks per second. The game disturbs the latter.
- A tray icon would not make it faster (measured 2026-12-29 on kana's PC with imitated fishing, one core): window in view 10.3%, behind the game 5.7%, minimized 4.6%, hidden 4.4%. Looks stayed at 66 a second.
- To try a slow PC, wait after each look for a multiple of what it took. Checks that ask for two sightings in a row then take seconds: six times slower than kana's PC, a reel was noticed after 2.2 s on average, now 1.4 s.
- The updater only offers a higher version number. Replacing files under the same number never reaches people who have it.
- Builds started from Git Bash pick up other Windows DLLs. Compare the manifest with the previous one.

## Appraising, as seen in the live game

- A fish held from the inventory is not in the hotbar. Its name stands above it, and in the open inventory its tile has the white frame.
- The name changes .4 to .9 s after paying. The Appraiser's menu is back about a second later and covers part of it.
- The note at the lower right starts with the OLD name. Only its lines "Mutation Changed" and "Became" tell what is new. They stay for longer than one try. Big and Giant are not mentioned.
- The first time the Appraiser asks Yes or No. "Can you appraise it again?" pays at once.
- One reading of a busy picture misses words, so each is read in several ways.
- The inventory and the note keep their size in pixels in a small window. The Appraiser's menu and the name above the fish shrink with the window's height, and also with the camera's distance. So a picture made smaller is no test for a smaller window; resize the game.
- Where the Appraiser's rows start depends on where the player stands and looks: from about 980 to 1075 of 1920 in eight videos. Up to 1.0.14 the macro always clicked at 1007, beside the text for some. "Yes!" is half a row above the middle of his first menu.
- His words and the player's float above the menu for a while, and can be the same as a row of it. The lowest one is the row.
- The Drowned Appraiser has "Isn't this just the same as normal Appraisal?" as second row. The Shady one says "That'll run ya 3 S$", "Deal." and "Forget it.".
- Scenery shines through between the hotbar's items. In front of snow each one gets white lines around it, and up to 1.0.14 the held one was not found then (19 of 66 test pictures, now none). Only the others have a dark edge inside those lines.
- The items themselves are see-through too, about a quarter of what is behind.
- Beside the Appraiser, "Can you appraise this fish?" passed for the inventory's Appraise Fish button.
- The count above the inventory is often a weight ("538.93T") instead of "29 Items, 22 Stacks". It was the only sign for an open inventory, so the key could close it.
- Fish of 100 kg and more lost their name above them: three digits passed for the player's name.
- Videos make text and white frames softer than the game does. What fails in them can still work live, not the other way round.
- 120 imitated names above the fish and 400 items of the hotbar, over real scenery in several kinds of light: wanted ones appraised away before 64 of 726 (items) and 9 of 180 (names), now 12 and 0. The 12 are nearly invisible names, mostly Entrenched; the note is a second check then.
- Until 2026-12-29 the inventory's Confirm was pressed as soon as it was read, about 150 ms after Appraise Fish, and kana saw presses get lost. A lost one even counted as a try. Now it waits (300 ms, adjustable) and then checks that the box closed. The cursor goes back to Appraise Fish, except where the chat reaches (within 490 pixels from the left, a guess from windows up to 1366 wide).
- Appraise Fish costs nothing, only Confirm pays. So it is clicked as soon as the fish's weight changes, and the name is read while the box opens (in an imitated game .2 s after the change instead of .45). The open box darkens the list, so if two pictures from before the click don't tell enough, Cancel closes it again.
- Fishing while Roblox is in the background: seeing works (its window keeps drawing and can be photographed), pressing does not. On 2026-12-30 one click and one key sent as messages to the window behind another one did nothing in the live game. Real clicks go to the window in front and move the player's own cursor. Reaching into the game's process is no option.
- Cost on kana's PC with still pictures, 2026-12-30: 15 to 20% of one core while waiting for a bite, mostly the search for SHAKE, and 15 to 19% while reeling, plus taking the pictures. With Navigation, SHAKE is looked for twice a second instead of about ten times. New memory for each large picture costs time, so the search uses the same again (10 to 15% faster in turns with the old code). A size that is saved wrong makes it look for a reel all the time: 67%.
- More processor cores don't help: with 12 threads the search for SHAKE took 10.5 ms instead of 11.8 but cost 24 ms of processor time instead of 10, which the game needs (2026-12-30). Rough looks at half the size do: they rule out the special reels in 2.0 instead of 3.7 ms, with the same 413 answers on the saved pictures. The catch text can't be ruled out that way, its rough score is up to .31 where there is none. The macro's own window costs 3%, the arrows 3% more.
- What made a try slow was reading, not adding up the C$ (.1 ms a try). In an imitated game a try went from 1.28 to 1.0 s, of which .6 is the game's own wait: the note is read once, during the wait before Confirm, instead of three times; with Enter the box is not read again before the press; the held fish is found in 9 ms instead of 22. Reading the note takes about 60 ms, so a wait below that changes nothing. The Appraising tab shows the seconds of each try, which is the first live number to ask for.
- Names that are not in the list, such as Small, Blessed or Guiltbound, made a whole name look unreadable, and the macro waited about 3 s: 25 of 33 real items in kana's inventory, now 7. They are fine if two ways of reading agree and they are unlike any wanted one.
- With the cursor over the chat's place, the chat shows over the inventory. Its button is there in small windows.
- A click on what the Appraiser says .85 to 1.1 s after paying ends his sentence, and his menu is back at 1.3 instead of 1.8 s. Earlier clicks do nothing.
- "Yes!" shows a moment after the question. A click before that is lost.
- A try takes about 1.9 s at the Appraiser and 1.3 s in the inventory, most of it the game's own time.
- The weight in the fish's tile is too small to read, but a changed digit shows as more than 12 very different pixels, and nothing else does.
- Dark names (Entrenched, Bioluminescent) in the note can be read from how colorful each pixel is.
- After "No" the Appraiser's menu has four rows, not five.
- Shiny and Sparkling have stayed through every try so far. A look without them missed a line of the name.
- A busy picture tears letters off a word ("S . my" for Shiny). Dropped as noise, that made a name look complete and could have cost a Big fish, which the note never mentions.
- The held fish's tile has nothing behind it: two pictures of it differ by at most 1 until the fish changes. So only read it when it does.
- Before a live test, look which fish is in hand. The player may have changed it.

## SHAKE by Navigation

- The game selects each new SHAKE itself and draws a light blue ring around it. Only Enter is needed.
- Pressing the switch key while a SHAKE is up deselects it. Don't switch for every cast.
- Catch messages can cover the button, so one sighting is enough to keep pressing Enter until hooked.

## MiguRod, as measured in videos and kana's own recordings

- 1.0.14 called most of a Chroma reel "Shared reel" and took the right end of the track for the fish. Each skin needs its own fish line and bar, so `migu.py` names the rod only once it has seen both.
- All numbers on a track of 780. The bar is cut in half about 2 s into the reel.
- With Mastery a "!" blinks every .30 s and hits about .90 s after it appears, four in a row, .2 s apart. Without it every .70 s, and about 1.9 s (rougher), three in a row.
- A slash only counts if the bar is over its spot when it hits. None of 70 landed closer than 100 to the fish, so the cut bar dodges by staying on the fish. A full bar (310 wide) can't escape them all: replayed, 6 to 7 of 22 hit, and about 2 even with perfect foresight.
- The counterattack's line crosses once, from either side, at about 765 a second in all ten recorded. On a slow PC its own speed comes from too few looks, so the known one fills in.
- The dark red track of Evil Pitchfork looks like Mankind's Demise.
- Makhroing failed in kana's game while the other skins worked. Its sample came from a blurry video with the reel at 62% of its size: in a sharp video the ends were 15.2 to 16.3 off, with a limit of 17, or 14 while the bar covers one end. The new sample is from a full-size video and is about 3 and 8 off in two sharp videos and 13 in the blurry one. Always check a skin against a second video, not only the one its sample came from.

- Lullaby: every press of the left button counts for the metronome, also the ones that only steer (kana). Holding, letting go and leaving out a mark are free. Ordinary steering made 109 to 218 wrong presses in a minute of imitated reels.
- Lullaby: a mark lights up 20 to 50 degrees before the drawn hand is on it and goes out late. In kana's five recordings (some 37 hits, no miss) every hit lay in that lit time, one of them before the painted edge. So `LAYOUTS` goes by the light, 0.16 to 0.42 s per mark, less a margin at both ends.
- Lullaby: the hand swings at an even speed and turns at once, 0.79 to 0.83 s there and back, or 1.50 to 1.57 s for Resistant and Strengthening. It turns around a point 9 pixels above the middle of the ring. The moon, ring, hand, track and bar are solid: the moon is 211 by day and 209 at night.
- `Mouse.set` presses again when someone's own click released the button. The Lullaby must not get such a press.

## Castbound and stripes, as measured in kana's two recordings and a screenshot

- Until 1.1.0 the Christmas look was "Shared reel" with the sword taken for the bar: right on 12% of the looks. The default look was right on 88%.
- All numbers on a track of 780. The bar starts at 342 wide (with their enchantment), shrinks to about 117, or 80 in the last reel moments, and grows back within .3 s. So never expect a width.
- The sword, the lit bar and the piece in the bar's middle are solid. The track lets about a third of the scenery through, and the faded bar some of it too. A slash pushes the sword down by up to 18, but not the track.
- Behind the sword an end can't be seen. It follows from the other end and the piece in the middle.
- Wide stripes behind the hotbar (the circle around an Isonade) are as evenly spaced as slots. `find_slots` took the commonest distance on a line, so with stripes wider than 25 pixels slot 1 was never found, in any color: the macro never pressed 1 and cast without a rod after 4 s. It now tries every distance.

## Remembrance, as measured in kana's two recordings

- Until 1.1.0 the white fish was followed, but the bar was read right in only 3 to 6% of the looks, and Automatic took the dark fish for the fish in Departed.
- Its track lies 31 higher than that of other reels, on a track of 780. It is a flat 116 gray in Living and 38 in Departed, and doesn't let the scenery through. The bar always has a rim (58 or 157); its inside turns see-through brown, red or green while the white fish is outside, and orange near the end.
- The bar was 160 wide for the whole reel. The dark line is drawn over the white one, and slashes over both. Where a line hides an end, it follows from the other end and the width.

## Still open

- Remembrance was only replayed (one reel per mode) and simulated, never tried live. With the fish moving as recorded, only the white one was in the bar 83% of the time in Living (65% without the avoiding) and all the time in Departed. The wiki says that in Departed the dark fish follows the bar: if it always did at its top recorded speed, that would be only some 27% (12% without). Not seen: other widths of the bar, a butterfly's slowing in numbers, and the skin The Butterfly's Wake.

- Castbound and the stripes were only replayed (recordings, and stripes drawn behind the hotbar of a screenshot), never tried live. That the stripes stopped kana's casting for this reason is likely, not proven: there is no recording of it. Copperbound and other skins are not read. A faded bar in front of wide white stripes can be misread.

- The Lullaby works in kana's game (their word, 2026-12-31, version 1.1.0); which modes and places they tried is not known. Not tried on a slow laptop. Unknown: whether a press right at the edge of the light counts, whether a second press on one mark does anything, and how strongly its bar is pulled. Serene Hymn was only seen on the wiki's clip and one video; it has the marks of Prismatic Sinfonia. Skins with another dial are not read.

- MiguRod was only tried on recordings, never live. Unknown: whether a right click counts as the counterattack (the wiki says so), and the timing without Mastery, since both of kana's recordings show four slashes.
- The new Makhroing sample works in kana's game (their word, 2026-12-29). No video showed its counterattack; the meter looks the same for Chroma and Mankind's Demise.
- Baguette is said to look like the default skin (kana). No picture of it was checked. Melodii and Time Reaper are not covered.

- The keycap under the knife was only seen as SHIFT. Other keys were tried as drawings (1.0.13), and whether the game shows something else for them is unknown.
- The game's list for Special Action Keybind is Shift (default), Ctrl, Alt, Space, Command and F, from the player's own screen.
- Which key the Oppressor takes is from one guide: the Special Action key or a right click, like the knife.
- Appraising was tried in the live game on one PC only, with the normal font, in windows of 1920x1017, 1600x900, 1366x768, 1280x720 and 1024x768. At 800x600 only the Appraiser works; the chat covers the inventory's button. Larger windows were only tried with enlarged pictures.
- The lighter reading of 1.0.13 worked in the live game at 1920x1017, also with the macro slowed down four times. Looking for Big at the Appraiser took 9 s a try then, and no Big came up.
- Enter presses the inventory's Confirm: kana saw it on 2026-12-29, on their PC. Whether it does on others is not known. If the box stays open or nothing changes before Enter has worked once, the macro clicks for the rest of the run.
- How long Confirm needs before it takes a press, and how long its box stays open after one, was never measured live (300 ms and at most 1.2 s are guesses).
- The appraising of 1.0.15 (2026-12-29) was only tried on pictures, from kana's game and from 20 or so videos, never live. The Shady Appraiser was never tried live, and no picture shows the name above a fish without a mutation close up.
- From far away the name above the fish is still often unreadable (16 of 48 tries in frames of videos). The macro stops then and advises a slot of the hotbar.
- Another macro's own window and tooltips over the inventory can hide the button or pass for Confirm.
- A price that can't be read is left out, so the C$ shown can be a little low (868 shown, 1,018 spent).
- The recast fix was tested on the pictures of one friend's report, not on their PC.
- The Oppressor's parry comes from videos and was not confirmed in the live game. Unknown: whether a right click with nothing to parry costs anything, and how early the second parry counts. A video from 2026-12-24 shows a flight of 1.4 s; another from that day one of about .3 s, which is too quick for the macro.
- Skins that change a reel's look, such as the Oppressor's, are not read.
- Ruinous Oath while its bar shrinks fast, and the first frames of Luminescent Oath.
