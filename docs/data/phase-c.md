# League configuration and draft replay

Phase C uses the same Python 3.12 install as [Phase B](phase-b.md). The local workspace defaults to `workspace.sqlite` in `DRAFTCOMPASS_DATA_DIR`. The league and draft commands accept `--workspace PATH` before the subcommand. Keep workspaces, populated configs, raw MFL responses, and scoring exports outside Git.

## Import a league configuration

The [BeerGoats rules file](beergoats-rules.json) contains the approved scoring, lineup and capacity fields. Start with a local copy and supply the fields below.

| Field | Value |
| --- | --- |
| `league_id`, `league_name` | Stable local identity and display name |
| `platform`, `platform_league_id` | Provider identity, or omit both |
| `season`, `rounds` | Integer season and number of rounds |
| `teams` | Array of objects with `team_id`, `name`, optional `owner_label`, and `is_me` true for exactly one team |
| `snake_order` | Team IDs in original first-round slot order |
| `trades` | Array of objects with an overall `pick` and its current owner ID `to`. Include the final owner once for each traded pick |
| `draft_positions`, `lineup`, `scoring_rules`, and `formulas` | Rules of the league. See [the rules file](beergoats-rules.json) and [contract §6](contract.md#6-league-configuration) |
| `active_roster_size`, `ir_slots`, `starter_total`, and `offense_starter_total` | Local capacity and starter totals |

Run `python -m draftcompass.league import-config /local/league.json`. The command returns the frozen config ID and its semantic digest. Reimporting identical content returns the same ID.

The alternative one-time import reads approved MFL league settings and rule exports. Supply your owner-verified order JSON with `rounds`, `snake_order` and `trades`. MFL does not expose draft order or trades anonymously for this league.

```text
python -m draftcompass.league import-mfl --season 2026 --league LEAGUE_ID --owner-team TEAM_ID --order /local/order.json
```

Pass `--responses /local/mfl-capture` to read local `league.json` and `rules.json` files instead of fetching them. A provider error body is reported even if its HTTP status is 200. Separately reported roster limits are informational until their draft-time meaning is confirmed. The importer does not read live picks.

## Start, confirm and recover

```text
python -m draftcompass.draft new --config CONFIG_ID --pack /local/datapack.sqlite --draft practice-1 --kind practice
python -m draftcompass.draft show --draft practice-1 --pack /local/datapack.sqlite
python -m draftcompass.draft confirm --draft practice-1 --pack /local/datapack.sqlite --submission-id confirm-1 --expected-seq 0 --pick 1 --team TEAM_ID --player PLAYER_UID
python -m draftcompass.draft replay --draft practice-1 --pack /local/datapack.sqlite
```

Use the next pick, owner and last sequence returned by `show` to make a confirmation. Use a new submission ID for a new action. For a lost response, retry the original action with the same ID and fields. If the pack is installed under the usual `packs/` directory, later commands can omit `--pack`.

Use `correct` with the same flags as `confirm` and add `--target-seq` for the effective event being replaced. It changes only that pick's player. Use `undo` for the highest effective pick, also supplying `--target-seq`. Omit `--player` for undo. Both write a new event and preserve the earlier one.

To reopen a saved draft elsewhere, copy the workspace plus the exact pinned pack and run `replay`. A missing or different pack causes an actionable error. Exit codes follow Phase B.

## Score from a pinned pack

`python -m draftcompass.league score --config CONFIG_ID --pack /local/datapack.sqlite --season 2025 --output /local/new-score-report.json` writes detailed per-game and season points plus missing-input and bounds warnings. The command prints aggregate coverage. Use `--season-type POST` to score postseason games separately. Phase B does not provide the two BeerGoats defensive points-allowed inputs, so real team-defense scores are partial.
