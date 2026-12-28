# Map of the code: what each file does and what a change hits

Look up the file you want to change, then open only that file and the ones under "Also check". Run the tests afterwards.

## How one look at the game travels

[fisch.py](../fisch.py) (window) starts [desktop.py](../desktop.py) `run`/`play` (the loop). Each look: a picture, [hook.py](../hook.py) (has a reel begun?), [tracker.py](../tracker.py) `Tracker` with [scanner.py](../scanner.py) (where are the bar and the fish?), [fishing.py](../fishing.py) `Fishing.step` (which state, hold or release?), and back to `desktop.Mouse`.

## Files

| File | Job | Also check when you change it |
|---|---|---|
| [fisch.py](../fisch.py) | window, tabs, settings, hotkeys, updates | new setting: `Settings` in [fishing.py](../fishing.py) |
| [desktop.py](../desktop.py) | the loop, pictures of the window or screen, mouse, Enter for SHAKE | nearly everything meets in `play`: read it before adding a step |
| [duplicate.py](../duplicate.py) | fast pictures of the screen, for PCs where the window looks blank | [desktop.py](../desktop.py) `Capture`, [problem.py](../problem.py) |
| [fishing.py](../fishing.py) | settings and states: cast, wait, reel, recast | how a reel ends: `ReelPresence` in [hook.py](../hook.py), `Caption` and `CatchNotice` in [tracker.py](../tracker.py) |
| [hook.py](../hook.py) | notices that a reel begins or is over, measures the reel's size, falling notes | [blade.py](../blade.py) and [oppressor.py](../oppressor.py) (`guitar`) |
| [tracker.py](../tracker.py) | `Tracker` (reads a reel), `Controller` (steers), `ShakeFinder`, `Caption`, `CatchNotice` | steering: also the notes and the parry, which use `Controller` |
| [scanner.py](../scanner.py) | finds the track and picks the right reader for the rod | [profiles.py](../profiles.py), [shape.py](../shape.py), [blade.py](../blade.py), [oppressor.py](../oppressor.py) |
| [profiles.py](../profiles.py) | rod list, notes on rods, matching by real artwork | `reel-art.npz`, `rod_catalog.json` |
| [shape.py](../shape.py) | finds the bar by its two ends when the artwork doesn't match | every rod without its own reader |
| [occlusion.py](../occlusion.py) | keeps following while an effect covers the reel | reels with slashes and teeth |
| [blade.py](../blade.py) | reader for the Black Fairy | [judgement.py](../judgement.py), `blade-reel.npz` |
| [judgement.py](../judgement.py) | times the Black Fairy's knife | `strike` in [desktop.py](../desktop.py) |
| [oppressor.py](../oppressor.py) | reader for the Oppressor, and its parry | `strike` in [desktop.py](../desktop.py), `oppressor-reel.npz` |
| [hotbar.py](../hotbar.py) | reads slot 1: is the rod in hand? `HotbarMemory` learns how the hotbar looks, for unknown fonts | equipping and the end of a reel in [desktop.py](../desktop.py) |
| [appraise.py](../appraise.py) | appraises the held fish until a chosen mutation; the list of mutations | the tab in [fisch.py](../fisch.py), `Mouse` in [desktop.py](../desktop.py) |
| [words.py](../words.py) | reads text with Windows' own reader, finds known names in it | [appraise.py](../appraise.py) |
| [guides.py](../guides.py) | arrows over the game, messages on screen | the picture in the window in [fisch.py](../fisch.py) |
| [calibrate.py](../calibrate.py) | F6: select a reel by hand | `profile_from_frame` in [tracker.py](../tracker.py) |
| [problem.py](../problem.py) | "Report a problem": pictures, states, sending | `report_link.py`, the private link: never push it |
| [updater.py](../updater.py) | `VERSION`, checks and downloads updates | `KanaUpdate.cs`, which swaps the files |
| [changes.py](../changes.py) | what is new in each version, shown after an update | one entry per version, a test insists |
| [build_release.py](../build_release.py) | builds the ZIP and the manifest | a new data file must be added to `DATA` |

Tests: [test_fisch.py](../test_fisch.py), [test_sizes.py](../test_sizes.py), [test_recast.py](../test_recast.py), [test_appraise.py](../test_appraise.py) and [test_words.py](../test_words.py), with `recast.npz`, `appraise.npz`, `footage.npz`, `catch-1.jpg` to `catch-4.jpg` and `idle-hotbar.png`. `footage.npz` is only on kana's PC, because it holds pictures from videos. Without it, the tests that need it are skipped.

## Traps

- Some file names are put together in the code (`f'catch-{i}.jpg'`), so searching for a name can miss a use.
- Reels are read as if the track were 780 px wide. `zoom` converts to the real size.
- The reel, hotbar, texts and SHAKE each have their own size on a PC. Measure them, never derive them from the window.
- Pictures carry the time they were taken (`tick`, `seen`). Clicks act later by `Controller.delay`.
- The app runs OpenCV and numpy on one thread. More doubled the work without being faster.
