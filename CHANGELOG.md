# Changelog

## v2026.12.24.2

- **Launch a table from the app:** `--launch --only "<table>"` starts it in VPX 10.9 (not through Popper) with the Unified install's settings folder; `--apply --launch` applies the DMD position and then starts the table, so you see the result at once. `--list` shows the table folders. A name that matches several tables starts nothing and lists the matches.

## v2026.12.24.1

- First build. Measures each table's `(ScoreView)` FullDMD media for the dark box where the DMD goes and proposes the DMD rectangle on the screen; dry run with a CSV report and preview pictures; `--apply` and `--undo` with a backup of every file; writes `ScoreView.DMD` in the table's `.ini` and the ScoreView entry of a PuP pack's `displays.pup`.
- Updates itself from GitHub (`--check-update`, `--update`), installed by `run_fitter.bat` before Python starts.
