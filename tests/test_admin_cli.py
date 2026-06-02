import json

import pytest

from aegisgrid.admin.auth import PermissionDenied, Principal, Role, require
from aegisgrid.admin.cli import cmd_inspect, cmd_repair, cmd_verify, main
from aegisgrid.events.journal import EventJournal
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.replay import ReplayEngine


def seeded_journal(tmp_path, count=10):
    path = tmp_path / "journal.jsonl"
    journal = EventJournal(path)
    for i in range(count):
        journal.append(
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 2, "city_id": "C"},
        )
    return path


VIEWER = Principal("vera", Role.VIEWER)
OPERATOR = Principal("oscar", Role.OPERATOR)
ADMIN = Principal("ada", Role.ADMIN)


def test_viewer_can_inspect(tmp_path):
    path = seeded_journal(tmp_path)
    result = cmd_inspect(VIEWER, path)
    assert result["events"] == 10
    assert result["active_incidents"] == 10
    assert result["state_digest"]


def test_viewer_cannot_verify_or_repair(tmp_path):
    path = seeded_journal(tmp_path)
    with pytest.raises(PermissionDenied):
        cmd_verify(VIEWER, path, tmp_path / "checkpoints")
    with pytest.raises(PermissionDenied):
        cmd_repair(VIEWER, path, tmp_path / "checkpoints")


def test_operator_can_verify_but_not_repair(tmp_path):
    path = seeded_journal(tmp_path)
    result = cmd_verify(OPERATOR, path, tmp_path / "checkpoints")
    assert result["ok"] is True
    with pytest.raises(PermissionDenied):
        cmd_repair(OPERATOR, path, tmp_path / "checkpoints")


def test_admin_repair_quarantines_and_compacts(tmp_path):
    path = seeded_journal(tmp_path)
    store = CheckpointStore(tmp_path / "checkpoints")
    engine = ReplayEngine(EventJournal(path), store)
    store.save(engine.rebuild_full(), 6)
    corrupt = store.save(engine.rebuild_full(), 9)
    corrupt.write_text("junk", encoding="utf-8")

    result = cmd_repair(ADMIN, path, tmp_path / "checkpoints")
    assert result["healthy_checkpoint"] == 6
    assert result["quarantined"] == ["checkpoint-0000000009.json.corrupt"]
    assert result["compaction"]["archived"] == 6


def test_verify_flags_journal_corruption(tmp_path):
    path = seeded_journal(tmp_path)
    content = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(content + [content[0]]) + "\n", encoding="utf-8")  # duplicate line
    result = cmd_verify(OPERATOR, path, tmp_path / "checkpoints")
    assert result["ok"] is False
    assert result["journal_problems"]


def test_unknown_action_denied_by_default():
    with pytest.raises(PermissionDenied, match="denied by default"):
        require(ADMIN, "format_disks")


def test_cli_main_inspect_smoke(tmp_path, capsys):
    path = seeded_journal(tmp_path)
    code = main(["--as-role", "viewer", "inspect", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["events"] == 10


def test_cli_main_verify_exit_code_reflects_health(tmp_path):
    path = seeded_journal(tmp_path)
    assert main(["--as-role", "operator", "verify", str(path), str(tmp_path / "cp")]) == 0
    content = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(content + [content[0]]) + "\n", encoding="utf-8")
    assert main(["--as-role", "operator", "verify", str(path), str(tmp_path / "cp")]) == 1
