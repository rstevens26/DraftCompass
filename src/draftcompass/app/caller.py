"""Export a self-contained practice page, without any connection back to the app."""

from collections import Counter
from hashlib import sha256
import json
from uuid import uuid4

from draftcompass.advise.board import adp_data
from draftcompass.app.board import ESCAPE_SCRIPT
from draftcompass.app.controller import InvalidRequest
from draftcompass.draft.replay import draft_context, draft_events
from draftcompass.league.workspace import workspace


def practice_inputs(path, draft, pack, *, fresh=False):
    with workspace(path) as db:
        db.execute('BEGIN')
        with draft_context(db, draft, pack) as (row, board):
            if row['kind'] != 'practice' or (fresh and draft_events(db, draft).fetchone()):
                raise InvalidRequest('Create the caller for a fresh practice draft before recording picks.')
            config = board.config
            order = [slot['current_team_id'] for slot in config['order']]
            available = set(board.snapshot()['available'])
            capacity = config['active_roster_size']
            if len(available) < len(order) or max(Counter(order).values()) > capacity:
                raise InvalidRequest('The pool or roster sizes cannot support this practice order.')
            _, adp = adp_data(pack.db)
            ranked = [uid for uid in adp if uid in available]
            players = [dict(uid=uid, name=board.players[uid][0], position=board.players[uid][1],
                            rank=adp[uid][0] if uid in adp else None)
                       for uid in ranked + sorted(available - set(ranked))]
            return dict(version=1, run=sha256(draft.encode()).hexdigest(), pack=row['pack_digest'],
                        league=row['version_id'], order=order, capacity=capacity, players=players,
                        positions=config['draft_positions'], teams={t['team_id']: t['name'] for t in config['teams']},
                        mine=next(t['team_id'] for t in config['teams'] if t['is_me']))


def create_page(template, path, draft, pack, folder, mock, seed):
    if type(mock) is not int or mock not in (1, 2) or type(seed) is not int or not 1 <= seed <= 4294967295:
        raise InvalidRequest('Choose a mock and a positive 32-bit seed.')
    data = practice_inputs(path, draft, pack, fresh=True)
    data.update(mock=mock, seed=seed)
    shell = template.read_text(encoding='utf-8')
    if shell.count('CALLER_DATA') != 1:
        raise InvalidRequest('The practice page template is missing.')
    file = folder / f'DraftCompass-caller-{mock}-{seed}-{uuid4().hex[:8]}.html'
    with file.open('x', encoding='utf-8') as stream:
        stream.write(shell.replace('CALLER_DATA', json.dumps(data, ensure_ascii=False).translate(ESCAPE_SCRIPT)))
    return file.name
