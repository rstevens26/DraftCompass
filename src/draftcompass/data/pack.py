"""Build and validate the immutable reference database."""

import hashlib
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

from .inputs import (
    AVAILABILITY_FIELDS, BUILD_KEYS, DST_SOURCE_KEYS, REGISTRY_KEYS, ROSTER_SOURCE_KEYS,
    DataError, MissingInput, atomic_write, availability_digest,
    cache_lock, csv_table, decimal_value, integer, json_line, load_adp, pinned_inputs, required, text, utc_now,
)
from .dst_points import populate_dst_points
from .mapping import PLAYER_STATS, TEAM_STATS
from .registry import (
    PLAYER_POSITIONS, TEAMS, TEAM_ALIASES, directory_rows, normalized_name, pinned_registry,
    position_code, stat_player_identity, team_code,
)
from .team_history import populate_team_history


CANONICAL_TABLES = (
    "pack_input", "source_file", "nfl_team", "team_alias", "player", "player_merge",
    "player_external_id", "player_alias", "player_team", "stat_definition", "stat_dataset",
    "player_game_stat", "adp_snapshot", "adp_entry",
)
EXCLUDED_COLUMNS = {"pack_input": {"pack_id"}, "source_file": {"retrieved_at"}}
CONTRACT_VERSION = "1"
BUILDER_VERSION = "0.1.0"
REGISTRY_INPUT_KINDS = {"players": "registry", "aliases": "alias_overrides", "merges": "registry_merges"}


def initialize_schema(conn):
    conn.executescript(files("draftcompass.data").joinpath("schema", "pack.sql").read_text(encoding="utf-8"))


def canonical_digest(conn):
    digest = hashlib.sha256(json_line({"format": "dc-canon", "version": 1}))
    tables = CANONICAL_TABLES
    if conn.execute("SELECT 1 FROM pack_input WHERE input_kind = 'roster_cutoff'").fetchone():
        tables = (*tables, 'player_team_observation')
    for table in tables:
        digest.update(json_line({"table": table}))
        schema = list(conn.execute(f"PRAGMA table_info({table})"))
        if not schema:
            raise DataError(f"Missing canonical pack table: {table}")
        included = [row for row in schema if row[1] not in EXCLUDED_COLUMNS.get(table, ())]
        columns = ", ".join(row[1] for row in included)
        primary_key = sorted((row[5], row[1]) for row in included if row[5])
        sort_columns = ", ".join(name for _, name in primary_key)
        for row in conn.execute(f"SELECT {columns} FROM {table} ORDER BY {sort_columns}"):
            digest.update(json_line(tuple(row)))
    return digest.hexdigest()


def open_pack(path, expected_digest=None):
    path = path.resolve()
    if not path.exists():
        raise MissingInput(f"Missing data pack: {path}")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        verify_pack(conn, path, expected_digest)
        return conn
    except BaseException:
        conn.close()
        raise


def verify_pack(conn, path, expected_digest=None):
    rows = conn.execute("SELECT pack_id, digest FROM data_pack").fetchall()
    actual = canonical_digest(conn)
    expected_id = f"dp-{actual[:12]}"
    if rows != [(expected_id, actual)] or (expected_digest is not None and actual != expected_digest):
        raise DataError(f"Data pack ID or digest mismatch: {path}")
    published_availability(conn)
    return expected_id, actual


class PackSnapshot:
    """One verified copy owned by the desktop worker, never a cached file handle."""

    def __init__(self, path, expected_digest=None):
        self.db = sqlite3.connect(':memory:')
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as source:
                source.execute('BEGIN')
                source.execute('SELECT count(*) FROM sqlite_schema').fetchone()
                source.backup(self.db)
            self.db.execute('PRAGMA query_only = ON')
            self.pack_id, self.digest = verify_pack(self.db, path, expected_digest)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.db.close()


def published_availability(conn):
    columns = (*AVAILABILITY_FIELDS, "record_digest")
    rows = conn.execute(f"SELECT {', '.join(columns)} FROM snapshot_availability").fetchall()
    snapshots = conn.execute("SELECT snapshot_id, file_sha256 FROM adp_snapshot").fetchall()
    if len(rows) != 1 or snapshots != [rows[0][:2]]:
        raise DataError("Published data pack is missing the pinned snapshot evidence")
    evidence = dict(zip(columns, rows[0]))
    if evidence["record_digest"] != availability_digest(evidence):
        raise DataError("Published data pack has a mismatched snapshot evidence digest")
    return evidence


def populate_registry(conn, registry, directory):
    conn.executemany("INSERT INTO nfl_team VALUES (?, ?)", sorted(TEAMS.items()))
    conn.executemany("INSERT INTO team_alias VALUES (?, ?)", sorted(TEAM_ALIASES.items()))
    players = []
    for uid, entry in registry.players.items():
        gsis_id = entry["gsis_id"]
        rookie = text(directory.get(gsis_id, {}).get("rookie_season"))
        players.append((
            uid, entry["kind"], entry["display_name"], entry["position"], entry["birth_date"] or None,
            integer(rookie, "rookie_season", minimum=1920) if rookie else None,
            uid.removeprefix("dst-") if entry["kind"] == "team_defense" else None,
        ))
    conn.executemany("INSERT INTO player VALUES (?, ?, ?, ?, ?, ?, ?)", players)
    defenses = {row[0] for row in conn.execute("SELECT nfl_team FROM player WHERE kind = 'team_defense'")}
    if defenses != TEAMS.keys():
        raise DataError("The registry must include one defense for each of the 32 NFL teams")
    conn.executemany("INSERT INTO player_merge VALUES (?, ?)", registry.merges.items())
    conn.executemany("INSERT INTO player_external_id VALUES (?, ?, ?)",
                     ((uid, source, value) for (source, value), uid in registry.external_ids.items()))
    seen = {}
    for uid, entry in registry.players.items():
        name = entry["display_name"]
        seen[uid, name] = (uid, name, normalized_name(name), "registry")
    for entry in registry.aliases:
        uid, alias = entry["player_uid"], entry["alias"]
        seen[uid, alias] = (uid, alias, normalized_name(alias), "override")
    conn.executemany("INSERT INTO player_alias VALUES (?, ?, ?, ?)", seen.values())


def populate_adp(conn, adp_input, registry, directory, report):
    input_id, record, _ = adp_input
    metadata, entries, evidence = load_adp(adp_input)
    conn.execute("INSERT INTO adp_snapshot VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        input_id, record["source_id"], metadata["platform"], metadata["format"], metadata["teams"],
        metadata["observed_at"], metadata["window_start"], metadata["window_end"],
        metadata["sample_size"], record["file_sha256"],
    ))
    conn.execute("INSERT INTO snapshot_availability VALUES (?, ?, ?, ?, ?, ?, ?)", (
        *(evidence[field] for field in AVAILABILITY_FIELDS), evidence["record_digest"],
    ))
    report["adp_provenance"] = evidence
    matches = Counter()
    omissions = Counter()
    used = set()
    for entry in entries:
        position = position_code(entry["position"])
        if position not in PLAYER_POSITIONS and position != "DST":
            omissions[entry["position"]] += 1
            continue
        team_code(entry["team"])
        try:
            uid, method = registry.resolve(entry, directory)
        except DataError as exc:
            report["unresolved"].append(str(exc))
            continue
        if uid in used:
            report["unresolved"].append(f"Duplicate player in ADP at rank {entry['rank']}: {uid}")
            continue
        used.add(uid)
        matches[method] += 1
        conn.execute("INSERT INTO adp_entry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            input_id, uid, entry["rank"], entry["adp"], entry["min"], entry["max"], entry["stdev"],
            entry["times_drafted"], entry["player_ref"], entry["name"], entry["team"], entry["position"],
        ))
        if entry["player_ref"] and position != "DST":
            _, value = entry["player_ref"].split(":", 1)
            conn.execute("INSERT INTO player_external_id VALUES (?, 'ffc', ?)", (uid, value))
    report["adp_matches"] = dict(matches)
    report["adp_out_of_scope"] = dict(omissions)
    if not used and not report["unresolved"]:
        raise DataError("The ADP snapshot contains no supported player positions")


def stat_uid(row, is_team, registry, directory):
    if is_team:
        return f"dst-{team_code(row['team'])}"
    gsis_id, source_position = stat_player_identity(row)
    uid = registry.external_ids.get(("gsis", gsis_id))
    if uid:
        return registry.canonical(uid)
    listed_position = position_code(directory.get(gsis_id, {}).get("position"))
    if source_position in PLAYER_POSITIONS or listed_position in PLAYER_POSITIONS:
        raise DataError(f"No registered GSIS identity for in-scope stat player {gsis_id}")
    return None


def game_stats(raw, season, is_team, registry, directory):
    identity = "team" if is_team else "player_id"
    keys = {identity, "game_id", "season", "season_type", "week", "team", "opponent_team"}
    if not is_team:
        keys.add("position")
    headers, rows = csv_table(raw, keys)
    mapping = TEAM_STATS if is_team else PLAYER_STATS
    seen = set()
    facts = {}
    skipped, unknown = Counter(), Counter()
    for row in rows:
        if integer(row["season"], "weekly season", minimum=1920) != season or row["season_type"] not in ("REG", "POST"):
            raise DataError("Weekly row is outside the selected season or season type")
        uid = stat_uid(row, is_team, registry, directory)
        if uid is None:
            skipped[stat_player_identity(row)[1]] += 1
            continue
        game_id = f"nflverse:{required(row['game_id'], 'game_id')}"
        if (uid, game_id) in seen:
            raise DataError(f"Duplicate weekly player-game key: {uid}, {game_id}")
        seen.add((uid, game_id))
        week = integer(row["week"], "game week", minimum=1)
        team, opponent = team_code(row["team"]), team_code(row["opponent_team"])
        if team == opponent:
            raise DataError(f"Game team matches opponent: {game_id}, {team}")
        if is_team and uid != f"dst-{team}":
            raise DataError(f"DST team mismatches {uid}: {game_id}")
        for column, stat_code, _, _ in mapping:
            value = text(row.get(column))
            if not value:
                unknown[stat_code] += 1
                continue
            facts[uid, game_id, stat_code] = (season, row["season_type"], week, team, opponent, decimal_value(value, column))
    diagnostics = {
        "out_of_scope_rows": dict(skipped), "omitted_unknown_facts": dict(unknown),
        "resolved_game_rows": len(seen),
        "unmapped_columns": sorted(set(headers) - keys - {spec[0] for spec in mapping}),
        "absent_mapped_columns": sorted({spec[0] for spec in mapping} - set(headers)),
    }
    return facts, diagnostics


def reconcile(raw, season, season_type, is_team, registry, directory, facts):
    identity = "team" if is_team else "player_id"
    headers, rows = csv_table(raw, ("season", "season_type", identity, "games"))
    mapping = TEAM_STATS if is_team else PLAYER_STATS
    sums, games = defaultdict(Decimal), defaultdict(set)
    for (uid, game, code), (_, kind, _, _, _, value) in facts.items():
        if kind == season_type:
            games[uid].add(game)
            if code != "pts_allowed":
                sums[uid, code] += Decimal(value)
    checked = set()
    failures = []
    metrics_checked = 0
    for row in rows:
        if integer(row["season"], "summary season", minimum=1920) != season or row["season_type"] != season_type:
            raise DataError("Summary row is outside the selected season or season type")
        uid = stat_uid(row, is_team, registry, directory)
        if uid is None:
            continue
        if uid in checked:
            raise DataError(f"Duplicate {season_type} summary for {uid}")
        checked.add(uid)
        expected_games = integer(row["games"], "summary games")
        if len(games[uid]) != expected_games:
            failures.append(f"{uid} games: weekly {len(games[uid])}, summary {expected_games}")
        for column, code, _, _ in mapping:
            if column not in headers or code == "pts_allowed" or not text(row[column]):
                continue
            expected = Decimal(decimal_value(row[column], column))
            metrics_checked += 1
            if (uid, code) not in sums or sums[uid, code] != expected:
                failures.append(f"{uid} {code}: weekly {sums.get((uid, code))}, summary {expected}")
    for uid in sorted(set(games) - checked):
        failures.append(f"{uid} has {season_type} weekly games without a summary")
    return {"entities": len(checked), "metrics": metrics_checked, "mismatches": failures}


def populate_stats(conn, inputs, registry, directory, season, report):
    conn.executemany("INSERT INTO stat_definition VALUES (?, ?, ?, ?, ?)", (
        (code, label, unit, int(code != "pts_allowed"), entity)
        for mapping, entity in ((PLAYER_STATS, "player"), (TEAM_STATS, "team_defense"))
        for _, code, label, unit in mapping
    ))
    report["weekly"] = {}
    report["reconciliation"] = {}
    report["corrections"] = {}
    for kind in ("player", "team"):
        key = f"{kind}_week"
        dataset_id, record, raw = inputs[key]
        is_team = kind == "team"
        facts, diagnostics = game_stats(raw, season, is_team, registry, directory)
        report["weekly"][key] = {**diagnostics, "facts": len(facts)}
        conn.execute("INSERT INTO stat_dataset VALUES (?, ?, ?, ?)", (
            dataset_id, record["source_id"], season, record["file_sha256"],
        ))
        conn.executemany("INSERT INTO player_game_stat VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (dataset_id, uid, game, *values[:5], code, values[-1])
            for (uid, game, code), values in facts.items()
        ))
        for season_type in ("REG", "POST"):
            summary_key = f"{kind}_{season_type.lower()}"
            report["reconciliation"][summary_key] = reconcile(
                inputs[summary_key][2], season, season_type, is_team, registry, directory, facts,
            )
        if previous := inputs.get(f"previous_{key}"):
            old, _ = game_stats(previous[2], season, is_team, registry, directory)
            report["corrections"][key] = [
                {"fact": fact, "before": old.get(fact), "after": facts.get(fact)}
                for fact in sorted(old.keys() | facts.keys()) if old.get(fact) != facts.get(fact)
            ]


def write_report(root, report):
    stem = root / "reports" / f"build-{uuid4().hex}"
    path = stem.with_suffix(".json")
    atomic_write(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
    summary = [
        "# DraftCompass reference pack build", "",
        f"- Result: {report['status']}",
        f"- Pack: {report.get('pack_id', 'not published')}",
        f"- Build time (UTC): {report['built_at']}",
        f"- Input IDs: {', '.join(report.get('inputs', {}).values())}",
        f"- ADP matches by method: {report.get('adp_matches', {})}",
        f"- ADP players with no regular-season games: {report.get('no_games', 0)}",
        f"- Unresolved identities: {len(report['unresolved'])}",
        f"- Weekly mapped facts: { {k: v['facts'] for k, v in report.get('weekly', {}).items()} }",
        f"- Reconciliation mismatches: {sum(len(v['mismatches']) for v in report.get('reconciliation', {}).values())}",
    ]
    if report.get("error"):
        summary.extend(("", report["error"]))
    summary.extend(("", "See the paired local JSON report for source hashes, provenance, omissions and row-level diagnostics."))
    atomic_write(stem.with_suffix(".md"), ("\n".join(summary) + "\n").encode())
    return path


def build_pack(root, manifest):
    report = {"status": "failed", "built_at": utc_now(), "unresolved": []}
    temporary = None
    try:
        season = integer(manifest.get("season"), "manifest season", minimum=1920)
        roster_inputs = tuple(ROSTER_SOURCE_KEYS) if ROSTER_SOURCE_KEYS.keys() & manifest.keys() else ()
        dst_inputs = tuple(DST_SOURCE_KEYS) if 'dst_pbp' in manifest or ('dst_schedule' in manifest and not roster_inputs) else ()
        if manifest.get('roster_as_of') is not None and not roster_inputs:
            raise DataError('A roster cutoff requires a pinned weekly roster input')
        optional = tuple(dict.fromkeys((*dst_inputs, *roster_inputs, *(("dst_schedule",) if roster_inputs else ()))))
        keys = (*dict.fromkeys((*REGISTRY_KEYS, *BUILD_KEYS)),
                *(key for key in ("previous_player_week", "previous_team_week") if key in manifest), *optional)
        inputs = pinned_inputs(root, manifest, keys)
        report["inputs"] = {key: record[0] for key, record in inputs.items()}
        report["source_hashes"] = {key: record[1]["file_sha256"] for key, record in inputs.items()}
        versions = manifest.get("registry")
        registry = pinned_registry(root, versions)
        directory = directory_rows(inputs["player_directory"][2])
        pack_dir = root / "packs"
        pack_dir.mkdir(parents=True, exist_ok=True)
        descriptor, filename = tempfile.mkstemp(dir=pack_dir, prefix="datapack-", suffix=".sqlite.partial")
        os.close(descriptor)
        temporary = Path(filename)
        with closing(sqlite3.connect(temporary)) as conn:
            initialize_schema(conn)
            conn.execute("INSERT INTO data_pack VALUES ('pending', '', ?, ?, ?)", (
                CONTRACT_VERSION, BUILDER_VERSION, report["built_at"],
            ))
            for _, record, _ in inputs.values():
                conn.execute("INSERT OR IGNORE INTO source_file VALUES (?, ?, ?, ?, ?, ?)", (
                    record["file_sha256"], record["source_id"], record["url"], record["retrieved_at"],
                    record["license_ref"], record["byte_count"],
                ))
                actual_source = conn.execute("SELECT source_id FROM source_file WHERE file_sha256 = ?",
                                             (record["file_sha256"],)).fetchone()
                if actual_source != (record["source_id"],):
                    raise DataError("Two source IDs claim the same raw file")
            manifest_rows = [
                ("stat_dataset" if key in ("player_week", "team_week") else "adp_snapshot" if key == "adp" else "source_file", value[0])
                for key, value in inputs.items()
            ] + [(REGISTRY_INPUT_KINDS[name], digest) for name, digest in versions.items()]
            conn.executemany("INSERT INTO pack_input VALUES ('pending', ?, ?)", sorted(set(manifest_rows)))
            populate_registry(conn, registry, directory)
            populate_adp(conn, inputs["adp"], registry, directory, report)
            populate_stats(conn, inputs, registry, directory, season, report)
            if dst_inputs:
                report["dst_points_allowed"] = {}
                populate_dst_points(conn, inputs["dst_pbp"], inputs["dst_schedule"], season, report["dst_points_allowed"])
            if roster_inputs:
                report["team_history"] = {}
                populate_team_history(conn, inputs["roster_weekly"], inputs["dst_schedule"], registry, season,
                                      manifest.get("roster_as_of"), report["team_history"])
            if report["unresolved"]:
                raise DataError(f"{len(report['unresolved'])} ADP identities failed validation")
            checks = report["reconciliation"]
            if any(result["mismatches"] for result in checks.values()):
                raise DataError("Weekly facts and season summaries failed reconciliation")
            report["no_games"] = conn.execute("""
                SELECT count(*) FROM adp_entry AS adp
                WHERE NOT EXISTS (
                    SELECT 1 FROM player_game_stat AS stat
                    WHERE stat.player_uid = adp.player_uid AND stat.season_type = 'REG'
                )
            """).fetchone()[0]
            digest = canonical_digest(conn)
            pack_id = f"dp-{digest[:12]}"
            conn.execute("INSERT INTO data_pack VALUES (?, ?, ?, ?, ?)", (
                pack_id, digest, CONTRACT_VERSION, BUILDER_VERSION, report["built_at"],
            ))
            conn.execute("UPDATE pack_input SET pack_id = ? WHERE pack_id = 'pending'", (pack_id,))
            conn.execute("DELETE FROM data_pack WHERE pack_id = 'pending'")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise DataError("Foreign key integrity check failed")
            conn.commit()

        with closing(open_pack(temporary, digest)):
            pass
        final = pack_dir / f"datapack-{pack_id}.sqlite"
        with cache_lock(root):
            if not final.exists():
                os.replace(temporary, final)
            with closing(open_pack(final, digest)) as verified:
                report["pack_built_at"] = verified.execute("SELECT built_at FROM data_pack").fetchone()[0]
                report["adp_provenance"] = published_availability(verified)
        report.update(status="built", pack_id=pack_id, digest=digest)
        report_path = write_report(root, report)
        return {"pack": str(final), "pack_id": pack_id, "digest": digest, "report": str(report_path)}
    except MissingInput:
        raise
    except (DataError, sqlite3.IntegrityError) as exc:
        report["error"] = str(exc)
        if "registered GSIS identity" in report["error"]:
            report["unresolved"].append(report["error"])
        report_path = write_report(root, report)
        raise DataError(f"{exc}. Local report: {report_path}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
