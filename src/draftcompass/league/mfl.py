"""Translate MyFantasyLeague exports to the same local league configuration."""

import json
from pathlib import Path
import re
from urllib.parse import urlencode

from draftcompass.data.inputs import DataError, download, integer, read_json, required, text
from draftcompass.data.registry import position_code

EVENT_CODES = {
    "#P": "pass_td", "PY": "pass_yd", "IN": "pass_int", "P2": "pass_2pt",
    "#R": "rush_td", "RY": "rush_yd", "RA": "rush_att", "R2": "rush_2pt",
    "#C": "rec_td", "CY": "rec_yd", "CC": "rec", "C2": "rec_2pt", "TGT": "targets",
    "FL": "fumbles_lost", "STPA": "stpa", "OPA": "opa", "STPA+OPA": "dst_points_allowed",
    "OPA+STPA": "dst_points_allowed", "#F": "team_fg_made", "#M": "team_fg_missed",
    "EP": "team_pat_made", "EM": "team_pat_missed", "FC": "def_fum_rec", "IC": "def_int",
    "BLF": "def_fg_block", "BLP": "def_punt_block", "BLE": "def_pat_block", "SK": "def_sack",
    "SF": "def_safety", "#T": "dst_total_td",
}
DST_FORMULAS = {
    "dst_points_allowed": {"stat_code": "dst_points_allowed", "unit": "points",
                           "positions": ["DST"], "inputs": ["stpa", "opa"]},
    "dst_total_td": {"stat_code": "dst_total_td", "unit": "count",
                     "positions": ["DST"], "inputs": ["def_td", "st_td"]},
}


def items(value, label):
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    raise DataError(f"Missing or invalid MFL object or list: {label}")


def object_value(value, label):
    if not isinstance(value, dict):
        raise DataError(f"Missing or invalid MFL object: {label}")
    return value


def field(value, label):
    if isinstance(value, dict):
        value = value.get("$t")
    return required(value, f"MFL {label}")


def envelope(raw, kind):
    if raw.get("error"):
        error = raw["error"]
        detail = text(error.get("$t")) if isinstance(error, dict) else text(error)
        if "login" in detail.lower() or "logged in" in detail.lower():
            raise DataError(f"MFL {kind} requires league login. Use an authorized local response or import-config")
        raise DataError(f"MFL reported an error for {kind}: {detail or 'no details'}")
    return object_value(raw.get(kind), kind)


def range_values(value):
    bounds = re.fullmatch(r"(-?\d+)-(-?\d+)", value)
    if bounds:
        return bounds.groups()
    if re.fullmatch(r"-?\d+", value):
        return value, value
    raise DataError(f"Invalid MFL range: {value!r}")


def mfl_scoring(raw):
    rule_rows = []
    needed = set()
    for group in items(envelope(raw, "rules").get("positionRules"), "positionRules"):
        positions = sorted(position_code(pos) for pos in field(group.get("positions"), "rule positions").split("|"))
        for rule in items(group.get("rule"), "rule"):
            event = field(rule.get("event"), "event")
            code = EVENT_CODES.get(event)
            if code is None:
                raise DataError(f"Unmapped MFL event code: {event}")
            needed.add(code)
            low, high = range_values(field(rule.get("range"), "rule range"))
            expression = field(rule.get("points"), "points")
            if expression.startswith("*"):
                kind, params = "per_unit", {"points": expression[1:]}
            elif "/" in expression:
                points, _, step = expression.partition("/")
                kind, params = "stepped", {"points": points, "step": step}
            else:
                kind, params = "tiered", {"tiers": [[low, high, expression]]}
            rule_rows.append({
                "rule_id": f"{code}:{','.join(positions)}:{low}:{high}", "stat_code": code,
                "rule_type": kind, "positions": positions, "range_min": low, "range_max": high,
                "params": params,
            })
    if not rule_rows:
        raise DataError("MFL supplied no scoring rules")
    return rule_rows, [formula for code, formula in DST_FORMULAS.items() if code in needed]


def mfl_config(raw_league, raw_rules, order, *, season, league_id, owner_team):
    league = envelope(raw_league, "league")
    if text(league.get("id")) and text(league["id"]) != league_id:
        raise DataError("MFL league response ID does not match the requested league")
    if text(league.get("year")) and integer(league["year"], "MFL season", minimum=1920) != season:
        raise DataError("MFL league response season does not match the requested season")
    starters = object_value(league.get("starters"), "starters")
    franchises = object_value(league.get("franchises"), "franchises")
    rows = items(franchises.get("franchise"), "franchise")
    teams = [
        {"team_id": field(row.get("id"), "franchise ID"), "name": field(row.get("name"), "franchise name"),
         "owner_label": text(row.get("owner_name")) or None, "is_me": field(row.get("id"), "franchise ID") == owner_team}
        for row in rows
    ]
    if integer(franchises.get("count"), "MFL franchise count", minimum=1) != len(teams):
        raise DataError("MFL franchise count does not match its franchise rows")
    lineup = []
    for row in items(starters.get("position"), "starter position"):
        low, high = range_values(field(row.get("limit"), "starter limit"))
        lineup.append({"position": position_code(field(row.get("name"), "starter position")), "min": low, "max": high})
    rules, formulas = mfl_scoring(raw_rules)
    config = {
        "league_id": f"mfl-{league_id}", "league_name": field(league.get("name"), "league name"),
        "platform": "mfl", "platform_league_id": league_id, "season": season, "teams": teams,
        "rounds": order.get("rounds"), "snake_order": order.get("snake_order"), "trades": order.get("trades", []),
        "active_roster_size": field(league.get("rosterSize"), "rosterSize"),
        "ir_slots": field(league.get("injuredReserve"), "injuredReserve"),
        "starter_total": field(starters.get("count"), "starter count"),
        "offense_starter_total": field(starters.get("iop_starters"), "offense starter count"),
        "draft_positions": [row["position"] for row in lineup], "lineup": lineup,
        "scoring_rules": rules, "formulas": formulas,
    }
    warnings = []
    if limits := league.get("rosterLimits"):
        recorded = ", ".join(f"{field(row.get('name'), 'roster position')} {field(row.get('limit'), 'roster limit')}"
                             for row in items(object_value(limits, "rosterLimits").get("position"), "roster position"))
        warnings.append(f"MFL separate roster limits were reported ({recorded}). Positional roster limits are not applied by this phase")
    return config, {"order_source": "owner_config", "warnings": warnings}


def acquire_mfl(host, season, league_id, response_dir):
    kinds = ("league", "rules")
    if response_dir is not None:
        return {kind: read_json(Path(response_dir) / f"{kind}.json") for kind in kinds}
    if not re.fullmatch(r"www\d+\.myfantasyleague\.com", host):
        raise DataError("Expected an MFL league host such as www49.myfantasyleague.com")
    result = {}
    for kind in kinds:
        query = urlencode({"TYPE": kind, "L": league_id, "JSON": 1})
        try:
            result[kind] = json.loads(download(f"https://{host}/{season}/export?{query}"))
        except json.JSONDecodeError as exc:
            raise DataError(f"MFL {kind} returned an unrecognized response") from exc
        if not isinstance(result[kind], dict):
            raise DataError(f"MFL {kind} returned an unrecognized response")
    return result
