"""Launch the Windows prototype or run its headless package check."""

import argparse
from contextlib import closing
import ctypes
import json
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from draftcompass.app.board import DISABLED_CONFIRM, load_board, render_board, render_desktop, render_start_page
from draftcompass.app.version import app_version
from draftcompass.data.inputs import DataError, data_directory, sha256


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
    from draftcompass.app.controller import DraftController

    with closing(DraftController(workspace, 'demo', pack)) as controller:
        view = controller.board(controller.session_id, {'team': None, 'position': None})
    desktop_template = (assets / 'desktop.html').read_text(encoding='utf-8')
    if (assets / 'caller.html').read_text(encoding='utf-8').count('CALLER_DATA') != 1:
        raise DataError('Invalid practice caller template.')
    desktop = render_desktop(desktop_template, controller.session_id, view)
    start_page = render_start_page(desktop_template, 'headless')
    if (len(view['board']['display_slots']) != 8 or DISABLED_CONFIRM not in desktop or
            'id="draft-start"' not in start_page or '<a ' in desktop):
        raise DataError('The packaged interactive board is invalid.')
    from draftcompass.app.sample import SamplePractice
    from draftcompass.app.start import StartBridge

    with TemporaryDirectory(prefix='draftcompass-self-test-') as directory:
        root = Path(directory)
        with closing(StartBridge(root / 'workspace.sqlite', root / 'packs', sample=SamplePractice(root, assets))) as starter:
            catalog = starter.drafts(starter.startup_id)['value']
            opened = starter.start_sample(starter.startup_id, catalog['catalog_id'], 'resume')
            if not opened['ok'] or len(opened['value']['view']['board']['display_slots']) != 220:
                raise DataError('The bundled fictional practice draft could not be opened.')
    if data['players'][0]['stats']['state'] != 'matched' or original != [sha256(path.read_bytes()) for path in (pack, workspace)]:
        raise DataError('The demo stats are missing or its files changed during the read.')
    return {
        'version': app_version(),
        'status': 'passed', 'mode': 'headless', 'visible_window': False,
        'pick': data['pick']['number'], 'rows': len(data['players']), 'read_only': True, 'desktop_board_checked': True,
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
    parser.add_argument('--pilot', action='store_true', help='Open the read-only Windows pilot for the supplied draft')
    args = parser.parse_args(argv)
    explicit = (args.workspace, args.draft, args.pack)
    if any(explicit) and (not all(explicit) or args.smoke or args.self_test):
        parser.error('Provide --workspace, --draft and --pack together, or use --smoke or --self-test.')
    if args.evidence and not args.self_test:
        parser.error('--evidence requires --self-test.')
    if args.pilot and not all(explicit):
        parser.error('--pilot requires --workspace, --draft and --pack.')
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
        from draftcompass.app.windows import show_window

        if all(explicit) and not args.pilot:
            from draftcompass.app.controller import DraftBridge, DraftController
            from draftcompass.app.instance import workspace_instance

            desktop_template = (assets / 'desktop.html').read_text(encoding='utf-8')
            with workspace_instance(args.workspace) as local_workspace:
                def bootstrap():
                    controller = DraftController(local_workspace, args.draft, args.pack)
                    try:
                        view = controller.board(controller.session_id, {'team': None, 'position': None})
                        return render_desktop(desktop_template, controller.session_id, view), DraftBridge(controller)
                    except BaseException:
                        controller.close()
                        raise

                show_window(bootstrap)
        elif args.smoke or all(explicit):
            paths = explicit if all(explicit) else (assets / 'demo-workspace.sqlite', 'demo', assets / 'demo-pack.sqlite')
            data = load_board(*paths)
            show_window(render_board(template, data))
        else:
            from draftcompass.app.sample import SamplePractice
            from draftcompass.app.start import StartBridge

            desktop_template = (assets / 'desktop.html').read_text(encoding='utf-8')
            with closing(StartBridge(sample=SamplePractice(data_directory(), assets),
                                     caller_template=assets / 'caller.html')) as bridge:
                show_window(render_start_page(desktop_template, bridge.startup_id), bridge, bind_picker=bridge.bind_picker)
    except (DataError, OSError, sqlite3.Error, UnicodeError) as exc:
        report_error(exc, visible=not args.self_test)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
