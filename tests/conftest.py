"""Fictional league, draft and pack inputs shared across the Phase C suites."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from draftcompass.data.inputs import availability_digest
from draftcompass.data.mapping import PLAYER_STATS, TEAM_STATS
from draftcompass.data.pack import canonical_digest, initialize_schema

ROOT = Path(__file__).parents[1]
TRADED_PICKS = {4: "09", 8: "09", 16: "04", 33: "04", 40: "08", 52: "08", 57: "08",
                64: "08", 80: "09", 89: "09", 104: "09"}


@pytest.fixture
def league_config():
    rules = json.loads((ROOT / "docs/data/beergoats-rules.json").read_text())
    snake = [f"{i:02}" for i in range(1, 13)]
    return {
        **rules, "league_id": "mfl-9000", "league_name": "Synthetic BeerGoats rules", "season": 2026,
        "platform": "mfl", "platform_league_id": "9000", "rounds": 18,
        "snake_order": snake, "trades": [{"pick": pick, "to": owner} for pick, owner in TRADED_PICKS.items()],
        "teams": [{"team_id": team, "name": f"Fictional Franchise {team}", "is_me": team == "04"} for team in snake],
    }


@pytest.fixture
def phase_c_pack(tmp_path):
    path = tmp_path / "fixture.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        initialize_schema(conn)
        conn.execute("INSERT INTO nfl_team VALUES ('JAX','Fictional JAX')")
        players = [
            (f"dc-{i:06}", "player", f"Fictional Runner {i}", "RB", None, None, None)
            for i in range(1, 81)
        ]
        players.extend((
            ("dc-000081", "player", "Fictional Kicker", "K", None, None, None),
            ("dc-000082", "player", "Fictional Runner Alias", "RB", None, None, None),
            ("dst-JAX", "team_defense", "Fictional Defense", "DST", None, None, "JAX"),
        ))
        conn.executemany("INSERT INTO player VALUES (?, ?, ?, ?, ?, ?, ?)", players)
        conn.execute("INSERT INTO player_merge VALUES ('dc-000082', 'dc-000001')")
        conn.executemany("INSERT INTO stat_definition VALUES (?, ?, ?, ?, ?)", (
            (code, label, unit, int(code != "pts_allowed"), entity)
            for mapping, entity in ((PLAYER_STATS, "player"), (TEAM_STATS, "team_defense"))
            for _, code, label, unit in mapping
        ))
        source_hash = "a" * 64
        conn.execute("INSERT INTO source_file VALUES (?, 'ffc.adp', 'https://example.invalid/', NULL, 'fixture', 0)",
                     (source_hash,))
        conn.execute("INSERT INTO adp_snapshot VALUES ('fictional', 'ffc.adp', NULL, 'ppr', 12, NULL, NULL, NULL, NULL, ?)",
                     (source_hash,))
        evidence = {
            "snapshot_id": "fictional", "file_sha256": source_hash, "held_since": None,
            "evidence_kind": "dated_archive", "evidence_ref": "synthetic", "imported_at": "2026-08-22T00:00:00Z",
        }
        conn.execute("INSERT INTO snapshot_availability VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (*evidence.values(), availability_digest(evidence)))
        digest = canonical_digest(conn)
        conn.execute("INSERT INTO data_pack VALUES (?, ?, '1', 'fixture', '2026-08-22T00:00:00Z')", (f"dp-{digest[:12]}", digest))
        conn.commit()
    return path
