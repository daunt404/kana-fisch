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
- To try a slow PC, wait after each look for a multiple of what it took. Checks that ask for two sightings in a row then take seconds: six times slower than kana's PC, a reel was noticed after 2.2 s on average, now 1.4 s.
- The updater only offers a higher version number. Replacing files under the same number never reaches people who have it.
- Builds started from Git Bash pick up other Windows DLLs. Compare the manifest with the previous one.

## Appraising, as seen in the live game

- A fish held from the inventory is not in the hotbar. Its name stands above it, and in the open inventory its tile has the white frame.
- The name changes .4 to .9 s after paying. The Appraiser's menu is back about a second later and covers part of it.
- The note at the lower right starts with the OLD name. Only its lines "Mutation Changed" and "Became" tell what is new. They stay for longer than one try. Big and Giant are not mentioned.
- The first time the Appraiser asks Yes or No. "Can you appraise it again?" pays at once.
- One reading of a busy picture misses words, so each is read in several ways.
- The inventory and the note keep their size in pixels in a small window. The Appraiser's menu and the name above the fish shrink with the window's height. So a picture made smaller is no test for a smaller window; resize the game.
- The Appraiser's rows always have their middle at .522 of the height. "Yes!" is at .508.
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

## Still open

- The keycap under the knife was only seen as SHIFT. Other keys were tried as drawings (1.0.13), and whether the game shows something else for them is unknown.
- The game's list for Special Action Keybind is Shift (default), Ctrl, Alt, Space, Command and F, from the player's own screen.
- Which key the Oppressor takes is from one guide: the Special Action key or a right click, like the knife.
- Appraising was tried in the live game on one PC only, with the normal font, in windows of 1920x1017, 1600x900, 1366x768, 1280x720 and 1024x768. At 800x600 only the Appraiser works; the chat covers the inventory's button. Larger windows were only tried with enlarged pictures.
- The lighter reading of 1.0.13 worked in the live game at 1920x1017, also with the macro slowed down four times. Looking for Big at the Appraiser took 9 s a try then, and no Big came up.
- A price that can't be read is left out, so the C$ shown can be a little low (868 shown, 1,018 spent).
- The recast fix was tested on the pictures of one friend's report, not on their PC.
- The Oppressor's parry comes from videos and was not confirmed in the live game. Unknown: whether a right click with nothing to parry costs anything, and how early the second parry counts. A video from 2026-12-24 shows a flight of 1.4 s; another from that day one of about .3 s, which is too quick for the macro.
- Skins that change a reel's look, such as the Oppressor's, are not read.
- Ruinous Oath while its bar shrinks fast, and the first frames of Luminescent Oath.
