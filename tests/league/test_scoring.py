from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pytest

from draftcompass.data.inputs import DataError
from draftcompass.league.__main__ import main
from draftcompass.league.config import config_digests, import_config, normalize_config
from draftcompass.league.mfl import mfl_config, mfl_scoring
from draftcompass.league.rules import score_game

CAPTURE_SHAPE = Path(__file__).with_name("fixtures") / "mfl-scoring-shape.json"
OFFENSE = {
    "pass_td": 2, "pass_yd": 250, "pass_int": 1, "pass_2pt": 1,
    "rush_td": 1, "rush_yd": -5, "rush_att": 8, "rush_2pt": 1,
    "rec_td": 1, "rec_yd": 30, "rec": 4, "targets": 8, "rec_2pt": 1,
    "fumbles_lost": 1,
}
DEFENSE = {
    "team_fg_made": 2, "team_fg_missed": 1, "team_pat_made": 3, "team_pat_missed": 1,
    "def_fum_rec": 1, "def_int": 2, "def_fg_block": 1, "def_punt_block": 1, "def_pat_block": 1,
    "def_sack": 2, "def_safety": 1, "def_td": 1, "st_td": 1,
}


@pytest.mark.parametrize("position,total,rule_scores", [
    ("QB", "37.5", {"pass_int": "-1"}),
    ("RB", "41.5", {"pass_int": "-1", "rush_att": "2", "rec": "2"}),
    ("WR", "44.5", {"rec": "4", "targets": "2"}),
    ("TE", "44.5", {"rec": "4", "targets": "2"}),
])
def test_each_offensive_rule(league_config, position, total, rule_scores):
    expected = {
        "pass_td": "10", "pass_yd": "10", "pass_2pt": "2", "rush_td": "6", "rush_yd": "-0.5",
        "rush_2pt": "2", "rec_td": "6", "rec_yd": "3", "rec_2pt": "2", "fumbles_lost": "-2",
    }
    config = normalize_config(league_config)
    result = score_game(config, position, OFFENSE)
    assert (result["status"], result["points"]) == ("exact", total)
    actual = {key.split(":")[0]: value for key, value in result["rules"].items()}
    assert actual == {**expected, **rule_scores}


@pytest.mark.parametrize("pa,total,pa_value", [
    (0, "46", "12"), (1, "43", "9"), (3, "43", "9"), (4, "40", "6"), (9, "40", "6"),
    (10, "37", "3"), (13, "37", "3"), (14, "34", "0"), (16, "34", "0"), (17, "32", "-2"),
    (19, "32", "-2"), (20, "30", "-4"), (35, "20", "-14"), (99, "-22", "-56"),
])
def test_all_defense_rules_and_points_boundaries(league_config, pa, total, pa_value):
    config = normalize_config(league_config)
    offensive_points = max(pa - 6, 0)
    returns = pa - offensive_points
    result = score_game(config, "DST", {**DEFENSE, "opa": offensive_points, "stpa": returns})
    actual = {key.split(":")[0]: value for key, value in result["rules"].items()}
    assert result["status"] == "exact" and result["points"] == total
    assert actual == {
        "team_fg_made": "6", "team_fg_missed": "-1", "team_pat_made": "3", "team_pat_missed": "-1",
        "def_fum_rec": "2", "def_int": "4", "def_fg_block": "1", "def_punt_block": "1", "def_pat_block": "1",
        "def_sack": "2", "def_safety": "4", "dst_total_td": "12", "dst_points_allowed": pa_value,
    }


def test_missing_zero_and_out_of_range(league_config):
    config = normalize_config(league_config)
    missing = score_game(config, "DST", {**DEFENSE, "opa": 0})
    assert missing["status"] == "partial" and missing["points"] == "34"
    assert missing["unscored"]["dst_points_allowed"] == {"reason": "missing", "inputs": ["stpa"]}
    zero = score_game(config, "QB", dict.fromkeys(OFFENSE, 0))
    assert zero["status"] == "exact" and zero["points"] == "0"
    unscored = score_game(config, "QB", {**OFFENSE, "rush_yd": -51})
    assert unscored["status"] == "partial"
    assert unscored["unscored"]["rush_yd"] == {"reason": "outside_range", "value": "-51"}
    excluded = score_game(config, "DST", {**DEFENSE, "opa": 101, "stpa": 0})
    assert excluded["status"] == "partial" and excluded["unscored"]["dst_points_allowed"]["reason"] == "outside_range"


def test_bad_lineup_bounds_formulas_and_overlapping_rules(league_config):
    config = deepcopy(league_config)
    for rule in config["lineup"]:
        if rule["position"] != "DST":
            rule.update(min=0, max=2)
    with pytest.raises(DataError, match="cannot produce"):
        normalize_config(config)
    config = deepcopy(league_config)
    config["scoring_rules"][0]["range_min"] = 100
    with pytest.raises(DataError, match="reversed bounds"):
        normalize_config(config)
    config = deepcopy(league_config)
    config["scoring_rules"].append({**config["scoring_rules"][0], "rule_id": "overlap"})
    with pytest.raises(DataError, match="Overlapping rules"):
        normalize_config(config)
    config = deepcopy(league_config)
    config["scoring_rules"].append({"rule_id": "double-count", "stat_code": "opa",
                                    "positions": ["DST"], "rule_type": "per_unit", "params": {"points": "1"}})
    with pytest.raises(DataError, match="both .* and a component"):
        normalize_config(config)
    config = deepcopy(league_config)
    config["formulas"][0]["unit"] = "yards"
    with pytest.raises(DataError, match="incompatible units"):
        normalize_config(config)


def league_response(config):
    lineup = [
        {"name": "Def" if row["position"] == "DST" else row["position"],
         "limit": str(row["min"]) if row["min"] == row["max"] else f"{row['min']}-{row['max']}"}
        for row in config["lineup"]
    ]
    return {"league": {
        "id": "9000", "year": "2026", "name": "Synthetic MFL League", "rosterSize": "18", "injuredReserve": "4",
        "starters": {"count": "12", "iop_starters": "11", "position": lineup},
        "franchises": {"count": "12", "franchise": [{"id": team["team_id"], "name": f"Alias {team['team_id']}",
                                                    "owner_name": "Example Owner"} for team in config["teams"]]},
        "rosterLimits": {"position": {"name": "RB", "limit": "0-0"}},
    }}


def test_mfl_shape_local_config_semantic_parity_and_cli(tmp_path, league_config):
    order = {key: league_config[key] for key in ("rounds", "snake_order", "trades")}
    captures = tmp_path / "MFL capture"
    captures.mkdir()
    (captures / "league.json").write_text(json.dumps(league_response(league_config)))
    rules = json.loads(CAPTURE_SHAPE.read_text())
    (captures / "rules.json").write_text(json.dumps(rules))
    draft_order = tmp_path / "order.json"
    draft_order.write_text(json.dumps(order))
    other, diagnosis = mfl_config(league_response(league_config), rules, order, season=2026,
                                  league_id="9000", owner_team="04")
    assert diagnosis["order_source"] == "owner_config"
    assert "RB 0-0" in diagnosis["warnings"][0]
    local = normalize_config(league_config)
    mfl = normalize_config(other)
    local_full, local_meaning = config_digests(local)
    mfl_full, mfl_meaning = config_digests(mfl)
    assert mfl_meaning == local_meaning
    assert mfl_full != local_full
    assert len(mfl["scoring_rules"]) == 65
    assert mfl["scoring_rules"] == local["scoring_rules"]
    workspace = tmp_path / "local workspace.sqlite"
    assert main(["--workspace", str(workspace), "import-mfl", "--responses", str(captures),
                 "--season", "2026", "--league", "9000", "--owner-team", "04", "--order", str(draft_order)]) == 0
    with closing(sqlite3.connect(workspace)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (1,)
        assert conn.execute("SELECT semantic_digest FROM league_config_version").fetchone() == (local_meaning,)
    # Deliberately future schema versions are refused without changing the workspace.
    with closing(sqlite3.connect(workspace)) as conn:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    before = workspace.read_bytes()
    with pytest.raises(DataError, match="Unsupported workspace schema version"):
        import_config(workspace, league_config)
    assert workspace.read_bytes() == before


def test_unknown_mfl_rule_and_http_200_error(league_config):
    rules = json.loads(CAPTURE_SHAPE.read_text())
    rules["rules"]["positionRules"][0]["rule"][0]["event"]["$t"] = "UNKNOWN-TEST-EVENT"
    with pytest.raises(DataError, match="Unmapped MFL event code"):
        mfl_scoring(rules)
    response = {"error": {"$t": "API requires logged in user in league ID 9000"}}
    with pytest.raises(DataError, match="requires league login"):
        mfl_config(response, rules, {}, season=2026, league_id="9000", owner_team="04")
