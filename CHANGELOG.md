# Changelog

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
