# DraftCompass data contract

**Status:** Phase A draft for review. Plan approved by Rob on [#38](https://github.com/rstevens26/DraftCompass/issues/38#issuecomment-7572541951) at Revision 2. Architecture approved on [#37](https://github.com/rstevens26/DraftCompass/issues/37#issuecomment-7571832223), decision 1. This document is the specification that Phase B (reference pack) and Phase C (league rules and replay) are built from. Nothing here is implemented yet.

Items marked **Proposed** depend on a decision Rob has not made yet. Items marked **Open** are not decided and must not be filled in by assumption.

Contents: [1 Data kinds](#1-data-kinds-and-where-they-live) · [2 Conventions](#2-conventions) · [3 Reference data](#3-reference-data-pack) · [4 Identity](#4-player-identity) · [5 Pack digest](#5-pack-manifest-and-digest) · [6 League configuration](#6-league-configuration) · [7 Draft events](#7-draft-events-and-replay) · [8 Derived results](#8-derived-results) · [9 Historical replay](#9-historical-replay-and-adp-eligibility) · [10 Validation](#10-build-validation) · [11 Open items](#11-open-items) · [12 Traceability](#12-traceability)

## 1. Data kinds and where they live

| Kind | Examples | Writer | Store | Mutable? |
| --- | --- | --- | --- | --- |
| Raw source files | nflverse CSVs, ADP JSON | `fetch` | Local raw cache plus `manifest.json` | Never edited; new versions are new files |
| Reference data | Players, IDs, stats, ADP | `build` | `datapack-<pack_id>.sqlite` | Immutable once built |
| Identity registry | DraftCompass player IDs | `register` | Local data directory, outside Git | IDs are append-only |
| Manual overrides | Name aliases and player merges | `register` with reviewed local inputs | Local data directory, outside Git | Versioned by content hash |
| League configuration | Roster slots, scoring, draft order | Owner | `workspace.sqlite` (**Proposed**) | Versioned; a used version is frozen |
| Draft events | Confirmed picks | Owner, through the app | `workspace.sqlite` | Append-only |
| Derived results | Board, scored points, labels | Computed | Memory, or a cache keyed by its inputs | Disposable |

The registry CSVs hold DraftCompass's own IDs and the external IDs needed to resolve them. The Git repository holds synthetic fixtures. The local registry and offline archive path were approved in [#41 Revision 2](https://github.com/rstevens26/DraftCompass/issues/41#issuecomment-7664607746). See [Phase B commands](phase-b.md) and [source rights](sources.md).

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
| pack_id | text **FK** → `data_pack` | Excluded from the digest (section 5), because it is derived from it |
| input_kind | text | `stat_dataset`, `adp_snapshot`, `source_file`, `registry`, `registry_merges`, `alias_overrides` |
| input_id | text | Dataset or snapshot ID, cache ID for another raw input, or SHA-256 of the normalized local registry, merge, or alias CSV |
| | | **PK** (pack_id, input_kind, input_id) |

The pack stores the data from the pinned registry, merge, and alias versions in `player`, `player_merge`, and `player_alias`. Replay uses those tables (section 7.2).

### 3.3 `source_file`

One row per raw file the build read.

| Column | Type | Notes |
| --- | --- | --- |
| file_sha256 | text **PK** | Hash of the raw bytes |
| source_id | text | Key into [sources.md](sources.md), for example `nflverse.stats_player_week` |
| url | text | Where it was fetched |
| retrieved_at | ts *nullable* | Exact acquisition time, unknown for the documented August archive. Excluded from the digest (section 5) |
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

Season values are derived only for `summable = 1` stats, filtered by `season_type`. Regular season and postseason are never combined unless a scoring rule asks for it. An unknown game fact has no row and is counted in the build report. An explicit zero is stored when the source supplies zero.

### 3.12 `adp_snapshot`

| Column | Type | Notes |
| --- | --- | --- |
| snapshot_id | text **PK** | `<source_id>@<file_sha256 first 12>` |
| source_id | text | |
| platform | text *nullable* | Platform the drafts came from, if the source says |
| scoring_format | text | As the source names it, for example `ppr` |
| team_count | int | |
| observed_at | ts *nullable* | The time the source says the ADP describes. Unknown for the documented August archive |
| window_start, window_end | date *nullable* | Collection window, if published |
| sample_size | int *nullable* | |
| file_sha256 | text **FK** → `source_file` | |

The snapshot payload carries no retrieval time. When DraftCompass held the snapshot is provenance, recorded in `snapshot_availability` (3.14) and kept out of the pack digest.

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

### 3.14 `snapshot_availability` (provenance, outside the digest)

An immutable acquisition record for a snapshot's exact bytes. `fetch` or `import-archive` writes it into the local raw-cache manifest, and `build` copies it into the pack. A repeated acquisition of the same bytes keeps the first record.

| Column | Type | Notes |
| --- | --- | --- |
| snapshot_id | text **PK** → `adp_snapshot` | |
| file_sha256 | text | Must equal the snapshot's `file_sha256` |
| held_since | ts *nullable* | First time DraftCompass held the live bytes. Null for the documented August archive |
| evidence_kind | text | `fetched_by_draftcompass` or `dated_archive`. Using archive dates as historical eligibility evidence remains **Open** (#10) |
| evidence_ref | text | Manifest entry or archive reference |
| imported_at | ts *nullable* | Actual local import time for a dated archive. Null for live fetches |
| record_digest | text | SHA-256 of the canonical JSON array `[snapshot_id, file_sha256, held_since, evidence_kind, evidence_ref, imported_at]` (section 5 value and JSON rules, one line, ending `\n`) |

**Consistency.** Live snapshots require exact `observed_at` and `held_since`, with `observed_at ≤ held_since`. A documented archive records the source date range in `evidence_ref` and the local import instant in `imported_at`. Its exact `observed_at`, `retrieved_at`, and `held_since` are null.

**When the record digest is checked.** `build` recomputes `record_digest` for every row and fails on a mismatch. An evaluation run recomputes it for the snapshot it selects and compares the result with the value pinned in its own run record. A mismatch stops the run.

### 3.15 `player_merge`

| Column | Type | Notes |
| --- | --- | --- |
| old_uid | text **PK** → `player` | |
| merged_into | text **FK** → `player` | |

Copied from the pinned local merge CSV at build time. It applies only within this pack. Both endpoints are rows in `player`. A merged ID stays in the registry and in `player`, so old events still resolve.

Rules, checked by registry validation (4.2):

- `old_uid ≠ merged_into`. No self-merges.
- An old ID has at most one target. The PK enforces this.
- `merged_into` is never itself an `old_uid`. Chains are flattened to the final target, so cycles cannot occur.

The **canonical ID** of a player is `merged_into` if the player has a merge row, and otherwise its own `player_uid`.

## 4. Player identity

### 4.1 Registry file

The registry lives under `registry/` in the local data directory. Its normalized player, alias, and merge CSVs are pinned by SHA-256. `current.json` identifies the three current versions. `backup-registry` copies their hashes and the retained version files. Player columns are `player_uid, kind, display_name, position, birth_date, gsis_id, sleeper_id, created_in`. `created_in` records the pinned player directory input that first registered the ID, or `nfl-team-codes` for team defenses.

`player_uid` format: `dc-` followed by six digits, allocated sequentially (`dc-000001`). Team defenses use `dst-<TEAM>`.

### 4.2 Operations

| Operation | Reads | Writes | On an unknown player |
| --- | --- | --- | --- |
| `register` | Pinned raw sources, current registry, reviewed local overrides | An atomic local registry update and aggregate diagnostics | Allocates the next ID for an unambiguous identity. Reports candidates when a reviewed alias is needed |
| `build` | Raw cache, registry, overrides | A new pack only | **Fails.** The report lists each unresolved record and its candidates |
| `fetch` | Network | Raw cache and manifest | Not applicable |

- `build` never writes the registry. A cache-only rebuild, a repeat rebuild, and a failed build all leave it unchanged.
- `register` holds an exclusive lock while it validates and publishes the current versions. `register` and `build` validate unique player IDs, unique (source, external ID) pairs and the merge constraints in 3.15. A failed registry validation prevents publication.
- An ID is never deleted, reassigned, or reused. A duplicate discovered later is merged in a new local merge CSV version. An existing pack, and every draft pinned to it, keeps the merges it was built with (3.15).

### 4.3 Resolution order and name normalization

A source record resolves, in order, by:

1. A source-qualified external ID found in `player_external_id`.
2. An explicit row in the pinned local alias CSV.
3. Normalized name plus position, only if exactly one player matches. Team and birth date break ties only if the result is still exactly one.

Zero matches or more than one match fails the build. A normalized name never identifies a player on its own.

Normalization: NFC, lowercase, strip `.` `'` `’` `,`, collapse whitespace, drop a trailing suffix in {`jr`, `sr`, `ii`, `iii`, `iv`, `v`}. Examples from PR #29: "James Cook III" → `james cook`, "Kenneth Walker" and "Kenneth Walker III" → `kenneth walker`, "A.J. Brown" → `aj brown`, "Ja'Marr Chase" → `jamarr chase`.

## 5. Pack manifest and digest

The digest makes an identical rebuild from the same cache give the same `pack_id`, on any operating system.

**Canonical form.** UTF-8 JSON Lines, built as follows:

1. The first line is the format marker `{"format":"dc-canon","version":1}`. It is independent of `data_pack` and changes only when these rules change.
2. Tables in this order: `pack_input`, `source_file`, `nfl_team`, `team_alias`, `player`, `player_merge`, `player_external_id`, `player_alias`, `player_team`, `stat_definition`, `stat_dataset`, `player_game_stat`, `adp_snapshot`, `adp_entry`.
3. For each table, one line `{"table":"<name>"}`, then one line per row sorted by primary key (after excluded columns are removed), comparing text by Unicode code point.
4. Each row is a JSON array of its included values in the column order in section 3.
5. Values: `text`, `dec`, `ts`, and `date` as JSON strings. `int` and `bool` as JSON integers. Null as JSON `null`. No floats.
6. JSON is written with no spaces, `\n` after every line including the last, and non-ASCII characters unescaped.

**Excluded:** the `data_pack` table, `pack_input.pack_id` (both derived from the digest), `source_file.retrieved_at`, the whole `snapshot_availability` table (provenance, 3.14), file paths, the SQLite file layout, and page order. Every other column is included.

`digest = sha256(canonical bytes)`, written as lowercase hex.

**Example.** A pack whose only rows are one `nfl_team` row (`PHI`, `Philadelphia Eagles`) and its `team_alias` row (`PHL` → `PHI`), with every other table empty, has these canonical bytes:

```text
{"format":"dc-canon","version":1}
{"table":"pack_input"}
{"table":"source_file"}
{"table":"nfl_team"}
["PHI","Philadelphia Eagles"]
{"table":"team_alias"}
["PHL","PHI"]
{"table":"player"}
{"table":"player_merge"}
{"table":"player_external_id"}
{"table":"player_alias"}
{"table":"player_team"}
{"table":"stat_definition"}
{"table":"stat_dataset"}
{"table":"player_game_stat"}
{"table":"adp_snapshot"}
{"table":"adp_entry"}
```

Its digest is `2e1e1ac5d95147a537707a32a78e0eda42ad2e360d5158c1773862ba02b1ae48`. Builders must reproduce this value before hashing a real pack.

**Build atomicity.** Build and compute the digest in a `datapack-<tmp>.sqlite.partial` file. Close the writable handle, verify by reopening read-only, then rename to `datapack-<pack_id>.sqlite` and verify again in read-only mode. An interrupted build may leave a `.partial` file, which is ignored. An existing pack with the same verified digest keeps its original build timestamp and availability record. Python's standard `sqlite3` module and `pathlib` paths handle the database and filenames.

## 6. League configuration

All tables live in the workspace. A `league_config_version` is frozen as soon as any `draft` references it. Editing it creates a new version. Every key below that includes `version_id` is scoped to that config version. A team, slot, or rule from one version is never referenced from another.

| Table | Column | Type | Keys and references | Notes |
| --- | --- | --- | --- | --- |
| `league` | league_id | text | **PK** | |
| | name | text | | |
| | platform | text *nullable* | | **Open** (#37 decision 5) |
| | platform_league_id | text *nullable* | | |
| `league_config_version` | version_id | text | **PK** | |
| | league_id | text | **FK** → `league` | |
| | season | int | | |
| | team_count | int | | Must equal the number of `fantasy_team` rows |
| | created_at | ts | | |
| `fantasy_team` | version_id | text | **PK** part · **FK** → `league_config_version` | |
| | team_id | text | **PK** part | **PK** (version_id, team_id) |
| | name | text | | |
| | owner_label | text | | |
| | is_me | bool | | Exactly one `1` per version |
| `roster_slot` | version_id | text | **PK** part · **FK** → `league_config_version` | |
| | slot | text | **PK** part | `QB`, `RB`, `WR`, `TE`, `FLEX`, `OP`, `K`, `DST`, `BN`, `IR` |
| | count | int | | |
| | eligible_positions | text | | Sorted, comma-separated position codes, for example FLEX = `RB,TE,WR` |
| | counts_toward_active | bool | | `0` for IR |
| `scoring_rule` | version_id | text | **PK** part · **FK** → `league_config_version` | |
| | rule_id | text | **PK** part | |
| | stat_code | text | Cross-file → pack `stat_definition` | Resolved against the pinned pack when a draft starts. An unknown code stops the draft from starting and names the rule |
| | rule_type | text | | Section 6.1 |
| | positions | text | | Sorted, comma-separated position codes, or `*` |
| | params | text | | Canonical JSON, or **Open** marker `{"open":true}` |
| `draft_slot_order` | version_id | text | **PK** part · **FK** → `league_config_version` | |
| | overall_pick | int | **PK** part | 1 to rounds × team_count, no gaps |
| | round | int | | |
| | round_slot | int | | |
| | original_team_id | text | **FK** (version_id, original_team_id) → `fantasy_team` | Never changed |
| | current_team_id | text | **FK** (version_id, current_team_id) → `fantasy_team` | Owner of the pick |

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

| Table | Column | Type | Keys and references | Notes |
| --- | --- | --- | --- | --- |
| `draft` | draft_id | text | **PK** | |
| | version_id | text | **FK** → `league_config_version` | Freezes the config |
| | pack_id | text | Cross-file → pack | |
| | pack_digest | text | | Pinned expected digest, copied at draft start |
| | kind | text | | `live`, `practice`, `historical` |
| | started_at | ts | | |
| | source | text *nullable* | | For historical drafts |
| `draft_event` | draft_id | text | **PK** part · **FK** → `draft` | |
| | seq | int | **PK** part | Starts at 1 with no gaps |
| | submission_id | text | **UQ** (draft_id, submission_id) | |
| | payload_hash | text | | Section 7.3 |
| | event_type | text | | `pick_confirmed`. Other types wait on #5 |
| | overall_pick | int | **FK** (draft.version_id, overall_pick) → `draft_slot_order` | |
| | team_id | text | **FK** (draft.version_id, team_id) → `fantasy_team` | |
| | player_uid | text | Cross-file → pinned pack `player` | |
| | recorded_at | ts | | |
| | entered_by | text | | `owner`, `import`, `simulation` |
| | supersedes_seq | int *nullable* | **FK** (draft_id, supersedes_seq) → `draft_event` | Reserved for #5. Always null until #5 is decided |
| `recommendation_shown` | draft_id | text | **PK** part · **FK** → `draft` | |
| | shown_id | text | **PK** part | |
| | after_seq | int *nullable* | **FK** (draft_id, after_seq) → `draft_event` | Last event the board reflected. **Null** means the board before the first pick, so the physical FK never points at a missing row |
| | overall_pick | int | **FK** (draft.version_id, overall_pick) → `draft_slot_order` | On-clock pick |
| | pack_id | text | Must equal `draft.pack_id` | |
| | version_id | text | Must equal `draft.version_id` | |
| | model_version | text | | |
| | candidates | text | | Canonical JSON array in display order: player_uid, rank shown, label, explanation payload |
| | filters | text | | Canonical JSON of the active filters |
| | shown_at | ts | | |

The FKs through `draft.version_id` are checked by the application in the same transaction, because SQLite cannot express a foreign key through another table. For `pick_confirmed`, the database also enforces **UQ** (draft_id, overall_pick) and **UQ** (draft_id, player_uid).

### 7.2 Opening a draft

Before reading any event, replay:

1. Finds `datapack-<pack_id>.sqlite`. If it is missing, it stops with: "Draft <id> needs data pack <pack_id>, which is not installed. Restore it from backup or the raw cache." It never substitutes another pack.
2. Recomputes the pack's digest and compares it with `draft.pack_digest`, not with the pack's own `data_pack.digest`. A mismatch stops with a message naming both values.
3. Checks that every `player_uid` referenced by an event exists in the pinned pack, and is canonical in that pack's own `player_merge` table. Replay never reads the registry, `merges.csv`, or any other file from Git, so a later registry edit cannot change the board for the same events and pack. A missing ID stops with a message naming the event `seq`.

### 7.3 Confirming a pick

A confirmation carries `submission_id` (generated once per Confirm action), `expected_overall_pick`, `expected_last_seq`, `team_id`, and `player_uid`. Its `payload_hash` is the SHA-256 of the canonical JSON array `[expected_overall_pick, expected_last_seq, team_id, player_uid]`, so all four fields are part of its retry identity.

Checks run in one write transaction (`BEGIN IMMEDIATE`):

1. If a `draft_event` already has this `submission_id`: if `payload_hash` matches, return its original result (accepted, with its `seq`) and write nothing. If it differs in any field, including `expected_last_seq`, reject with `conflict`.
2. Reject with `stale` if `expected_last_seq` is not the current last `seq`.
3. Reject with `out_of_order` if `expected_overall_pick` is not the on-clock pick.
4. Reject with `wrong_owner` if `team_id` is not that pick's `current_team_id`.
5. Reject with `unknown_player` if `player_uid` is not in the pinned pack.
6. Reject with `noncanonical_player` if `player_uid` is not canonical in the pinned pack (3.15). The app always offers canonical IDs, so two IDs for one player can never both be drafted.
7. Reject with `already_drafted` if `player_uid` has already been picked.
8. Otherwise append the event with `seq = last + 1` and its `payload_hash`, then commit.

**Invariant: a rejected confirmation changes nothing.** It writes no row to `workspace.sqlite`, so the board, the events, and the file are unchanged, which matches the Phase 1 exit criterion. The rejection reason is returned to the caller only. Retrying a rejected submission re-runs the checks. Because nothing changed, it gets the same rejection. If another pick has been confirmed in between, it is rejected as `stale`, because its `expected_last_seq` is out of date. A durable record of rejected attempts would need Rob to restate the Phase 1 criterion, and is not part of this contract.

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

For a historical draft that started at time `T`:

1. **Eligibility gate.** A snapshot is eligible only if it has both exact timestamps with `observed_at ≤ held_since < T` and `evidence_kind = fetched_by_draftcompass` (3.14). The August archive may be used for the reference-pack milestone. It is ineligible for historical evaluation. The snapshot's `scoring_format` and `team_count` must also match the league, unless a documented compatibility rule allows the difference (**Open**, #10).
2. **Ranking.** Among eligible snapshots, use the latest `observed_at`. Break a tie by the later `held_since`, then by `snapshot_id` in code-point order. Because `held_since` is never updated (3.14), re-fetching an older snapshot cannot make it win.
3. **Missing data.** If no snapshot is eligible, replay returns `no_eligible_adp_snapshot`. The draft is excluded from evaluation, with that reason recorded. A later snapshot is never substituted.
4. **Pinning.** An evaluation run records the chosen `snapshot_id` and its `snapshot_availability.record_digest`, so the availability evidence is integrity-pinned separately from the pack digest.

A held-out draft's outcome never selects, creates, or updates its own input snapshot.

## 10. Build validation

`build` fails, writing only a report, if any check fails.

| Check | Rule |
| --- | --- |
| Schema | Every NOT NULL column is present, types parse, and codes are in their allowed sets |
| Identity | Every ADP entry and stat row resolves to exactly one `player_uid` (4.3) |
| Uniqueness | Every PK and UQ in section 3 holds |
| Registry | The registry validation in 4.2 and the merge rules in 3.15 pass |
| Provenance | Every `adp_snapshot` has exactly one `snapshot_availability` row whose `file_sha256` and recomputed `record_digest` match. Live and archive times follow 3.14 |
| ADP order | Within a snapshot, `adp` does not decrease as `source_rank` increases. Ties are kept in source order |
| Teams | 32 teams in `nfl_team`. Every DST entity maps to one |
| Reconciliation | For every player in a published season-summary file, derived summable totals equal the source totals |
| Digest | Recomputing the digest of the renamed pack gives the same value |

The build report lists counts for matched by ID, matched by alias, matched by name, no games, and unresolved, in the format PR #29 used.

## 11. Open items

| Item | Decided by |
| --- | --- |
| Desktop UI framework and executable packaging | #11 |
| Sources and their rights | #37 decisions 3 and 4, #8, [sources.md](sources.md) |
| Dated-archive evidence for ADP availability, snapshot compatibility | #10 |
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
| **#37 Codex 2:** separately versioned inputs, observed and retrieved times, pre-draft snapshot rule | 3.2, 3.10, 3.12, 3.14, 9 |
| **#37 Codex 3:** stable IDs, lookup-only names, missing pack or ID errors | 4, 7.2 |
| **#37 Codex 4:** two files, cross-file contract, digest, atomic build, Windows checks | 1, 5, 7.2. The Windows checks are Phase B and C acceptance tests |
| **#37 Codex 5:** atomic rejections, retries, the "shown" record | 7.1, 7.3 |
| **#38 Codex 1:** reproducible example, mapping of Phase 1 checks | [worked-example.md](worked-example.md), this table |
| **#38 Codex 2:** registry operations, digest form, pinned digest, stat key, Proposed labels | 4.2, 5, 7.1, 3.11 |
| **#38 Codex 3:** ADP eligibility evidence, retry conflict, stale rejection | 9, 7.3 |
| **PR 40 Codex 1:** digest excludes derived ID, format marker, byte example | 3.2, 5 |
| **PR 40 Codex 2:** retrieval time outside the digest, observed_at ranking, archive evidence | 3.12, 3.14, 5, 9 |
| **PR 40 Codex 3:** replay independent of the live registry, registry validation | 3.15, 4.2, 7.2, 10 |
| **PR 40 Codex 4:** full payload retry identity, zero-write rejections | 7.1, 7.3, [worked-example.md](worked-example.md) |
| **PR 40 Codex 5:** column-level types and FKs | 6, 7.1 |
| **PR 40 Codex follow-up:** availability digest scope and consistency, merge rules and canonical IDs, pre-pick shown board | 3.14, 3.15, 4.2, 7.1, 7.3, 9, 10 |
| **#37 data rights note:** per-endpoint dated terms, three rights, adapters do not grant permission | [sources.md](sources.md) |
| **Phase 1:** traded owners at picks 8, 16, 33, 52, 64, 69 | 6.2. The Phase C fixture asserts them |
| **Phase 1:** full roster and availability state after every pick | 7.4 |
| **Phase 1:** duplicate and out-of-order picks fail with zero state change | 7.3 (invariant: no workspace write) |
| **Phase 1:** confirmed picks append events; replay after restart gives the same board | 7.1, 7.4 |
| **Phase 1:** corrections preserve events and replay correctly | 7.1 `supersedes_seq`, **Open** (#5) |
| **Phase 1:** hand-calculated scoring for every approved rule and flexible lineup constraint | 6.1, 6.2, [worked-example.md](worked-example.md). The flexible lineup waits on #15 |
