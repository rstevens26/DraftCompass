"""Export the existing pick-1 mockup's data shape from a verified pack."""

from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
import json

from .inputs import DataError, atomic_write
from .mapping import PLAYER_STATS, TEAM_STATS
from .pack import open_pack
from .registry import TEAMS, position_code, team_code

RUSHING = ("rush_att", "rush_yd", "rush_td")
RECEIVING = ("targets", "rec", "rec_yd", "rec_td")
MOCKUP_STATS = {
    "QB": ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int") + RUSHING,
    "RB": RUSHING + RECEIVING,
    "WR": RUSHING + RECEIVING,
    "TE": RECEIVING,
    "DST": ("def_sack", "def_int", "def_fum_rec", "def_td", "st_td"),
    "K": ("fg_made", "fg_missed", "pat_made", "pat_missed"),
}
LABELS = {code: label for _, code, label, _ in (*PLAYER_STATS, *TEAM_STATS)}


def json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def export_mockup(pack, output, match_archived=False):
    if output.suffix.lower() != ".json":
        raise DataError("The mockup export output must have a .json extension")
    if output.exists():
        raise DataError(f"Export destination already exists: {output}")
    with closing(open_pack(pack)) as conn:
        players = mockup_players(conn, match_archived=match_archived)
    atomic_write(output, (json.dumps(players, ensure_ascii=False, indent=2) + "\n").encode())
    return {
        "output": str(output), "entries": len(players),
        "stats": dict(Counter(player["stats"]["state"] for player in players)),
    }


def mockup_stats(conn, uid, position, season=None):
    """Return the latest regular-season line and totals for a selected player."""
    stats = conn.execute("""
        SELECT week, game_id, team, opponent, stat_code, value
        FROM player_game_stat WHERE player_uid = ? AND season_type = 'REG' AND (? IS NULL OR season = ?)
        ORDER BY week, game_id, stat_code
    """, (uid, season, season))
    games = {}
    totals = defaultdict(Decimal)
    for week, game_id, stat_team, opponent, stat, value in stats:
        facts = games.setdefault((week, game_id, stat_team, opponent), {})
        facts[stat] = Decimal(value)
        totals[stat] += Decimal(value)
    if games:
        (week, _, _, opponent), latest = next(reversed(games.items()))
        return {
            "state": "matched", "games": len(games),
            "teams": list(dict.fromkeys(game_key[2] for game_key in games)),
            "week": week, "opponent": opponent,
            "metrics": [[LABELS[code], json_number(latest[code]), json_number(totals[code])]
                        for code in MOCKUP_STATS[position] if code in latest],
        }
    return {"state": "no-games"}


def mockup_players(conn, *, match_archived=False, include_uid=False, season=None):
    """Read the mockup rows without creating an export file."""
    if match_archived and conn.execute(
        "SELECT evidence_kind FROM snapshot_availability"
    ).fetchall() != [("dated_archive",)]:
        raise DataError("The archived mockup comparison needs the dated August archive")
    rows = conn.execute("""
        SELECT a.player_uid, a.source_rank, a.src_name, a.src_position, a.src_team, a.adp,
               i.external_id, p.display_name
        FROM adp_entry AS a JOIN player AS p USING (player_uid)
        LEFT JOIN player_external_id AS i ON i.player_uid = a.player_uid AND i.source = 'gsis'
        ORDER BY a.source_rank
    """)
    players, positions, teams = [], Counter(), set()
    for uid, rank, name, source_position, source_team, adp, gsis_id, display in rows:
        position, team = position_code(source_position), team_code(source_team)
        if match_archived and position == "K":
            continue
        panel = mockup_stats(conn, uid, position, season)
        adp_text = format(Decimal(adp).normalize(), "f")
        if "." not in adp_text:
            adp_text += ".0"
        entry = {"rank": rank, "name": name, "position": position, "team": team, "adp": adp_text, "stats": panel}
        if include_uid:
            entry["uid"] = uid
        if gsis_id:
            entry["playerId"] = gsis_id
        if gsis_id and display != name:
            entry["statsName"] = display
        players.append(entry)
        positions[position] += 1
        teams.add(team)
        if match_archived and teams == TEAMS.keys() and all(positions[p] >= 5 for p in ("QB", "RB", "WR", "TE", "DST")):
            break
    else:
        if match_archived:
            raise DataError("Archive cannot meet the mockup's 32-team and five-per-position coverage cutoff")
    return players
