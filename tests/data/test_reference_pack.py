"""Synthetic source fixtures for the Phase B reference pack."""

import csv
import gzip
from contextlib import closing
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

from draftcompass.data import pack
from draftcompass.data.__main__ import main
from draftcompass.data.export import export_mockup
from draftcompass.data.dst_points import PBP_COLUMNS, SCHEDULE_COLUMNS
from draftcompass.data.team_history import ROSTER_COLUMNS, WEEK_COLUMNS
from draftcompass.data.inputs import (
    DST_SOURCE_KEYS, FFC, ROSTER_SOURCE_KEYS, SOURCE_KEYS, DataError, archived_adp, availability_digest, cache_record, json_line,
    load_adp, pinned_inputs, read_json,
)
from draftcompass.data.registry import (
    PLAYER_COLUMNS, backup_registry, checked_registry, normalized_name, register,
)

ARCHIVE = """# 2026 fantasy football ADP · 12-team PPR
Fetched live 2026-08-21/22 from fantasyfootballcalculator.com/adp/ppr
| Rank | Player | Pos | Team | ADP |
| --- | --- | --- | --- | --- |
| 1 | Synth Quarterback | QB | IND | 1.00 |
| 2 | Synth Runner Jr. | RB | IND | 2.00 |
| 3 | Synth Receiver | WR | JAX | 2.00 |
| 4 | Synth Defense | DEF | JAX | 4.00 |
| 5 | Synth Rookie Back | RB | IND | 5.00 |
| 6 | Synth Rookie Wideout | WR | JAX | 6.00 |
"""
DIRECTORY = [
    ("fiction-1", "Synth Quarterback", "QB", "IND", "", "2025"),
    ("fiction-2", "Synth Runner", "RB", "IND", "", "2025"),
    ("fiction-3", "Synth Receiver", "WR", "JAX", "", "2025"),
    ("fiction-4", "Synth Rookie Back", "RB", "IND", "", "2026"),
    ("fiction-5", "Synth Rookie Wideout", "WR", "JAX", "", "2026"),
]
PLAYER_COLUMNS_SOURCE = ("passing_tds", "carries", "targets", "receptions")
TEAM_COLUMNS_SOURCE = ("def_sacks", "def_interceptions", "pts_allowed")


def csv_data(headers, rows):
    handle = io.StringIO(newline="")
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return handle.getvalue().encode()


def fixture_sources():
    return {
        "player_directory": csv_data(
            ("gsis_id", "display_name", "position", "latest_team", "birth_date", "rookie_season"),
            DIRECTORY,
        ),
        "player_week": csv_data(
            ("player_id", "position", "season", "season_type", "game_id", "week", "team", "opponent_team",
             *PLAYER_COLUMNS_SOURCE),
            [
                ("fiction-1", "QB", 2025, "REG", "2025_01_IND_JAX", 1, "IND", "JAX", 2, 5, "", ""),
                ("fiction-1", "QB", 2025, "REG", "2025_02_JAX_IND", 2, "IND", "JAX", 1, 3, "", ""),
                ("fiction-2", "RB", 2025, "REG", "2025_01_IND_JAX", 1, "IND", "JAX", "", 18, 4, 3),
                ("fiction-2", "RB", 2025, "REG", "2025_02_JAX_IND", 2, "IND", "JAX", "", 22, 6, 5),
                ("fiction-3", "WR", 2025, "REG", "2025_01_IND_JAX", 1, "IND", "JAX", "", 1, 9, 6),
                ("fiction-3", "WR", 2025, "REG", "2025_02_JAX_IND", 2, "JAX", "IND", "", "", 7, 5),
                ("", "", 2025, "REG", "2025_02_JAX_IND", 2, "IND", "JAX", 0, 0, 0, 0),
            ],
        ),
        "player_reg": csv_data(
            ("player_id", "position", "season", "season_type", "games", *PLAYER_COLUMNS_SOURCE),
            [
                ("fiction-1", "QB", 2025, "REG", 2, 3, 8, "", ""),
                ("fiction-2", "RB", 2025, "REG", 2, "", 40, 10, 8),
                ("fiction-3", "WR", 2025, "REG", 2, "", 1, 16, 11),
            ],
        ),
        "player_post": csv_data(("player_id", "position", "season", "season_type", "games", *PLAYER_COLUMNS_SOURCE), []),
        "team_week": csv_data(
            ("team", "season", "season_type", "game_id", "week", "opponent_team", *TEAM_COLUMNS_SOURCE),
            [
                ("JAX", 2025, "REG", "2025_01_IND_JAX", 1, "IND", 3, 1, 17),
                ("JAX", 2025, "REG", "2025_02_JAX_IND", 2, "IND", 2, 0, 24),
            ],
        ),
        "team_reg": csv_data(
            ("team", "season", "season_type", "games", *TEAM_COLUMNS_SOURCE),
            [("JAX", 2025, "REG", 2, 5, 1, 41)],
        ),
        "team_post": csv_data(("team", "season", "season_type", "games", *TEAM_COLUMNS_SOURCE), []),
    }


def add_archive(root, content):
    raw = content.encode()
    _, _, evidence = archived_adp(raw)
    return cache_record(root, "ffc.adp", raw, f"{FFC}/adp/ppr", archive_evidence=evidence)


@pytest.fixture
def pinned(tmp_path):
    root = tmp_path / "data"
    manifest = {"season": 2025}
    sources = fixture_sources()
    for key, raw in sources.items():
        source, _, filename = SOURCE_KEYS[key]
        manifest[key] = cache_record(root, source, raw, f"https://example.invalid/{filename}")
    manifest["adp"] = add_archive(root, ARCHIVE)
    manifest["registry"] = register(root, manifest)["registry"]
    return root, manifest


def test_canonical_contract_example():
    with closing(sqlite3.connect(":memory:")) as conn:
        pack.initialize_schema(conn)
        conn.execute("INSERT INTO nfl_team VALUES ('PHI', 'Philadelphia Eagles')")
        conn.execute("INSERT INTO team_alias VALUES ('PHL', 'PHI')")
        assert pack.canonical_digest(conn) == "2e1e1ac5d95147a537707a32a78e0eda42ad2e360d5158c1773862ba02b1ae48"


def test_worked_example_and_export(pinned, tmp_path):
    root, manifest = pinned
    versions = read_json(root / "registry" / "current.json")
    result = pack.build_pack(root, manifest)
    report = read_json(Path(result["report"]))
    assert report["no_games"] == 2
    assert report["adp_matches"] == {"id": 1, "name": 5}
    assert report["adp_provenance"]["evidence_kind"] == "dated_archive"
    assert report["adp_provenance"]["held_since"] is None
    assert report["weekly"]["player_week"]["out_of_scope_rows"] == {"unassigned": 1}
    assert all(not summary["mismatches"] for summary in report["reconciliation"].values())
    assert read_json(root / "registry" / "current.json") == versions
    with closing(pack.open_pack(Path(result["pack"]))) as conn:
        totals = dict(conn.execute("""
            SELECT p.display_name, group_concat(stat_code || '=' || total, ',') FROM (
                SELECT stat.player_uid, stat.stat_code, CAST(SUM(stat.value) AS INTEGER) AS total
                FROM player_game_stat AS stat JOIN stat_definition AS d USING (stat_code)
                WHERE season_type = 'REG' AND d.summable = 1
                GROUP BY stat.player_uid, stat.stat_code ORDER BY stat.stat_code
            ) AS facts JOIN player AS p USING (player_uid) GROUP BY p.display_name
        """))
        assert totals == {
            "Jacksonville Jaguars Defense": "def_int=1,def_sack=5",
            "Synth Quarterback": "pass_td=3,rush_att=8",
            "Synth Receiver": "rec=11,rush_att=1,targets=16",
            "Synth Runner": "rec=8,rush_att=40,targets=10",
        }
        assert conn.execute("SELECT value FROM player_game_stat WHERE stat_code = 'pts_allowed' ORDER BY week").fetchall() == [
            ("17.00",), ("24.00",),
        ]
        assert conn.execute("SELECT observed_at FROM adp_snapshot").fetchone() == (None,)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM adp_entry")
    output = tmp_path / "mockup.json"
    export_mockup(Path(result["pack"]), output)
    entries = json.loads(output.read_text())
    assert [entry["rank"] for entry in entries] == list(range(1, 7))
    assert [entry["adp"] for entry in entries[1:3]] == ["2.0", "2.0"]
    assert entries[2]["team"] == "JAX" and entries[2]["stats"]["teams"] == ["IND", "JAX"]
    assert entries[2]["stats"]["state"] == "matched"
    assert [entry["stats"]["state"] for entry in entries[-2:]] == ["no-games", "no-games"]


def test_reproducible_pack_and_stat_correction(pinned, tmp_path, monkeypatch):
    root, manifest = pinned
    original = pack.build_pack(root, manifest)
    clone = tmp_path / "rebuilt"
    shutil.copytree(root, clone, ignore=shutil.ignore_patterns("packs", "reports"))
    monkeypatch.setattr(pack, "utc_now", lambda: "2099-01-01T00:00:00Z")
    rebuilt = pack.build_pack(clone, manifest)
    assert rebuilt["digest"] == original["digest"]
    assert rebuilt["pack_id"] == original["pack_id"]
    assert read_json(Path(rebuilt["report"]))["pack_built_at"] == "2099-01-01T00:00:00Z"
    assert read_json(Path(original["report"]))["pack_built_at"] != "2099-01-01T00:00:00Z"
    raw = fixture_sources()
    new_week = cache_record(root, SOURCE_KEYS["player_week"][0],
                            raw["player_week"].replace(b"JAX,2,5", b"JAX,4,5"), "https://example.invalid/player-week")
    new_summary = cache_record(root, SOURCE_KEYS["player_reg"][0],
                               raw["player_reg"].replace(b"REG,2,3,8", b"REG,2,5,8"), "https://example.invalid/player-reg")
    corrected = pack.build_pack(root, {**manifest, "player_week": new_week, "player_reg": new_summary,
                                      "previous_player_week": manifest["player_week"]})
    assert corrected["digest"] != original["digest"]
    report = read_json(Path(corrected["report"]))
    assert len(report["corrections"]["player_week"]) == 1
    assert report["corrections"]["player_week"][0]["before"][-1] == "2.00"
    assert report["corrections"]["player_week"][0]["after"][-1] == "4.00"


def test_interruption_and_reconciliation_preserve_published_pack(pinned):
    root, manifest = pinned
    original = pack.build_pack(root, manifest)
    before = Path(original["pack"]).read_bytes()
    source = fixture_sources()["player_reg"].replace(b"REG,2,3,8", b"REG,2,4,8")
    misreported = cache_record(root, SOURCE_KEYS["player_reg"][0], source, "https://example.invalid/player-reg")
    with pytest.raises(DataError, match="failed reconciliation"):
        pack.build_pack(root, {**manifest, "player_reg": misreported})
    assert list((root / "packs").glob("*.sqlite")) == [Path(original["pack"])]
    interrupted = subprocess.run([sys.executable, "-c", """
import json, os, sys
from pathlib import Path
from draftcompass.data import pack
initialize = pack.initialize_schema
def interrupt(conn):
    initialize(conn)
    os._exit(35)
pack.initialize_schema = interrupt
pack.build_pack(Path(sys.argv[1]), json.loads(sys.argv[2]))
""", str(root), json.dumps(manifest)], check=False, timeout=20)
    assert interrupted.returncode == 35
    assert any(path.stat().st_size > 0 for path in (root / "packs").glob("*.partial"))
    assert Path(original["pack"]).read_bytes() == before
    assert list((root / "packs").glob("*.sqlite")) == [Path(original["pack"])]


def test_availability_evidence_and_unknown_archive_time(pinned, monkeypatch):
    root, manifest = pinned
    original = pack.build_pack(root, manifest)
    cache = root / "raw" / "manifest.json"
    raw_manifest = read_json(cache)
    raw_manifest[manifest["player_directory"]]["retrieved_at"] = "2099-01-01T00:00:00Z"
    archive = raw_manifest[manifest["adp"]]["availability"]
    archive["imported_at"] = "2099-01-01T00:00:00Z"
    archive["record_digest"] = availability_digest(archive)
    cache.write_bytes(json_line(raw_manifest))
    assert pack.build_pack(root, manifest)["digest"] == original["digest"]
    archive["evidence_ref"] = "changed"
    cache.write_bytes(json_line(raw_manifest))
    with pytest.raises(DataError, match="availability digest"):
        load_adp(pinned_inputs(root, manifest, ("adp",))["adp"])


def test_live_refetch_and_future_snapshot(pinned, monkeypatch):
    root, manifest = pinned
    raw = json_line({"meta": {"type": "ppr", "teams": 12, "observed_at": "2026-08-20T01:00:00Z"},
                     "players": [{"player_id": 888, "name": "Synth Quarterback", "position": "QB", "team": "IND",
                                  "adp": 1.1, "high": 1, "low": 3, "stdev": 0.4}]})
    url = f"{FFC}/api/v1/adp/ppr?teams=12&year=2026"
    times = iter(("2026-08-21T01:00:00Z", "2026-08-20T00:00:00Z"))
    monkeypatch.setattr("draftcompass.data.inputs.utc_now", lambda: next(times))
    live = cache_record(root, "ffc.adp", raw, url)
    assert cache_record(root, "ffc.adp", raw, url) == live
    _, entries, provenance = load_adp(pinned_inputs(root, {"adp": live}, ("adp",))["adp"])
    assert provenance["held_since"] == "2026-08-21T01:00:00Z"
    assert entries[0]["min"] == "1.00" and entries[0]["stdev"] == "0.40"
    built = pack.build_pack(root, {**manifest, "adp": live})
    manifest_file = root / "raw" / "manifest.json"
    cached = read_json(manifest_file)
    cached[live]["retrieved_at"] = "2026-08-22T01:00:00Z"
    evidence = cached[live]["availability"]
    evidence["held_since"] = cached[live]["retrieved_at"]
    evidence["record_digest"] = availability_digest(evidence)
    manifest_file.write_bytes(json_line(cached))
    assert pack.build_pack(root, {**manifest, "adp": live})["digest"] == built["digest"]
    future = cache_record(root, "ffc.adp", raw.replace(b'"player_id":888', b'"player_id":889'), url)
    with pytest.raises(DataError, match="observed_at is later"):
        pack.build_pack(root, {**manifest, "adp": future})


@pytest.mark.parametrize("old,new", [("| 2 |", "| 1 |"), ("| WR | JAX | 2.00 |", "| WR | JAX | 1.00 |")])
def test_invalid_source_rank_or_order(old, new):
    with pytest.raises(DataError, match="Duplicate ADP rank|decreases as"):
        archived_adp(ARCHIVE.replace(old, new).encode())


def test_duplicate_adp_player_rejected(pinned):
    root, manifest = pinned
    duplicate = add_archive(root, ARCHIVE.replace("Synth Rookie Back", "Synth Runner Jr."))
    with pytest.raises(DataError, match="1 ADP identities"):
        pack.build_pack(root, {**manifest, "adp": duplicate})


def test_local_alias_for_ambiguous_player(pinned, tmp_path):
    root, manifest = pinned
    raw = fixture_sources()["player_directory"] + b"fiction-6,Synth Runner Sr.,RB,IND,,2025\n"
    directory = cache_record(root, SOURCE_KEYS["player_directory"][0], raw, "https://example.invalid/player-directory")
    explicit = {**manifest, "player_directory": directory}
    with pytest.raises(DataError, match="candidates"):
        register(root, explicit)
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,position,gsis_id\nSynth Runner Jr.,RB,fiction-1\n")
    with pytest.raises(DataError, match="ADP positions conflict"):
        register(root, explicit, aliases)
    aliases.write_text("alias,position,gsis_id\nSynth Runner Jr.,RB,fiction-2\n")
    versions = register(root, explicit, aliases)["registry"]
    assert versions == register(root, explicit)["registry"]
    report = read_json(Path(pack.build_pack(root, {**explicit, "registry": versions})["report"]))
    assert report["adp_matches"]["alias"] == 1
    for raw_name, expected in (("James Cook III", "james cook"), ("Kenneth Walker III", "kenneth walker"),
                               ("A.J. Brown", "aj brown"), ("Ja'Marr Chase", "jamarr chase")):
        assert normalized_name(raw_name) == expected


def registry_player(uid, gsis_id):
    return dict(zip(PLAYER_COLUMNS, (uid, "player", "Synthetic Runner", "RB", "", gsis_id, "", "fixture")))


@pytest.mark.parametrize("players,merges", [
    ([("dc-000001", "fiction-1"), ("dc-000001", "fiction-2")], []),
    ([("dc-000001", "fiction-1"), ("dc-000002", "fiction-1")], []),
    ([("dc-000001", "fiction-1")], [("dc-000001", "dc-000001")]),
    ([("dc-000001", "fiction-1"), ("dc-000002", "fiction-2"), ("dc-000003", "fiction-3")],
     [("dc-000001", "dc-000002"), ("dc-000002", "dc-000003")]),
    ([("dc-000001", "fiction-1"), ("dc-000002", "fiction-2"), ("dc-000003", "fiction-3")],
     [("dc-000001", "dc-000002"), ("dc-000001", "dc-000003")]),
])
def test_invalid_registry_and_merges(players, merges):
    with pytest.raises(DataError):
        checked_registry([registry_player(*player) for player in players], [],
                         [{"old_uid": old, "merged_into": target} for old, target in merges])


def test_path_override_manifest_and_backup(pinned, tmp_path, monkeypatch):
    root, manifest = pinned
    monkeypatch.setenv("DRAFTCOMPASS_DATA_DIR", str(root))
    manifest_file = tmp_path / "selection with spaces.json"
    manifest_file.write_bytes(json_line(manifest))
    assert main(["build", "--manifest", str(manifest_file)]) == 0
    backup = tmp_path / "registry backup"
    assert main(["backup-registry", "--output", str(backup)]) == 0
    assert read_json(backup / "current.json") == manifest["registry"]
    assert set((backup / "versions").iterdir())
    assert backup_registry(root, tmp_path / "second backup") == manifest["registry"]
    assert main(["build", "--manifest", str(tmp_path / "missing.json")]) == 3


def test_dst_enrichment_is_opt_in_and_preserves_old_pack(pinned):
    root, manifest = pinned
    before = pack.build_pack(root, manifest)
    old_path = Path(before["pack"])
    old_bytes = old_path.read_bytes()
    fixtures = fixture_sources()
    expanded = dict(manifest)
    team_week = fixtures["team_week"].decode().strip().splitlines()
    team_week.extend(line.replace("JAX,2025", "IND,2025", 1).replace(",IND,", ",JAX,", 1) for line in team_week[1:])
    team_reg = fixtures["team_reg"].decode().strip().splitlines()
    team_reg.append(team_reg[-1].replace("JAX", "IND", 1))
    for key, raw in (("team_week", "\n".join(team_week)), ("team_reg", "\n".join(team_reg))):
        expanded[key] = cache_record(root, SOURCE_KEYS[key][0], (raw + "\n").encode(), "https://example.invalid/synthetic")

    schedule = []
    plays = []
    for week, game in enumerate(("2025_01_IND_JAX", "2025_02_JAX_IND"), 1):
        value = {"season": 2025, "game_type": "REG", "week": week, "game_id": game, "home_team": "IND",
                 "away_team": "JAX", "home_score": 3, "away_score": 0}
        schedule.append([value.get(column, "") for column in SCHEDULE_COLUMNS])
        value.update(season_type="REG", play_id=1, total_home_score=3, total_away_score=0, posteam="IND", field_goal_result="made")
        plays.append([value.get(column, "") for column in PBP_COLUMNS])
    expanded["dst_schedule"] = cache_record(root, DST_SOURCE_KEYS["dst_schedule"][0], csv_data(SCHEDULE_COLUMNS, schedule),
                                            "https://example.invalid/scores")
    expanded["dst_pbp"] = cache_record(root, DST_SOURCE_KEYS["dst_pbp"][0], gzip.compress(csv_data(PBP_COLUMNS, plays), mtime=0),
                                       "https://example.invalid/plays")
    result = pack.build_pack(root, expanded)
    assert result["digest"] != before["digest"]
    assert pack.build_pack(root, expanded)["digest"] == result["digest"]
    assert pack.build_pack(root, manifest)["digest"] == before["digest"]
    assert old_path.read_bytes() == old_bytes
    report = read_json(Path(result["report"]))["dst_points_allowed"]
    assert report["team_games"] == {"REG": 4}
    with closing(pack.open_pack(Path(result["pack"]))) as conn:
        rows = conn.execute("SELECT player_uid, stat_code, value FROM player_game_stat WHERE stat_code = 'opa' ORDER BY player_uid, week")
        assert rows.fetchall() == [("dst-IND", "opa", "0")] * 2 + [("dst-JAX", "opa", "3")] * 2
    with pytest.raises(DataError, match="failed event classification, final-score reconciliation, or weekly matchup parity"):
        pack.build_pack(root, {**expanded, "team_week": manifest["team_week"], "team_reg": manifest["team_reg"]})


def test_opt_in_team_history_pins_cutoff_and_preserves_legacy_digest(pinned):
    root, manifest = pinned
    original = pack.build_pack(root, manifest)
    raw_rosters = csv_data(ROSTER_COLUMNS, [(2025, 1, "REG", "fiction-1", "JAX", "ACT")])
    raw_schedule = csv_data(WEEK_COLUMNS, [(2025, 1, "REG", "2025-09-08", 14, 7)])
    request = {**manifest,
               "roster_weekly": cache_record(root, ROSTER_SOURCE_KEYS["roster_weekly"][0], raw_rosters, "urn:rosters"),
               "dst_schedule": cache_record(root, DST_SOURCE_KEYS["dst_schedule"][0], raw_schedule, "urn:finals")}
    with pytest.raises(DataError, match="ADP observation date is unknown"):
        pack.build_pack(root, request)
    early = pack.build_pack(root, {**request, "roster_as_of": "2025-09-07"})
    dated = pack.build_pack(root, {**request, "roster_as_of": "2025-09-08"})
    assert len({original["pack_id"], early["pack_id"], dated["pack_id"]}) == 3
    assert pack.build_pack(root, manifest)["digest"] == original["digest"]
    assert pack.build_pack(root, {**request, "roster_as_of": "2025-09-08"})["digest"] == dated["digest"]
    with closing(pack.open_pack(Path(dated["pack"]))) as conn:
        assert conn.execute("SELECT team, date_basis FROM player_team_observation").fetchall() == [("JAX", "week_last_game")]
        assert conn.execute("SELECT count(*) FROM stat_dataset WHERE source_id = 'dc.dst_points_allowed'").fetchone() == (0,)
        assert conn.execute("SELECT src_team FROM adp_entry WHERE source_rank = 1").fetchone() == ("IND",)
