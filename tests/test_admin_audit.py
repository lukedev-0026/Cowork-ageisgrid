"""Security hardening: every administrative attempt leaves an audit record.

Repair and migration change operational state with human hands on the
keyboard; both allowed and denied attempts must be reconstructable from the
journal months later.
"""

import pytest

from aegisgrid.admin.audit import AUDIT_EVENT_TYPE, AuditTrail, authorize_and_audit
from aegisgrid.admin.auth import PERMISSIONS, PermissionDenied, Principal, Role
from aegisgrid.admin.cli import cmd_inspect, cmd_repair
from aegisgrid.events.journal import EventJournal


VIEWER = Principal("vera", Role.VIEWER)
ADMIN = Principal("ada", Role.ADMIN)


def seeded_journal(tmp_path):
    path = tmp_path / "journal.jsonl"
    journal = EventJournal(path)
    journal.append(
        tick=1, origin="incidents", event_type="incident_created",
        payload={"incident_id": "INC-1", "severity": 1, "city_id": "C"},
    )
    return path


def test_allowed_action_is_audited(tmp_path):
    audit = AuditTrail(EventJournal())
    path = seeded_journal(tmp_path)
    cmd_inspect(VIEWER, path, audit=audit)
    entries = audit.entries()
    assert len(entries) == 1
    assert entries[0]["principal"] == "vera"
    assert entries[0]["action"] == "inspect"
    assert entries[0]["outcome"] == "allowed"


def test_denied_attempt_is_audited_and_still_raises(tmp_path):
    audit = AuditTrail(EventJournal())
    path = seeded_journal(tmp_path)
    with pytest.raises(PermissionDenied):
        cmd_repair(VIEWER, path, tmp_path / "cp", audit=audit)
    denied = audit.denied_attempts()
    assert len(denied) == 1
    assert denied[0]["action"] == "repair"
    assert denied[0]["role"] == "VIEWER"


def test_audit_records_parameters_for_reconstruction(tmp_path):
    audit = AuditTrail(EventJournal())
    path = seeded_journal(tmp_path)
    cmd_inspect(ADMIN, path, audit=audit)
    assert audit.entries()[0]["params"] == {"journal": str(path)}


def test_audit_events_live_in_the_journal():
    journal = EventJournal()
    audit = AuditTrail(journal)
    authorize_and_audit(audit, ADMIN, "repair", {"target": "x"}, tick=42)
    events = [e for e in journal.events() if e.event_type == AUDIT_EVENT_TYPE]
    assert len(events) == 1
    assert events[0].origin == "admin"
    assert events[0].correlation_id == "admin:ada"
    assert events[0].tick == 42


def test_non_serializable_params_are_rejected():
    audit = AuditTrail(EventJournal())
    with pytest.raises(TypeError):
        audit.record(ADMIN, "repair", {"handle": object()}, "allowed")


def test_permission_matrix_is_pinned():
    assert PERMISSIONS == {
        "inspect": Role.VIEWER,
        "verify": Role.OPERATOR,
        "compact": Role.ADMIN,
        "repair": Role.ADMIN,
        "migrate": Role.ADMIN,
        "rollback": Role.ADMIN,
    }


def test_audit_is_optional_and_commands_still_enforce(tmp_path):
    path = seeded_journal(tmp_path)
    with pytest.raises(PermissionDenied):
        cmd_repair(VIEWER, path, tmp_path / "cp")  # no audit wired, still denied


def test_audit_trail_filters_only_admin_events():
    journal = EventJournal()
    journal.append(tick=1, origin="incidents", event_type="incident_created",
                   payload={"incident_id": "INC-1", "severity": 1, "city_id": "C"})
    audit = AuditTrail(journal)
    authorize_and_audit(audit, ADMIN, "verify", {}, tick=2)
    assert len(audit.entries()) == 1
