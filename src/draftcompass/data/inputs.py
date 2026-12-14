"""Read and pin provider data without modifying the original bytes."""

import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


class DataError(ValueError):
    """An input or a generated record violates the data contract."""


class MissingInput(DataError):
    """An explicitly requested file or pinned input is missing."""


class NetworkFailure(DataError):
    """A provider could not be reached successfully."""


NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
FFC = "https://fantasyfootballcalculator.com"
ROSTER_SOURCE_KEYS = {
    "roster_weekly": ("nflverse.roster_weekly", "weekly_rosters", "roster_weekly_2025.csv"),
}
DST_SOURCE_KEYS = {
    "dst_pbp": ("nflverse.pbp", "pbp", "play_by_play_2025.csv.gz"),
    "dst_schedule": ("nflverse.schedule", "schedules", "games.csv"),
}
SOURCE_KEYS = {
    "player_directory": ("nflverse.players", "players", "players.csv"),
    "player_week": ("nflverse.stats_player_week", "stats_player", "stats_player_week_2025.csv"),
    "player_reg": ("nflverse.stats_player_reg", "stats_player", "stats_player_reg_2025.csv"),
    "player_post": ("nflverse.stats_player_post", "stats_player", "stats_player_post_2025.csv"),
    "team_week": ("nflverse.stats_team_week", "stats_team", "stats_team_week_2025.csv"),
    "team_reg": ("nflverse.stats_team_reg", "stats_team", "stats_team_reg_2025.csv"),
    "team_post": ("nflverse.stats_team_post", "stats_team", "stats_team_post_2025.csv"),
}
BUILD_KEYS = ("player_week", "team_week", "player_reg", "player_post", "team_reg", "team_post")
REGISTRY_KEYS = ("player_directory", "player_week", "adp")
ARCHIVE_ROW = re.compile(r"^\|\s*(\d+)\s*\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|\s*$")
AVAILABILITY_FIELDS = (
    "snapshot_id", "file_sha256", "held_since", "evidence_kind", "evidence_ref", "imported_at"
)


def text(value):
    return unicodedata.normalize("NFC", str(value).strip()) if value is not None else ""


def required(value, label):
    value = text(value)
    if not value:
        raise DataError(f"{label} is missing")
    return value


def integer(value, label, *, minimum=0):
    value = required(value, label)
    if not re.fullmatch(r"-?\d+", value):
        raise DataError(f"{label} is not an integer: {value!r}")
    result = int(value)
    if result < minimum or result >= 2**63:
        raise DataError(f"{label} is outside the supported range: {result}")
    return result


def decimal_value(value, label):
    try:
        number = Decimal(required(value, label))
        if not number.is_finite() or abs(number) >= Decimal(2**53):
            raise InvalidOperation
        number = number.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise DataError(f"{label} is not a finite decimal: {value!r}") from exc
    return format(number if number else Decimal("0.00"), ".2f")


def date_value(value, label):
    try:
        return date.fromisoformat(required(value, label)).isoformat()
    except ValueError as exc:
        raise DataError(f"{label} is not a date: {value!r}") from exc


def timestamp(value, label):
    try:
        parsed = datetime.fromisoformat(required(value, label))
        if parsed.tzinfo is None:
            raise ValueError
    except ValueError as exc:
        raise DataError(f"{label} needs a timestamp with a timezone: {value!r}") from exc
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def utc_now():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def json_line(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def availability_digest(record):
    return sha256(json_line([record[key] for key in AVAILABILITY_FIELDS]))


def data_directory():
    if override := os.environ.get("DRAFTCOMPASS_DATA_DIR"):
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(base) / "DraftCompass"
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "draftcompass"


def outside_repository(path):
    path = path.expanduser().resolve()
    for parent in (path, *path.parents):
        git = parent / ".git"
        if (git / "HEAD").is_file() or git.is_file():
            raise DataError(f"Choose a local path outside the Git checkout: {path}")
    return path


def read_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise MissingInput(f"Missing input: {path}") from exc


def read_json(path):
    raw = read_bytes(path)
    try:
        result = json.loads(raw)
    except ValueError as exc:
        raise DataError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(result, dict):
        raise DataError(f"Expected a JSON object in {path}")
    return result


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".partial")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def cache_lock(root):
    """SQLite provides a process lock on Windows and POSIX without stale lock files."""
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "local-lock.sqlite", timeout=30)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield
        conn.commit()
    finally:
        conn.close()


def csv_table(data, required_columns=()):
    stream = io.StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.DictReader(stream)
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)) or set(required_columns) - set(headers):
        missing = ", ".join(sorted(set(required_columns) - set(headers)))
        raise DataError(f"Bad CSV header (missing columns: {missing or 'none'}; check duplicate headings)")
    rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise DataError("CSV row has a different number of cells than its header")
    return headers, rows


def cache_record(root, source_id, data, url, *, archive_evidence=None):
    """Record the first acquisition of exact bytes and return the pinned input ID."""
    digest = sha256(data)
    input_id = f"{source_id}@{digest[:12]}"
    manifest_path = root / "raw" / "manifest.json"
    with cache_lock(root):
        manifest = read_json(manifest_path) if manifest_path.exists() else {}
        if input_id in manifest:
            existing = manifest[input_id]
            if existing["file_sha256"] != digest:
                raise DataError(f"Input ID collision: {input_id}")
            raw_file = root / "raw" / digest
            if not raw_file.is_file() or sha256(raw_file.read_bytes()) != digest:
                raise DataError(f"Cached input changed or disappeared: {input_id}")
            return input_id
        now = utc_now()
        record = {
            "file_sha256": digest,
            "source_id": source_id,
            "url": url,
            "retrieved_at": now if archive_evidence is None else None,
            "license_ref": "shared-terms",
            "byte_count": len(data),
        }
        if source_id == "ffc.adp":
            evidence = {
                "snapshot_id": input_id,
                "file_sha256": digest,
                "held_since": now if archive_evidence is None else None,
                "evidence_kind": "fetched_by_draftcompass" if archive_evidence is None else "dated_archive",
                "evidence_ref": url if archive_evidence is None else archive_evidence,
                "imported_at": now if archive_evidence is not None else None,
            }
            evidence["record_digest"] = availability_digest(evidence)
            record["availability"] = evidence
        atomic_write(root / "raw" / digest, data)
        manifest[input_id] = record
        atomic_write(manifest_path, json_line(manifest))
    return input_id


def download(url):
    try:
        with urlopen(Request(url, headers={"User-Agent": "DraftCompass"}), timeout=25) as response:
            return response.read()
    except (URLError, TimeoutError, OSError) as exc:
        raise NetworkFailure(f"Could not fetch {url}: {exc}") from exc


def fetch(root, provider):
    if provider == "ffc":
        url = f"{FFC}/api/v1/adp/ppr?teams=12&year=2026"
        data = download(url)
        live_adp(data)
        return {"adp": cache_record(root, "ffc.adp", data, url)}
    result = {}
    for key, (source_id, release, filename) in SOURCE_KEYS.items():
        url = f"{NFLVERSE}/{release}/{filename}"
        data = download(url)
        csv_table(data, ("gsis_id",) if key == "player_directory" else ("season", "season_type"))
        result[key] = cache_record(root, source_id, data, url)
    return result


def pinned_inputs(root, manifest, keys):
    sources = SOURCE_KEYS | DST_SOURCE_KEYS | ROSTER_SOURCE_KEYS
    cache = read_json(root / "raw" / "manifest.json")
    selected = {}
    for key in keys:
        input_id = manifest.get(key)
        if not isinstance(input_id, str) or input_id not in cache:
            raise MissingInput(f"Manifest must name a cached input ID for {key}: {input_id!r}")
        record = cache[input_id]
        source_id = "ffc.adp" if key == "adp" else sources[key.removeprefix("previous_")][0]
        if record["source_id"] != source_id or input_id != f"{source_id}@{record['file_sha256'][:12]}":
            raise DataError(f"Wrong source or input ID for {key}: {input_id}")
        digest = record["file_sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise DataError(f"Invalid cache digest for {key}")
        data = read_bytes(root / "raw" / digest)
        if sha256(data) != digest or len(data) != record["byte_count"]:
            raise DataError(f"Pinned bytes changed for {key}: {input_id}")
        selected[key] = (input_id, record, data)
    return selected


def adp_row(rank, name, position, team, adp, fields=None):
    fields = fields or {}
    rank = integer(rank, "ADP rank", minimum=1)
    value = decimal_value(adp, f"ADP at rank {rank}")
    if Decimal(value) <= 0:
        raise DataError(f"ADP must be positive at rank {rank}")
    result = {
        "rank": rank, "name": required(name, "ADP player name"),
        "position": required(position, "ADP position"), "team": required(team, "ADP team"),
        "adp": value,
    }
    for dest, source in (("min", "high"), ("max", "low"), ("stdev", "stdev")):
        result[dest] = decimal_value(fields[source], source) if text(fields.get(source)) else None
    count = fields.get("times_drafted")
    result["times_drafted"] = integer(count, "times_drafted") if text(count) else None
    player_id = text(fields.get("player_id"))
    result["player_ref"] = f"ffc:{player_id}" if player_id else None
    if result["min"] is not None and result["max"] is not None:
        if Decimal(result["min"]) > Decimal(result["max"]):
            raise DataError(f"Invalid ADP range at rank {rank}")
    return result


def validate_adp(entries):
    if not entries:
        raise DataError("The ADP snapshot contains no player entries")
    ranks = [entry["rank"] for entry in entries]
    if len(ranks) != len(set(ranks)):
        raise DataError("Duplicate ADP rank")
    entries.sort(key=lambda entry: entry["rank"])
    if any(Decimal(a["adp"]) > Decimal(b["adp"]) for a, b in zip(entries, entries[1:])):
        raise DataError("ADP decreases as source rank increases")
    return entries


def archived_adp(data):
    content = data.decode("utf-8-sig")
    header = "\n".join(content.splitlines()[:8])
    evidence = re.search(r"Fetched live (2026-08-21/22) from fantasyfootballcalculator\.com", header)
    if not evidence or "12-team PPR" not in header:
        raise DataError("Expected the approved August 21–22, 2026 Fantasy Football Calculator 12-team PPR archive")
    entries = [adp_row(*match.groups()) for line in content.splitlines() if (match := ARCHIVE_ROW.fullmatch(line))]
    metadata = {"platform": None, "format": "ppr", "teams": 12, "observed_at": None,
                "window_start": None, "window_end": None, "sample_size": None}
    return metadata, validate_adp(entries), f"Colair archive header: fetched {evidence[1]} from Fantasy Football Calculator"


def live_adp(data):
    try:
        payload = json.loads(data)
        metadata = payload["meta"]
        players = payload["players"]
        entries = [
            adp_row(row.get("rank", index), row["name"], row["position"], row["team"], row["adp"], row)
            for index, row in enumerate(players, 1)
        ]
        parsed = {
            "platform": text(metadata.get("platform")) or None,
            "format": required(metadata.get("type", metadata.get("format")), "FFC scoring format"),
            "teams": integer(metadata.get("teams"), "FFC team count", minimum=1),
            "observed_at": timestamp(metadata.get("observed_at"), "FFC observed_at"),
            "window_start": date_value(metadata["start_date"], "FFC start_date") if metadata.get("start_date") else None,
            "window_end": date_value(metadata["end_date"], "FFC end_date") if metadata.get("end_date") else None,
            "sample_size": integer(metadata["total_drafts"], "FFC total_drafts") if metadata.get("total_drafts") is not None else None,
        }
    except DataError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise DataError(f"Unrecognized FFC API response: {exc}") from exc
    if parsed["format"].lower() != "ppr" or parsed["teams"] != 12:
        raise DataError("FFC snapshot does not describe 12-team PPR")
    return parsed, validate_adp(entries)


def load_adp(adp_input):
    input_id, record, data = adp_input
    evidence = record.get("availability", {})
    if not all(key in evidence for key in (*AVAILABILITY_FIELDS, "record_digest")) or (
        evidence["snapshot_id"] != input_id or evidence["file_sha256"] != record["file_sha256"]
        or evidence["record_digest"] != availability_digest(evidence)
    ):
        raise DataError("ADP availability digest or snapshot reference does not match")
    if evidence["evidence_kind"] == "dated_archive":
        metadata, entries, recorded_evidence = archived_adp(data)
        if (
            evidence["held_since"] is not None or record["retrieved_at"] is not None
            or evidence["evidence_ref"] != recorded_evidence
            or timestamp(evidence["imported_at"], "imported_at") != evidence["imported_at"]
        ):
            raise DataError("Archive provenance must preserve the recorded fetch range and local import time")
    elif evidence["evidence_kind"] == "fetched_by_draftcompass":
        metadata, entries = live_adp(data)
        held_since = timestamp(evidence["held_since"], "held_since")
        if (
            held_since != record["retrieved_at"] or metadata["observed_at"] > held_since
            or evidence["imported_at"] is not None
        ):
            raise DataError("ADP observed_at is later than held_since or live provenance is inconsistent")
    else:
        raise DataError("Unknown ADP evidence kind")
    return metadata, entries, evidence
