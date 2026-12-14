# DraftCompass source register

**Status:** Phase A draft. Every source is **Pending #8** until Rob approves it, and every right below is unverified until checked against the provider's own dated terms for that dataset or endpoint. This register records what was found and does not grant permission to use any source.

Rob, December 9, 2026: DraftCompass may be for personal use or commercialized ([#37 decision 6](https://github.com/rstevens26/DraftCompass/issues/37#issuecomment-7572416125)). Each source is therefore checked for three separate rights:

- **Commercial use:** the data may be used in a product that is sold.
- **Redistribution:** provider data may ship inside a released app or data pack.
- **Owner-side fetch:** each user's copy of the app may download the data itself.

Each right is marked **Allowed**, **Not allowed**, or **Unknown**. "Allowed" requires a dated, linked term that says so. A swappable adapter keeps the option to switch providers. It does not establish permission for any current use, including owner-side fetching.

## How to read the register

- **Source ID** is used in `source_file.source_id` and `stat_dataset` ([contract.md](contract.md#33-source_file)).
- **Terms** links to a dated entry under Shared terms. Terms must be checked again before any release.
- Any value not yet backed by dated evidence is marked **Unknown**.

## Shared terms

| Terms ID | Applies to | Evidence | Checked |
| --- | --- | --- | --- |
| T-nflverse | nflverse release assets below | Repository license is **CC-BY 4.0**, verified by Codex in [LICENSE.md at `66d3046`](https://github.com/nflverse/nflverse-data/blob/66d3046c51f5b547c6e52253da6b074c48c13e68/LICENSE.md#section-2--scope). It permits sharing covered material if it is attributed and modifications are marked. The release descriptions do not say whether every asset and its upstream inputs fall under that license | December 9, 2026 ET (Codex, PR 40) |
| T-dp | DynastyProcess data | Repository license is **GPL-3.0**, verified by Codex in [LICENSE at `666c7e1`](https://github.com/dynastyprocess/data/blob/666c7e1eb6706943175cec5c13495d1c830cf028/LICENSE). How it applies to the crosswalk data file is not settled | December 9, 2026 ET (Codex, PR 40) |
| T-ffc | Fantasy Football Calculator ADP API | [Help page](https://help.fantasyfootballcalculator.com/article/42-adp-rest-api), dated July 17, 2018: free for personal and commercial use, attribution requested ("a link or mention of some kind"), do not call too often, data updates daily. The current site terms have not been read | December 10, 2026 (Claude) |
| T-sleeper | Sleeper API | [docs.sleeper.com](https://docs.sleeper.com/): free for non-commercial use; commercial use requires contacting Sleeper; stay under 1,000 calls per minute; call `/players/nfl` at most about once a day; attribution for trending data | December 10, 2026 (Claude), from a copy dated 2026-12-09 |

## Register

Approval for every entry: **Pending** [#8](https://github.com/rstevens26/DraftCompass/issues/8), with the matching decision in [#37 section 8](https://github.com/rstevens26/DraftCompass/issues/37) noted.

| Source ID | Supplies | Endpoint | Terms | Commercial use | Redistribution | Owner-side fetch | Attribution | Refresh | Adapter | Approval |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nflverse.players` | Player directory, GSIS and some cross-platform IDs | [`players` release](https://github.com/nflverse/nflverse-data/releases/tag/players) | T-nflverse | **Unknown.** The repository license allows it, but coverage of this asset is unconfirmed | **Unknown**, same reason | **Unknown.** No fetch terms found | CC-BY 4.0 attribution to nflverse, with modifications marked. Exact wording Unknown | Unknown. Check the release notes | Yes | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8) · #37 decision 3 |
| `nflverse.stats_player_week` | Weekly player stats, the source for `player_game_stat` | [`stats_player` release](https://github.com/nflverse/nflverse-data/releases/tag/stats_player) | T-nflverse | **Unknown**, as above | **Unknown** | **Unknown** | As above | Weekly in season (to confirm). Corrections arrive as new datasets | Yes | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8) · #37 decision 3. The mockup uses it within #8's review-only scope |
| `nflverse.stats_team_week` | Team totals for DST lines | [`stats_team` release](https://github.com/nflverse/nflverse-data/releases/tag/stats_team) | T-nflverse | **Unknown** | **Unknown** | **Unknown** | As above | As above | Yes | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8) · #37 decision 3 |
| `dynastyprocess.playerids` | Cross-platform ID crosswalk (nflverse serves it as `ff_playerids`) | [`db_playerids.csv`](https://github.com/dynastyprocess/data) | T-dp | **Unknown.** Copyleft terms need review before any commercial use | **Unknown.** GPL-3.0 redistribution conditions could reach a shipped pack | **Unknown** | Unknown | Unknown. The repository says an automated script maintains it | Yes. Fallback: build mappings from `nflverse.players` and platform IDs | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8). **Flag for Rob:** copyleft license |
| `ffc.adp` | ADP by format, team count, and year (JSON) | `https://fantasyfootballcalculator.com/api/v1/adp/{format}?teams={n}&year={yyyy}` | T-ffc | **Unknown.** The 2018 page says allowed; the current terms are unread | **Unknown.** Not addressed | **Unknown.** No numeric rate limit | A link to fantasyfootballcalculator.com (2018 page). Current wording Unknown | Daily (2018 page) | Yes | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8) · #37 decision 4 (recommended) |
| `sleeper.api` | League settings, draft order, picks, traded picks, player IDs | `GET /v1/draft/<id>`, `/v1/draft/<id>/picks`, `/v1/draft/<id>/traded_picks`, `/v1/players/nfl` | T-sleeper | **Not allowed** without a Sleeper license | **Unknown** | **Unknown** for a commercial product. Rob's personal use appears to be non-commercial | Required for trending data only | Players: at most daily. Drafts: on demand | Yes. Relevant only if the league drafts on Sleeper (#37 decision 5) | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8) |
| `colair.beergoats_adp_2026` | The archived 116-player ADP list used in `design/pick-01.html` | Upstream: `ffc.adp`, 12-team PPR, fetched August 21–22, 2026 | T-ffc | As `ffc.adp` | As `ffc.adp` | Not applicable (archived) | As `ffc.adp` | None (frozen) | Not applicable | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8). Local test fixture only |
| `mfl.api` | Owner's league settings and scoring rules | MyFantasyLeague exports `TYPE=league` and `TYPE=rules` | Public responses checked December 12, 2026 ET. Draft order and trades required authentication. License terms await review | **Unknown** | **Unknown** | **Unknown** | Unknown | Owner-initiated import | Yes | Pending [#8](https://github.com/rstevens26/DraftCompass/issues/8). [Phase C approval](https://github.com/rstevens26/DraftCompass/issues/45#issuecomment-7664926530) covers development for Rob’s league |

## Phase B.1 local development inputs

Rob approved these uses for local development under [#56](https://github.com/rstevens26/DraftCompass/issues/56). This does not resolve release use under #8. Raw files, provider packs, and play-level reports stay local.

| Source ID | Input and approved use | Terms and release status |
| --- | --- | --- |
| `nflverse.pbp` | 2025 play-by-play for the OPA/STPA ledger. [nflverse PBP release](https://github.com/nflverse/nflverse-data/releases/tag/pbp) | T-nflverse. Commercial use, redistribution, and release owner-side fetch pending #8. |
| `nflverse.schedule` | Published schedule and final scores for independent DST reconciliation and approximate weekly roster dates. [nflverse schedules release](https://github.com/nflverse/nflverse-data/releases/tag/schedules) | T-nflverse. Commercial use, redistribution, and release owner-side fetch pending #8. |
| `nflverse.roster_weekly` | Weekly roster observations matched by GSIS ID and dated by the last game of each week. [nflverse weekly rosters release](https://github.com/nflverse/nflverse-data/releases/tag/weekly_rosters) | T-nflverse. Commercial use, redistribution, and release owner-side fetch pending #8. |

## Not yet chosen

Projections, injury status, and depth-chart roles have no source yet. They are deferred until ranking moves beyond ADP (#13).
