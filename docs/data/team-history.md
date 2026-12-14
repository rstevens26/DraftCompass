# Dated NFL team history

Phase B.1b optionally adds dated weekly roster observations to a local reference pack. ADP-ranked players still use the snapshot team, and game statistics keep their recorded teams. A player without ADP can show a roster team with its season, week and approximate date. The team stays unknown when there is no qualifying evidence at the pack's cutoff.

Rob approved the pinned schedule's last game date for each season, week and game type as the approximate date for that week's roster observations. The date is a week-ending estimate of the observation, not a claim about when the weekly roster file was published. The report and advisor preserve `date_basis = week_last_game`. A week with no completed game date is reported and cannot supply a team. [Decision record](https://github.com/rstevens26/DraftCompass/issues/56#issuecomment-7684464331)

## Build an enriched pack

```shell
python -m draftcompass.data import-team-history --weekly-rosters /local/roster_weekly_2025.csv --schedule /local/games.csv
python -m draftcompass.data build --manifest /local/history-build.json --roster-as-of 2025-12-30
```

Insert the returned `roster_weekly` and `dst_schedule` IDs into the build manifest before running the second command. An explicit date can also be pinned with `roster_as_of` in that manifest. When a pinned ADP `observed_at` timestamp exists, its UTC date is the default. The archived August 2026 ADP provides no such timestamp, so its team-history build needs the explicit cutoff. The raw files and reports stay local under the private development scope approved in Issue #56. Team history works with or without the separate DST scoring enrichment.

Intervals use merged DraftCompass IDs and close on a recorded switch, release or other status that leaves the team unknown. Same-team observations continue across byes. Conflicting effective teams on the same date block publication. A last-known team expires at the end of its season. Historical observations remain available in the pack after expiry, but a new draft does not display those expired teams as current.
