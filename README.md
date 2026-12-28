# kana macro

A fishing macro for the Roblox game Fisch, for 64-bit Windows. **Made by kana ([daunt404](https://github.com/daunt404)).**

1. Download the Windows ZIP from [Releases](https://github.com/daunt404/kana-fisch/releases/latest).
2. Extract the entire ZIP and open `kana macro.exe`. Python is included.
3. Use **Check for updates** in the app. It downloads changed files and keeps your settings and profiles.

Press **F8** in Roblox to start and **F10** to stop.

## Using this code

You may use, change and share it, but **you must credit kana**. It is under the [GNU GPL 3.0](LICENSE) with the credit terms in [NOTICE](NOTICE): if you share it or your own version of it, keep the credit to kana in the code and in the app, say that you changed it, and share your code under the same license. The rod list and much of the reel artwork come from [Fischipedia](https://fischipedia.org) and the [Fisch Wiki](https://fisch.wiki) under their own licenses, see [NOTICE](NOTICE).

To run it from the code, install Python 3.10 or newer with Tk, run `python -m pip install -r requirements.txt` and open `Start Fisch.cmd`. [map/CONTEXT.md](map/CONTEXT.md) explains what each file does. Copies you build yourself keep problem reports on the PC instead of sending them.

## How it works

Double-click **Start Fisch.cmd**. The tracker reads the visible Roblox window and uses the left mouse button and the **1** key. Keep the game unobstructed and close chat and menus before starting.

1. Keep your rod in **slot 1**, face open water and finish any fishing tutorial.
2. For a tracking check, start a reel manually and click **Preview** and switch to Roblox. Keep playing normally. Stop with **F10** while the bar is visible to freeze a preview. The dark tick marks the middle of the mint catch bar. The orange line marks the fish. **From center** shows their distance in pixels, with negative values on the left and positive values on the right.
3. When ready for automatic fishing, press **F8** in Roblox with the line out of the water. You can also click **Start fishing** and switch to Roblox within 12 seconds.
4. Press **F10** to stop. Switching away from Roblox also stops input. F8 toggles the current run off. The reel count measures completed tracking sessions, including fish that got away.

If tracking fails on a PC, click **Report a problem**, switch to Roblox and fish by hand for 60 seconds. This saves pictures of the game and what the macro read in `kana report.zip` beside the app, then asks whether to send it to kana's private Discord channel. Nothing is sent unless you click **Send**. The pictures can show your name and the chat.

## Automatic rod equip

**Equip slot 1** is on by default. F8 checks the first hotbar slot before casting. A white outline means the rod is already selected. If the outline stays dark for three checks, the tracker taps **1** and waits for confirmation. It checks again between casts and while waiting for a bite. If the rod gets put away, it equips it and starts a fresh cast when **Auto cast** is on.

The tracker checks the slot outline, so keep the rod in slot 1. It skips the hotkey during a cast or reel, while the hotbar is hidden, and during a scan or preview. If you see **Waiting for slot 1**, make the hotbar visible. For a different layout, turn off **Equip slot 1** and equip the rod yourself before F8.

## Profiles

The macro fits itself to the Roblox window, and carries on after you resize it. Players see the hotbar, texts and reel in different sizes even in equal windows, so it measures each of them in the game and remembers them on that PC (`%LOCALAPPDATA%\kana macro\sizes.json`). The first catch can take a little longer to recognize. Delete that file to measure again.

Leave **Rod** on **Automatic** to match each new reel. Reuse one profile for rods with the same design, even when their catch bars have different lengths. The tracker measures both ends of the fill around the fish marker and arrows on each clear frame. Automatic checks the blade artwork, gallery measurements, manual calibrations for the current window size and saved scans. **Shared reel** means the tracker can follow the bar but has no unique rod match.

Open **Profiles**, search by name and double-click a row or click **Use profile**. The tracker remembers your choice. **My profiles** shows your manual calibrations, rods with saved scans and Automatic. **Rod wiki** opens the rod's page. **View UI** opens its reference when available. **Remove** deletes a profile you made, or the scans you saved for the chosen rod or with Automatic. The rods that come with the macro stay.

The offline catalogue includes all 293 entries in the [official Fishing Rods table](https://fischipedia.org/wiki/Fishing_Rods) at the time of lookup, including unavailable rods. Base bar width comes from the Control stat. It helps the tracker choose between possible edges. Bait, enchantments and rod effects can change the actual width.

| Tracking | Count | What to expect |
| --- | ---: | --- |
| Standard | 221 | The shared white bar and grey marker, with a rod-specific width hint. |
| Gallery | 70 | Matched against the real artwork of that reel: its fish marker and both ends of its bar. |
| Custom · scan | 1 | Black Fairy, which has its own built-in tracker. |
| Rhythm | 1 | [Tranquility Rod](https://fischipedia.org/wiki/Tranquility_Rod) uses a four-lane rhythm game. The tracker lists it for reference and disables fishing on this profile. |

**Special rules** lists known exceptions. The tracker follows the white fish on [Remembrance](https://fischipedia.org/wiki/Remembrance), keeps the bar between both fish on D.R.E.D. and switches when [Dreambreaker](https://fischipedia.org/wiki/Dreambreaker) inverts its controls, if you select that rod by name. On **Requiem** it keeps clicks at least 0.28 seconds apart, because quicker ones snap the line. On **Pinion's Aria** it leaves the fish just long enough to catch each falling note. On **Verdant Oath** it keeps the fish on the green part of the bar. Select these by name if you use a skin, since Automatic may not recognize one. The tracker does not handle extra timed actions. Check the note on the selected profile. Skins can change the design. If a skin does not match, use **Scan reel** on a visible reel.

For 43 rods the artwork comes from the wiki galleries. A bar keeps being tracked when it turns dark, red or see-through, shrinks or flashes, because the tracker falls back to its shape: two upright ends, taller than the track.

Keep `profiles.py`, `rod_catalog.json`, `reel-art.npz` and `prompts.npz` beside the app. The catalogue contains numerical measurements and source links, separate from your personal `rods.json`. It uses the [official Fisch Wiki](https://fischipedia.org/wiki/Fishing_Rods) and supplementary [Fisch Wiki galleries](https://fisch.wiki/wiki/fishing-rods/). Tracking runs offline.

## After a catch

Leave **Auto cast** on for continuous fishing. When the tracker recognizes the English “You just caught” message, it releases the mouse, clears the arrows and starts the recast timer. It casts again when the timer expires, even if the message is still visible. Set **Recast delay** to **0 ms** to cast on the next update. The tracker confirms the hook from the progress meter or a moving fish marker in a recognizable reel before looking for the catch bar. Steering and arrows return after two consistent bar readings. Press **F10** to end the session.

Keep `catch-notice.npz` beside the app. It contains the text pattern used for detection. If the message is hidden, translated or scaled differently, the tracker can miss it and retry as if the fish escaped. **F10** always stops the run.

## Tracking arrows

Use the **Arrows** checkbox to show or hide the live guides. They appear while the tracker has a reading during a scan, preview or fishing run. The arrows let mouse clicks through. The preview in the tracker keeps its guides even when you hide them in Roblox.

- **Orange** points to the fish marker.
- **Mint** marks both ends of the moving catch bar. The label shows its current width in pixels and the small tick marks its midpoint.
- **Blue** points inward at the two outer track borders. Automatic mode estimates those borders. Manual profiles use the lane you selected.

The tracker searches for the fish and catch bar between the blue borders. The fish can move outside the mint bar and still be tracked. If the blue arrows include nearby scenery, use **Scan reel** again or **F6** to select the exact borders.

## Slashes and companion effects

When tracking is interrupted during an active reel, the macro releases the mouse and keeps looking while the progress meter or outer lane remains visible. On reels that hide the hotbar, it also waits for the hotbar to return before treating an obscured reel as gone. With a font it can't read, it learns how your hotbar looks instead. If the bar stays hidden for 40 seconds, it recasts. A recognized catch ends the reel immediately.

Recovery works the same way for every rod. The tracker remembers the colors of the marker, the fill and the track from the last clear frame, and measures the reel from the parts that still match. Anything else, such as a slash, a companion or its teeth, is ignored. **Estimated** in the status line means recovery is active.

If the whole marker is covered, the tracker keeps aiming at its last known spot for up to 1.5 seconds while the bar stays measurable. Estimated frames cannot start a reel or train a scan.

Each press or release lasts at least 30 ms (0.28 seconds on Requiem), because the game can miss a shorter one. If the bar keeps speeding up against the button for about 0.3 seconds, the macro sends the click again.

## Shaking reels

**Automatic** recognizes the guitar-shaped reel and uses its end decorations and blade marker to track it. If the hotbar shows **Black Fairy** in slot 1, the tracker displays that name during the reel. You can also select **Black Fairy** in Profiles. Keep `blade-reel.npz` and `black-fairy-name.png` beside the app. Use **Preview** to check the tracker.

The **Minigames** tab has a switch for each extra action the macro can do: **Soul Judgement** (Black Fairy), **Parry** (Oppressor) and **Falling notes** (Pinion's Aria). All are on at first. With one off, the macro still reels and leaves that part to you.

**Press later by** moves the press of Soul Judgement or Parry. Raise it if the macro presses too early, lower it if too late, and go below 0 to press earlier than usual. **Key to press** is **Right click**. If that doesn't work for you, choose the one set as **Special Action Keybind** in Fisch. Falling notes needs no key. Changes count from the next start.

During an active Black Fairy reel, it presses once when the moving line reaches the knife's center. The tracker sets the outer lane width when it acquires the reel at the current game size, then follows its position through shake while measuring the moving catch bar separately.

**Parry:** the **Oppressor** also has its own tracker, which needs `oppressor-reel.npz` beside the app. When the landing mark shows, the tracker moves the bar there and right-clicks while the mark glows. It then follows the ball through the air and does the same for the second parry. Balls that hop very low and far leave too little time for the second one. Skins of this rod are not recognized.

During the shark effect, Black Fairy can use the visible blade tip and the grip at the center of the catch bar. A tilde before the width means the center is visible and one or both ends are inferred. If the fish and catch bar disappear while the lane is still visible, only the blue border arrows stay up.

Automatic and manual profiles follow small horizontal and vertical shifts using the track edges. The controller steers from the distance between the fish and the middle of the bar, so shaking both together shouldn't change steering. During a scan, let the fish or bar move within the lane. Shaking alone won't complete a scan. Very large shifts, hidden borders or a different version of the artwork can still interrupt tracking.

## Scan a reel

Leave **Rod** set to **Automatic**. It looks for a horizontal track, a tall narrow fish marker and the two moving bar edges. It measures the width again as the bar expands or shrinks. It can try new designs without a saved profile or rod name.

For moving colour gradients, both Automatic and manual profiles look for the outer edges of the fill. No colour changes are needed in settings. Use **Preview** to check that the mint arrows follow both ends. If the bar blends into the track or an effect covers its edges, the measured width can be less accurate.

1. Stop any active run. While fishing manually in Roblox, click **Scan reel** and switch to Roblox. It starts when the reel appears. Be in Roblox within 12 seconds.
2. Keep playing manually and let the bar move. Scanning sends no clicks. It watches for up to 45 seconds and stops after a stable moving sample. **F10** cancels.
3. Look for **Scan saved** in the app and check the mint bar and orange marker against the captured strip. The app saves the marker colour, lane measurements and game window size locally. If you selected a wiki rod, the scan stays attached to that rod. Automatic also has access to saved scans.
4. Use **Preview** to check tracking on another reel or **F8** to start fishing. If a scan times out, retry during a clear reel. If the UI uses a different shape, try manual selection below.

## Appraising

The **Appraising** tab appraises the fish in your hand again and again until it has one of the mutations you ticked. Choose **Inventory (gamepass)** if you own Appraise Anywhere. Choose **Appraiser (NPC)** if not, and stand next to him.

1. Search and tick one or more mutations. The list shows the chance of each try and what it does to the value, from the [Fisch Wiki](https://fischipedia.org/wiki/Appraiser). Those marked **In its event** only come up while their event runs.
2. Set **Most tries**, or switch on **Keep trying until I get it**. Every try costs C$, 30% of the fish's price, and replaces the mutation the fish has.
3. Hold the fish. For the inventory, also type its name in the search there, so that it shows. For the NPC, turn the camera so you can read the name above the fish.
4. Click **Start appraising** and switch to Roblox within 12 seconds, or press the hotkey you chose in the **Settings** tab. **F10** or the same hotkey stops.

The macro reads the game's text with the text reader built into Windows, on your PC. After each payment it reads the fish's name and the note at the lower right. It stops if it can't tell what the fish got, so it doesn't appraise a good fish away. If Windows has no text reader, add English under Settings > Time & Language > Language.

## Updates

The macro looks for an update each time it opens and asks before it installs one. It never asks while you fish or while another window is in front. Turn this off with **Check for updates when kana macro opens** in the **Settings** tab. **Check for updates** in the Tracker tab always works.

## Hotkeys

The **Settings** tab changes or removes the keys for Start fishing, Preview, Scan reel and Arrows. The key for Appraising starts and stops it. Only Start fishing has one at first, **F8**. **F10** always stops. A message at the top of the screen tells when a scan or report starts and finishes.

## Optional manual selection

1. Stop the tracker. Reel manually. Press **F6** when the bar and fish are clear, ideally separated. The captured image freezes for selection while Roblox keeps running. Alternatively, load a screenshot cropped to the exact game client area.
   The picture opens maximized. Scroll to zoom, hold the right mouse button to move it, and use **Fit** to see all of it again.
2. On the frozen image, drag around the **entire lane** across which the control bar travels. Leave out the progress meter underneath.
3. In the zoomed view, drag around **only the moving bar**, from edge to edge. Include a clean horizontal band through it and avoid animated decorations.
4. Drag over the **fish marker** itself. For a narrow line, sample its solid core. For an icon, include its distinctive details and as little surrounding background as possible.
5. Name the profile and check it with **Preview**. Return to **Automatic** for profile switching. Recalibrate after a resolution or UI scale change.

Manual profiles measure the bar’s visible ends on each frame and steer toward their midpoint. The saved sample identifies the fill, so you can reuse it when only the width changes. Solid markers use colour tracking. Detailed icons use image matching. Animated skins, multiple targets and reversed controls may need separate tracking logic. The SHAKE detector looks for the word SHAKE inside a thin ring, at most sizes and over any background. If it misses, turn off **Press SHAKE for me** in the Shake tab and let the bite come naturally or handle the prompt manually. The **Shake** tab picks how it is pressed. **Mouse** clicks the button. **Navigation** starts pressing Enter when it sees SHAKE and keeps going until the fish is hooked, even while text covers SHAKE. Once that has worked, it starts pressing Enter right after each cast. **Wait between presses** and **Presses at once** set how fast. It works through Roblox's UI navigation, which selects each SHAKE by itself, so the rest of the game UI can stay visible. If navigation is off, the macro turns it on once with `\` and leaves it on. It needs **UI Navigation Toggle** in the Roblox settings, and clicks with the mouse if Enter does nothing. Press `\` yourself to turn navigation off again. For **Mouse**, hide the rest of the game UI first: click the three dots at the top right of Roblox, then the camera icon.

## Tuning

- During fishing or preview, press **F2** to reduce **Brake lead** by 5 ms or **F3** to increase it by 5 ms. The change applies immediately and is saved. Increase it if the bar repeatedly passes the fish. Reduce it if the bar turns back too early. Keep Roblox focused.
- The controller knows how strongly the game pulls the bar, adjusts that value while you fish, and judges every click for the moment it takes effect. **Brake lead** tells it how late clicks take effect on your PC. Sudden reversals and delayed frames can still move the fish outside a small bar.
- **Cast hold** controls how long to hold the mouse for a cast. **Bite timeout** controls the wait before retrying an unseen bite. Increase **Recast delay** if a catch animation blocks the next cast.
- Disable **Auto cast** to cast manually. Disable **Press SHAKE for me** in the Shake tab as well for reel-only control.

The app stores settings, scan measurements and any manually selected image patches in `rods.json` beside the script. It doesn't save full screenshots. Run `python -B fisch.py` for console diagnostics or `python -B -m unittest -v` for offline tests. On another Windows machine, install Python 3.10+ with Tk and run `python -m pip install -r requirements.txt`.
