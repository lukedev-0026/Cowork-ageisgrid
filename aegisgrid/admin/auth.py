"""Authorization for administrative actions.

Read-only inspection is open to anyone on the ops floor; actions that change
operational state (repair, migration, compaction) require elevated roles.
Authorization is deny-by-default: an action missing from the permission
matrix is refused for everyone rather than silently allowed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Role(IntEnum):
    VIEWER = 0
    OPERATOR = 1
    ADMIN = 2


@dataclass(frozen=True)
class Principal:
    name: str
    role: Role

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("principal needs a name")


class PermissionDenied(Exception):
    pass


# Minimum role required per action. Deny-by-default for anything unlisted.
PERMISSIONS: dict[str, Role] = {
    "inspect": Role.VIEWER,
    "verify": Role.OPERATOR,
    "compact": Role.ADMIN,
    "repair": Role.ADMIN,
    "migrate": Role.ADMIN,
    "rollback": Role.ADMIN,
}


def require(principal: Principal, action: str) -> None:
    needed = PERMISSIONS.get(action)
    if needed is None:
        raise PermissionDenied(f"unknown action '{action}' is denied by default")
    if principal.role < needed:
        raise PermissionDenied(
            f"{principal.name} ({principal.role.name}) may not '{action}'; "
            f"requires {needed.name}"
        )
