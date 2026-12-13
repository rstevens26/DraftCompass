"""Validate the versioned scoring vocabulary and evaluate game points."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from draftcompass.data.inputs import DataError, json_line, required, sha256
from draftcompass.data.mapping import PLAYER_STATS, TEAM_STATS
from draftcompass.data.registry import PLAYER_POSITIONS

BASE_STATS = {code: (unit, PLAYER_POSITIONS) for _, code, _, unit in PLAYER_STATS}
BASE_STATS.update({code: (unit, frozenset({"DST"})) for _, code, _, unit in TEAM_STATS})
# The Phase B assets do not supply these MFL components.
MISSING_PACK_STATS = {"stpa", "opa"}
BASE_STATS.update({code: ("points", frozenset({"DST"})) for code in MISSING_PACK_STATS})


def decimal(value, label):
    try:
        result = Decimal(required(value, label))
        if not result.is_finite() or abs(result) > 10**12 or result.as_tuple().exponent < -12:
            raise InvalidOperation
        return result
    except InvalidOperation as exc:
        raise DataError(f"{label} is not a supported decimal: {value!r}") from exc


def decimal_string(value, label):
    result = decimal(value, label)
    return format(result.normalize(), "f") if result else "0"


def optional_decimal(value, label):
    return None if value is None else decimal_string(value, label)


def inclusive_bounds(low, high, label):
    if low is not None and high is not None and Decimal(low) > Decimal(high):
        raise DataError(f"{label} has reversed bounds")


def sorted_positions(values, eligible, label):
    if values == "*":
        return sorted(eligible)
    if not isinstance(values, list) or not values or any(not isinstance(value, str) for value in values):
        raise DataError(f"{label} needs a nonempty list of position codes")
    if len(set(values)) != len(values) or not set(values) <= set(eligible):
        raise DataError(f"{label} has duplicate or inapplicable positions")
    return sorted(values)


def validate_formulas(formulas, eligible):
    result = {}
    for row in formulas:
        code = required(row.get("stat_code"), "formula stat_code")
        if code in BASE_STATS or code in result:
            raise DataError(f"Duplicate base or formula code: {code}")
        unit = required(row.get("unit"), f"{code} unit")
        inputs = row.get("inputs")
        if (
            not isinstance(inputs, list) or not inputs
            or any(not isinstance(item, str) for item in inputs) or len(set(inputs)) != len(inputs)
        ):
            raise DataError(f"Formula {code} needs distinct base stat codes")
        positions = sorted_positions(row.get("positions"), eligible, f"{code} positions")
        for item in inputs:
            if item not in BASE_STATS:
                raise DataError(f"Formula {code} has unsupported or derived input {item}")
            input_unit, input_positions = BASE_STATS[item]
            if unit != input_unit or not set(positions) <= input_positions:
                raise DataError(f"Formula {code} has incompatible units or positions for {item}")
        result[code] = {"stat_code": code, "unit": unit, "positions": positions, "inputs": sorted(inputs)}
    return result


def bound_contains(value, low, high):
    return (low is None or value >= Decimal(low)) and (high is None or value <= Decimal(high))


def bounds_overlap(first, second):
    first_low, first_high = first
    second_low, second_high = second
    if first_high is not None and second_low is not None and Decimal(first_high) < Decimal(second_low):
        return False
    return not (second_high is not None and first_low is not None and Decimal(second_high) < Decimal(first_low))


def validate_rules(rules, formulas, eligible):
    known = {**BASE_STATS, **{code: (row["unit"], set(row["positions"])) for code, row in formulas.items()}}
    groups = defaultdict(list)
    seen = set()
    result = []
    for row in rules:
        rule = required(row.get("rule_id"), "rule_id")
        code = required(row.get("stat_code"), f"{rule} stat code")
        if rule in seen or code not in known:
            raise DataError(f"Duplicate rule ID or unknown stat in {rule}: {code}")
        seen.add(rule)
        positions = sorted_positions(row.get("positions"), set(eligible) & known[code][1], f"{rule} positions")
        low = optional_decimal(row.get("range_min"), f"{rule} range minimum")
        high = optional_decimal(row.get("range_max"), f"{rule} range maximum")
        inclusive_bounds(low, high, rule)
        kind = row.get("rule_type")
        values = row.get("params", {})
        if not isinstance(values, dict):
            raise DataError(f"{rule} needs a params object")
        if kind in ("per_unit", "stepped", "threshold_bonus"):
            params = {"points": decimal_string(values.get("points"), f"{rule} points")}
            if kind == "stepped":
                step = decimal(values.get("step"), f"{rule} step")
                if low is None or high is None or step <= 0:
                    raise DataError(f"Stepped rule {rule} needs finite bounds and a positive step")
                params["step"] = decimal_string(step, f"{rule} step")
            elif kind == "threshold_bonus":
                params["at_least"] = decimal_string(values.get("at_least"), f"{rule} threshold")
                if not bound_contains(Decimal(params["at_least"]), low, high):
                    raise DataError(f"Threshold for {rule} is outside the rule's bounds")
        elif kind == "tiered":
            params = {"tiers": []}
            last_high = None
            tiers = values.get("tiers", [])
            if not isinstance(tiers, list) or not tiers:
                raise DataError(f"Tiered rule {rule} needs at least one tier")
            for index, tier in enumerate(tiers):
                if not isinstance(tier, list) or len(tier) != 3:
                    raise DataError(f"{rule} tier requires minimum, maximum and points")
                tier_low = decimal_string(tier[0], "tier minimum")
                tier_high = optional_decimal(tier[1], "tier maximum")
                inclusive_bounds(tier_low, tier_high, rule)
                if index and (last_high is None or Decimal(last_high) >= Decimal(tier_low)):
                    raise DataError(f"{rule} has overlapping or unordered tiers")
                if not bound_contains(Decimal(tier_low), low, high) or (
                    tier_high is None and high is not None
                    or tier_high is not None and not bound_contains(Decimal(tier_high), low, high)
                ):
                    raise DataError(f"{rule} contains a tier outside its bounds")
                params["tiers"].append([tier_low, tier_high, decimal_string(tier[2], "tier points")])
                last_high = tier_high
        else:
            raise DataError(f"Unsupported rule type in {rule}: {kind!r}")

        for position in positions:
            group = groups[position, code, kind == "threshold_bonus"]
            if any(bounds_overlap(bounds, (low, high)) for bounds in group):
                raise DataError(f"Overlapping rules for {position} {code}: {rule}")
            group.append((low, high))
        result.append({
            "rule_id": rule, "stat_code": code, "rule_type": kind, "positions": positions,
            "range_min": low, "range_max": high, "params": params,
        })
    used = {(position, row["stat_code"]) for row in result for position in row["positions"]}
    for position, code in used:
        if code in formulas and any((position, part) in used for part in formulas[code]["inputs"]):
            raise DataError(f"Scoring would count both {code} and a component for {position}")
    # The provider can group identical awards by any set of positions. Use the
    # effective position-specific award as the identity in the stored config.
    canonical = []
    for row in result:
        semantics = {key: value for key, value in row.items() if key not in ("rule_id", "positions")}
        for position in row["positions"]:
            rule = {**semantics, "positions": [position]}
            digest = sha256(json_line(rule))[:12]
            rule["rule_id"] = f"{rule['stat_code']}:{position}:{rule['rule_type']}:{digest}"
            canonical.append(rule)
    return sorted(canonical, key=lambda row: row["rule_id"])


def evaluate(rule, value):
    params = rule["params"]
    match rule["rule_type"]:
        case "per_unit":
            return value * Decimal(params["points"])
        case "stepped":
            steps = ((value - Decimal(rule["range_min"])) / Decimal(params["step"])).to_integral_value(rounding=ROUND_FLOOR)
            return steps * Decimal(params["points"])
        case "threshold_bonus":
            return Decimal(params["points"]) if value >= Decimal(params["at_least"]) else Decimal(0)
        case "tiered":
            for low, high, points in params["tiers"]:
                if bound_contains(value, low, high):
                    return Decimal(points)
            return None
    raise DataError(f"Unknown stored scoring rule: {rule['rule_type']}")


def score_game(config, position, raw):
    """Apply matching bounded rules. A covered zero is distinguishable from missing evidence."""
    applicable = defaultdict(list)
    for rule in config["scoring_rules"]:
        if position in rule["positions"]:
            applicable[rule["stat_code"]].append(rule)
    formulas = {row["stat_code"]: row for row in config["formulas"]}
    components = set(applicable)
    points = Decimal(0)
    details = {}
    unmatched = {}
    for code, rules in applicable.items():
        if code in formulas:
            inputs = formulas[code]["inputs"]
            components.update(inputs)
            absent = [item for item in inputs if raw.get(item) is None]
            value = None if absent else sum(decimal(raw[item], item) for item in inputs)
        else:
            absent = [code] if raw.get(code) is None else []
            value = None if absent else decimal(raw[code], code)
        if absent:
            unmatched[code] = {"reason": "missing", "inputs": absent}
            continue

        applied = False
        for rule in rules:
            if bound_contains(value, rule["range_min"], rule["range_max"]):
                award = evaluate(rule, value)
                if award is not None:
                    details[rule["rule_id"]] = decimal_string(award, "score")
                    points += award
                    applied = True
        if not applied:
            unmatched[code] = {"reason": "outside_range", "value": decimal_string(value, code)}
    return {
        "points": decimal_string(points, "score") if details else None,
        "status": "partial" if unmatched else "exact" if details else "unscored",
        "rules": details, "unscored": unmatched,
        "uncovered": sorted(code for code, value in raw.items() if value is not None and code not in components),
    }
