# DraftCompass source register

**Status:** Phase A draft. Every source is **Pending #8** until Rob approves it, and every right below is unverified until checked against the provider's own dated terms for that dataset or endpoint. This register records what was found and does not grant permission to use any source.

Rob, December 9, 2026: DraftCompass may be for personal use or commercialized ([#37 decision 6](https://github.com/rstevens26/DraftCompass/issues/37#issuecomment-7572416125)). Each source is therefore checked for three separate rights:

- **Commercial use:** the data may be used in a product that is sold.
- **Redistribution:** provider data may ship inside a released app or data pack.
- **Owner-side fetch:** each user's copy of the app may download the data itself.

Each right is marked **Allowed**, **Not allowed**, or **Unknown**. "Allowed" requires a dated, linked term that says so. A swappable adapter keeps the option to switch providers. It does not establish permission for any current use, including owner-side fetching.

## How to read an entry

- **Source ID:** used in `source_file.source_id` and `stat_dataset` ([contract.md](contract.md#33-source_file)).
- **Checked:** the date DraftCompass last read the terms, and the date of the copy that was read. Terms must be checked again before a release.
- **Approval:** a link to Rob's ruling, or Pending #8.

## Register

### nflverse.players · player directory and IDs

| Field | Value |
| --- | --- |
| Supplies | Player names, positions, birth dates, GSIS IDs, and some cross-platform IDs |
| URL | https://github.com/nflverse/nflverse-data/releases (`players` release) |
| Terms found | Repository license listed as CC-BY 4.0 ([nflverse-data](https://github.com/nflverse/nflverse-data)). The full LICENSE.md text and any per-release exceptions were not read |
| Checked | 2026-12-10, from a copy of the README page dated 2026-10-21 |
| Commercial use | **Unknown.** CC-BY 4.0 allows it with attribution, but the license text and per-release scope are not yet confirmed |
| Redistribution | **Unknown**, for the same reason |
| Owner-side fetch | **Unknown.** Public GitHub release assets; no fetch terms found |
| Attribution | To be taken from LICENSE.md once read |
| Refresh | Daily or weekly during the season (from the release notes, to confirm) |
| Adapter | Yes |
| Approval | Pending #8 (#37 decision 3) |

### nflverse.stats_player_week · weekly player stats

| Field | Value |
| --- | --- |
| Supplies | Weekly player stat lines; the source for `player_game_stat` |
| URL | https://github.com/nflverse/nflverse-data/releases/tag/stats_player (already linked in the mockup) |
| Terms found | Same repository license as above |
| Checked | 2026-12-10, as above |
| Commercial use, redistribution, owner-side fetch | **Unknown**, as above |
| Refresh | Weekly during the season; check for corrections |
| Adapter | Yes |
| Approval | Pending #8. The mockup uses it under the review-only scope noted in #8 |

### nflverse.stats_team_week · weekly team stats

| Field | Value |
| --- | --- |
| Supplies | Team totals used for DST stat lines |
| URL | https://github.com/nflverse/nflverse-data/releases/tag/stats_team |
| Terms, rights, approval | As nflverse.stats_player_week |

### dynastyprocess.playerids · cross-platform ID crosswalk

| Field | Value |
| --- | --- |
| Supplies | Mapping between GSIS, Sleeper, ESPN, Yahoo, FantasyPros, MFL, and other IDs. nflverse serves it as `ff_playerids` |
| URL | https://github.com/dynastyprocess/data (`db_playerids.csv`) |
| Terms found | Repository license listed as **GPL-3.0** ([dynastyprocess/data](https://github.com/dynastyprocess/data)). The upstream origin of the IDs is not stated |
| Checked | 2026-12-10, from a copy of the page dated 2026-12-04 |
| Commercial use | **Unknown.** It is not clear how GPL-3.0 applies to a data file, and that needs review before any use in a sold product |
| Redistribution | **Unknown.** GPL-3.0 conditions on redistribution could reach a shipped pack |
| Owner-side fetch | **Unknown** |
| Adapter | Yes. Fallback: build mappings from nflverse.players and the draft platform's own IDs |
| Approval | Pending #8. **Flag for Rob:** this crosswalk carries a copyleft license, unlike the nflverse stats |

### ffc.adp · Fantasy Football Calculator ADP

| Field | Value |
| --- | --- |
| Supplies | ADP by scoring format, team count, and year, with JSON output; the source for `adp_snapshot` and `adp_entry` |
| URL | https://fantasyfootballcalculator.com/api/v1/adp/{format}?teams={n}&year={yyyy} ([help page](https://help.fantasyfootballcalculator.com/article/42-adp-rest-api)) |
| Terms found | The help page says the API is free for personal and commercial use, asks for attribution "in the form of a link or mention of some kind", and asks users not to call it too often. Data updates daily |
| Checked | 2026-12-10. The help page is dated July 17, 2018 |
| Commercial use | **Unknown.** The 2018 page says Allowed. Current site terms need checking before this can be marked Allowed |
| Redistribution | **Unknown.** The page does not address shipping the data inside a product |
| Owner-side fetch | **Unknown.** No numeric rate limit is published |
| Attribution | A link to fantasyfootballcalculator.com, pending current terms |
| Notes | Mock-draft ADP. The archived August 2026 fixture used in the mockup comes from this source (12-team PPR, fetched August 21–22, 2026, per Codex on #37) |
| Adapter | Yes |
| Approval | Pending #8 (#37 decision 4, recommended) |

### sleeper.api · Sleeper league, draft, and player API

| Field | Value |
| --- | --- |
| Supplies | League settings, draft order, picks, traded picks, and player IDs, for leagues hosted on Sleeper. Endpoints include `GET /v1/draft/<id>`, `/v1/draft/<id>/picks`, `/v1/draft/<id>/traded_picks`, and `/v1/players/nfl` |
| URL | https://docs.sleeper.com/ |
| Terms found | Free for non-commercial use; commercial use requires contacting Sleeper about licensing. Stay under 1,000 calls per minute. Call `/players/nfl` at most about once a day and store the result. Attribution requested for trending data |
| Checked | 2026-12-10, from a copy dated 2026-12-09 |
| Commercial use | **Not allowed** without a license from Sleeper |
| Redistribution | **Unknown.** Not addressed beyond the commercial-use term |
| Owner-side fetch | **Unknown** for a commercial product. For Rob's personal use it appears to fall under non-commercial use |
| Adapter | Yes. Relevant only if the league drafts on Sleeper (#37 decision 5) |
| Approval | Pending #8 |

### colair.beergoats_adp_2026 · archived ADP fixture

| Field | Value |
| --- | --- |
| Supplies | The 116-player August 2026 ADP list in `design/pick-01.html` |
| Origin | Fantasy Football Calculator, 12-team PPR, fetched August 21–22, 2026, archived in Colair |
| Rights | As ffc.adp. Its use outside the mockup stays Pending #8 |
| Use | Local test fixture only. Not committed as provider data beyond what the mockup already contains |

## Not yet chosen

Projections, injury status, and depth-chart roles have no source yet. They are deferred until ranking moves beyond ADP (#13).
