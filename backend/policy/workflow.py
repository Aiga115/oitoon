"""The life of a story under moderation, as a state machine. Plain Python, no Django.

Every change of state goes through apply(). A change that is not in TRANSITIONS is impossible.
"""
from dataclasses import dataclass

PUBLIC, IN_REVIEW, REJECTED, HIDDEN = "public", "in_review", "rejected", "hidden"
RULES, ADMIN, AUTHOR = "rules", "admin", "author"


@dataclass(frozen=True)
class Transition:
    target: str
    roles: tuple          # who may do it
    needs_note: bool = False


TRANSITIONS = {
    (PUBLIC, "hold"): Transition(IN_REVIEW, (RULES,)),
    (PUBLIC, "hide"): Transition(HIDDEN, (RULES, ADMIN)),
    (IN_REVIEW, "approve"): Transition(PUBLIC, (ADMIN,)),
    (IN_REVIEW, "reject"): Transition(REJECTED, (ADMIN,), needs_note=True),
    (IN_REVIEW, "hide"): Transition(HIDDEN, (RULES, ADMIN)),
    (REJECTED, "resubmit"): Transition(IN_REVIEW, (AUTHOR,)),
    (REJECTED, "restore"): Transition(PUBLIC, (ADMIN,)),
    (REJECTED, "hide"): Transition(HIDDEN, (RULES,)),
    (HIDDEN, "restore"): Transition(PUBLIC, (ADMIN,)),
}


class NotAllowed(Exception):
    pass


def can(state, action, role):
    transition = TRANSITIONS.get((state, action))
    return transition is not None and role in transition.roles


def apply(state, action, role, note=""):
    """Return the new state, or raise NotAllowed."""
    if not can(state, action, role):
        raise NotAllowed(f"'{action}' is not possible for a story that is {state.replace('_', ' ')}.")
    transition = TRANSITIONS[(state, action)]
    if transition.needs_note and not note.strip():
        raise NotAllowed("Please give a reason.")
    return transition.target
