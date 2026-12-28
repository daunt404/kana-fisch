# kana macro

A fishing macro for the Roblox game **Fisch**, for 64-bit Windows. It casts, shakes, reels and casts again.

**Made by kana ([daunt404](https://github.com/daunt404)).** Free and open source.

<img src="docs/app.png" alt="The kana macro window" width="420">

## Get it

1. Download the ZIP from [Releases](https://github.com/daunt404/kana-fisch/releases/latest).
2. Extract the whole ZIP.
3. Open `kana macro.exe`.

It tells you when there is an update. Updating keeps your settings.

## Start fishing

1. Put your rod in **slot 1** and face open water.
2. Keep Roblox visible, with chat and menus closed.
3. Press **F8** in Roblox to start and **F10** to stop.

## What it does

| Part | What the macro does |
|---|---|
| **Fishing** | Casts, presses SHAKE, follows the fish and casts again after a catch. |
| **Rods** | Recognizes many reel designs by itself. **Scan reel** learns one it doesn't know. |
| **Minigames** | Black Fairy's Soul Judgement, the Oppressor's parry and Pinion's Aria's falling notes. |
| **Appraising** | Appraises the fish in your hand until it gets a mutation you picked. Every try costs C$. |
| **Slow PCs** | Made to stay light on weak laptops. |

## If something is wrong

- **The bar goes past the fish:** press **F3** a few times. If it turns back too early, press **F2**.
- **A minigame press comes too early or late:** change **Press later by** in the Minigames tab.
- **It doesn't work on your PC:** click **Report a problem**. It asks before it sends anything.

The [full guide](docs/guide.md) explains every tab and setting.

## Using the code

You may use, change and share it, but **you must credit kana**. If you share your own version, keep the credit in the code and the app, say that you changed it, and share your code too. The rules are in [LICENSE](LICENSE) (GNU GPL 3.0) and [NOTICE](NOTICE).

To run it from the code, install Python 3.10 or newer with Tk, then:

```powershell
python -m pip install -r requirements.txt
```

Open `Start Fisch.cmd` after that. Copies you build yourself keep problem reports on the PC instead of sending them.

| Folder | What is in it |
|---|---|
| [src](src) | the macro |
| [tests](tests) | checks that it still works |
| [docs](docs) | the guide, [what each file does](docs/CONTEXT.md), [past problems](docs/lessons.md) and [how to publish](docs/RELEASE.md) |

The rod list and much of the reel artwork come from [Fischipedia](https://fischipedia.org) and the [Fisch Wiki](https://fisch.wiki).
