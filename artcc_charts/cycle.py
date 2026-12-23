"""FAA 28-day cycle dates."""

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
        number = (self.start.timetuple().tm_yday - 1) // 28 + 1
        return f"{self.start:%y}{number:02d}"

    @property
    def next(self) -> "Cycle":
        """The cycle after this one."""
        return Cycle(self.end)

    @classmethod
    def at(cls, moment: datetime) -> "Cycle":
        """Return the cycle in effect at a given moment."""
        return cls(ANCHOR + ((moment - ANCHOR) // LENGTH) * LENGTH)

    @classmethod
    def current(cls) -> "Cycle":
        """Return the cycle in effect now."""
        return cls.at(datetime.now(timezone.utc))


def parse_faa_date(text: str) -> datetime:
    """Read dates like '0901Z  11/26/26'."""
    match = re.fullmatch(r"\s*(\d{2})(\d{2})Z\s+(\d{2})/(\d{2})/(\d{2})\s*", text)
    if not match:
        raise ValueError(f"unexpected FAA date: {text!r}")
    hour, minute, month, day, year = map(int, match.groups())
    return datetime(2000 + year, month, day, hour, minute, tzinfo=timezone.utc)
