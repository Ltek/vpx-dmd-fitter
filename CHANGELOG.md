# Changelog

## v2026.12.26.22

- **The PuP pack's FullDMD media is measured.** When a table's PuP pack draws the DMD screen (its FullDMD screen, else its DMD screen, in `screens.pup`), that is what VPX 10.9 shows, so the fitter now measures the pack's own file (for example `TRON-NEON\PuPAlphas\TRON_FullDMD.png`) and not `medias\(ScoreView) *`. Before, a table like Tron Neon got a box measured on its Popper video, which VPX never shows. Tables without such a pack are measured as before. Those that have one are measured again by the next Scan New.
- **Measure:** a table with both a PuP pack and a `medias` video can choose which one is measured (Automatic, PuP pack, medias folder). A pack that shows several files on the DMD screen also gets a **File** choice. The choice is kept for the table and measures it again at once. The table shows which media was measured.
- **Show Scanned** next to Scan All: shows the tables measured before, as they were measured, without measuring anything, and how many are not measured yet.
- **Edited** / **Not edited** and a text box above the table list narrow it (by table name or media); the counts follow them, and Tick all shown ticks only what is shown.
- A table's row has **Apply** (just this table) next to **Launch**, instead of Apply & launch. The large picture keeps Apply & launch.

## v2026.12.24.21

- **Fixed: Deadpool's neon frame was missed.** A small framed shape inside the box (the logo) was found first and stopped the search before the white frame round it was looked for. The frame searches for a grey or bright inside now all run, and the largest frame wins. Deadpool: 56,408,1172,268 (was 240,328,820,332), with Automatic and with "a white frame round a bright inside". Because the measuring changed, the next Scan New measures every table once.
- **Check for update** at the top of the page looks on GitHub at once (before, only when the page was loaded); **Update & restart** shows up when there is a newer version.
- **Save ZIPs to a folder:** under Folders and options, **Save ZIPs to this folder** (for example `C:\vPinball`). When it is set, Download results and the troubleshooting ZIPs are written there and the page says where; empty, they go to your browser's Downloads as before. It is remembered (`dmd-fitter-settings.json` next to the app).

## v2026.12.24.20

- **Troubleshooting ZIP** for just the tables that need a look: **Troubleshooting ZIP (ticked)** under the table list, or **Troubleshooting ZIP** in a table's large picture. It holds, per table, the grey samples the box is measured on (darkest and brightest), the plain and the marked picture, its report row and its own settings, plus the app's version and options: a few hundred KB per table instead of the whole folder.
- **Make it 4:1** in the large picture: the new DMD becomes 4:1 (a 128 x 32 DMD), keeping its width and center.

## v2026.12.24.19

- **No command window**, like the VPX Migration Wizard: `run_fitter.bat` (no options) starts the app without a window, and the page in the browser is the app. **Stop** at the top of the page stops it (it also stops by itself a few minutes after the page is closed). What it prints goes to `vpxfitter.log` next to it; if the page cannot start, a message box says why.
- `run_fitter_console.bat` runs it in a window instead, to troubleshoot. Command-line options (`--apply`, `--update`, ...) run in the window as before.

## v2026.12.24.18

- **Flickering frames are found (Deadpool).** The box is measured on a few moments of the video. Dark insides are still found on the darkest of them (something moving through the box does not cut it), but frame lines are now found on the brightest: a neon frame that flickers was dark in one moment, so only the white letters inside it were left and taken as the frame. Because the measuring changed, the next Scan New measures every table once.
- The results ZIP's `sample\` now also holds `<table>.max.png`, the brightest picture the frame lines are found on.

## v2026.12.24.17

- **Scan New skips the tables you fixed.** A table this app applied, still at that position, and whose video or picture did not change since, is not measured again: it shows as Fixed straight away. Each Apply now also records the media's name, size and time in the table's `vpxwiz-backup\dmd-fitter.json`.
- **Older Apply records are migrated:** one made before this version (without the media) counts as unchanged when the table is still at the position the app wrote, and gets the media's details written into it, once.
- Scan New saves what it measured every 10 tables, so a scan that is stopped keeps its work.

## v2026.12.24.16

- **Choose the color of each box** in a table's large picture, next to its checkbox: the new DMD, 10.8 / Popper, VPX now, the dark box found and a frame found. Pick one that stands out (a red DMD box disappears on a red neon frame). The colors are remembered and used everywhere on the page.
- **Download results (ZIP)** now also holds `sample\`: the small grey picture each table is measured on, exactly, so a review can check the detection on what the app really sees.

## v2026.12.24.15

- **Chips in the table list:**
  - **✓ Applied <date>** (green): this app wrote the table's position, and it is still that one. These tables are under the **Fixed** filter and not ticked.
  - **Applied <date>, changed since** (yellow): this app wrote a position once, but it is different now (changed by hand, or by another tool).
  - **Edited** (blue): you nudged it, placed it by hand, chose a detection method or Use current setting.
- Where it comes from: every Apply is recorded in the table's `vpxwiz-backup\dmd-fitter.json`, so the chips are there in every later session too.

## v2026.12.24.14

- **Scan New and Scan All.** The app now remembers what each table's FullDMD media measured (`dmd-fitter-cache.json` next to the app, with the media's name, size and time). **Scan New** measures only tables that are new or whose video or picture changed; the others keep their measurement (no ffmpeg), while their current VPX and 10.8 / Popper positions are read again. **Scan All** measures every table again. A new version of the measuring makes Scan New measure everything once. Command line: `--new`.
- **Tables fixed earlier are known:** a table whose position is still the one this app last wrote (its `vpxwiz-backup` log) says "fixed earlier (applied by this app, <date>)", is not ticked, and is listed under **Fixed**.
- Tables whose measurement was kept show **unchanged**.

## v2026.12.24.13

- **Use current setting: VPX / Popper**, for each table (in the list and in the large picture): for a video without a frame, where the position you have now is right. VPX keeps its position as it is; Popper uses the 10.8 / Popper one. Drawing or dragging the box clears it.
- **Pictures in color** (a frame of the video), and a **Brighten** slider (1x to 10x, remembered) for dark videos where the box is hard to see. The box is still measured on the grey version.
- **Better detection:**
  - A thin white frame round a grey inside, with a dark strip above it (Defender).
  - A dim, rounded frame on a black picture, the black above it as dark as inside (Spiderman, Thundercats, The A-Team).
  - A frame that also takes in a lit part of the picture next to the dark box now gives way to the dark box (Daredevil).
  - On the same 168 media: 124 tables with a clear box (120 before); the known-good tables did not move.
- **Fixed: scanning a bright, busy picture could take minutes** (every row looked like a frame line at the lower brightness levels); each picture is now measured in about a second at most, and a test makes sure it stays so.

## v2026.12.24.12

- **Fixed: Update & restart hung on "Installing ... and starting again".** The restart now works the way the VPX Migration Wizard's does: a helper in its own (minimised) window waits for the app and for the window running `run_fitter.bat` to close, copies the new files in (the replaced ones go to `_previous\last`; if the copy fails, they are put back), and starts the app again on the same port; the page reloads by itself. Every step is written to `vpxfitter-update.log` in the app's folder. If the app is not back within 90 seconds, the page says so.

## v2026.12.24.11

- **Show or hide each box in the large picture:** the box found, 10.8 / Popper, VPX now, and the new DMD each have a checkbox. By default only the new DMD (red) shows, so its lines are easy to see; your choice is remembered. The small pictures in the list still show all of them.
- **Better detection on dark pictures:**
  - A dim grey frame on a dark picture is found, so the DMD no longer runs up into the dark area above it.
  - A frame now wins over a larger dark area that is not closed (Predator: a dark strip above the framed box was taken before).
  - On the same 168 media: 120 tables with a clear box (116 before); the known-good tables did not move.
- The pictures in `dmd-fitter-preview\base` are now plain (the page draws every box on them); the ones zipped for a review still have every box drawn.
- README: in PowerShell, start it as `.\run_fitter.bat`.

## v2026.12.24.10

- **Fixed: the page did nothing in 2026.12.24.9** (the folders stayed empty and Scan did not react): its script stopped at start, because the new popup code ran before a helper it uses was defined. Every build now runs the page's script in a stand-in browser first (`tools/page-test.mjs`): it must start, fill in the settings and send a scan, or the build stops.
- The page's title bar shows the LTek logo to the left of **VPX DMD Fitter** (it links to LTek on GitHub) and the version right after the title.

## v2026.12.24.9

- **Place the DMD by hand in the large picture** (click a table's picture):
  - **Drag the red box** to move it; **drag one edge** to push or pull just that side; **drag outside it** to draw a new box. It works for tables where no box was found too.
  - **Arrow keys** move it 1 px (Shift: 10 px); **Ctrl + arrows** make it wider / narrower, taller / shorter.
  - **Center horizontally** and **Center vertically** on the video, separately.
  - **Back to the detected box** undoes all of it for that table.
  - A box placed by hand is used exactly as placed (the all-tables edge setting does not move it); the per-edge − / + still nudge it. It is saved for the table (`dmd-fitter-adjust.json`) and kept by later scans.
- **Detect again, one table, another way:** Automatic, the dark box, a frame (dark inside, a logo or digits allowed), or a white frame round a bright inside. The choice is saved for that table.
- **Better frame finding:** a frame whose line is broken by a figure or a light standing in front of it is found (JP's IT, Rambo); a frame whose sides glow less than its top and bottom is found. On the same 168 media, 116 tables now have a clear box (107 before); the known-good tables did not move.

## v2026.12.24.8

- **Adjust each edge yourself, and see it at once.**
  - **Move every DMD's edges out by** Top / Right / Bottom / Left (pixels; negative moves an edge in), for all tables (replaces Grow; `--adjust T,R,B,L` on the command line, `--grow` still adds to all four).
  - **Nudge one table** the same way, under its picture, or **click the picture** to open it large with − / + buttons per edge (Shift+click: 5 px), Reset, Apply, and Apply & launch. The red box moves as you change a number; each table's nudge is saved (`dmd-fitter-adjust.json` next to the app) and used by Apply. VPX shows it after Apply, the next time the table starts.
- **Download results (ZIP)** on the page: the pictures with the red DMD as it is now, and the report, in one file to upload for a review.
- **The report (`dmd-fitter-report.csv`) is written into `dmd-fitter-preview`**, by the page's scan too (it wrote none before), with the fitted box, the adjustments and the new position. The pictures the page shows without the red box are in `dmd-fitter-preview\base`.

## v2026.12.24.7

- **A page in the browser.** `run_fitter.bat` with no options opens it (the command line still works with options).
  - **Folders and options** filled in by themselves, each marked found or not: the Tables folder, 10.8's `DmdDevice.ini`, the DMD screen's top-left, ffmpeg; the screen size, **Make every DMD larger by**, **Keep the DMD 4:1**, **Also tick tables that need a look**.
  - **Scan all tables** (or only those with a name) in the background, with a progress bar. It changes nothing.
  - **Tables**, one row each: the preview (blue 10.8 / Popper, purple VPX now, red new), the three positions, the method and why. Filters: Need a look, Clear boxes, Applied, Already right, No box. The clear ones start ticked.
  - **Apply ticked**, **Undo ticked**, and **Launch** on every row (VPX 10.9, not through Popper).
  - **Update & restart**: one button when a newer version is out; the page reloads by itself.
- The page only listens on this PC (127.0.0.1) and every action carries the page's token. The app stops by itself a few minutes after the page is closed (never during a scan).

## v2026.12.24.6

- **The current settings are shown, in the window, the report and the preview:**
  - **10.8 / Popper** (blue): the position VPX 10.8 used when Popper started the table, from 10.8's `DmdDevice.ini` (the table's ROM section, else `[virtualdmd]`), on the DMD screen. The ROM comes from the table's PuP pack folder or its `pinmame\roms`. `DmdDevice.ini` is found next to the VPX install (`--dmddevice` to choose it), the DMD screen's top-left from `VPinballX.ini`'s `ScoreViewDisplay` (`--dmd-origin X,Y`).
  - **VPX 10.9 now** (purple): the PuP pack's `displays.pup` when the table has one (that is the one VPX uses), else `ScoreView.DMD` in the table's `.ini`.
  - The new DMD stays red, the box found green (dark box) or orange (frame).
- Previews are twice as large (640 x 360).

## v2026.12.24.5

From the first run on a real cabinet (175 tables):

- **The DMD fills the box by default.** The 4:1 shape inside the box made most DMDs too small; the measured box matched a hand-tuned position within 2 pixels. `--aspect 4` keeps the old behaviour; `--grow N` makes every DMD N pixels larger on each side (negative: smaller).
- **Frames are found too**, so a logo or score digits drawn inside the box (24, Ghostbusters, F-14, Inspector Gadget) no longer cut it: the inside of the lit frame is used. A white frame round a bright, moving inside is found as well, but only applied with `--force`.
- **A frame with a double line or rounded corners counts as closed.** Before, only 37 of 175 tables were applied; on the same media about 120 now are.
- **Still images (.png, .jpg) are read.** All 12 "ffmpeg could not read the media" were pictures: a seek past their only frame gave nothing.
- The report has a **method** column (dark box, frame, frame-lit); the preview draws a frame in orange.

## v2026.12.24.4

- **The ZIP holds one folder, `vpxfitter`**, so you can copy it to the drive as it is (for example to `C:\vPinball\vpxfitter`). Before, the folder was named after the version. Updates work the same.

## v2026.12.24.3

- **It searches for ffmpeg itself.** After `--ffmpeg`, the `tools` folder and PATH, it now searches the vPin's folders (`PinUPSystem` and the folder above the VPX install, where PinUP Popper puts its copy; then `C:\vPinball`, `C:\ffmpeg`, `C:\Tools` and the program folders), skipping the big table and media folders. It says which one it uses, and stops with a clear message when there is none.
- **It shows what it is doing at once**: the version, the ffmpeg it found, and `[n/N] <table>` for every table. Before, nothing showed until every table was done, so the window looked stuck.
- ffmpeg no longer reads the console (`-nostdin`), which could stall it when it was started from the batch file.

## v2026.12.24.2

- **Launch a table from the app:** `--launch --only "<table>"` starts it in VPX 10.9 (not through Popper) with the Unified install's settings folder; `--apply --launch` applies the DMD position and then starts the table, so you see the result at once. `--list` shows the table folders. A name that matches several tables starts nothing and lists the matches.

## v2026.12.24.1

- First build. Measures each table's `(ScoreView)` FullDMD media for the dark box where the DMD goes and proposes the DMD rectangle on the screen; dry run with a CSV report and preview pictures; `--apply` and `--undo` with a backup of every file; writes `ScoreView.DMD` in the table's `.ini` and the ScoreView entry of a PuP pack's `displays.pup`.
- Updates itself from GitHub (`--check-update`, `--update`), installed by `run_fitter.bat` before Python starts.
