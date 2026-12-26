<h1 align="center">VPX DMD Fitter</h1>

<p align="center">
  <strong>Put each table's DMD exactly where it should go, automagically!  (manually tweak if wanted). Check all at once, or one-by-one and everything in between. Made for 10.9's native FE and Pinup Popper ... FullDMD videos and image. </strong><br>
  A companion to the <a href="https://github.com/Ltek/vpx-migration-wizard">VPX Migration Wizard</a> and the <a href="https://github.com/Ltek/vpx-medialoop">MediaLoop</a> plugin.
</p>

<p align="center">
  <a href="https://github.com/Ltek/vpx-dmd-fitter/raw/release-files/vpx-dmd-fitter-latest.zip"><strong>⬇️ Download the Windows portable ZIP</strong></a> · no Python needed
</p>

---

## Why

FullDMD videos and images are all different: each draws its own dark box, in its own place and size, for the DMD. A position carried over from 10.8's `DmdDevice.ini` is only right when the screen and the media match what you had then, and many do not. The fitter assumes nothing about size or place. It measures each table's own `(ScoreView)` media and works out where the DMD goes.

## What it does

- Looks at each table's FullDMD video or image: the one its PuP pack shows on the DMD screen (from the pack's `screens.pup`), else `medias\(ScoreView) *`. When a table has both, you can choose which one is measured. It takes a few small frames with ffmpeg and keeps the darkest value of every pixel, so animated bits do not close the box.
- Finds the largest dark rectangle of DMD shape and checks how many of its sides are closed by a frame (4 is a clear box). When a logo or score digits inside the box cut it, it finds the lit frame around them instead.
- Puts the DMD over the whole box, scaled to your DMD screen (1280x720 by default). `--aspect 4` keeps a 4:1 DMD centered in the box instead; `--adjust T,R,B,L` moves every DMD's edges (pixels, + out), and the page lets you nudge each table.
- Writes it where the table reads it: `[Plugin.MediaLoop] ScoreView.DMD` in the table's own `.ini`, and the ScoreView entry of a PuP pack's `displays.pup`.
- A table with no FullDMD media, or no clear box, is listed and left alone.

## Safe by default

- **A dry run first.** You get a CSV report and one picture per table, with on the media:
  - **blue**: the 10.8 / Popper position (from 10.8's `DmdDevice.ini`)
  - **purple**: what VPX 10.9 uses now (the PuP pack's `displays.pup`, else `ScoreView.DMD` in the table's `.ini`)
  - **red**: the new DMD
  - **green / orange**: the box it found (a dark box / a frame)
- `--apply` writes. Every file is backed up into the table's `vpxwiz-backup` folder first, and written as a new file so a hardlink to 10.8 is never edited.
- `--undo` puts everything back.
- Only clear boxes are applied: a dark box closed on at least 3 sides (`--min-sides`), or a frame. `--force` takes the rest, after you checked their previews.

## Use

The ZIP holds one folder, `vpxfitter`. Copy it to the vPin (for example to `C:\vPinball\vpxfitter`) and double-click **`run_fitter.bat`**: a page opens in your browser.

1. Check **Folders and options** (they are filled in by themselves; each says whether it was found).
2. **Scan New** (or **Scan All**). Nothing is changed. Each table gets a row with its preview and positions. Scan New measures only tables that are new or whose FullDMD media changed since the last scan; Scan All measures every table again. **Show Scanned** shows the tables measured before, without measuring. Tables you fixed with this app are under the **Fixed** filter; **Edited** / **Not edited** and the text box narrow the list.
3. A table with a PuP pack and a `medias` video has a **Measure** choice: Automatic (the PuP pack, when it draws the DMD screen), PuP pack or medias folder. A pack with several files on the DMD screen also has a **File** choice. Changing either measures that table again.
4. Look at **Need a look** first. Tick the tables whose red box is right; the clear ones are ticked already.
5. Not right? **Click the picture**: it opens large. Drag the red box to move it, drag an edge to push or pull that side, or drag outside it to draw a new one; or use the arrow keys (Ctrl + arrows to resize), − / + per edge, and **Center horizontally / vertically**. **Detect again** tries another way to find the box. Everything is saved for that table. To move every table's edges, use **Move every DMD's edges out by** under Folders and options.
6. **Apply ticked** (or **Apply** on one table's row), then **Launch** to see it in VPX 10.9 (in the large picture, **Apply & launch** does both). **Undo ticked** puts the old files back.
7. **Download results (ZIP)** gives you the pictures and the report in one file. To send only the tables that need a look, tick them and use **Troubleshooting ZIP (ticked)** (or **Troubleshooting ZIP** in a table's large picture): a few hundred KB per table.

The app has no window of its own: the page is the app. **Stop** at the top stops it, and it also stops by itself a few minutes after you close the page. **Update & restart** shows up at the top when there is a newer version. To troubleshoot, start `run_fitter_console.bat` instead: it shows what the app prints (otherwise in `vpxfitter.log`).

### Command line

The same, without the page. Open a Command Prompt in the folder (in **PowerShell**, Windows Terminal's default, type `.\run_fitter.bat` instead of `run_fitter.bat`):

```
run_fitter.bat --only "Cirqus"            dry run for the tables whose folder name has "Cirqus"
run_fitter.bat --only "Cirqus" --apply
run_fitter.bat --new                      dry run for the new or changed tables
run_fitter.bat                            (with no option: the page)
run_fitter.bat --apply                    every table with a clear box
run_fitter.bat --undo
run_fitter.bat --list                     the table folders (with --only, just the matches)
run_fitter.bat --launch --only "Cirqus"   start that table in VPX 10.9 to look at it
run_fitter.bat --only "Cirqus" --apply --launch    apply, then start it
```

`--launch` starts the one table you name with VPX 10.9 the way Popper's launch script does (the Unified install's settings folder, `-LessCPUThreads`, `-play`). Popper itself does not start. It looks for VPX in the folder above `--tables` (`--vpx-root` to change).

It needs **ffmpeg**, and finds it by itself: `tools\ffmpeg.exe` next to the app, `PATH`, then a search of the vPin's folders (PinUP Popper installs a copy under `PinUPSystem`). It prints which one it uses; give `--ffmpeg <path>` to choose another.

By default it reads `C:\vPinball\VPinballX\Tables` (`--tables` to change) and a 1280x720 DMD screen (`--screen`).

## Updates

The page shows **Update & restart** when GitHub has a newer version. From the command line: `run_fitter.bat --check-update`, and `--update` downloads it and installs it the next time you start `run_fitter.bat` (the files it replaces are kept in `_previous\last`).

## Status

Early. The measuring is tested on made-up pictures; check the preview pictures before you apply, and tell me about any media it gets wrong.

## Credits

MIT licensed. Made by [LTek](https://github.com/Ltek).
