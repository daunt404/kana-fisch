# Publishing kana macro

The ZIP is a portable 64-bit Windows build. It includes Python and the tracker’s libraries. Extract the whole ZIP and open `kana macro.exe`. Personal profiles and settings are stored in `rods.json` beside the executable.

1. Increase `VERSION` in `src/updater.py` (the last number for fixes, the middle one for new features, the first for a full rework; the numbers after it go back to 0) and describe the version in `src/changes.py`. The macro shows that once after the update.
2. Check that `src/report_link.py` is there, or the app can't send reports. Run the build command below in the environment that has PyInstaller and the tracker’s dependencies installed.
3. In `daunt404/kana-fisch`, create a release with the matching `v` version tag. Attach both the Windows ZIP and `manifest.json` from the `release` folder. Publish them together and make the release the latest.
4. Save it once to the local Git history (one save per version, never pushed): `kana macro <version>, as published`.
5. Put the same code on GitHub: copy what `git archive HEAD` gives into a clone of `daunt404/kana-fisch`, commit and push there. Never push this folder's own Git history. Search the copy for `webhooks/` first.
6. Open a copy of the previous release and use **Check for updates**. Confirm that it reopens and retains its settings.

```powershell
python -B src/build_release.py --feed https://github.com/daunt404/kana-fisch/releases/latest/download/manifest.json
```

The manifest indexes individual files inside the ZIP. The tracker compares their SHA-256 hashes to local files, requests the compressed ranges for changed files, and verifies them before installing. Keep the ZIP filename and contents as generated so those ranges stay valid.
