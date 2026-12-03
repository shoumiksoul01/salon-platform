"""FR-06.2 How long each waiting person waits. Pure functions, no database.

Every active staff member serves one person at a time. The people being served keep their staff
member busy for the rest of the service (its length minus the time already spent, never below
zero). Then the waiting people, in the order they joined, each go to the staff member who is free
first, and a person who asked for a staff member (or whose services only some staff do) is only
given to those. The wait is the time until that staff member is free, rounded up to 5 minutes.
"""

import math
import uuid
from dataclasses import dataclass, field

STEP_MINUTES = 5
DEFAULT_SERVICE_MINUTES = 30

# FR-06.4: a waiting customer with an account is told "your turn is close" once they are this far
# up the line (1 = next) or nearer.
TURN_NEAR_POSITION = 2


def round_up(minutes: float) -> int:
    return int(math.ceil(minutes / STEP_MINUTES - 1e-9) * STEP_MINUTES)


@dataclass
class Serving:
    staff_id: uuid.UUID | None  # None = nobody chosen; the person takes the staff member free first
    remaining_minutes: float


@dataclass
class Waiting:
    id: uuid.UUID
    duration_minutes: int
    staff_id: uuid.UUID | None = None  # the staff member asked for, None = anyone
    able_staff: set[uuid.UUID] = field(default_factory=set)  # who can do all its services; empty = anyone


def _least_busy(free: dict, allowed: list) -> uuid.UUID | None:
    # min() keeps the first of equal values, so the order of `free` (by name) breaks ties.
    return min(allowed, key=lambda key: free[key])


def estimate_waits(
    staff_ids: list[uuid.UUID], serving: list[Serving], waiting: list[Waiting]
) -> tuple[dict[uuid.UUID, int], int]:
    """Returns ({waiting id: minutes}, minutes a person who joins now would wait)."""
    free: dict[uuid.UUID | None, float] = {staff_id: 0.0 for staff_id in staff_ids} or {None: 0.0}

    for person in serving:
        target = person.staff_id if person.staff_id in free else _least_busy(free, list(free))
        free[target] += max(person.remaining_minutes, 0.0)

    waits: dict[uuid.UUID, int] = {}
    for person in waiting:
        if person.staff_id in free:
            candidates = [person.staff_id]
        else:
            candidates = [key for key in free if not person.able_staff or key in person.able_staff] or list(free)
        target = _least_busy(free, candidates)
        waits[person.id] = round_up(free[target])
        free[target] += person.duration_minutes
    return waits, round_up(min(free.values()))
