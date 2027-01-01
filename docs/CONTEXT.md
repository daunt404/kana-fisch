# Map of the code: what each file does and what a change hits

Look up the file you want to change, then open only that file and the ones under "Also check". Run the tests afterwards.

## How one look at the game travels

[fisch.py](../src/fisch.py) (window) starts [desktop.py](../src/desktop.py) `run`/`play` (the loop). Each look: a picture, [hook.py](../src/hook.py) (has a reel begun?), [tracker.py](../src/tracker.py) `Tracker` with [scanner.py](../src/scanner.py) (where are the bar and the fish?), [fishing.py](../src/fishing.py) `Fishing.step` (which state, hold or release?), and back to `desktop.Mouse`.

## Files

| File | Job | Also check when you change it |
|---|---|---|
| [fisch.py](../src/fisch.py) | window, tabs, settings, hotkeys, updates | new setting: `Settings` in [fishing.py](../src/fishing.py) |
| [desktop.py](../src/desktop.py) | the loop, pictures of the window or screen, mouse, Enter for SHAKE | nearly everything meets in `play`: read it before adding a step |
| [duplicate.py](../src/duplicate.py) | fast pictures of the screen, for PCs where the window looks blank | [desktop.py](../src/desktop.py) `Capture`, [problem.py](../src/problem.py) |
| [fishing.py](../src/fishing.py) | settings and states: cast, wait, reel, recast | how a reel ends: `ReelPresence` in [hook.py](../src/hook.py), `Caption` and `CatchNotice` in [tracker.py](../src/tracker.py) |
| [hook.py](../src/hook.py) | notices that a reel begins or is over, measures the reel's size, falling notes | [blade.py](../src/blade.py), [oppressor.py](../src/oppressor.py) and [migu.py](../src/migu.py) (`guitar`) |
| [tracker.py](../src/tracker.py) | `Tracker` (reads a reel), `Controller` (steers), `ShakeFinder`, `Caption`, `CatchNotice` | steering: also the notes, the parry and the dodging, which use `Controller` |
| [scanner.py](../src/scanner.py) | finds the track and picks the right reader for the rod | [profiles.py](../src/profiles.py), [shape.py](../src/shape.py), [blade.py](../src/blade.py), [oppressor.py](../src/oppressor.py), [migu.py](../src/migu.py) |
| [profiles.py](../src/profiles.py) | rod list, notes on rods, matching by real artwork | `reel-art.npz`, `rod_catalog.json` |
| [shape.py](../src/shape.py) | finds the bar by its two ends when the artwork doesn't match | every rod without its own reader |
| [occlusion.py](../src/occlusion.py) | keeps following while an effect covers the reel | reels with slashes and teeth |
| [blade.py](../src/blade.py) | reader for the Black Fairy | [judgement.py](../src/judgement.py), `blade-reel.npz` |
| [judgement.py](../src/judgement.py) | times the Black Fairy's knife | `strike` in [desktop.py](../src/desktop.py) |
| [oppressor.py](../src/oppressor.py) | reader for the Oppressor, and its parry | `strike` in [desktop.py](../src/desktop.py), `oppressor-reel.npz` |
| [migu.py](../src/migu.py) | reader for MiguRod in each skin, its slashes (`Slashes`, `Escape`) and counterattack | `strike` in [desktop.py](../src/desktop.py), `Controller.dodge` in [tracker.py](../src/tracker.py), `migu-reel.npz` |
| [lullaby.py](../src/lullaby.py) | reader for the Lullaby, when its metronome is on a mark (`Metronome`), steering with few presses (`steer`) | `Controller.step_on_marks` in [tracker.py](../src/tracker.py), `lullaby-reel.npz` |
| [castbound.py](../src/castbound.py) | reader for Castbound in its default and Christmas look | `Scanner.own` in [scanner.py](../src/scanner.py), `castbound-reel.npz` |
| [remembrance.py](../src/remembrance.py) | reader for Remembrance in both modes, and where to `aim` so that the dark fish stays out. Its `Reading.fish` is that aim, not the white fish | `Scanner.own` in [scanner.py](../src/scanner.py) |
| [hotbar.py](../src/hotbar.py) | reads slot 1: is the rod in hand? `HotbarMemory` learns how the hotbar looks, for unknown fonts | equipping and the end of a reel in [desktop.py](../src/desktop.py) |
| [appraise.py](../src/appraise.py) | appraises the held fish until a chosen mutation; the list of mutations | the tab in [fisch.py](../src/fisch.py), `Mouse` in [desktop.py](../src/desktop.py) |
| [words.py](../src/words.py) | reads text with Windows' own reader, finds known names in it | [appraise.py](../src/appraise.py) |
| [guides.py](../src/guides.py) | arrows over the game, messages on screen | the picture in the window in [fisch.py](../src/fisch.py) |
| [calibrate.py](../src/calibrate.py) | F6: select a reel by hand | `profile_from_frame` in [tracker.py](../src/tracker.py) |
| [problem.py](../src/problem.py) | "Report a problem": pictures, states, sending | `report_link.py`, the private link: never push it |
| [updater.py](../src/updater.py) | `VERSION`, checks and downloads updates | `KanaUpdate.cs`, which swaps the files |
| [changes.py](../src/changes.py) | what is new in each version, shown after an update | one entry per version, a test insists |
| [build_release.py](../src/build_release.py) | builds the ZIP and the manifest | a new data file must be added to `DATA` |

Tests: [test_fisch.py](../tests/test_fisch.py), [test_sizes.py](../tests/test_sizes.py), [test_recast.py](../tests/test_recast.py), [test_appraise.py](../tests/test_appraise.py), [test_words.py](../tests/test_words.py), [test_migu.py](../tests/test_migu.py), [test_lullaby.py](../tests/test_lullaby.py), [test_castbound.py](../tests/test_castbound.py) and [test_remembrance.py](../tests/test_remembrance.py), with `recast.npz`, `appraise.npz`, `appraise-others.npz`, `footage.npz`, `migu.npz`, `migu-run.npz` and `lullaby-run.npz` (positions only), `lullaby.npz`, `castbound.npz`, `remembrance.npz`, `catch-1.jpg` to `catch-4.jpg` and `idle-hotbar.png`. `footage.npz`, `migu.npz`, `lullaby.npz`, `castbound.npz`, `remembrance.npz` and `appraise-others.npz` are only on kana's PC, because they hold pictures from videos. Without them, the tests that need them are skipped.

## Traps

- Some file names are put together in the code (`f'catch-{i}.jpg'`), so searching for a name can miss a use.
- Reels are read as if the track were 780 px wide. `zoom` converts to the real size.
- The reel, hotbar, texts and SHAKE each have their own size on a PC. Measure them, never derive them from the window.
- Pictures carry the time they were taken (`tick`, `seen`). Clicks act later by `Controller.delay`.
- The app runs OpenCV and numpy on one thread. More doubled the work without being faster.
