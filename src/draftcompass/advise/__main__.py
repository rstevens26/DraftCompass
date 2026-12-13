"""Compute or acknowledge a headless DraftCompass board."""

import argparse
from pathlib import Path
import sqlite3
import sys

from draftcompass.data.inputs import DataError, MissingInput, outside_repository

from . import advise, canonical_json, record_display


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--workspace', type=Path, required=True)
    cli.add_argument('--draft', required=True)
    cli.add_argument('--pack', type=Path)
    cli.add_argument('--team')
    cli.add_argument('--position')
    cli.add_argument('--select', help='Select a player by stable DraftCompass ID')
    cli.add_argument('--record', help='Acknowledge this exact board with a per-display ID')
    args = cli.parse_args(argv)
    try:
        path = outside_repository(args.workspace)
        board = advise(path, args.draft, args.pack, team=args.team, position=args.position, selected=args.select)
        if args.record is not None:
            record_display(path, board, args.record)
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        print(f"DraftCompass: {' '.join(str(exc).splitlines())}", file=sys.stderr)
        if isinstance(exc, MissingInput):
            return 3
        return 2 if isinstance(exc, (DataError, sqlite3.IntegrityError, UnicodeError)) else 5
    sys.stdout.buffer.write((canonical_json(board) + '\n').encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
