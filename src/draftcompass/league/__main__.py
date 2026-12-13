"""Headless league configuration and scoring commands."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from draftcompass.data.inputs import DataError, MissingInput, NetworkFailure, atomic_write, integer, outside_repository, read_json, required

from .config import import_config, score_pack
from .mfl import acquire_mfl, mfl_config
from .workspace import default_workspace


def main(argv=None):
    cli = argparse.ArgumentParser(description="Manage DraftCompass league configurations")
    cli.add_argument("--workspace", type=Path, default=default_workspace())
    commands = cli.add_subparsers(dest="command", required=True)
    local = commands.add_parser("import-config", help="import a versioned local league JSON object")
    local.add_argument("config", type=Path)
    mfl = commands.add_parser("import-mfl", help="import a one-time MyFantasyLeague configuration")
    mfl.add_argument("--host", default="www49.myfantasyleague.com")
    mfl.add_argument("--season", type=int, required=True)
    mfl.add_argument("--league", required=True)
    mfl.add_argument("--owner-team", required=True)
    mfl.add_argument("--responses", type=Path, help="use locally captured MFL JSON responses")
    mfl.add_argument("--order", type=Path, required=True, help="owner-verified local draft order and trades")
    score = commands.add_parser("score", help="calculate per-game and season scoring from a pinned pack")
    score.add_argument("--config", required=True)
    score.add_argument("--pack", type=Path, required=True)
    score.add_argument("--season", type=int, required=True)
    score.add_argument("--season-type", choices=("REG", "POST"), default="REG")
    score.add_argument("--output", type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        path = outside_repository(args.workspace)
        if args.command == "import-config":
            result = import_config(path, read_json(args.config))
        elif args.command == "import-mfl":
            season = integer(args.season, "MFL season", minimum=1920)
            league_id = required(args.league, "MFL league ID")
            order = read_json(args.order)
            captures = acquire_mfl(args.host, season, league_id, args.responses)
            config, diagnostics = mfl_config(captures["league"], captures["rules"], order, season=season,
                                             league_id=league_id, owner_team=args.owner_team)
            result = {**import_config(path, config), **diagnostics}
        else:
            output = outside_repository(args.output)
            if output.suffix.lower() != ".json" or output.exists():
                raise DataError("Choose a new .json scoring report outside Git")
            scored = score_pack(path, args.config, args.pack, args.season, args.season_type)
            atomic_write(output, (json.dumps(scored, ensure_ascii=False, indent=2) + "\n").encode())
            result = {"coverage": scored["coverage"], "report": str(output)}
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        print(f"DraftCompass: {str(exc).replace(chr(10), ' ')}", file=sys.stderr)
        if isinstance(exc, MissingInput):
            return 3
        if isinstance(exc, NetworkFailure):
            return 4
        return 2 if isinstance(exc, (DataError, sqlite3.IntegrityError, UnicodeError)) else 5
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
