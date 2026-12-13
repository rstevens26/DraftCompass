"""Headless commands for draft confirmation and replay."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from draftcompass.data.inputs import DataError, MissingInput, outside_repository
from draftcompass.league.workspace import default_workspace

from .replay import RejectedPick, new_draft, show_draft, submit


def main(argv=None):
    cli = argparse.ArgumentParser(description="Operate a DraftCompass draft")
    cli.add_argument("--workspace", type=Path, default=default_workspace())
    commands = cli.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new", help="start a draft with an exact league and data version")
    new.add_argument("--config", required=True)
    new.add_argument("--pack", type=Path, required=True)
    new.add_argument("--draft")
    new.add_argument("--kind", choices=("live", "practice", "historical"), default="live")
    for name in ("show", "replay", "confirm", "correct", "undo"):
        command = commands.add_parser(name)
        command.add_argument("--draft", required=True)
        command.add_argument("--pack", type=Path)
        if name in ("show", "replay"):
            continue
        command.add_argument("--submission-id", required=True)
        command.add_argument("--expected-seq", type=int, required=True)
        command.add_argument("--pick", type=int, required=True)
        command.add_argument("--team", required=True)
        if name != "undo":
            command.add_argument("--player", required=True)
        if name != "confirm":
            command.add_argument("--target-seq", type=int, required=True)
    args = cli.parse_args(argv)
    try:
        path = outside_repository(args.workspace)
        if args.command == "new":
            result = new_draft(path, args.config, args.pack, args.kind, args.draft)
        elif args.command in ("show", "replay"):
            result = show_draft(path, args.draft, args.pack)
        else:
            event_type = {"confirm": "pick_confirmed", "correct": "pick_corrected", "undo": "pick_undone"}[args.command]
            result = submit(path, args.draft, args.pack, event_type, args.submission_id, args.expected_seq,
                            args.pick, args.team, getattr(args, "player", None), getattr(args, "target_seq", None))
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        print(f"DraftCompass: {str(exc).replace(chr(10), ' ')}", file=sys.stderr)
        if isinstance(exc, MissingInput):
            return 3
        if isinstance(exc, RejectedPick):
            return 2
        return 2 if isinstance(exc, (DataError, sqlite3.IntegrityError, UnicodeError)) else 5
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
