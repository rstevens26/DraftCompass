"""Manage local player IDs and immutable registry inputs."""

import csv
import io
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .inputs import (
    DataError, MissingInput, atomic_write, cache_lock, csv_table, date_value,
    json_line, load_adp, pinned_inputs, read_bytes, read_json, required, sha256, text,
)

TEAMS = {
    "ARI": "Arizona Cardinals", "ATL": "Atlanta Falcons", "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills", "CAR": "Carolina Panthers", "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals", "CLE": "Cleveland Browns", "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos", "DET": "Detroit Lions", "GB": "Green Bay Packers",
    "HOU": "Houston Texans", "IND": "Indianapolis Colts", "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs", "LAC": "Los Angeles Chargers", "LAR": "Los Angeles Rams",
    "LV": "Las Vegas Raiders", "MIA": "Miami Dolphins", "MIN": "Minnesota Vikings",
    "NE": "New England Patriots", "NO": "New Orleans Saints", "NYG": "New York Giants",
    "NYJ": "New York Jets", "PHI": "Philadelphia Eagles", "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks", "SF": "San Francisco 49ers", "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans", "WAS": "Washington Commanders",
}
TEAM_ALIASES = {
    "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "GNB": "GB", "HST": "HOU",
    "JAC": "JAX", "KAN": "KC", "LA": "LAR", "NWE": "NE", "NOR": "NO",
    "OAK": "LV", "SD": "LAC", "SFO": "SF", "STL": "LAR", "TAM": "TB", "WSH": "WAS",
}
PLAYER_POSITIONS = frozenset(("QB", "RB", "WR", "TE", "K"))
POSITIONS = PLAYER_POSITIONS | {"DST"}
PLAYER_COLUMNS = ("player_uid", "kind", "display_name", "position", "birth_date", "gsis_id", "sleeper_id", "created_in")
ALIAS_COLUMNS = ("alias", "position", "player_uid")
MERGE_COLUMNS = ("old_uid", "merged_into")
REGISTRY_COLUMNS = {"players": PLAYER_COLUMNS, "aliases": ALIAS_COLUMNS, "merges": MERGE_COLUMNS}


def team_code(value):
    code = required(value, "NFL team").upper()
    code = TEAM_ALIASES.get(code, code)
    if code not in TEAMS:
        raise DataError(f"Unknown NFL team: {value!r}")
    return code


def directory_team(row):
    code = text(row.get("latest_team")).upper()
    return TEAM_ALIASES.get(code, code)


def position_code(value):
    code = text(value).upper()
    return {"DEF": "DST", "D/ST": "DST", "PK": "K"}.get(code, code)


def stat_player_identity(row):
    gsis_id = text(row.get("player_id"))
    position = position_code(row.get("position"))
    if not gsis_id and (position in PLAYER_POSITIONS or (not position and text(row.get("player_display_name")))):
        raise DataError("A stats row identifies a player without a GSIS ID or an out-of-scope position")
    return gsis_id, position or "unassigned"


def normalized_name(value):
    value = text(value).lower().translate(str.maketrans("", "", ".'’,"))
    value = " ".join(value.split())
    return re.sub(r"\s+(jr|sr|ii|iii|iv|v)$", "", value)


def directory_rows(raw):
    _, rows = csv_table(raw, ("gsis_id", "display_name", "position", "latest_team", "birth_date", "rookie_season"))
    entries = {}
    for row in rows:
        gsis_id = text(row["gsis_id"])
        if not gsis_id:
            continue
        if gsis_id in entries:
            raise DataError(f"Duplicate GSIS ID in player directory: {gsis_id}")
        entries[gsis_id] = row
    return entries


def csv_bytes(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


@dataclass
class Registry:
    players: dict
    aliases: list
    merges: dict
    external_ids: dict
    names: dict

    def canonical(self, uid):
        return self.merges.get(uid, uid)

    def resolve(self, entry, directory):
        if position_code(entry["position"]) == "DST":
            uid = f"dst-{team_code(entry['team'])}"
            if uid not in self.players:
                raise DataError(f"DST {uid} has no registered entry")
            return uid, "id"
        position = position_code(entry["position"])
        identity = entry.get("player_ref")
        if identity and (uid := self.external_ids.get(tuple(identity.split(":", 1)))):
            return self.canonical(uid), "id"
        name = normalized_name(entry["name"])
        override = next((
            row["player_uid"] for row in self.aliases
            if normalized_name(row["alias"]) == name and row["position"] == position
        ), None)
        if override:
            return self.canonical(override), "alias"
        candidates = set(self.names.get((name, position), ()))
        if len(candidates) > 1:
            team = team_code(entry["team"])
            team_matches = {
                uid for uid in candidates
                if directory_team(directory.get(self.players[uid]["gsis_id"], {})) == team
            }
            if team_matches:
                candidates = team_matches
        if len(candidates) != 1:
            raise DataError(f"ADP rank {entry['rank']} {entry['name']!r} unresolved; candidates: {sorted(candidates)}")
        return candidates.pop(), "name"


def checked_registry(player_rows, aliases, merge_rows):
    players, external_ids, merges = {}, {}, {}
    for row in player_rows:
        uid = required(row["player_uid"], "registry player_uid")
        position = row["position"]
        if uid in players:
            raise DataError(f"Duplicate registry player UID: {uid}")
        if row["kind"] == "team_defense":
            if position != "DST" or uid != f"dst-{team_code(uid.removeprefix('dst-'))}":
                raise DataError(f"Invalid DST registry entry: {uid}")
            if row["gsis_id"] or row["sleeper_id"]:
                raise DataError(f"DST must use its team code as identity: {uid}")
        elif row["kind"] != "player" or position not in PLAYER_POSITIONS or not re.fullmatch(r"dc-\d{6}", uid):
            raise DataError(f"Invalid registry identity or position: {uid} {position}")
        required(row["display_name"], "registry display_name")
        if row["birth_date"]:
            date_value(row["birth_date"], "registry birth_date")
        for source in ("gsis", "sleeper"):
            if value := row[f"{source}_id"]:
                if (source, value) in external_ids:
                    raise DataError(f"Duplicate external ID: {source}:{value}")
                external_ids[(source, value)] = uid
        players[uid] = row
    for row in merge_rows:
        old, target = row["old_uid"], row["merged_into"]
        if old in merges or old == target or not {old, target} <= players.keys():
            raise DataError(f"Invalid or duplicate player merge: {old} → {target}")
        if players[old]["position"] != players[target]["position"] or players[old]["kind"] != "player":
            raise DataError(f"Merge must join two players of the same position: {old} → {target}")
        merges[old] = target
    if merges.keys() & set(merges.values()):
        raise DataError("Player merges contain a chain or cycle")
    names = defaultdict(set)
    for uid, row in players.items():
        names[(normalized_name(row["display_name"]), row["position"])].add(merges.get(uid, uid))
    alias_keys = set()
    for row in aliases:
        identity = (normalized_name(row["alias"]), row["position"])
        if row["player_uid"] not in players or players[row["player_uid"]]["position"] != row["position"]:
            raise DataError(f"Invalid alias target: {row['player_uid']}")
        if not identity[0] or identity in alias_keys:
            raise DataError(f"Empty or duplicate alias: {row['alias']!r}")
        alias_keys.add(identity)
    return Registry(players, aliases, merges, external_ids, names)


def pinned_registry(root, versions):
    if not isinstance(versions, dict) or set(versions) != REGISTRY_COLUMNS.keys():
        raise MissingInput("Manifest needs SHA-256 versions for registry.players, registry.aliases, and registry.merges")
    records = {}
    for name, columns in REGISTRY_COLUMNS.items():
        digest = versions[name]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise DataError(f"Invalid registry hash for {name}")
        raw = read_bytes(root / "registry" / "versions" / f"{digest}.csv")
        if sha256(raw) != digest:
            raise DataError(f"Registry version changed: {name} {digest}")
        headers, rows = csv_table(raw, columns)
        if tuple(headers) != columns:
            raise DataError(f"Unexpected columns in registry {name}")
        records[name] = rows
    return checked_registry(records["players"], records["aliases"], records["merges"])


def adp_directory_matches(entries, directory, overrides):
    by_name = defaultdict(list)
    for gsis_id, row in directory.items():
        by_name[normalized_name(row["display_name"]), position_code(row["position"])].append(gsis_id)
    matches = {}
    for entry in entries:
        position = position_code(entry["position"])
        if position == "DST":
            continue
        if position not in PLAYER_POSITIONS:
            continue
        identity = normalized_name(entry["name"]), position
        candidates = by_name[identity]
        if override := overrides.get(identity):
            candidates = [override]
        elif len(candidates) > 1:
            team = team_code(entry["team"])
            team_matches = [gsis_id for gsis_id in candidates if directory_team(directory[gsis_id]) == team]
            if team_matches:
                candidates = team_matches
        if len(candidates) != 1 or candidates[0] not in directory:
            raise DataError(
                f"ADP rank {entry['rank']} {entry['name']!r} unresolved in directory; "
                f"candidates: {sorted(candidates)}. Supply a reviewed local alias."
            )
        gsis_id = candidates[0]
        if gsis_id in matches and matches[gsis_id] != position:
            raise DataError(f"ADP positions conflict for GSIS ID {gsis_id}")
        matches[gsis_id] = position
    return matches


def register(root, manifest, aliases_path=None, merges_path=None):
    chosen = pinned_inputs(root, manifest, ("player_directory", "player_week", "adp"))
    directory = directory_rows(chosen["player_directory"][2])
    _, weekly = csv_table(chosen["player_week"][2], ("player_id", "position"))
    _, entries, _ = load_adp(chosen["adp"])
    provided = []
    if aliases_path:
        _, provided = csv_table(read_bytes(aliases_path), ("alias", "position", "gsis_id"))
    with cache_lock(root):
        current = root / "registry" / "current.json"
        existing = pinned_registry(root, read_json(current)) if current.exists() else checked_registry([], [], [])
        overrides = {
            (normalized_name(row["alias"]), row["position"]): existing.players[row["player_uid"]]["gsis_id"]
            for row in existing.aliases
        }
        if len({(normalized_name(row["alias"]), position_code(row["position"])) for row in provided}) != len(provided):
            raise DataError("Duplicate local alias entries")
        for row in provided:
            key = (normalized_name(required(row["alias"], "alias")), position_code(row["position"]))
            gsis_id = required(row["gsis_id"], "alias GSIS ID")
            if key[1] not in PLAYER_POSITIONS or gsis_id not in directory:
                raise DataError(f"Invalid local alias: {row['alias']} → {gsis_id}")
            overrides[key] = gsis_id
        wanted = adp_directory_matches(entries, directory, overrides)
        omitted = Counter()
        for row in weekly:
            gsis_id, position = stat_player_identity(row)
            record = directory.get(gsis_id)
            if gsis_id in wanted:
                continue
            if not record:
                if position in PLAYER_POSITIONS:
                    raise DataError(f"In-scope GSIS ID absent from the player directory: {gsis_id}")
                omitted[position] += 1
                continue
            primary = position_code(record["position"])
            if primary in PLAYER_POSITIONS:
                wanted[gsis_id] = primary
            elif position in PLAYER_POSITIONS:
                wanted[gsis_id] = position
            else:
                omitted[position] += 1
        for (_, position), gsis_id in overrides.items():
            if gsis_id not in directory:
                raise DataError(f"Alias target {gsis_id} is absent from the pinned directory")
            wanted.setdefault(gsis_id, position)

        players = dict(existing.players)
        next_id = max((int(uid.removeprefix("dc-")) for uid in players if uid.startswith("dc-")), default=0) + 1
        ids = {gsis_id: uid for (source, gsis_id), uid in existing.external_ids.items() if source == "gsis"}
        for gsis_id, position in sorted(wanted.items()):
            if gsis_id in ids:
                if players[ids[gsis_id]]["position"] != position:
                    raise DataError(f"Registry position for {gsis_id} conflicts with {position}")
                continue
            row = directory[gsis_id]
            uid = f"dc-{next_id:06}"
            next_id += 1
            players[uid] = dict(zip(PLAYER_COLUMNS, (
                uid, "player", required(row["display_name"], "directory player name"), position,
                text(row["birth_date"]), gsis_id, "", chosen["player_directory"][0],
            )))
            ids[gsis_id] = uid
        for code, name in TEAMS.items():
            uid = f"dst-{code}"
            players.setdefault(uid, dict(zip(PLAYER_COLUMNS, (uid, "team_defense", f"{name} Defense", "DST", "", "", "", "nfl-team-codes"))))
        alias_rows = {(normalized_name(row["alias"]), row["position"]): row for row in existing.aliases}
        for row in provided:
            position = position_code(row["position"])
            alias_rows[normalized_name(row["alias"]), position] = {
                "alias": text(row["alias"]), "position": position, "player_uid": ids[text(row["gsis_id"])],
            }
        merge_rows = [{"old_uid": old, "merged_into": target} for old, target in existing.merges.items()]
        if merges_path:
            _, merge_rows = csv_table(read_bytes(merges_path), MERGE_COLUMNS)
        registry = checked_registry(list(players.values()), list(alias_rows.values()), merge_rows)
        files = {
            "players": sorted(registry.players.values(), key=lambda row: row["player_uid"]),
            "aliases": sorted(registry.aliases, key=lambda row: (row["position"], row["alias"])),
            "merges": sorted(merge_rows, key=lambda row: row["old_uid"]),
        }
        versions = {}
        for name, rows in files.items():
            raw = csv_bytes(REGISTRY_COLUMNS[name], rows)
            digest = sha256(raw)
            version = root / "registry" / "versions" / f"{digest}.csv"
            if not version.exists():
                atomic_write(version, raw)
            elif read_bytes(version) != raw:
                raise DataError(f"Existing registry version does not match its hash: {digest}")
            versions[name] = digest
        atomic_write(current, json_line(versions))
    return {
        "registry": versions, "new_ids": len(players) - len(existing.players),
        "positions": dict(Counter(row["position"] for row in players.values())),
        "weekly_rows_out_of_scope": dict(omitted),
    }


def backup_registry(root, output):
    with cache_lock(root):
        versions = read_json(root / "registry" / "current.json")
        pinned_registry(root, versions)
        if output.exists():
            raise DataError(f"Backup destination already exists: {output}")
        output.mkdir(parents=True)
        shutil.copytree(root / "registry" / "versions", output / "versions")
        atomic_write(output / "current.json", json_line(versions))
    return versions
