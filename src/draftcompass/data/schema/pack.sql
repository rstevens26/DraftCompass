PRAGMA foreign_keys = ON;

CREATE TABLE data_pack (
    pack_id TEXT NOT NULL PRIMARY KEY,
    digest TEXT NOT NULL,
    contract_version TEXT NOT NULL,
    builder_version TEXT NOT NULL,
    built_at TEXT NOT NULL
) STRICT;

CREATE TABLE pack_input (
    pack_id TEXT NOT NULL REFERENCES data_pack(pack_id),
    input_kind TEXT NOT NULL,
    input_id TEXT NOT NULL,
    PRIMARY KEY (pack_id, input_kind, input_id)
) STRICT;

CREATE TABLE source_file (
    file_sha256 TEXT NOT NULL PRIMARY KEY,
    source_id TEXT NOT NULL,
    url TEXT NOT NULL,
    retrieved_at TEXT,
    license_ref TEXT NOT NULL,
    byte_count INTEGER NOT NULL CHECK (byte_count >= 0)
) STRICT;

CREATE TABLE nfl_team (
    team TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL
) STRICT;

CREATE TABLE team_alias (
    alias TEXT NOT NULL PRIMARY KEY,
    team TEXT NOT NULL REFERENCES nfl_team(team)
) STRICT;

CREATE TABLE player (
    player_uid TEXT NOT NULL PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('player', 'team_defense')),
    display_name TEXT NOT NULL,
    position TEXT NOT NULL CHECK (position IN ('QB', 'RB', 'WR', 'TE', 'K', 'DST')),
    birth_date TEXT,
    rookie_season INTEGER,
    nfl_team TEXT REFERENCES nfl_team(team),
    CHECK (
        (kind = 'team_defense' AND position = 'DST' AND nfl_team IS NOT NULL)
        OR (kind = 'player' AND position != 'DST' AND nfl_team IS NULL)
    )
) STRICT;

CREATE TABLE player_merge (
    old_uid TEXT NOT NULL PRIMARY KEY REFERENCES player(player_uid),
    merged_into TEXT NOT NULL REFERENCES player(player_uid),
    CHECK (old_uid != merged_into)
) STRICT;

CREATE TABLE player_external_id (
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    PRIMARY KEY (source, external_id),
    UNIQUE (player_uid, source)
) STRICT;

CREATE TABLE player_alias (
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    origin TEXT NOT NULL,
    PRIMARY KEY (player_uid, alias)
) STRICT;

CREATE TABLE player_team (
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    team TEXT NOT NULL REFERENCES nfl_team(team),
    valid_from TEXT NOT NULL,
    valid_to TEXT,
    source_id TEXT NOT NULL,
    PRIMARY KEY (player_uid, valid_from),
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
) STRICT;

CREATE TABLE player_team_observation (
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    observed_on TEXT NOT NULL,
    team TEXT REFERENCES nfl_team(team),
    season INTEGER NOT NULL CHECK (season >= 1920),
    week INTEGER NOT NULL CHECK (week > 0),
    game_type TEXT NOT NULL CHECK (game_type IN ('REG', 'WC', 'DIV', 'CON', 'SB')),
    date_basis TEXT NOT NULL CHECK (date_basis = 'week_last_game'),
    source_id TEXT NOT NULL,
    PRIMARY KEY (player_uid, observed_on)
) STRICT;

CREATE TABLE stat_definition (
    stat_code TEXT NOT NULL PRIMARY KEY,
    label TEXT NOT NULL,
    unit TEXT NOT NULL CHECK (unit IN ('count', 'yards', 'points')),
    summable INTEGER NOT NULL CHECK (summable IN (0, 1)),
    entity_kind TEXT NOT NULL CHECK (entity_kind IN ('player', 'team_defense'))
) STRICT;

CREATE TABLE stat_dataset (
    dataset_id TEXT NOT NULL PRIMARY KEY,
    source_id TEXT NOT NULL,
    season INTEGER NOT NULL CHECK (season >= 1920),
    file_sha256 TEXT NOT NULL REFERENCES source_file(file_sha256)
) STRICT;

CREATE TABLE player_game_stat (
    dataset_id TEXT NOT NULL REFERENCES stat_dataset(dataset_id),
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    game_id TEXT NOT NULL,
    season INTEGER NOT NULL CHECK (season >= 1920),
    season_type TEXT NOT NULL CHECK (season_type IN ('REG', 'POST')),
    week INTEGER NOT NULL CHECK (week > 0),
    team TEXT NOT NULL REFERENCES nfl_team(team),
    opponent TEXT NOT NULL REFERENCES nfl_team(team),
    stat_code TEXT NOT NULL REFERENCES stat_definition(stat_code),
    value TEXT NOT NULL,
    PRIMARY KEY (dataset_id, player_uid, game_id, stat_code)
) STRICT;

CREATE INDEX stat_by_player ON player_game_stat(player_uid, season_type, stat_code);

CREATE TABLE adp_snapshot (
    snapshot_id TEXT NOT NULL PRIMARY KEY,
    source_id TEXT NOT NULL,
    platform TEXT,
    scoring_format TEXT NOT NULL,
    team_count INTEGER NOT NULL CHECK (team_count > 0),
    observed_at TEXT,
    window_start TEXT,
    window_end TEXT,
    sample_size INTEGER CHECK (sample_size IS NULL OR sample_size >= 0),
    file_sha256 TEXT NOT NULL REFERENCES source_file(file_sha256)
) STRICT;

CREATE TABLE adp_entry (
    snapshot_id TEXT NOT NULL REFERENCES adp_snapshot(snapshot_id),
    player_uid TEXT NOT NULL REFERENCES player(player_uid),
    source_rank INTEGER NOT NULL CHECK (source_rank > 0),
    adp TEXT NOT NULL,
    adp_min TEXT,
    adp_max TEXT,
    adp_stdev TEXT,
    times_drafted INTEGER CHECK (times_drafted IS NULL OR times_drafted >= 0),
    src_player_ref TEXT,
    src_name TEXT NOT NULL,
    src_team TEXT NOT NULL,
    src_position TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, player_uid),
    UNIQUE (snapshot_id, source_rank)
) STRICT;

CREATE TABLE snapshot_availability (
    snapshot_id TEXT NOT NULL PRIMARY KEY REFERENCES adp_snapshot(snapshot_id),
    file_sha256 TEXT NOT NULL REFERENCES source_file(file_sha256),
    held_since TEXT,
    evidence_kind TEXT NOT NULL CHECK (evidence_kind IN ('fetched_by_draftcompass', 'dated_archive')),
    evidence_ref TEXT NOT NULL,
    imported_at TEXT,
    record_digest TEXT NOT NULL,
    CHECK (evidence_kind != 'fetched_by_draftcompass' OR held_since IS NOT NULL)
) STRICT;
