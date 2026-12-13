# Phase D advisor

The headless advisor reads a saved draft, its frozen league configuration and its pinned pack. It returns a deterministic board for Phase F to display. Computing the board leaves the workspace unchanged.

```shell
python -m draftcompass.advise --workspace /local/workspace.sqlite --draft draft-1 --pack /local/datapack.sqlite
python -m draftcompass.advise --workspace /local/workspace.sqlite --draft draft-1 --pack /local/datapack.sqlite --team CHI --position TE
python -m draftcompass.advise --workspace /local/workspace.sqlite --draft draft-1 --pack /local/datapack.sqlite --select dc-000123
```

Omit `--pack` to use the saved draft's pinned pack in the local data directory. Filters are optional. `--select` uses the stable `player_uid` from the board.

## Board fields

- `on_clock`, `owner_roster`, `next_owned_pick` and `after_seq` come from the replayed event log and the pinned traded order. The next owned pick is strictly after the current pick. `draft_complete`, `roster_full` and `empty_filter` are distinct states.
- `ranked` holds up to five legal players in snapshot ADP order, preserving overall source rank and source tie order. `ranked_count` counts the displayed choices and `further_ranked_count` counts remaining ranked matches. `unranked` and `unranked_count` cover legal players with no ADP for Other. The owner's roster can contain more players at a position than its starting lineup permits.
- `adp_snapshot` identifies the pack's market snapshot and its evidence. Availability uses `point-adp-band-v1`. At the next owned pick, the inclusive Toss-up band spans that pick ± the larger of three picks or 15% of that pick. Outside the band, lower ADP gives Likely gone and higher ADP gives Likely there. Players with no ADP or no later owner pick have no availability label. These labels use point ADP alone.
- `league_points` contains 2025 regular-season points under the frozen league rules, with `complete`, `partial` or `no_games` coverage. Totals are decimal strings. `null` means there is no scored total and `"0"` means zero points were scored. Team defenses can have partial totals when points-allowed inputs are missing.
- `selection.comparison` compares the selected player with the next ranked player at the same position within the active filters. It returns `no_comparison` when none qualifies. Comparison uses all ranked matches, including any beyond the five displayed rows.

## Acknowledge a displayed board

Record a display only when the caller explicitly acknowledges it. The headless CLI takes a fresh board snapshot and explicitly acknowledges it using `--record`. A UI should call `record_display` with the exact board it displayed and a caller-generated `shown_id`.

```shell
python -m draftcompass.advise --workspace /local/workspace.sqlite --draft draft-1 --pack /local/datapack.sqlite --record display-001
```

The first successful acknowledgment upgrades a Phase C workspace to schema version 2 and appends the exact canonical JSON, source versions, filter scope and event sequence in one transaction. Retrying that exact payload with the same ID succeeds without another row. Reusing an ID for different JSON returns `conflict`. A new acknowledgment anchored to an earlier event sequence returns `stale`. Rejected acknowledgments leave the database unchanged, and an acknowledgment does not advance the draft.
