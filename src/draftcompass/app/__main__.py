"""Launch the Windows prototype or run its headless package check."""

import argparse
import ctypes
import json
from pathlib import Path
import re
import sqlite3
import sys
from time import perf_counter

from draftcompass.app.board import DISABLED_CONFIRM, load_board, render_board
from draftcompass.data.inputs import DataError, sha256


def self_test(assets, template):
    started = perf_counter()
    pack, workspace = assets / 'demo-pack.sqlite', assets / 'demo-workspace.sqlite'
    original = [sha256(path.read_bytes()) for path in (pack, workspace)]
    data = load_board(workspace, 'demo', pack)
    html = render_board(template, data)
    match = re.search(r'<script id="draft-data" type="application/json">(.*?)</script>', html)
    if not match or json.loads(match[1]) != data or data['pick']['number'] != 1 or len(data['players']) != 8:
        raise DataError('The bundled demo draft or injected board is incorrect.')
    if DISABLED_CONFIRM not in html or 'confirmPick' in html or 'recordedRank' in html or '<a ' in html:
        raise DataError('The bundled board includes an active confirmation path or a link.')
    if data['players'][0]['stats']['state'] != 'matched' or original != [sha256(path.read_bytes()) for path in (pack, workspace)]:
        raise DataError('The demo stats are missing or its files changed during the read.')
    return {
        'status': 'passed', 'mode': 'headless', 'visible_window': False,
        'pick': data['pick']['number'], 'rows': len(data['players']), 'read_only': True,
        'board_preparation_ms': round((perf_counter() - started) * 1000),
    }


def report_error(message, visible):
    message = ' '.join(str(message).splitlines())
    if sys.stderr is not None:
        print(f'DraftCompass: {message}', file=sys.stderr)
    if visible and sys.platform == 'win32':
        ctypes.windll.user32.MessageBoxW(None, message, 'DraftCompass', 0x10)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--draft')
    parser.add_argument('--pack', type=Path)
    parser.add_argument('--smoke', action='store_true', help='Open the bundled sample draft')
    parser.add_argument('--self-test', action='store_true', help='Verify the bundle without opening a window')
    parser.add_argument('--evidence', type=Path, help='Write headless self-test results as JSON')
    parser.add_argument('--asset-dir', type=Path, help='Use assets generated from a source checkout')
    args = parser.parse_args(argv)
    explicit = (args.workspace, args.draft, args.pack)
    if any(explicit) and (not all(explicit) or args.smoke or args.self_test):
        parser.error('Provide --workspace, --draft and --pack together, or use --smoke or --self-test.')
    if args.evidence and not args.self_test:
        parser.error('--evidence requires --self-test.')
    if args.self_test and args.smoke:
        parser.error('Choose --smoke or --self-test.')
    assets = args.asset_dir or Path(getattr(sys, '_MEIPASS', 'build')) / 'spike-assets'
    try:
        template = (assets / 'board.html').read_text(encoding='utf-8')
        if args.self_test:
            result = json.dumps(self_test(assets, template), indent=2) + '\n'
            if args.evidence:
                args.evidence.write_text(result, encoding='utf-8')
            if sys.stdout is not None:
                print(result, end='')
            return 0
        paths = explicit if all(explicit) else (assets / 'demo-workspace.sqlite', 'demo', assets / 'demo-pack.sqlite')
        data = load_board(*paths)
        from draftcompass.app.windows import show_window

        show_window(render_board(template, data))
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        report_error(exc, visible=not args.self_test)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
