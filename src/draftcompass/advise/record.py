"""Append an explicit, idempotent acknowledgment of a displayed board."""

import json

from draftcompass.data.inputs import DataError, required, utc_now
from draftcompass.draft.replay import draft_row
from draftcompass.league.workspace import migrate, workspace

from .board import BOARD_VERSION, LABEL_RULE_VERSION


class RejectedDisplay(DataError):
    """A display acknowledgment rejected without writing to the workspace."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True, allow_nan=False)


def record_display(path, board, shown_id):
    shown_id = required(shown_id, 'shown ID')
    payload = canonical_json(board)
    # Pin the bytes first so mutable caller data cannot separate the audit
    # columns from the payload written below.
    board = json.loads(payload)
    draft_id = board['draft_id']
    with workspace(path, writable=True) as conn:
        conn.execute('BEGIN IMMEDIATE')
        schema = conn.execute('PRAGMA user_version').fetchone()[0]
        if schema >= 2:
            prior = conn.execute('SELECT payload FROM recommendation_shown WHERE draft_id = ? AND shown_id = ?', (draft_id, shown_id)).fetchone()
            if prior:
                if prior['payload'] != payload:
                    raise RejectedDisplay('conflict')
                return {'status': 'recorded', 'shown_id': shown_id, 'retried': True}
        draft = draft_row(conn, draft_id)
        seq = conn.execute('SELECT COALESCE(MAX(seq), 0) FROM draft_event WHERE draft_id = ?', (draft_id,)).fetchone()[0]
        if seq != board['after_seq'] or any(board[key] != draft[key] for key in ('pack_id', 'pack_digest', 'version_id')):
            raise RejectedDisplay('stale')
        if board['board_version'] != BOARD_VERSION or board['label_rule_version'] != LABEL_RULE_VERSION:
            raise RejectedDisplay('unsupported_board_version')
        if schema < 2:
            migrate(conn, target=2)
            # A workspace might already contain a reserved v1 record with this ID.
            if conn.execute('SELECT 1 FROM recommendation_shown WHERE draft_id = ? AND shown_id = ?', (draft_id, shown_id)).fetchone():
                raise RejectedDisplay('conflict')
        current = board['on_clock']
        conn.execute('''
            INSERT INTO recommendation_shown
                (draft_id, shown_id, after_seq, overall_pick, pack_id, pack_digest, version_id,
                 label_rule_version, filters, payload, shown_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (draft_id, shown_id, seq or None, current['overall_pick'] if current else None,
              draft['pack_id'], draft['pack_digest'], draft['version_id'], LABEL_RULE_VERSION,
              canonical_json(board['filters']), payload, utc_now()))
        conn.commit()
    return {'status': 'recorded', 'shown_id': shown_id, 'retried': False}
