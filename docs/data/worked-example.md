# Worked example

**Status:** Phase A draft. Every number here was calculated by hand. Codex recomputes them independently in review ([#38](https://github.com/rstevens26/DraftCompass/issues/38)).

This example is fully synthetic. The teams, players, and games are invented, so the 32-team validation check ([contract.md §10](contract.md#10-build-validation)) does not apply to it. It shows the contract working on a small case. It does **not** replace the Phase 1 fixture, which checks traded owners at picks 8, 16, 33, 52, 64, and 69 of a 12-team draft and the full board after each accepted pick. That fixture belongs to Phase C.

## 1. Reference data

### Entities

| player_uid | kind | display_name | position | Stats? |
| --- | --- | --- | --- | --- |
| dc-900001 | player | Synth Quarterback | QB | Yes |
| dc-900002 | player | Synth Runner | RB | Yes |
| dc-900003 | player | Synth Receiver | WR | Yes. Changes team between games |
| dst-SYB | team_defense | Synth B Defense | DST | Yes |
| dc-900004 | player | Synth Rookie Back | RB | No games |
| dc-900005 | player | Synth Rookie Wideout | WR | No games |

### Games

| game_id | season | season_type | week | Teams |
| --- | --- | --- | --- | --- |
| synthetic:2025_01_SYA_SYB | 2025 | REG | 1 | SYA vs SYB |
| synthetic:2025_02_SYB_SYA | 2025 | REG | 2 | SYB vs SYA |

### `player_game_stat` rows (dataset `synthetic.week@000000000001`)

| player_uid | game | team | opponent | stat_code | value |
| --- | --- | --- | --- | --- | --- |
| dc-900001 | wk 1 | SYA | SYB | pass_td | 2.00 |
| dc-900001 | wk 1 | SYA | SYB | rush_att | 5.00 |
| dc-900001 | wk 2 | SYA | SYB | pass_td | 1.00 |
| dc-900001 | wk 2 | SYA | SYB | rush_att | 3.00 |
| dc-900002 | wk 1 | SYA | SYB | rush_att | 18.00 |
| dc-900002 | wk 1 | SYA | SYB | rec | 3.00 |
| dc-900002 | wk 1 | SYA | SYB | targets | 4.00 |
| dc-900002 | wk 2 | SYA | SYB | rush_att | 22.00 |
| dc-900002 | wk 2 | SYA | SYB | rec | 5.00 |
| dc-900002 | wk 2 | SYA | SYB | targets | 6.00 |
| dc-900003 | wk 1 | **SYA** | SYB | targets | 9.00 |
| dc-900003 | wk 1 | **SYA** | SYB | rec | 6.00 |
| dc-900003 | wk 1 | **SYA** | SYB | rush_att | 1.00 |
| dc-900003 | wk 2 | **SYB** | SYA | targets | 7.00 |
| dc-900003 | wk 2 | **SYB** | SYA | rec | 5.00 |
| dst-SYB | wk 1 | SYB | SYA | def_sack | 3.00 |
| dst-SYB | wk 1 | SYB | SYA | def_int | 1.00 |
| dst-SYB | wk 1 | SYB | SYA | pts_allowed | 17.00 |
| dst-SYB | wk 2 | SYB | SYA | def_sack | 2.00 |
| dst-SYB | wk 2 | SYB | SYA | def_int | 0.00 |
| dst-SYB | wk 2 | SYB | SYA | pts_allowed | 24.00 |

Each row's team is the team for that game. Synth Receiver's two games stay on two different teams and are never merged.

### Season totals (REG, summable stats only)

| player_uid | Totals |
| --- | --- |
| dc-900001 | pass_td 3, rush_att 8 |
| dc-900002 | rush_att 40, rec 8, targets 10 |
| dc-900003 | targets 16, rec 11, rush_att 1 |
| dst-SYB | def_sack 5, def_int 1. **No `pts_allowed` total**, because it is not summable |

## 2. Scoring with the recorded BeerGoats rules

Only the five recorded rules from [contract.md §6.1](contract.md#61-scoring-rules) are applied: pass TD 5; RB reception 0.5; RB carry 0.25; WR/TE reception 1; WR/TE target 0.25. Every result is **partial**, because yardage, other TDs, turnovers, kicking, and DST values are Open (#37 decision 8).

| player_uid | Week 1 | Week 2 | Total | Not scored (no recorded rule) |
| --- | --- | --- | --- | --- |
| dc-900001 QB | 2 × 5 = **10.00** | 1 × 5 = **5.00** | **15.00** partial | rush_att (the carry rule is RB only) |
| dc-900002 RB | 18 × 0.25 + 3 × 0.5 = 4.50 + 1.50 = **6.00** | 22 × 0.25 + 5 × 0.5 = 5.50 + 2.50 = **8.00** | **14.00** partial | targets (the target rule is WR/TE only) |
| dc-900003 WR | 6 × 1 + 9 × 0.25 = 6.00 + 2.25 = **8.25** | 5 × 1 + 7 × 0.25 = 5.00 + 1.75 = **6.75** | **15.00** partial | rush_att |
| dst-SYB | **0.00** | **0.00** | **0.00** partial | def_sack, def_int, pts_allowed (all DST rules Open) |
| dc-900004, dc-900005 | none | none | none | No games. Shown as "no games", not as 0 |

The scoring report for this example lists, as uncovered: `rush_att` for QB and WR, `targets` for RB, and `def_sack`, `def_int`, and `pts_allowed` for DST.

## 3. League and draft order

| Setting | Value |
| --- | --- |
| Teams | T1 Alpha, T2 Bravo, T3 Charlie (`is_me`) |
| Rounds | 2, snake |
| Trade | Pick 5 (round 2, originally T2) traded to T1 |

| overall_pick | round | round_slot | original_team_id | current_team_id |
| --- | --- | --- | --- | --- |
| 1 | 1 | 1 | T1 | T1 |
| 2 | 1 | 2 | T2 | T2 |
| 3 | 1 | 3 | T3 | T3 |
| 4 | 2 | 3 | T3 | T3 |
| 5 | 2 | 2 | T2 | **T1** |
| 6 | 2 | 1 | T1 | T1 |

## 4. Draft, step by step

Each confirmation is (`submission_id`, expected pick, expected last seq, team, player). All four fields after the ID form the payload hash. Rules from [contract.md §7.3](contract.md#73-confirming-a-pick).

**Start.** On the clock: pick 1 (T1). Last seq: 0. All rosters empty. Available: all six.

| Step | Submission | Outcome | Events written | Last seq | On the clock after |
| --- | --- | --- | --- | --- | --- |
| 1 | sub-01: pick 1, seq 0, T1, dc-900002 | accepted, seq 1 | 1 | 1 | Pick 2 (T2) |
| 2 | sub-02: pick 2, seq 1, T2, dc-900003 | accepted, seq 2 | 1 | 2 | Pick 3 (T3) |
| 3 | sub-03: pick 3, seq 2, T3, **dc-900002** | rejected: `already_drafted` | 0 | 2 | Pick 3 (T3), unchanged |
| 4 | sub-04: pick 3, seq 2, T3, dc-900001 | accepted, seq 3 | 1 | 3 | Pick 4 (T3) |
| 5 | **sub-04 again**, same payload | returns "accepted, seq 3" | 0 | 3 | Pick 4 (T3), unchanged |
| 6 | **sub-04 again**, player changed to dc-900004 | rejected: `conflict` | 0 | 3 | Pick 4 (T3), unchanged |
| 7 | sub-05: pick 4, seq 3, T3, dst-SYB | accepted, seq 4 | 1 | 4 | Pick 5 (T1, traded) |
| 8 | sub-06: pick 5, seq 4, **T2**, dc-900005 | rejected: `wrong_owner` | 0 | 4 | Pick 5 (T1), unchanged |
| 9 | sub-07: pick 5, seq 4, T1, dc-900005 | accepted, seq 5 | 1 | 5 | Pick 6 (T1) |
| 10 | sub-08: pick 6, seq 5, T1, dc-900004 | accepted, seq 6 | 1 | 6 | None, draft complete |

Notes:

- Rejected steps 3, 6, and 8 write nothing to the workspace (contract §7.3 invariant). Step 6 is a `conflict` because the stored event for sub-04 has a different payload hash.
- Step 8 shows that pick 5's owner comes from `current_team_id`.
- **Stale example.** After step 9, a fresh sub-09 sent as (pick 6, expected seq 4, T1, dc-900004) is rejected with `stale`, because the last seq is 5. It writes nothing. Reusing sub-07 with a changed expected seq would instead be a `conflict`, because sub-07 is already accepted with a different payload. Neither attempt is part of the step table above.

### Board after each step

| After step | T1 Alpha | T2 Bravo | T3 Charlie | Available |
| --- | --- | --- | --- | --- |
| Start | none | none | none | 900001, 900002, 900003, SYB, 900004, 900005 |
| 1 | RB 900002 | none | none | 900001, 900003, SYB, 900004, 900005 |
| 2 | RB 900002 | WR 900003 | none | 900001, SYB, 900004, 900005 |
| 3 | unchanged | unchanged | unchanged | unchanged |
| 4 | RB 900002 | WR 900003 | QB 900001 | SYB, 900004, 900005 |
| 5, 6 | unchanged | unchanged | unchanged | unchanged |
| 7 | RB 900002 | WR 900003 | QB 900001, DST SYB | 900004, 900005 |
| 8 | unchanged | unchanged | unchanged | unchanged |
| 9 | RB 900002, WR 900005 | WR 900003 | QB 900001, DST SYB | 900004 |
| 10 | RB 900002, WR 900005, RB 900004 | WR 900003 | QB 900001, DST SYB | none |

(IDs shortened: `900002` is `dc-900002`, `SYB` is `dst-SYB`.)

### Final tables

`draft_event`: six rows, seq 1 to 6, with submissions sub-01, sub-02, sub-04, sub-05, sub-07, and sub-08.

No other workspace rows are written. Rejected submissions sub-03 and sub-06 leave no trace, and each `draft_event` row stores the `payload_hash` of its four-field payload.

### Restart

Closing and reopening the workspace, then replaying seq 1 to 6 on an empty board, gives the board after step 10 exactly. Replay first checks the pack against `draft.pack_digest` ([contract.md §7.2](contract.md#72-opening-a-draft)).
