"""FAA 28-day cycle dates.

The FAA replaces all of its charts every 28 days, always at 0901Z. A cycle's name is the year
and its number in that year: 2612 is the 12th cycle of 2026. All times here are in UTC (Zulu).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# Cycle 2601 took effect at 0901Z on January 22, 2026. Every other cycle is a
# multiple of 28 days away. This only picks which files to ask for: the dates
# shown on the site come from the FAA's own index.
ANCHOR = datetime(2026, 1, 22, 9, 1, tzinfo=timezone.utc)
LENGTH = timedelta(days=28)


@dataclass(frozen=True)
class Cycle:
    """One 28-day FAA cycle, known by the moment it takes effect."""

    start: datetime

    @property
    def end(self) -> datetime:
        """The moment this cycle expires, which is when the next one takes effect."""
        return self.start + LENGTH

    @property
    def id(self) -> str:
        """The FAA's four-digit name for the cycle, such as 2612: the year, then the cycle's number in it."""
        # A cycle's number is how many cycles have started this year, this one included. The first
        # always starts within the first 28 days of January, the second in the 28 days after, and so
        # on, so the day of the year gives the number.
        number = (self.start.timetuple().tm_yday - 1) // 28 + 1
        return f"{self.start:%y}{number:02d}"

    @property
    def next(self) -> "Cycle":
        """The cycle after this one."""
        return Cycle(self.end)

    @classmethod
    def at(cls, moment: datetime) -> "Cycle":
        """Return the cycle in effect at a given moment."""
        # Whole cycles between the anchor and the moment. // rounds down, also for moments before
        # the anchor, so this always lands on the start of the cycle that holds the moment.
        return cls(ANCHOR + ((moment - ANCHOR) // LENGTH) * LENGTH)

    @classmethod
    def current(cls) -> "Cycle":
        """Return the cycle in effect now."""
        return cls.at(datetime.now(timezone.utc))


def parse_faa_date(text: str) -> datetime:
    """Read dates like '0901Z  11/26/26'."""
    # The parts in brackets are: hour, minute, then month, day and two-digit year.
    match = re.fullmatch(r"\s*(\d{2})(\d{2})Z\s+(\d{2})/(\d{2})/(\d{2})\s*", text)
    if not match:
        raise ValueError(f"unexpected FAA date: {text!r}")
    hour, minute, month, day, year = map(int, match.groups())
    return datetime(2000 + year, month, day, hour, minute, tzinfo=timezone.utc)
