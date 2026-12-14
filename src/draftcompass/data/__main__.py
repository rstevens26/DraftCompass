"""DraftCompass reference data command line."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .export import export_mockup
from .inputs import (
    DST_SOURCE_KEYS, NFLVERSE, ROSTER_SOURCE_KEYS, DataError, FFC, MissingInput, NetworkFailure, archived_adp, cache_record,
    data_directory, fetch, outside_repository, read_bytes, read_json,
)
from .pack import build_pack
from .registry import backup_registry, register


def parser():
    cli = argparse.ArgumentParser(description="Manage DraftCompass reference data")
    commands = cli.add_subparsers(dest="command", required=True)
    fetch_cmd = commands.add_parser("fetch", help="fetch the approved provider inputs")
    fetch_cmd.add_argument("provider", choices=("nflverse", "ffc"))
    archive = commands.add_parser("import-archive", help="pin the approved August 2026 ADP archive")
    archive.add_argument("path", type=Path)
    dst = commands.add_parser("import-dst", help="pin private play-by-play and final-score inputs for DST scoring")
    dst.add_argument("--play-by-play", type=Path, required=True)
    dst.add_argument("--schedule", type=Path, required=True)
    roster = commands.add_parser("import-team-history", help="pin the private weekly rosters and schedule")
    roster.add_argument("--weekly-rosters", type=Path, required=True)
    roster.add_argument("--schedule", type=Path, required=True)
    registry = commands.add_parser("register", help="update the local player registry")
    registry.add_argument("--manifest", type=Path, required=True)
    registry.add_argument("--aliases", type=Path)
    registry.add_argument("--merges", type=Path)
    build = commands.add_parser("build", help="build a read-only pack from pinned inputs")
    build.add_argument("--manifest", type=Path, required=True)
    build.add_argument("--roster-as-of", help="pin the latest allowed roster date (YYYY-MM-DD)")
    export = commands.add_parser("export-mockup", help="export a standalone player JSON file")
    export.add_argument("--pack", type=Path, required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--match-archived-mockup", action="store_true")
    backup = commands.add_parser("backup-registry", help="back up the local registry and pinned versions")
    backup.add_argument("--output", type=Path, required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        root = outside_repository(data_directory())
        if args.command == "fetch":
            result = fetch(root, args.provider)
        elif args.command == "import-archive":
            data = read_bytes(args.path)
            _, _, evidence = archived_adp(data)
            result = {"adp": cache_record(root, "ffc.adp", data, f"{FFC}/adp/ppr", archive_evidence=evidence)}
        elif args.command == "import-dst":
            raw = {"dst_pbp": read_bytes(args.play_by_play), "dst_schedule": read_bytes(args.schedule)}
            result = {key: cache_record(root, source, raw[key], f"{NFLVERSE}/{release}/{filename}")
                      for key, (source, release, filename) in DST_SOURCE_KEYS.items()}
        elif args.command == "import-team-history":
            raw = {"roster_weekly": read_bytes(args.weekly_rosters), "dst_schedule": read_bytes(args.schedule)}
            sources = ROSTER_SOURCE_KEYS | {"dst_schedule": DST_SOURCE_KEYS["dst_schedule"]}
            result = {key: cache_record(root, source, raw[key], f"{NFLVERSE}/{release}/{filename}")
                      for key, (source, release, filename) in sources.items()}
        elif args.command == "register":
            result = register(root, read_json(args.manifest), args.aliases, args.merges)
        elif args.command == "build":
            manifest = read_json(args.manifest)
            if args.roster_as_of is not None:
                if manifest.get("roster_as_of") not in (None, args.roster_as_of):
                    raise DataError("Roster cutoff differs from the pinned build manifest")
                manifest["roster_as_of"] = args.roster_as_of
            result = build_pack(root, manifest)
        elif args.command == "export-mockup":
            result = export_mockup(args.pack, outside_repository(args.output), args.match_archived_mockup)
        else:
            result = {"registry": backup_registry(root, outside_repository(args.output))}
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        print(f"DraftCompass: {str(exc).replace(chr(10), ' ')}", file=sys.stderr)
        if isinstance(exc, MissingInput):
            return 3
        if isinstance(exc, NetworkFailure):
            return 4
        return 2 if isinstance(exc, (DataError, UnicodeError)) else 5
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
