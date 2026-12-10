# DraftCompass data contract

**Status:** Phase A draft for review. Plan approved by Rob on [#38](https://github.com/rstevens26/DraftCompass/issues/38#issuecomment-7572541951) at Revision 2. Architecture approved on [#37](https://github.com/rstevens26/DraftCompass/issues/37#issuecomment-7571832223), decision 1. This document is the specification that Phase B (reference pack) and Phase C (league rules and replay) are built from. Nothing here is implemented yet.

Items marked **Proposed** depend on a decision Rob has not made yet. Items marked **Open** are not decided and must not be filled in by assumption.

Contents: [1 Data kinds](#1-data-kinds-and-where-they-live) · [2 Conventions](#2-conventions) · [3 Reference data](#3-reference-data-pack) · [4 Identity](#4-player-identity) · [5 Pack digest](#5-pack-manifest-and-digest) · [6 League configuration](#6-league-configuration) · [7 Draft events](#7-draft-events-and-replay) · [8 Derived results](#8-derived-results) · [9 Historical replay](#9-historical-replay-and-adp-eligibility) · [10 Validation](#10-build-validation) · [11 Open items](#11-open-items) · [12 Traceability](#12-traceability)

## 1. Data kinds and where they live

| Kind | Examples | Writer | Store | Mutable? |
| --- | --- | --- | --- | --- |
| Raw source files | nflverse CSVs, ADP JSON | `fetch` | Local raw cache plus `manifest.json` | Never edited; new versions are new files |
| Reference data | Players, IDs, stats, ADP | `build` | `datapack-<pack_id>.sqlite` (**Proposed**, #37 decision 2) | Immutable once built |
| Identity registry | DraftCompass player IDs | `register`, through a reviewed pull request | `data/registry/players.csv` in Git | Append-only by review |
| Manual overrides | Name aliases, team aliases | People, through a reviewed pull request | `data/registry/*.csv` in Git | By review |
| League configuration | Roster slots, scoring, draft order | Owner | `workspace.sqlite` (**Proposed**) | Versioned; a used version is frozen |
| Draft events | Confirmed picks | Owner, through the app | `workspace.sqlite` | Append-only |
| Derived results | Board, scored points, labels | Computed | Memory, or a cache keyed by its inputs | Disposable |

Real provider data is not committed to Git unless #37 decision 7 and the source's terms allow it ([sources.md](sources.md)). The registry CSVs hold DraftCompass's own IDs and the external IDs needed to resolve them.

## 2. Conventions

- **Types.** `text` is UTF-8, NFC-normalized. `int` is a 64-bit integer. `dec(p)` is a decimal stored as text with exactly `p` digits after the point (for example ADP `dec(2)` = `"12.60"`), so no value depends on floating point. `ts` is an ISO 8601 UTC timestamp with a `Z` suffix and second precision. `date` is `YYYY-MM-DD`. `bool` is `0` or `1`.
- **Null rule.** A column is NOT NULL unless the tables below mark it *nullable*. An unknown value is null, never `0` or `""`.
- **Keys.** **PK** is the primary key. **UQ** is a unique constraint. **FK** is a reference. A reference into a pack from the workspace is a *cross-file reference* (section 7.2) and is checked by the application, not by the database.
- **Codes.** Positions: `QB`, `RB`, `WR`, `TE`, `K`, `DST`. NFL team codes follow nflverse's current codes (`LAR`, not `LA`); every other spelling goes through `team_alias`.
- **Source-qualified IDs** are written `<source>:<id>`, for example `nflverse:2025_01_DAL_PHI`, so IDs from different sources never collide.

## 3. Reference data (pack)

Every table in this section lives in one pack. The pack's own identity is in `data_pack`.

### 3.1 `data_pack`

| Column | Type | Notes |
| --- | --- | --- |
| pack_id | text **PK** | `dp-<first 12 hex of digest>` |
| digest | text | SHA-256 hex of the canonical form (section 5) |
| contract_version | text | Version of this document, for example `1` |
| builder_version | text | Version of the build tool |
| built_at | ts | Excluded from the digest |

### 3.2 `pack_input` (the manifest)

| Column | Type | Notes |
| --- | --- | --- |
| pack_id | text **FK** | |
| input_kind | text | `stat_dataset`, `adp_snapshot`, `registry`, `alias_overrides` |
| input_id | text | `dataset_id`, `snapshot_id`, or the Git blob SHA of the registry or override file |
| | | **PK** (pack_id, input_kind, input_id) |

### 3.3 `source_file`

One row per raw file the build read.

| Column | Type | Notes |
| --- | --- | --- |
| file_sha256 | text **PK** | Hash of the raw bytes |
| source_id | text | Key into [sources.md](sources.md), for example `nflverse.stats_player_week` |
| url | text | Where it was fetched |
| retrieved_at | ts | Excluded from the digest (section 5) |
| license_ref | text | Section anchor in sources.md |
| byte_count | int | |

### 3.4 `player`

| Column | Type | Notes |
| --- | --- | --- |
| player_uid | text **PK** | From the registry (section 4). Never reassigned |
| kind | text | `player` or `team_defense` |
| display_name | text | |
| position | text | Primary fantasy position |
| birth_date | date *nullable* | |
| rookie_season | int *nullable* | |
| nfl_team | text *nullable* | For `team_defense` only: the team it represents |

A team defense is a draftable entity with `kind = team_defense` and `player_uid = dst-<TEAM>`, for example `dst-PHI`.

### 3.5 `player_external_id`

| Column | Type | Notes |
| --- | --- | --- |
| player_uid | text **FK** | |
| source | text | `gsis`, `sleeper`, `espn`, `yahoo`, `fantasypros`, `mfl`, `ffc`, … |
| external_id | text | |
| | | **PK** (source, external_id) · **UQ** (player_uid, source) |

### 3.6 `player_alias`

| Column | Type | Notes |
| --- | --- | --- |
| player_uid | text **FK** | |
| alias | text | As written by the source |
| alias_norm | text | Section 4.3. For lookup only |
| origin | text | `registry`, `override`, or a `source_id` |
| | | **PK** (player_uid, alias) |

`alias_norm` is not unique, because two players can share a normalized name.

### 3.7 `nfl_team` and `team_alias`

| `nfl_team` column | Type | Notes |
| --- | --- | --- |
| team | text **PK** | Current code |
| name | text | |

| `team_alias` column | Type | Notes |
| --- | --- | --- |
| alias | text **PK** | For example `LA`, `JAC`, `OAK` |
| team | text **FK** | |

### 3.8 `player_team`

| Column | Type | Notes |
| --- | --- | --- |
| player_uid | text **FK** | |
| team | text **FK** | |
| valid_from | date | |
| valid_to | date *nullable* | Null means current |
| source_id | text | |
| | | **PK** (player_uid, valid_from) |

Spans for one player may not overlap. A stat row's team (3.11) and an ADP entry's team (3.13) are kept as recorded by their sources and never overwritten from this table.

### 3.9 `stat_definition`

| Column | Type | Notes |
| --- | --- | --- |
| stat_code | text **PK** | For example `pass_td`, `rush_att`, `rec`, `targets`, `def_sack`, `pts_allowed` |
| label | text | |
| unit | text | `count`, `yards`, `points` |
| summable | bool | Whether a season value may be the sum of game values. `pts_allowed` is `0` because tiered rules score each game |
| entity_kind | text | `player` or `team_defense` |

### 3.10 `stat_dataset`

| Column | Type | Notes |
| --- | --- | --- |
| dataset_id | text **PK** | `<source_id>@<file_sha256 first 12>` |
| source_id | text | |
| season | int | |
| file_sha256 | text **FK** | |

A source correction arrives as a new file and therefore a new `dataset_id`. The build report lists every value that differs from the previous dataset for the same source and season.

### 3.11 `player_game_stat`

| Column | Type | Notes |
| --- | --- | --- |
| dataset_id | text **FK** | |
| player_uid | text **FK** | A player or a `dst-` entity |
| game_id | text | Source-qualified, for example `nflverse:2025_01_DAL_PHI` |
| season | int | |
| season_type | text | `REG` or `POST` |
| week | int | |
| team | text **FK** | Team for this game, as recorded |
| opponent | text **FK** | |
| stat_code | text **FK** | |
| value | dec(2) | |
| | | **PK** (dataset_id, player_uid, game_id, stat_code) |

Season values are derived only for `summable = 1` stats, filtered by `season_type`. Regular season and postseason are never combined unless a scoring rule asks for it.

### 3.12 `adp_snapshot`

| Column | Type | Notes |
| --- | --- | --- |
| snapshot_id | text **PK** | `<source_id>@<file_sha256 first 12>` |
| source_id | text | |
| platform | text *nullable* | Platform the drafts came from, if the source says |
| scoring_format | text | As the source names it, for example `ppr` |
| team_count | int | |
| observed_at | ts | The time the source says the ADP describes |
| window_start, window_end | date *nullable* | Collection window, if published |
| retrieved_at | ts | When DraftCompass fetched it. Included in the digest (section 5) |
| sample_size | int *nullable* | |
| file_sha256 | text **FK** | |

### 3.13 `adp_entry`

| Column | Type | Notes |
| --- | --- | --- |
| snapshot_id | text **FK** | |
| player_uid | text **FK** | |
| source_rank | int | |
| adp | dec(2) | |
| adp_min, adp_max | dec(2) *nullable* | |
| adp_stdev | dec(2) *nullable* | |
| times_drafted | int *nullable* | |
| src_player_ref | text *nullable* | Source-qualified player ID, if any |
| src_name, src_team, src_position | text | Exactly as received |
| | | **PK** (snapshot_id, player_uid) · **UQ** (snapshot_id, source_rank) |

## 4. Player identity

### 4.1 Registry file

`data/registry/players.csv`, committed to Git. Columns: `player_uid, kind, display_name, position, birth_date, gsis_id, sleeper_id, created_in`. `created_in` is the pull request number that added the row.

`player_uid` format: `dc-` followed by six digits, allocated sequentially (`dc-000001`). Team defenses use `dst-<TEAM>`.

### 4.2 Operations

| Operation | Reads | Writes | On an unknown player |
| --- | --- | --- | --- |
| `register` | Raw cache, registry | A proposed registry change, for review in a pull request | Proposes a new row with candidate matches listed. Allocates the next ID |
| `build` | Raw cache, registry, overrides | A new pack only | **Fails.** The report lists each unresolved record and its candidates |
| `fetch` | Network | Raw cache and manifest | Not applicable |

- `build` never writes the registry. A cache-only rebuild, a repeat rebuild, and a failed build all leave it unchanged.
- Two parallel `register` runs both propose the next sequential ID. Git surfaces this as a merge conflict, and the second pull request is regenerated. No ID is reused.
- An ID is never deleted, reassigned, or reused. A duplicate discovered later is merged by adding a `merged_into` row to `data/registry/merges.csv`. The old ID stays valid for replaying old drafts.

### 4.3 Resolution order and name normalization

A source record resolves, in order, by:

1. A source-qualified external ID found in `player_external_id`.
2. An explicit row in `data/registry/aliases.csv`.
3. Normalized name plus position, only if exactly one player matches. Team and birth date break ties only if the result is still exactly one.

Zero matches or more than one match fails the build. A normalized name never identifies a player on its own.

Normalization: NFC, lowercase, strip `.` `'` `’` `,`, collapse whitespace, drop a trailing suffix in {`jr`, `sr`, `ii`, `iii`, `iv`, `v`}. Examples from PR #29: "James Cook III" → `james cook`, "Kenneth Walker" and "Kenneth Walker III" → `kenneth walker`, "A.J. Brown" → `aj brown`, "Ja'Marr Chase" → `jamarr chase`.

## 5. Pack manifest and digest

The digest makes an identical rebuild from the same cache give the same `pack_id`, on any operating system.

**Canonical form.** UTF-8 JSON Lines, built as follows:

1. Tables in this order: `pack_input`, `source_file`, `nfl_team`, `team_alias`, `player`, `player_external_id`, `player_alias`, `player_team`, `stat_definition`, `stat_dataset`, `player_game_stat`, `adp_snapshot`, `adp_entry`.
2. For each table, one line `{"table":"<name>"}`, then one line per row sorted by primary key, comparing text by Unicode code point.
3. Each row is a JSON array of its values in the column order in section 3.
4. Values: `text`, `dec`, `ts`, and `date` as JSON strings. `int` and `bool` as JSON integers. Null as JSON `null`. No floats.
5. JSON is written with no spaces, `\n` line endings, and non-ASCII characters unescaped.

**Excluded:** `data_pack` itself (its digest would be circular, and `built_at` varies), `source_file.retrieved_at`, file paths, the SQLite file layout, and page order. **Included:** every other column, including `adp_snapshot.retrieved_at`. That value is fixed for a cached file, so rebuilds stay reproducible, and section 9 depends on it.

`digest = sha256(canonical bytes)`, written as lowercase hex.

**Build atomicity.** Build to `datapack-<tmp>.sqlite.partial`, close every handle, compute and verify the digest, then rename to `datapack-<pack_id>.sqlite`. Reopen the result read-only (`mode=ro` URI). An interrupted build leaves only a `.partial` file, which is ignored and may be deleted. Use Python's standard `sqlite3` module and `pathlib` paths (**Proposed**, #37 decision 2).

## 6. League configuration

All tables live in the workspace. A `league_config_version` is frozen as soon as any `draft` references it. Editing it creates a new version.

| Table | Columns (key **bold**) | Notes |
| --- | --- | --- |
| `league` | **league_id**, name, platform *nullable*, platform_league_id *nullable* | Platform is Open (#37 decision 5) |
| `league_config_version` | **version_id**, league_id, season, team_count, created_at | |
| `fantasy_team` | **(version_id, team_id)**, name, owner_label, is_me | Exactly one `is_me = 1` per version |
| `roster_slot` | **(version_id, slot)**, count, eligible_positions, counts_toward_active | `eligible_positions` is a sorted, comma-separated list, for example FLEX = `RB,TE,WR` |
| `scoring_rule` | **(version_id, rule_id)**, stat_code, rule_type, positions, params | Section 6.1 |
| `draft_slot_order` | **(version_id, overall_pick)**, round, round_slot, original_team_id, current_team_id | Section 6.2 |

### 6.1 Scoring rules

`positions` is a sorted, comma-separated list, or `*` for all. `params` is canonical JSON.

| rule_type | params | Meaning |
| --- | --- | --- |
| `per_unit` | `{"points":"0.25"}` | `points × value`, per game |
| `threshold_bonus` | `{"at_least":"100","points":"3"}` | Award `points` once in any game where value ≥ `at_least` |
| `tiered` | `{"tiers":[["0","0","10"],["1","6","7"],…]}` | Each tier is [min, max, points] for the game value, both ends inclusive. The last tier's max may be `null` |

Points are computed per game and then summed. A rule on a non-summable stat must be `threshold_bonus` or `tiered`.

**BeerGoats rules as recorded** ([PROJECT_INITIALIZATION.md](../../PROJECT_INITIALIZATION.md#verified-historical-requirements-and-results)):

| Rule | stat_code | rule_type | positions | Value |
| --- | --- | --- | --- | --- |
| Passing TD | `pass_td` | per_unit | `*` | 5 |
| RB reception | `rec` | per_unit | `RB` | 0.5 |
| RB carry | `rush_att` | per_unit | `RB` | 0.25 |
| WR/TE reception | `rec` | per_unit | `TE,WR` | 1 |
| WR/TE target | `targets` | per_unit | `TE,WR` | 0.25 |
| QB reception | `rec` | per_unit | `QB` | **Open** |
| Yardage, other TDs, turnovers, 2-pt | various | per_unit | | **Open** |
| Kicking | various | per_unit or tiered | `K` | **Open** (#37 decision 8) |
| DST categories | various | per_unit or tiered | `DST` | **Open** (#37 decision 8). The archived notes name the categories without point values |

A scoring report lists every stat a league's players record that no rule covers, and every rule marked Open. A score computed with Open rules missing is labeled *partial* everywhere it appears.

### 6.2 Roster and draft order

- BeerGoats: 12 teams, 18 active roster spots (12 starters and 6 bench), plus 4 IR slots with `counts_toward_active = 0` (D1, confirmed). The exact starter slots, including the optional second QB slot, are **Open** (#15).
- Snake order: in an odd round, `round_slot` runs 1 to N; in an even round, it runs N to 1. Traded picks change `current_team_id` only. `original_team_id` is never changed.
- The owner of a pick is always `current_team_id`.

## 7. Draft events and replay

### 7.1 Tables

| Table | Column | Type | Notes |
| --- | --- | --- | --- |
| `draft` | draft_id | text **PK** | |
| | version_id | text **FK** | Frozen config |
| | pack_id | text | Cross-file reference |
| | pack_digest | text | Pinned expected digest, copied at draft start |
| | kind | text | `live`, `practice`, `historical` |
| | started_at | ts | |
| | source | text *nullable* | For historical drafts |
| `draft_event` | draft_id, seq | text, int | **PK** (draft_id, seq). `seq` starts at 1 with no gaps |
| | submission_id | text | **UQ** (draft_id, submission_id) |
| | event_type | text | `pick_confirmed`. Other types wait on #5 |
| | overall_pick | int | |
| | team_id | text | |
| | player_uid | text | Cross-file reference |
| | recorded_at | ts | |
| | entered_by | text | `owner`, `import`, `simulation` |
| | supersedes_seq | int *nullable* | Reserved for #5. Always null until #5 is decided |
| `submission_outcome` | draft_id, submission_id | text | **PK**. Includes rejected submissions |
| | payload_hash | text | SHA-256 of canonical (overall_pick, team_id, player_uid) |
| | outcome | text | `accepted` or `rejected:<reason>` |
| | seq | int *nullable* | Set when accepted |
| `recommendation_shown` | draft_id, shown_id | text | **PK** |
| | after_seq | int | Last event the board reflected |
| | overall_pick | int | On-clock pick |
| | pack_id, version_id, model_version | text | |
| | candidates | text | Canonical JSON array, in display order: player_uid, rank shown, label, explanation payload |
| | filters | text | Canonical JSON of the active filters |
| | shown_at | ts | |

For `pick_confirmed`, the database also enforces **UQ** (draft_id, overall_pick) and **UQ** (draft_id, player_uid).

### 7.2 Opening a draft

Before reading any event, replay:

1. Finds `datapack-<pack_id>.sqlite`. If it is missing, it stops with: "Draft <id> needs data pack <pack_id>, which is not installed. Restore it from backup or the raw cache." It never substitutes another pack.
2. Recomputes the pack's digest and compares it with `draft.pack_digest`, not with the pack's own `data_pack.digest`. A mismatch stops with a message naming both values.
3. Checks that every `player_uid` referenced by an event exists in the pack, following `merges.csv`. A missing ID stops with a message naming the event `seq`.

### 7.3 Confirming a pick

A confirmation carries `submission_id` (generated once per Confirm action), `expected_overall_pick`, `expected_last_seq`, `team_id`, and `player_uid`. In one write transaction (`BEGIN IMMEDIATE`):

1. If `submission_id` already exists in `submission_outcome`: if the payload hash matches, return the stored outcome and write nothing. If it differs, reject with `conflict`.
2. Reject with `stale` if `expected_last_seq` is not the current last `seq`.
3. Reject with `out_of_order` if `expected_overall_pick` is not the on-clock pick.
4. Reject with `wrong_owner` if `team_id` is not that pick's `current_team_id`.
5. Reject with `already_drafted` if `player_uid` has already been picked.
6. Reject with `unknown_player` if `player_uid` is not in the pack.
7. Otherwise append the event with `seq = last + 1`.
8. Record the outcome in `submission_outcome`, then commit.

A rejection writes only the `submission_outcome` row, so a retried rejected submission also returns its original outcome. The board does not change on any rejection.

### 7.4 Replay

The board is the result of applying `pick_confirmed` events in `seq` order to an empty board built from the config version and pack. Replay must give the same board after a restart, on any machine, from the same workspace and pack. Correction, undo, and restart events are **Open** (#5).

## 8. Derived results

| Result | Inputs (cache key) |
| --- | --- |
| League-scored points | dataset_id, scoring rules version, season_type filter |
| Season totals | dataset_id, stat_code (summable only), season_type |
| Availability label | snapshot_id, board after_seq, picks until the owner's next pick, label thresholds version (#10) |
| Ranking | snapshot_id and board state. ADP only in this phase (#13) |

Labels are **Likely gone**, **Toss-up**, and **Likely there** (D5). Their thresholds are **Open** (#10). No numeric survival percentage is shown (#9).

## 9. Historical replay and ADP eligibility

For a historical draft that started at time `T`, an ADP snapshot is eligible only if:

- `retrieved_at < T`, which is evidence that DraftCompass held it before the draft. `observed_at` alone is not enough.
- Its `scoring_format` and `team_count` match the draft's league, or a documented compatibility rule allows the difference (**Open**, #10).

Among eligible snapshots, use the one with the latest `retrieved_at`. A snapshot retrieved after `T` is never eligible, even if its `observed_at` is earlier. If none is eligible, replay returns `no_eligible_adp_snapshot`, and the draft is excluded from evaluation with that reason recorded. A held-out draft's outcome never selects, creates, or updates its own input snapshot.

## 10. Build validation

`build` fails, writing only a report, if any check fails.

| Check | Rule |
| --- | --- |
| Schema | Every NOT NULL column is present, types parse, and codes are in their allowed sets |
| Identity | Every ADP entry and stat row resolves to exactly one `player_uid` (4.3) |
| Uniqueness | Every PK and UQ in section 3 holds |
| ADP order | Within a snapshot, `adp` does not decrease as `source_rank` increases. Ties are kept in source order |
| Teams | 32 teams in `nfl_team`. Every DST entity maps to one |
| Reconciliation | For every player in a published season-summary file, derived summable totals equal the source totals |
| Digest | Recomputing the digest of the renamed pack gives the same value |

The build report lists counts for matched by ID, matched by alias, matched by name, no games, and unresolved, in the format PR #29 used.

## 11. Open items

| Item | Decided by |
| --- | --- |
| Storage engine, language, test framework | #37 decision 2, #11 |
| Sources and their rights | #37 decisions 3 and 4, #8, [sources.md](sources.md) |
| Draft platform and pick import | #37 decision 5, #4 |
| Real data in Git | #37 decision 7 |
| DST, K, and other unrecorded scoring values | #37 decision 8 |
| Mid-draft pack switching | #37 decision 9 |
| Exact starter slots | #15 |
| Corrections, undo, restart | #5 |
| Label thresholds, snapshot compatibility | #10 |

## 12. Traceability

| Requirement | Section |
| --- | --- |
| **#37 Codex 1:** long-format stats keyed by game, season type, team, summability, corrections, tiered rules | 3.9–3.11, 6.1 |
| **#37 Codex 2:** separately versioned inputs, observed and retrieved times, pre-draft snapshot rule | 3.2, 3.10, 3.12, 9 |
| **#37 Codex 3:** stable IDs, lookup-only names, missing pack or ID errors | 4, 7.2 |
| **#37 Codex 4:** two files, cross-file contract, digest, atomic build, Windows checks | 1, 5, 7.2. The Windows checks are Phase B and C acceptance tests |
| **#37 Codex 5:** atomic rejections, retries, the "shown" record | 7.1, 7.3 |
| **#38 Codex 1:** reproducible example, mapping of Phase 1 checks | [worked-example.md](worked-example.md), this table |
| **#38 Codex 2:** registry operations, digest form, pinned digest, stat key, Proposed labels | 4.2, 5, 7.1, 3.11 |
| **#38 Codex 3:** ADP eligibility evidence, retry conflict, stale rejection | 9, 7.3 |
| **#37 data rights note:** per-endpoint dated terms, three rights, adapters do not grant permission | [sources.md](sources.md) |
| **Phase 1:** traded owners at picks 8, 16, 33, 52, 64, 69 | 6.2. The Phase C fixture asserts them |
| **Phase 1:** full roster and availability state after every pick | 7.4 |
| **Phase 1:** duplicate and out-of-order picks fail with zero state change | 7.3 |
| **Phase 1:** confirmed picks append events; replay after restart gives the same board | 7.1, 7.4 |
| **Phase 1:** corrections preserve events and replay correctly | 7.1 `supersedes_seq`, **Open** (#5) |
| **Phase 1:** hand-calculated scoring for every approved rule and flexible lineup constraint | 6.1, 6.2, [worked-example.md](worked-example.md). The flexible lineup waits on #15 |
