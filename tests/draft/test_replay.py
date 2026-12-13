from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import shutil
import sqlite3

import pytest

from draftcompass.data.inputs import DataError, MissingInput
from draftcompass.draft.replay import RejectedPick, new_draft, show_draft, submit
from draftcompass.league.config import import_config


@pytest.fixture
def saved(league_config, phase_c_pack, tmp_path):
    path = tmp_path / "workspace.sqlite"
    version = import_config(path, league_config)["version_id"]
    draft = new_draft(path, version, phase_c_pack, "practice", "test-draft")["draft_id"]
    return path, draft, phase_c_pack


def logical_dump(path):
    with closing(sqlite3.connect(path)) as conn:
        return "\n".join(conn.iterdump())


def confirm(saved, pick, owner, seq=None, uid=None, submission_id=None):
    return submit(*saved, "pick_confirmed", submission_id or f"submit-{pick}", pick - 1 if seq is None else seq,
                  pick, owner, uid or f"dc-{pick:06}")


def test_archived_traded_pick_fixture_and_full_state(saved):
    lines = Path(__file__).with_name("fixtures").joinpath("traded-owners.txt").read_text().splitlines()
    owners = " ".join(line for line in lines if not line.startswith("#")).split()
    assert [owners[pick - 1] for pick in (8, 16, 33, 52, 64, 69)] == ["09", "04", "04", "08", "08", "04"]
    expected_rosters = {f"{i:02}": [] for i in range(1, 13)}
    expected_pool = {f"dc-{i:06}" for i in range(1, 81)} | {"dst-JAX"}
    for pick, owner in enumerate(owners, 1):
        selection = f"dc-{pick:06}"
        before = show_draft(*saved)
        assert before["next_pick"] == {"overall_pick": pick, "team_id": owner}
        assert confirm(saved, pick, owner)["seq"] == pick
        expected_rosters[owner].append(selection)
        expected_pool.remove(selection)
        after = show_draft(*saved)
        assert after["rosters"] == expected_rosters
        assert after["available"] == sorted(expected_pool)
        assert after["last_seq"] == pick


def test_atomic_rejections_and_retries(saved):
    path, draft, fixture = saved
    first = confirm(saved, 1, "01")
    assert first == {"status": "accepted", "seq": 1, "retried": False}
    before = logical_dump(path)
    assert confirm(saved, 1, "01") == {"status": "accepted", "seq": 1, "retried": True}
    for args, error in [
        ((2, "02", 0, "dc-000002", "new"), "stale"),
        ((1, "01", 1, "dc-000002", "new"), "out_of_order"),
        ((3, "03", 1, "dc-000003", "new"), "out_of_order"),
        ((2, "03", 1, "dc-000002", "new"), "wrong_owner"),
        ((2, "02", 1, "dc-000001", "new"), "already_drafted"),
        ((2, "02", 1, "dc-000081", "new"), "ineligible_position"),
        ((2, "02", 1, "dc-000082", "new"), "noncanonical_player"),
        ((2, "02", 1, "dc-999999", "new"), "unknown_player"),
        ((2, "01", 0, "dc-000001", "submit-1"), "conflict"),
    ]:
        with pytest.raises(RejectedPick, match=error):
            confirm(saved, *args)
        assert logical_dump(path) == before
    # A rejected submission ID remains unused, so a corrected request may now succeed.
    assert confirm(saved, 2, "02", 1, "dc-000002", "new")["seq"] == 2
    assert show_draft(path, draft, fixture)["rosters"]["02"] == ["dc-000002"]


@pytest.mark.parametrize("replacement", ["dc-000002", "dc-000012"])
def test_correction_undo_repick_and_windows_copy(saved, tmp_path, replacement):
    path, draft, fixture = saved
    confirm(saved, 1, "01")
    confirm(saved, 2, "02")
    with pytest.raises(RejectedPick, match="already_drafted"):
        submit(*saved, "pick_corrected", "bad", 2, 1, "01", "dc-000002", 1)
    corrected = submit(*saved, "pick_corrected", "correct", 2, 1, "01", "dc-000010", 1)
    assert corrected["seq"] == 3
    board = show_draft(*saved)
    assert board["next_pick"]["overall_pick"] == 3
    assert board["rosters"]["01"] == ["dc-000010"]
    assert board["rosters"]["02"] == ["dc-000002"]
    unchanged = logical_dump(path)
    with pytest.raises(RejectedPick, match="undo_requires_latest_pick"):
        submit(*saved, "pick_undone", "bad-undo", 3, 1, "01", None, 3)
    assert logical_dump(path) == unchanged
    undone = submit(*saved, "pick_undone", "undo", 3, 2, "02", None, 2)
    assert undone["seq"] == 4
    assert show_draft(*saved)["next_pick"]["overall_pick"] == 2
    assert confirm(saved, 2, "02", 4, replacement, "repick")["seq"] == 5
    restored = tmp_path / "Windows restore with spaces"
    restored.mkdir()
    restored_db, restored_pack = restored / path.name, restored / fixture.name
    shutil.copyfile(path, restored_db)
    shutil.copyfile(fixture, restored_pack)
    assert show_draft(restored_db, draft, restored_pack) == show_draft(*saved)
    with closing(sqlite3.connect(restored_db)) as conn, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM draft_event WHERE seq = 1")
    restored_pack.unlink()
    unchanged = logical_dump(restored_db)
    with pytest.raises(MissingInput, match="Restore it"):
        show_draft(restored_db, draft, restored_pack)
    assert logical_dump(restored_db) == unchanged
    shutil.copyfile(fixture, restored_pack)
    with closing(sqlite3.connect(restored_pack)) as conn:
        conn.execute("UPDATE data_pack SET digest = 'wrong'")
        conn.commit()
    with pytest.raises(DataError, match="digest mismatch"):
        show_draft(restored_db, draft, restored_pack)
    assert logical_dump(restored_db) == unchanged


def test_two_writers_are_serialized(saved):
    def attempt(submission_id):
        try:
            return confirm(saved, 1, "01", submission_id=submission_id)["status"]
        except RejectedPick as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcome = sorted(pool.map(attempt, ("first", "second")))
    assert outcome == ["accepted", "stale"]
    assert show_draft(*saved)["last_seq"] == 1


def test_finish_and_reopen_last_pick(league_config, phase_c_pack, tmp_path):
    config = {**league_config, "rounds": 1, "trades": []}
    path = tmp_path / "one-round.sqlite"
    version = import_config(path, config)["version_id"]
    draft_id = new_draft(path, version, phase_c_pack)["draft_id"]
    saved = path, draft_id, phase_c_pack
    for pick in range(1, 13):
        assert confirm(saved, pick, f"{pick:02}")["seq"] == pick
    assert show_draft(*saved)["next_pick"] is None
    assert submit(*saved, "pick_undone", "undo-last", 12, 12, "12", None, 12)["seq"] == 13
    assert show_draft(*saved)["next_pick"] == {"overall_pick": 12, "team_id": "12"}


def test_active_roster_capacity_is_separate_from_starter_maximum(league_config, phase_c_pack, tmp_path):
    config = deepcopy(league_config)
    config.update(active_roster_size=2, starter_total=2, offense_starter_total=1)
    for rule in config["lineup"]:
        if rule["position"] != "DST":
            rule.update(min=0, max=1)
    config["trades"] = [{"pick": pick, "to": "01"} for pick in (2, 3)]
    path = tmp_path / "capacity.sqlite"
    version = import_config(path, config)["version_id"]
    draft = new_draft(path, version, phase_c_pack)["draft_id"]
    saved = path, draft, phase_c_pack
    assert confirm(saved, 1, "01")["seq"] == 1
    assert confirm(saved, 2, "01")["seq"] == 2
    unchanged = logical_dump(path)
    with pytest.raises(RejectedPick, match="roster_full"):
        confirm(saved, 3, "01")
    assert logical_dump(path) == unchanged
