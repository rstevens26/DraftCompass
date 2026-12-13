CREATE TABLE league (
    league_id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT,
    platform_league_id TEXT
) STRICT;

CREATE TABLE league_config_version (
    version_id TEXT NOT NULL PRIMARY KEY,
    league_id TEXT NOT NULL REFERENCES league(league_id),
    league_name TEXT NOT NULL,
    season INTEGER NOT NULL CHECK (season >= 1920),
    team_count INTEGER NOT NULL CHECK (team_count > 0),
    rounds INTEGER NOT NULL CHECK (rounds > 0),
    active_roster_size INTEGER NOT NULL CHECK (active_roster_size > 0),
    ir_slots INTEGER NOT NULL CHECK (ir_slots >= 0),
    starter_total INTEGER NOT NULL CHECK (starter_total > 0),
    offense_starter_total INTEGER NOT NULL CHECK (offense_starter_total > 0),
    draft_positions TEXT NOT NULL,
    semantic_digest TEXT NOT NULL,
    content_digest TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE fantasy_team (
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    team_id TEXT NOT NULL,
    name TEXT NOT NULL,
    owner_label TEXT,
    is_me INTEGER NOT NULL CHECK (is_me IN (0, 1)),
    PRIMARY KEY (version_id, team_id)
) STRICT;

CREATE TABLE lineup_rule (
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    position TEXT NOT NULL,
    min INTEGER NOT NULL CHECK (min >= 0),
    max INTEGER NOT NULL CHECK (max >= min),
    PRIMARY KEY (version_id, position)
) STRICT;

CREATE TABLE scoring_rule (
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    rule_id TEXT NOT NULL,
    stat_code TEXT NOT NULL,
    rule_type TEXT NOT NULL CHECK (rule_type IN ('per_unit', 'threshold_bonus', 'tiered', 'stepped')),
    positions TEXT NOT NULL,
    range_min TEXT,
    range_max TEXT,
    params TEXT NOT NULL,
    PRIMARY KEY (version_id, rule_id)
) STRICT;

CREATE TABLE stat_formula (
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    stat_code TEXT NOT NULL,
    unit TEXT NOT NULL,
    positions TEXT NOT NULL,
    inputs TEXT NOT NULL,
    PRIMARY KEY (version_id, stat_code)
) STRICT;

CREATE TABLE draft_slot_order (
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    overall_pick INTEGER NOT NULL CHECK (overall_pick > 0),
    round INTEGER NOT NULL CHECK (round > 0),
    round_slot INTEGER NOT NULL CHECK (round_slot > 0),
    original_team_id TEXT NOT NULL,
    current_team_id TEXT NOT NULL,
    PRIMARY KEY (version_id, overall_pick),
    UNIQUE (version_id, round, round_slot),
    FOREIGN KEY (version_id, original_team_id) REFERENCES fantasy_team(version_id, team_id),
    FOREIGN KEY (version_id, current_team_id) REFERENCES fantasy_team(version_id, team_id)
) STRICT;

CREATE TABLE draft (
    draft_id TEXT NOT NULL PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    pack_id TEXT NOT NULL,
    pack_digest TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('live', 'practice', 'historical')),
    started_at TEXT NOT NULL,
    source TEXT
) STRICT;

CREATE TABLE draft_event (
    draft_id TEXT NOT NULL REFERENCES draft(draft_id),
    seq INTEGER NOT NULL CHECK (seq > 0),
    submission_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('pick_confirmed', 'pick_corrected', 'pick_undone')),
    overall_pick INTEGER NOT NULL CHECK (overall_pick > 0),
    team_id TEXT NOT NULL,
    player_uid TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    entered_by TEXT NOT NULL CHECK (entered_by IN ('owner', 'import', 'simulation')),
    supersedes_seq INTEGER,
    PRIMARY KEY (draft_id, seq),
    UNIQUE (draft_id, submission_id),
    FOREIGN KEY (draft_id, supersedes_seq) REFERENCES draft_event(draft_id, seq),
    CHECK ((event_type = 'pick_confirmed' AND supersedes_seq IS NULL)
        OR (event_type <> 'pick_confirmed' AND supersedes_seq < seq AND supersedes_seq IS NOT NULL))
) STRICT;

CREATE TRIGGER draft_event_no_update BEFORE UPDATE ON draft_event
BEGIN
    SELECT RAISE(ABORT, 'draft events are append-only');
END;

CREATE TRIGGER draft_event_no_delete BEFORE DELETE ON draft_event
BEGIN
    SELECT RAISE(ABORT, 'draft events are append-only');
END;

CREATE TABLE recommendation_shown (
    draft_id TEXT NOT NULL REFERENCES draft(draft_id),
    shown_id TEXT NOT NULL,
    after_seq INTEGER,
    overall_pick INTEGER NOT NULL,
    pack_id TEXT NOT NULL,
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    model_version TEXT NOT NULL,
    candidates TEXT NOT NULL,
    filters TEXT NOT NULL,
    shown_at TEXT NOT NULL,
    PRIMARY KEY (draft_id, shown_id),
    FOREIGN KEY (draft_id, after_seq) REFERENCES draft_event(draft_id, seq)
) STRICT;
