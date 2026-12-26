"""Append draft events and reconstruct the effective board from a pinned workspace."""

from collections import Counter
from contextlib import closing, contextmanager, nullcontext
from uuid import uuid4

from draftcompass.data.inputs import DataError, MissingInput, data_directory, integer, json_line, required, sha256, utc_now
from draftcompass.data.pack import PackSnapshot, open_pack
from draftcompass.league.config import load_config, validate_pack_stats
from draftcompass.league.workspace import workspace


class RejectedPick(DataError):
    """A draft action rejected without appending an event."""


class DraftBoard:
    def __init__(self, config, players, noncanonical):
        self.config = config
        self.players = players
        self.noncanonical = noncanonical
        self.picks = {}
        self.player_picks = {}
        self.team_sizes = Counter()
        self.last_seq = 0

    @property
    def next_pick(self):
        if len(self.picks) == len(self.config["order"]):
            return None
        slot = self.config["order"][len(self.picks)]
        return {"overall_pick": slot["overall_pick"], "team_id": slot["current_team_id"]}

    def validate_player(self, uid):
        if uid not in self.players:
            raise RejectedPick("unknown_player")
        if uid in self.noncanonical:
            raise RejectedPick("noncanonical_player")
        if self.players[uid][1] not in self.config["draft_positions"]:
            raise RejectedPick("ineligible_position")
        if uid in self.player_picks:
            raise RejectedPick("already_drafted")

    def apply(self, event):
        pick, team_id, uid = event["overall_pick"], event["team_id"], event["player_uid"]
        kind = event["event_type"]
        if event["seq"] != self.last_seq + 1:
            raise RejectedPick("event_sequence_gap")
        if not 1 <= pick <= len(self.config["order"]):
            raise RejectedPick("out_of_order")
        slot = self.config["order"][pick - 1]
        if team_id != slot["current_team_id"]:
            raise RejectedPick("wrong_owner")
        if kind == "pick_confirmed":
            if self.next_pick is None or pick != self.next_pick["overall_pick"]:
                raise RejectedPick("out_of_order")
            self.validate_player(uid)
            if self.team_sizes[team_id] >= self.config["active_roster_size"]:
                raise RejectedPick("roster_full")
            self.team_sizes[team_id] += 1
            self.picks[pick] = event
            self.player_picks[uid] = pick
        else:
            current = self.picks.get(pick)
            if not current or current["seq"] != event["supersedes_seq"]:
                raise RejectedPick("target_not_effective")
            if kind == "pick_corrected":
                self.validate_player(uid)
                del self.player_picks[current["player_uid"]]
                self.picks[pick] = event
                self.player_picks[uid] = pick
            elif kind == "pick_undone":
                if pick != len(self.picks):
                    raise RejectedPick("undo_requires_latest_pick")
                if uid != current["player_uid"]:
                    raise RejectedPick("undo_player_mismatch")
                del self.player_picks[uid]
                del self.picks[pick]
                self.team_sizes[team_id] -= 1
            else:
                raise RejectedPick("unknown_event")
        self.last_seq = event["seq"]

    def snapshot(self):
        rosters = {team["team_id"]: [] for team in self.config["teams"]}
        picks = []
        for number in sorted(self.picks):
            event = self.picks[number]
            pick = {key: event[key] for key in ("overall_pick", "team_id", "player_uid", "seq")}
            picks.append(pick)
            rosters[pick["team_id"]].append(pick["player_uid"])
        return {
            "next_pick": self.next_pick, "last_seq": self.last_seq, "picks": picks, "rosters": rosters,
            "available": sorted(uid for uid, (_, pos) in self.players.items()
                                if uid not in self.noncanonical and uid not in self.player_picks
                                and pos in self.config["draft_positions"]),
        }


def draft_row(conn, draft_id):
    row = conn.execute("SELECT * FROM draft WHERE draft_id = ?", (draft_id,)).fetchone()
    if not row:
        raise MissingInput(f"Unknown draft: {draft_id}")
    return row


@contextmanager
def draft_pack(row, pack_path=None):
    if isinstance(pack_path, PackSnapshot):
        if (pack_path.pack_id, pack_path.digest) != (row["pack_id"], row["pack_digest"]):
            raise DataError("Session pack does not match the draft pin")
        yield pack_path.db
        return
    path = pack_path if pack_path is not None else data_directory() / "packs" / f"datapack-{row['pack_id']}.sqlite"
    if not path.is_file():
        raise MissingInput(f"Draft {row['draft_id']} needs data pack {row['pack_id']}. Restore it from backup or the raw cache")
    with closing(open_pack(path, row["pack_digest"])) as pack_db:
        pack_id = pack_db.execute("SELECT pack_id FROM data_pack").fetchone()[0]
        if pack_id != row["pack_id"]:
            raise DataError(f"Draft {row['draft_id']} expects pack {row['pack_id']}, found {pack_id}")
        yield pack_db


def board_from_pack(config, pack_db):
    validate_pack_stats(config, pack_db)
    players = {
        uid: (name, position) for uid, name, position in pack_db.execute(
            "SELECT player_uid, display_name, position FROM player"
        )
    }
    noncanonical = {uid for uid, in pack_db.execute("SELECT old_uid FROM player_merge")}
    return DraftBoard(config, players, noncanonical)


@contextmanager
def draft_context(conn, draft_id, pack_path=None):
    row = draft_row(conn, draft_id)
    with draft_pack(row, pack_path) as pack_db:
        config = load_config(conn, row["version_id"])
        yield row, board_from_pack(config, pack_db)


def draft_events(conn, draft_id):
    return conn.execute("SELECT * FROM draft_event WHERE draft_id = ? ORDER BY seq", (draft_id,))


def replay_events(board, draft_id, events):
    for row in events:
        try:
            board.apply(dict(row))
        except RejectedPick as exc:
            raise DataError(f"Cannot replay draft {draft_id}, event {row['seq']}: {exc}") from exc
    return board


def rebuild(conn, draft_id, board):
    return replay_events(board, draft_id, draft_events(conn, draft_id))


def new_draft(path, version_id, pack_path, kind="live", draft_id=None):
    if kind not in ("live", "practice", "historical"):
        raise DataError(f"Unknown draft kind: {kind}")
    draft_id = required(draft_id, "draft ID") if draft_id is not None else f"draft-{uuid4().hex}"
    pack = nullcontext(pack_path.db) if isinstance(pack_path, PackSnapshot) else closing(open_pack(pack_path))
    with pack as pack_db, workspace(path, writable=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        config = load_config(conn, version_id)
        validate_pack_stats(config, pack_db)
        pack_id, digest = pack_db.execute("SELECT pack_id, digest FROM data_pack").fetchone()
        conn.execute("INSERT INTO draft VALUES (?, ?, ?, ?, ?, ?, ?)", (
            draft_id, version_id, pack_id, digest, kind, utc_now(), None,
        ))
        conn.commit()
        return {
            "draft_id": draft_id, "pack_id": pack_id, "version_id": version_id,
            "last_seq": 0, "next_pick": {"overall_pick": 1, "team_id": config["order"][0]["current_team_id"]},
        }


def show_draft(path, draft_id, pack_path=None):
    with workspace(path) as conn:
        conn.execute("BEGIN")  # Pin the config, draft and event reads to one snapshot.
        with draft_context(conn, draft_id, pack_path) as (row, board):
            rebuild(conn, draft_id, board)
            return {
                "draft_id": draft_id, "pack_id": row["pack_id"], "version_id": row["version_id"],
                **board.snapshot(),
            }


def submit(path, draft_id, pack_path, kind, submission_id, expected_seq, pick, team=None, player=None, target=None):
    submission_id = required(submission_id, "submission ID")
    expected_seq = integer(expected_seq, "expected last event sequence")
    pick = integer(pick, "expected overall pick", minimum=1)
    if kind not in ("pick_confirmed", "pick_corrected", "pick_undone"):
        raise RejectedPick("unknown_event")
    if kind == "pick_confirmed" and target is not None:
        raise RejectedPick("unexpected_target")
    if kind != "pick_confirmed":
        target = integer(target, "target event sequence", minimum=1)
    team = required(team, "team ID")
    if kind == "pick_undone":
        if player is not None:
            raise RejectedPick("unexpected_player")
    else:
        player = required(player, "player UID")
    payload_hash = sha256(json_line([kind, target, pick, expected_seq, team, player]))
    with workspace(path, writable=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        with draft_context(conn, draft_id, pack_path) as (_, board):
            prior = conn.execute("""
                SELECT seq, payload_hash FROM draft_event WHERE draft_id = ? AND submission_id = ?
            """, (draft_id, submission_id)).fetchone()
            if prior:
                if payload_hash != prior["payload_hash"]:
                    raise RejectedPick("conflict")
                conn.rollback()
                return {"status": "accepted", "seq": prior["seq"], "retried": True}
            rebuild(conn, draft_id, board)
            if expected_seq != board.last_seq:
                raise RejectedPick("stale")
            if kind == "pick_undone":
                current = board.picks.get(pick)
                if not current:
                    raise RejectedPick("target_not_effective")
                player = current["player_uid"]
            event = {
                "draft_id": draft_id, "seq": expected_seq + 1, "submission_id": submission_id,
                "payload_hash": payload_hash, "event_type": kind, "overall_pick": pick, "team_id": team,
                "player_uid": player, "recorded_at": utc_now(), "entered_by": "owner", "supersedes_seq": target,
            }
            board.apply(event)
            conn.execute("INSERT INTO draft_event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", tuple(event.values()))
            conn.commit()
            return {"status": "accepted", "seq": event["seq"], "retried": False}
