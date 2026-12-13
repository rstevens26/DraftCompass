# Build a reference data pack

The Phase B commands use Python 3.12 and SQLite. Install from the repository with `python -m pip install .`. Run the synthetic checks with `python -m pip install ".[test]"` and `python -m pytest`.

## Choose a local data directory

On Windows the default is `%LOCALAPPDATA%\DraftCompass`. On Linux it is `$XDG_DATA_HOME/draftcompass` or `~/.local/share/draftcompass`. Set `DRAFTCOMPASS_DATA_DIR` to use a different local directory. Keep this directory and any outputs outside the Git checkout.

## Pin the sources and registry

1. Run `python -m draftcompass.data fetch nflverse`. The command prints the IDs of the pinned player directory and the seven-asset selection's weekly and summary inputs.
2. Run `python -m draftcompass.data import-archive /path/to/authorized-august-adp.md`. Use the authorized archived Fantasy Football Calculator table. The command prints the `adp` input ID. The archive's first local import time is recorded separately from the exact source times, which are unknown.
3. Put the resulting IDs and `"season": 2025` into a local JSON manifest. The source selection keys are:

   | Key | Source asset |
   | --- | --- |
   | `player_directory` | `players.csv` |
   | `player_week` | `stats_player_week_2025.csv` |
   | `team_week` | `stats_team_week_2025.csv` |
   | `player_reg` | `stats_player_reg_2025.csv` |
   | `player_post` | `stats_player_post_2025.csv` |
   | `team_reg` | `stats_team_reg_2025.csv` |
   | `team_post` | `stats_team_post_2025.csv` |
   | `adp` | Approved August 2026 archive |

4. Run `python -m draftcompass.data register --manifest /path/to/selection.json`. The output's `registry` object contains the SHA-256 versions for players, aliases, and merges. Add that object to the manifest before building.

If an identity is unresolved, verify the candidate in the pinned directory and pass a reviewed local `--aliases` CSV with columns `alias,position,gsis_id`. A local `--merges` CSV has columns `old_uid,merged_into`. These files and the real registry stay local. The registry can be backed up with `python -m draftcompass.data backup-registry --output /path/to/new-backup-directory`. To restore on another machine, copy the backup's `current.json` and `versions/` to the local data directory's `registry/` folder before registering additional players. Preserve the registry and the raw-cache manifest together with the raw files and packs for repeatable rebuilds.

## Build and export

- `python -m draftcompass.data build --manifest /path/to/selection.json` writes a verified SQLite pack and local Markdown and JSON reports. To report a source correction, pin a previous weekly input as `previous_player_week` or `previous_team_week` in that same manifest. REG and POST are reconciled independently. Rows with no attributed player are counted separately. Team points allowed and player team-history intervals are absent from these assets, so the build leaves those facts absent. A second build of identical content verifies and reuses the existing immutable pack.
- `python -m draftcompass.data export-mockup --pack /path/to/datapack.sqlite --output /path/to/new-player-pool.json --match-archived-mockup` reproduces the archived sample cutoff with original ranks and order. Omit the comparison flag to export the full snapshot. The command writes a new JSON file.
- `python -m draftcompass.data fetch ffc` checks the live endpoint separately. The live adapter requires an explicit observation timestamp before it can build a live snapshot. The archive can build the first reference pack and is ineligible for historical evaluation.

Commands exit with 0 on success, 2 for a validation failure, 3 for a missing input, 4 for a network failure, or 5 for another error. Build validation failures print the location of the local diagnostics. An interrupted build may leave a `.partial` file. It is outside the set of published packs.
