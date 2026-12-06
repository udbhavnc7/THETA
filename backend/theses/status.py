"""Thesis Status State Machine (Phase 4, Task 4.6).

Enforces valid transitions between thesis statuses:
  Draft → Under Review → Active → Strengthened/Weakened → Invalidated/Archived

Requirement references
--------------------
- 12.2  Thesis status state machine with valid transitions
- 12.3  Status transitions tracked via thesis_versions.change_reason
"""

from __future__ import annotations

from typing import Dict, Set, FrozenSet

# ──────────────────────────────────────────────────────────────────────
# Valid status transition graph
# ──────────────────────────────────────────────────────────────────────

# Define allowed transitions as a directed graph.
# Each status maps to a set of statuses that may legally follow it.
_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "Draft": frozenset({"Under Review", "Invalidated", "Archived"}),
    "Under Review": frozenset({"Active", "Invalidated", "Archived"}),
    "Active": frozenset({"Strengthened", "Weakened", "Invalidated", "Archived"}),
    "Strengthened": frozenset({"Active", "Invalidated", "Archived"}),
    "Weakened": frozenset({"Active", "Invalidated", "Archived"}),
    "Invalidated": frozenset({"Archived"}),
    "Archived": frozenset(),  # Archived is a terminal state
}

# Reverse transition graph: given a target status, which statuses can transition TO it?
_REVERSE_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    status: {src for src, targets in _TRANSITIONS.items() if status in targets}
    for status in {s for transitions in _TRANSITIONS.values() for s in transitions}
}
_REVERSE_TRANSITIONS.setdefault("Draft", frozenset())
# Draft can be the initial status for any new thesis

# ──────────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────────

def is_valid_transition(from_status: str, to_status: str) -> bool:
    """Check whether a status transition is allowed.

    Parameters
    ----------
    from_status : str
        The current thesis status.
    to_status : str
        The proposed new thesis status.

    Returns
    -------
    bool
        True if the transition is permitted, False otherwise.

    Raises
    ------
    ValueError
        If either ``from_status`` or ``to_status`` is not a recognized status.
    """
    valid_statuses = set(_TRANSITIONS.keys()) | set(_REVERSE_TRANSITIONS.keys())
    if from_status not in valid_statuses:
        raise ValueError(f"Unknown from_status: {from_status}")
    if to_status not in valid_statuses:
        raise ValueError(f"Unknown to_status: {to_status}")

    return to_status in _TRANSITIONS.get(from_status, frozenset())


def get_allowed_next_statuses(current_status: str) -> frozenset:
    """Return the set of statuses that are valid next states for ``current_status``."""
    return _TRANSITIONS.get(current_status, frozenset())


def get_allowed_prev_statuses(target_status: str) -> frozenset:
    """Return the set of statuses from which ``target_status`` is a valid next state."""
    return _REVERSE_TRANSITIONS.get(target_status, frozenset())


# ──────────────────────────────────────────────────────────────────────
# Terminal / initial status helpers
# ──────────────────────────────────────────────────────────────────────

def is_terminal_status(status: str) -> bool:
    """Return True if ``status`` is a terminal state (no outgoing transitions)."""
    return status in _TRANSITIONS and len(_TRANSITIONS[status]) == 0


def is_initial_status(status: str) -> bool:
    """Return True if ``status`` can be the initial status of a new thesis."""
    return status in _REVERSE_TRANSITIONS and "Draft" in _REVERSE_TRANSITIONS.get(status, frozenset())


# ──────────────────────────────────────────────────────────────────────
# Example usage (for documentation / manual testing)
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Example transition sequences
    test_cases = [
        ("Draft", "Under Review", True),
        ("Under Review", "Active", True),
        ("Active", "Strengthened", True),
        ("Strengthened", "Active", True),
        ("Weakened", "Invalidated", True),
        ("Active", "Archived", True),
        ("Draft", "Archived", True),  # direct terminal transition allowed
        ("Archived", "Active", False),  # terminal state cannot transition out
        ("Invalidated", "Under Review", False),  # invalid transition
    ]

    for frm, to, expected in test_cases:
        result = is_valid_transition(frm, to)
        status = "✅" if result == expected else "❌"
        print(f"{status} is_valid_transition({frm!r}, {to!r}) = {result} (expected {expected})")