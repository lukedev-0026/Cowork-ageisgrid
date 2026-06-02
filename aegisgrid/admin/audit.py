"""Audit trail for administrative actions.

Repair and migration change operational state with human hands on the
keyboard — exactly the actions that must be reconstructable months later.
Every attempt is journaled: who, what, with which parameters, and whether
it was allowed or denied. Denied attempts are recorded too; a probe against
the permission matrix is itself a signal worth keeping.
"""

from __future__ import annotations

import json

from aegisgrid.admin.auth import PermissionDenied, Principal, require
from aegisgrid.events.journal import EventJournal

AUDIT_EVENT_TYPE = "admin_action"


class AuditTrail:
    def __init__(self, journal: EventJournal) -> None:
        self._journal = journal

    def record(
        self,
        principal: Principal,
        action: str,
        params: dict,
        outcome: str,
        tick: int = 0,
    ) -> None:
        json.dumps(params)  # parameters must be reconstructable from the journal
        self._journal.append(
            tick=tick,
            origin="admin",
            event_type=AUDIT_EVENT_TYPE,
            payload={
                "principal": principal.name,
                "role": principal.role.name,
                "action": action,
                "params": params,
                "outcome": outcome,
            },
            correlation_id=f"admin:{principal.name}",
        )

    def entries(self) -> list[dict]:
        return [
            e.payload for e in self._journal.events() if e.event_type == AUDIT_EVENT_TYPE
        ]

    def denied_attempts(self) -> list[dict]:
        return [e for e in self.entries() if e["outcome"] == "denied"]


def authorize_and_audit(
    audit: AuditTrail | None,
    principal: Principal,
    action: str,
    params: dict,
    tick: int = 0,
) -> None:
    """Check permission; record the attempt either way; re-raise denials."""
    try:
        require(principal, action)
    except PermissionDenied:
        if audit is not None:
            audit.record(principal, action, params, "denied", tick)
        raise
    if audit is not None:
        audit.record(principal, action, params, "allowed", tick)
