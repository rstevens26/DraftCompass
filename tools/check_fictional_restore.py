"""Check the synthetic Windows transfer on a fresh runner without network access."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def offline(event, args):
    if event.startswith('socket.'):
        raise RuntimeError('Network access during offline replay')


def verify():
    sys.addaudithook(offline)
    from draftcompass.app.backup import MANIFEST, WORKSPACE, inspect_copy, restore
    from draftcompass.draft.replay import show_draft
    from draftcompass.league.workspace import workspace

    source = Path(os.environ['RUNNER_TEMP']) / 'fictional-draft-96'
    manifest = json.loads((source / MANIFEST).read_bytes())
    with TemporaryDirectory() as temp:
        notices = []
        result = restore(source, Path(temp), notices=notices)
        if notices or inspect_copy(result, manifest['app_version']) != manifest:
            raise RuntimeError('Expected identical files, board, rosters, pool, picks and displays')
        db_path = result / WORKSPACE
        pack, = (result / 'packs').glob('datapack-*.sqlite')
        draft, = manifest['drafts']
        if draft != 'full-draft':
            raise RuntimeError('Unexpected fixture')
        state = show_draft(db_path, draft, pack)
        with workspace(db_path) as db:
            counts = dict(db.execute('SELECT event_type, count(*) FROM draft_event GROUP BY event_type'))
            displays = db.execute('SELECT count(*) FROM recommendation_shown').fetchone()[0]
        if (counts != {'pick_confirmed': 217, 'pick_undone': 1, 'pick_corrected': 1}
                or len(state['picks']) != 216 or len(state['available']) != 84 or displays < 216
                or state['picks'][0]['player_uid'] != 'fixture-220'
                or state['picks'][15]['player_uid'] != 'fixture-221'):
            raise RuntimeError('Missing correction, undo, Other pick or display evidence')
        print(f'Offline restore matched 216 picks, {displays} displays, all rosters, pool and board.')


if __name__ == '__main__':
    verify()
