ALTER TABLE recommendation_shown RENAME TO recommendation_shown_old;

CREATE TABLE recommendation_shown (
    draft_id TEXT NOT NULL REFERENCES draft(draft_id),
    shown_id TEXT NOT NULL,
    after_seq INTEGER,
    overall_pick INTEGER CHECK (overall_pick > 0),
    pack_id TEXT NOT NULL,
    pack_digest TEXT NOT NULL CHECK (length(pack_digest) = 64),
    version_id TEXT NOT NULL REFERENCES league_config_version(version_id),
    label_rule_version TEXT NOT NULL,
    filters TEXT NOT NULL CHECK (json_valid(filters)),
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    shown_at TEXT NOT NULL,
    PRIMARY KEY (draft_id, shown_id),
    FOREIGN KEY (draft_id, after_seq) REFERENCES draft_event(draft_id, seq)
) STRICT;

INSERT INTO recommendation_shown
SELECT old.draft_id, old.shown_id, old.after_seq, old.overall_pick, old.pack_id,
       draft.pack_digest, old.version_id, old.model_version,
       CASE WHEN json_valid(old.filters) THEN old.filters ELSE json_quote(old.filters) END,
       json_object('legacy_candidates', old.candidates, 'legacy_filters', old.filters), old.shown_at
FROM recommendation_shown_old AS old JOIN draft ON draft.draft_id = old.draft_id;

DROP TABLE recommendation_shown_old;

CREATE TRIGGER recommendation_shown_no_update BEFORE UPDATE ON recommendation_shown
BEGIN
    SELECT RAISE(ABORT, 'recommendation displays are append-only');
END;

CREATE TRIGGER recommendation_shown_no_delete BEFORE DELETE ON recommendation_shown
BEGIN
    SELECT RAISE(ABORT, 'recommendation displays are append-only');
END;
