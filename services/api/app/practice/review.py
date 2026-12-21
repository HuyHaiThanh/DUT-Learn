"""UX7: when a question is due for review, computed on read from the student's attempts.

- Never answered wrong: not in the schedule.
- Last graded attempt wrong: due one day after it.
- Correct after having been wrong: the 1st correct in a row → 3 days, the 2nd → 7 days,
  the 3rd → out of the schedule.
Ungraded attempts (``is_correct is None``) are ignored.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta

WRONG_DELAY = timedelta(days=1)
STREAK_DELAYS = (timedelta(days=3), timedelta(days=7))


def review_due(attempts: Iterable[tuple[bool | None, datetime]]) -> datetime | None:
    graded = sorted(((ok, at) for ok, at in attempts if ok is not None), key=lambda a: a[1])
    if not any(ok is False for ok, _ in graded):
        return None
    last_ok, last_at = graded[-1]
    if last_ok is False:
        return last_at + WRONG_DELAY
    streak = 0
    for ok, _ in reversed(graded):
        if not ok:
            break
        streak += 1
    if streak > len(STREAK_DELAYS):
        return None
    return last_at + STREAK_DELAYS[streak - 1]
