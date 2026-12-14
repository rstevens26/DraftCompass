"""Normalize versioned league rules and store them in the local workspace."""

from collections import Counter
from contextlib import closing
from decimal import Decimal
from itertools import groupby
import json

from draftcompass.data.inputs import DataError, MissingInput, integer, json_line, required, sha256, text, utc_now
from draftcompass.data.pack import open_pack
from draftcompass.data.registry import POSITIONS

from .rules import BASE_STATS, MISSING_PACK_STATS, decimal_string, score_game, sorted_positions, validate_formulas, validate_rules
from .workspace import workspace


def object_rows(value, label):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise DataError(f"{label} must be a list of objects")
    return value


def normalize_config(data):
    eligible = sorted_positions(data.get("draft_positions"), POSITIONS, "Draft eligibility")
    league = {
        "league_id": required(data.get("league_id"), "league ID"),
        "league_name": required(data.get("league_name"), "league name"),
        "platform": text(data.get("platform")) or None,
        "platform_league_id": text(data.get("platform_league_id")) or None,
        "season": integer(data.get("season"), "league season", minimum=1920),
        "rounds": integer(data.get("rounds"), "draft rounds", minimum=1),
        "active_roster_size": integer(data.get("active_roster_size"), "active roster size", minimum=1),
        "ir_slots": integer(data.get("ir_slots"), "IR slots"),
        "starter_total": integer(data.get("starter_total"), "starter total", minimum=1),
        "offense_starter_total": integer(data.get("offense_starter_total"), "offense starter total", minimum=1),
        "draft_positions": eligible,
    }
    if league["starter_total"] != league["offense_starter_total"] + 1 or league["starter_total"] > league["active_roster_size"]:
        raise DataError("The starting lineup needs exactly one DST in addition to the offense and must fit the active roster")

    teams = {}
    for row in object_rows(data.get("teams"), "teams"):
        team_id = required(row.get("team_id"), "team ID")
        if team_id in teams:
            raise DataError(f"Duplicate team ID: {team_id}")
        is_me = row.get("is_me", False)
        if not isinstance(is_me, bool):
            raise DataError(f"{team_id} is_me must be true or false")
        teams[team_id] = {"team_id": team_id, "name": required(row.get("name"), "team name"),
                          "owner_label": text(row.get("owner_label")) or None, "is_me": is_me}
    if not teams or sum(row["is_me"] for row in teams.values()) != 1:
        raise DataError("The league needs teams and exactly one owner's team")
    snake = data.get("snake_order")
    if not isinstance(snake, list) or any(not isinstance(item, str) for item in snake) or (
        len(snake) != len(teams) or set(snake) != teams.keys()
    ):
        raise DataError("Snake order must contain each team ID exactly once")
    count = len(teams)
    league["team_count"] = count
    trades = {}
    for item in object_rows(data.get("trades", []), "trades"):
        pick = integer(item.get("pick"), "traded pick", minimum=1)
        owner = required(item.get("to"), "trade owner")
        if pick in trades or pick > count * league["rounds"] or owner not in teams:
            raise DataError(f"Invalid or duplicate traded pick {pick} to {owner}")
        trades[pick] = owner
    order = []
    for round_number in range(1, league["rounds"] + 1):
        slots = range(count) if round_number % 2 else range(count - 1, -1, -1)
        for slot in slots:
            overall = len(order) + 1
            original = snake[slot]
            current = trades.get(overall, original)
            order.append({
                "overall_pick": overall, "round": round_number, "round_slot": slot + 1,
                "original_team_id": original, "current_team_id": current,
            })

    lineup = {}
    for row in object_rows(data.get("lineup"), "lineup"):
        position = required(row.get("position"), "lineup position")
        minimum = integer(row.get("min"), f"{position} minimum")
        maximum = integer(row.get("max"), f"{position} maximum")
        if position in lineup or position not in eligible or minimum > maximum:
            raise DataError(f"Invalid or duplicate lineup rule for {position}")
        lineup[position] = {"position": position, "min": minimum, "max": maximum}
    if lineup.keys() != set(eligible) or lineup.get("DST") != {"position": "DST", "min": 1, "max": 1}:
        raise DataError("Lineup rules must cover eligible positions and require exactly one DST")
    offense = [row for code, row in lineup.items() if code != "DST"]
    if not sum(row["min"] for row in offense) <= league["offense_starter_total"] <= sum(row["max"] for row in offense):
        raise DataError("Offensive lineup minimums and maximums cannot produce the starter total")
    formulas = validate_formulas(object_rows(data.get("formulas", []), "formulas"), eligible)
    rules = validate_rules(object_rows(data.get("scoring_rules"), "scoring_rules"), formulas, eligible)
    return {
        **league, "teams": [teams[key] for key in sorted(teams)],
        "lineup": [lineup[key] for key in sorted(lineup)], "order": order,
        "scoring_rules": rules, "formulas": [formulas[key] for key in sorted(formulas)],
    }


def canonical(value):
    return json_line(json.loads(json.dumps(value, sort_keys=True, ensure_ascii=False)))


def config_digests(config):
    semantic = {key: value for key, value in config.items() if key not in ("league_name", "teams")}
    semantic["teams"] = [team["team_id"] for team in config["teams"]]
    return sha256(canonical(config)), sha256(canonical(semantic))


def import_config(path, data):
    config = normalize_config(data)
    full_digest, semantic_digest = config_digests(config)
    version_id = f"cfg-{full_digest[:12]}"
    with workspace(path, writable=True, create=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT content_digest FROM league_config_version WHERE version_id = ?", (version_id,)).fetchone()
        if existing:
            if existing["content_digest"] != full_digest:
                raise DataError(f"League config ID collision: {version_id}")
            load_config(conn, version_id)
            conn.commit()
            return {"version_id": version_id, "semantic_digest": semantic_digest, "reused": True}
        league_id = config["league_id"]
        platform = config["platform"], config["platform_league_id"]
        existing = conn.execute("SELECT platform, platform_league_id FROM league WHERE league_id = ?", (league_id,)).fetchone()
        if existing and tuple(existing) != platform:
            raise DataError("League ID already identifies a different platform league")
        if not existing:
            conn.execute("INSERT INTO league VALUES (?, ?, ?, ?)", (league_id, config["league_name"], *platform))
        conn.execute("""
            INSERT INTO league_config_version VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            version_id, league_id, config["league_name"], config["season"], config["team_count"], config["rounds"],
            config["active_roster_size"], config["ir_slots"], config["starter_total"], config["offense_starter_total"],
            canonical(config["draft_positions"]).decode().strip(), semantic_digest, full_digest, utc_now(),
        ))
        conn.executemany("INSERT INTO fantasy_team VALUES (?, ?, ?, ?, ?)", (
            (version_id, row["team_id"], row["name"], row["owner_label"], int(row["is_me"])) for row in config["teams"]
        ))
        conn.executemany("INSERT INTO lineup_rule VALUES (?, ?, ?, ?)", (
            (version_id, row["position"], row["min"], row["max"]) for row in config["lineup"]
        ))
        conn.executemany("INSERT INTO draft_slot_order VALUES (?, ?, ?, ?, ?, ?)", (
            (version_id, row["overall_pick"], row["round"], row["round_slot"], row["original_team_id"], row["current_team_id"])
            for row in config["order"]
        ))
        conn.executemany("INSERT INTO scoring_rule VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            (version_id, row["rule_id"], row["stat_code"], row["rule_type"],
             canonical(row["positions"]).decode().strip(), row["range_min"], row["range_max"],
             canonical(row["params"]).decode().strip()) for row in config["scoring_rules"]
        ))
        conn.executemany("INSERT INTO stat_formula VALUES (?, ?, ?, ?, ?)", (
            (version_id, row["stat_code"], row["unit"], canonical(row["positions"]).decode().strip(),
             canonical(row["inputs"]).decode().strip()) for row in config["formulas"]
        ))
        load_config(conn, version_id)
        conn.commit()
    return {"version_id": version_id, "semantic_digest": semantic_digest, "reused": False}


def load_config(conn, version_id):
    row = conn.execute("""
        SELECT version.league_id, version.league_name, league.platform, league.platform_league_id, season,
               team_count, rounds, active_roster_size, ir_slots, starter_total, offense_starter_total,
               draft_positions, semantic_digest, content_digest
        FROM league_config_version AS version JOIN league USING (league_id)
        WHERE version.version_id = ?
    """, (version_id,)).fetchone()
    if not row:
        raise MissingInput(f"Missing league configuration: {version_id}")
    config = dict(row)
    full_digest = config.pop("content_digest")
    semantic_digest = config.pop("semantic_digest")
    try:
        config["draft_positions"] = json.loads(config["draft_positions"])
    except ValueError as exc:
        raise DataError(f"Invalid stored draft positions for {version_id}") from exc
    config["teams"] = [dict(team) for team in conn.execute("""
        SELECT team_id, name, owner_label, is_me FROM fantasy_team WHERE version_id = ? ORDER BY team_id
    """, (version_id,))]
    for team in config["teams"]:
        team["is_me"] = bool(team["is_me"])
    config["lineup"] = [dict(rule) for rule in conn.execute("""
        SELECT position, min, max FROM lineup_rule WHERE version_id = ? ORDER BY position
    """, (version_id,))]
    config["order"] = [dict(slot) for slot in conn.execute("""
        SELECT overall_pick, round, round_slot, original_team_id, current_team_id
        FROM draft_slot_order WHERE version_id = ? ORDER BY overall_pick
    """, (version_id,))]
    config["scoring_rules"] = [dict(rule) for rule in conn.execute("""
        SELECT rule_id, stat_code, rule_type, positions, range_min, range_max, params
        FROM scoring_rule WHERE version_id = ? ORDER BY rule_id
    """, (version_id,))]
    for rule in config["scoring_rules"]:
        try:
            for field in ("positions", "params"):
                rule[field] = json.loads(rule[field])
        except ValueError as exc:
            raise DataError(f"Invalid stored scoring rule {rule['rule_id']} for {version_id}") from exc
    config["formulas"] = [dict(formula) for formula in conn.execute("""
        SELECT stat_code, unit, positions, inputs FROM stat_formula WHERE version_id = ? ORDER BY stat_code
    """, (version_id,))]
    for formula in config["formulas"]:
        try:
            for field in ("positions", "inputs"):
                formula[field] = json.loads(formula[field])
        except ValueError as exc:
            raise DataError(f"Invalid stored stat formula {formula['stat_code']} for {version_id}") from exc
    if config_digests(config) != (full_digest, semantic_digest) or version_id != f"cfg-{full_digest[:12]}":
        raise DataError(f"Stored league configuration does not match its pinned digest: {version_id}")
    return config


def validate_pack_stats(config, pack_db):
    pack_codes = {code: (unit, kind) for code, unit, kind in pack_db.execute(
        "SELECT stat_code, unit, entity_kind FROM stat_definition"
    )}
    formulas = {formula["stat_code"] for formula in config["formulas"]}
    needed = {code for rule in config["scoring_rules"] if (code := rule["stat_code"]) not in formulas}
    needed.update(code for formula in config["formulas"] for code in formula["inputs"])
    missing = needed - pack_codes.keys() - MISSING_PACK_STATS
    if missing:
        raise DataError(f"Pinned pack does not define required stat codes: {', '.join(sorted(missing))}")
    for code in needed & pack_codes.keys():
        unit, positions = BASE_STATS[code]
        expected_kind = "team_defense" if "DST" in positions else "player"
        if pack_codes[code] != (unit, expected_kind):
            raise DataError(f"Pinned pack has incompatible units or entity type for {code}")


def score_pack(path, version_id, pack_path, season, season_type):
    with workspace(path) as conn, closing(open_pack(pack_path)) as pack_db:
        config = load_config(conn, version_id)
        return score_config_pack(config, pack_db, season, season_type)


def score_config_pack(config, pack_db, season, season_type):
    """Run the same scorer with an already loaded config and verified pack."""
    validate_pack_stats(config, pack_db)
    if season_type not in ("REG", "POST"):
        raise DataError("Season type must be REG or POST")
    data = pack_db.execute("""
        SELECT stat.player_uid, p.position, stat.game_id, stat.stat_code, stat.value
        FROM player_game_stat AS stat JOIN player AS p USING (player_uid)
        WHERE stat.season = ? AND stat.season_type = ?
        ORDER BY stat.player_uid, stat.game_id, stat.stat_code
    """, (season, season_type))
    players = []
    for (uid, position), facts in groupby(data, key=lambda row: row[:2]):
        if position not in config["draft_positions"]:
            continue
        games = []
        subtotal = Decimal(0)
        coverage = Counter()
        for game_id, rows in groupby(facts, key=lambda row: row[2]):
            game_facts = {}
            for _, _, _, code, value in rows:
                if code in game_facts:
                    raise DataError(f"Duplicate canonical stat for {uid}, {game_id}: {code}")
                game_facts[code] = value
            result = score_game(config, position, game_facts)
            games.append({"game": game_id, **result})
            coverage[result["status"]] += 1
            if result["points"] is not None:
                subtotal += Decimal(result["points"])
        status = "partial" if coverage["partial"] else "exact" if coverage["exact"] else "unscored"
        players.append({"player_uid": uid, "position": position, "status": status,
                        "points": decimal_string(subtotal, "season score") if any(g["points"] is not None for g in games) else None,
                        "games": games})
    return {"players": players, "coverage": dict(Counter(row["status"] for row in players))}
