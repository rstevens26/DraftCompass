# DST points allowed

Phase B.1a can add offensive points allowed (OPA) and special-teams points allowed (STPA) to a reference pack. The existing BeerGoats rules score the sum per game. The scoring config does not change. Older packs remain valid and report partial DST points when these inputs are absent.

## Build from private, pinned inputs

Rob approved nflverse 2025 play-by-play and the nflverse schedule for private local development and final-score reconciliation under [Issue #56](https://github.com/rstevens26/DraftCompass/issues/56). Keep the raw files, built packs and play-level reports local. Owner-side release use and redistribution remain open in [Issue #8](https://github.com/rstevens26/DraftCompass/issues/8).

```shell
python -m draftcompass.data import-dst --play-by-play /local/play_by_play_2025.csv.gz --schedule /local/games.csv
```

Copy the returned `dst_pbp` and `dst_schedule` input IDs into a copy of your Phase B build manifest, then run `python -m draftcompass.data build --manifest /local/dst-build.json`. Both IDs are required for enrichment. Leaving both out builds the old pack with the same canonical identity. A new enriched pack has a different digest and cannot replace the pinned pack of an existing draft.

## Evidence and scoring

The local build report contains the scoring-event ledger and aggregates for regular season and postseason. Play identity uses game, play and scoring team. The feed's row order supplies chronological order. A conversion follows the scoring touchdown category. Successful field goals and pass or rush touchdowns and their conversions count in OPA. Ordinary punt and kickoff returns and their conversions count in STPA. Defensive scores, blocked-kick and other recovery returns, safeties, defensive returns during a try, and offensive touchdowns outside the passing and rushing categories are identified separately. The local pilot checks the written MFL rule against play evidence. Direct parity with MFL's per-game scoring is still unverified.

Publication of the local pack requires every scoring change to be classified, game totals to agree with the independently published schedule, and team-game coverage to match the pinned weekly team input. Only a fully classified game can supply a zero. Season points are complete only when the scorer has every component required by the frozen league config. The derived dataset identity pins both raw SHA-256 values and the classification policy version.
