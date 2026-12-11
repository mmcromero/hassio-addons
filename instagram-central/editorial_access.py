"""Authorization decisions for the shared editorial workspace.

Adapters must resolve both principals and grants from server-side state on every
request. This module deliberately does not accept identity assertions from clients.
"""
from dataclasses import dataclass
from enum import Enum


class Action(str, Enum):
    VIEW = "view"
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"
    APPROVE = "approve"
    PUBLISH = "publish"
    MANAGE_ACCESS = "manage_access"


@dataclass(frozen=True)
class User:
    id: str
    active: bool = True
    owner: bool = False


@dataclass(frozen=True)
class Agent:
    id: str
    user_id: str
    active: bool = True
    approve_and_publish: bool = False


@dataclass(frozen=True)
class Grant:
    # None means an explicitly granted global scope, not a missing grant.
    space_id: str | None
    actions: frozenset[Action]


def may_act(
    user: User, action: Action, space_id: str | None, grants: tuple[Grant, ...] = (),
    *, agent: Agent | None = None,
) -> bool:
    """Decide for a verified human session or a verified agent credential."""
    if not user.active or not isinstance(action, Action):
        return False
    if agent is not None and (not agent.active or agent.user_id != user.id):
        return False
    if action is Action.MANAGE_ACCESS:
        return user.owner and agent is None
    if not space_id:
        return False
    if agent is not None and action in (Action.APPROVE, Action.PUBLISH):
        if not agent.approve_and_publish:
            return False
    if user.owner:
        return True
    return any(
        (grant.space_id is None or grant.space_id == space_id)
        and action in grant.actions
        for grant in grants
    )
