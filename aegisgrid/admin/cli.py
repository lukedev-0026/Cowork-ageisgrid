"""Operational admin tooling.

``python -m aegisgrid.admin <role> <command> ...`` — inspection, verification
and repair against a journal and its checkpoint directory. Commands return
JSON so they compose with ops scripting.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aegisgrid.admin.audit import AuditTrail, authorize_and_audit
from aegisgrid.admin.auth import Principal, Role
from aegisgrid.events.journal import EventJournal
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.compaction import compact
from aegisgrid.recovery.replay import ReplayEngine


def cmd_inspect(principal: Principal, journal_path: Path, audit: AuditTrail | None = None) -> dict:
    authorize_and_audit(audit, principal, "inspect", {"journal": str(journal_path)})
    journal = EventJournal(journal_path)
    projection = ReplayEngine(journal).rebuild_full()
    return {
        "events": len(journal),
        "active_incidents": len(projection.active_incidents()),
        "engaged_resources": len(projection.engaged_resources()),
        "counters": dict(projection.counters),
        "state_digest": projection.state_digest(),
    }


def cmd_verify(
    principal: Principal,
    journal_path: Path,
    checkpoint_dir: Path,
    audit: AuditTrail | None = None,
) -> dict:
    authorize_and_audit(
        audit, principal, "verify",
        {"journal": str(journal_path), "checkpoints": str(checkpoint_dir)},
    )
    journal = EventJournal(journal_path)
    store = CheckpointStore(checkpoint_dir)
    problems = journal.verify_integrity()
    engine = ReplayEngine(journal, store)
    recovery_ok = engine.verify_recovery()
    return {
        "journal_problems": problems,
        "recovery_matches_cold_rebuild": recovery_ok,
        "quarantined_checkpoints": store.quarantined(),
        "ok": not problems and recovery_ok,
    }


def cmd_repair(
    principal: Principal,
    journal_path: Path,
    checkpoint_dir: Path,
    audit: AuditTrail | None = None,
) -> dict:
    """Quarantine corrupt checkpoints and compact behind the newest healthy one."""
    authorize_and_audit(
        audit, principal, "repair",
        {"journal": str(journal_path), "checkpoints": str(checkpoint_dir)},
    )
    store = CheckpointStore(checkpoint_dir)
    latest = store.load_latest()  # quarantines corrupt files as a side effect
    report = {
        "healthy_checkpoint": latest.sequence if latest else None,
        "quarantined": store.quarantined(),
        "compaction": None,
    }
    if latest is not None:
        report["compaction"] = compact(journal_path, store)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aegisgrid-admin")
    parser.add_argument("--as-role", choices=[r.name.lower() for r in Role], default="viewer")
    parser.add_argument("--name", default="ops")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("inspect", "verify", "repair"):
        cmd_parser = sub.add_parser(command)
        cmd_parser.add_argument("journal", type=Path)
        if command != "inspect":
            cmd_parser.add_argument("checkpoints", type=Path)
    args = parser.parse_args(argv)

    principal = Principal(args.name, Role[args.as_role.upper()])
    if args.command == "inspect":
        result = cmd_inspect(principal, args.journal)
    elif args.command == "verify":
        result = cmd_verify(principal, args.journal, args.checkpoints)
    else:
        result = cmd_repair(principal, args.journal, args.checkpoints)
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "verify":
        return 0 if result["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
