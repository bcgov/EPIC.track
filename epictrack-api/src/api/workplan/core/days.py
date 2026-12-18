# Copyright © 2019 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""A phase's day counts: the one definition every screen and check uses."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import groupby
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from . import template as tpl

TIME_LIMIT_EXTENSION = "TIME_LIMIT_EXTENSION"
TIME_LIMIT_SUSPENSION = "TIME_LIMIT_SUSPENSION"
TIME_LIMIT_RESUMPTION = "TIME_LIMIT_RESUMPTION"

# A time limit's status: within it, or over it and whether extensions cover the days over.
WITHIN = "WITHIN"
EXTENDED = "EXTENDED"
AWAITING_APPROVAL = "AWAITING_APPROVAL"
NOT_COVERED = "NOT_COVERED"


class Milestone(NamedTuple):
    """A milestone of the phase, as the counts read it."""

    role: Optional[str]
    actual_date: Optional[date]
    number_of_days: Optional[int]


@dataclass
class PhaseFacts:  # pylint: disable=too-many-instance-attributes
    """What a phase's counts depend on."""

    # None when there's nothing to count, as for a phase completed without both dates.
    start: Optional[date]
    # When it ended, or the end date being entered.
    end: Optional[date] = None
    # Empty or 0 means the phase has no time limit, and its planned length is what it's allowed.
    time_limit: Optional[int] = None
    planned_days: int = 0
    day_basis: str = tpl.DAY_ZERO
    # The work's current phase, not yet complete.
    is_current: bool = False
    suspended_since: Optional[date] = None
    milestones: List[Milestone] = field(default_factory=list)


class PhaseDays(NamedTuple):
    """A phase's day counts."""

    time_allowed: int
    extension_days: int
    suspended_days: int
    days_taken: int
    days_left: int
    # Undated extensions: awaiting approval, they count toward closing the phase but not toward its time allowed.
    pending_extension_days: int = 0
    # The time limit before any extension, or the planned length without one; what's left of it in a shared limit.
    time_limit: int = 0
    # False for a phase whose time limit a later phase shares: the later one closes it.
    closes_limit: bool = True

    @property
    def days_over_limit(self) -> int:
        """Days taken beyond the time limit, whatever extensions allow."""
        return self.days_taken - self.time_limit

    @property
    def days_over(self) -> int:
        """Days taken beyond the time allowed, or below 0 when there's time left."""
        return self.days_taken - self.time_allowed

    @property
    def extension_days_needed(self) -> int:
        """Days over that no extension, dated or awaiting approval, covers yet, once the phase closes its time limit."""
        return max(0, self.days_over - self.pending_extension_days) if self.closes_limit else 0

    @property
    def limit_status(self) -> str:
        """Whether the time limit went over, and if so whether extensions, dated or awaiting approval, cover it.

        For the days of a whole limit, or of the phase closing it.
        """
        if self.days_over_limit <= 0:
            return WITHIN
        if self.days_over <= 0:
            return EXTENDED
        return AWAITING_APPROVAL if self.extension_days_needed == 0 else NOT_COVERED


def phase_days(facts: PhaseFacts, today: date) -> PhaseDays:
    """Count a phase's days.

    Extensions count once they have an actual date; until then they're awaiting approval. A suspension pauses the clock: its days leave the days taken,
    while one still running counts up to today in the current phase. Day One counts the start day as day 1.
    """
    extension_days = _dated_days(facts.milestones, TIME_LIMIT_EXTENSION)
    time_allowed = facts.time_limit + extension_days if facts.time_limit else facts.planned_days
    # v1 records each suspension's length on the resumption that ends it.
    suspended_days = _dated_days(facts.milestones, TIME_LIMIT_RESUMPTION)
    first_day = 1 if facts.day_basis == tpl.DAY_ONE else 0
    if facts.start is None:
        elapsed = 0
    elif facts.end is not None:
        elapsed = (facts.end - facts.start).days + first_day
    elif facts.is_current:
        elapsed = (today - facts.start).days + first_day
        if facts.suspended_since is not None:
            suspended_days += (today - facts.suspended_since).days
    else:
        elapsed = 0
    days_taken = max(0, elapsed - suspended_days)
    days_left = time_allowed - days_taken if facts.is_current else time_allowed
    pending = sum(m.number_of_days or 0 for m in facts.milestones if m.role == TIME_LIMIT_EXTENSION and m.actual_date is None)
    return PhaseDays(time_allowed, extension_days, suspended_days, days_taken, days_left, pending,
                     facts.time_limit or facts.planned_days)


def shared_limit(phases: Sequence[Tuple[bool, bool]], index: int) -> List[int]:
    """The indexes of the phases sharing this phase's time limit, in order, or just its own.

    Each phase is (legislated, shares_previous_time_limit). A legislated phase that shares joins the nearest earlier
    legislated phase's limit; the phases between them don't count toward it.
    """
    return _shared_limits(phases).get(index, [index])


def shared_limit_groups(phases: Sequence[Tuple[bool, bool]]) -> List[List[int]]:
    """Each time limit among the phases once, as `shared_limit` gives it, in order of its first phase."""
    limits = _shared_limits(phases)
    groups: Dict[int, List[int]] = {}
    for index in range(len(phases)):
        group = limits.get(index, [index])
        groups.setdefault(group[0], group)
    return list(groups.values())


def _shared_limits(phases: Sequence[Tuple[bool, bool]]) -> Dict[int, List[int]]:
    """Each legislated phase's position, with the positions of the phases sharing its time limit."""
    limits, current = {}, None
    for position, (legislated, shares) in enumerate(phases):
        if not legislated:
            continue
        if not (shares and current):
            current = []
        current.append(position)
        limits[position] = current
    return limits


def shared_days(members: Sequence[Tuple[Optional[PhaseDays], int]], index: int) -> PhaseDays:
    """One phase's days against a time limit it shares: its own days taken, against what the limit left it.

    `members` are the sharing phases in order, each with its own days and time limit. Extensions in any of them
    count for all. A skipped phase has no days (None) but keeps its time limit in the total, and the last phase
    not skipped closes the limit.
    """
    own = members[index][0]
    totals = _totals(members)
    before = sum(days.days_taken for days, _ in members[:index] if days is not None)
    time_allowed = totals.time_limit + totals.extension_days - before
    return own._replace(
        time_allowed=time_allowed,
        extension_days=totals.extension_days,
        days_left=own.days_left + time_allowed - own.time_allowed,
        pending_extension_days=totals.pending_extension_days,
        time_limit=totals.time_limit - before,
        closes_limit=index == max(position for position, (days, _) in enumerate(members) if days is not None),
    )


def limit_days(members: Sequence[Tuple[Optional[PhaseDays], int]]) -> PhaseDays:
    """A whole time limit's days: the sharing phases' days added up, against their time limits and extensions.

    `members` are as for `shared_days`. A skipped phase keeps its time limit in the total; a phase alone keeps its own
    count, which falls back on its planned length when it has no time limit.
    """
    if len(members) == 1 and members[0][0] is not None:
        return members[0][0]
    totals = _totals(members)
    days_taken = sum(days.days_taken for days in totals.counted)
    time_allowed = totals.time_limit + totals.extension_days
    return PhaseDays(
        time_allowed=time_allowed,
        extension_days=totals.extension_days,
        suspended_days=sum(days.suspended_days for days in totals.counted),
        days_taken=days_taken,
        days_left=time_allowed - days_taken,
        pending_extension_days=totals.pending_extension_days,
        time_limit=totals.time_limit,
    )


class _Totals(NamedTuple):
    counted: List[PhaseDays]
    time_limit: int
    extension_days: int
    pending_extension_days: int


def _totals(members: Sequence[Tuple[Optional[PhaseDays], int]]) -> _Totals:
    """The sharing phases not skipped, and every phase's time limit, extensions and those awaiting approval, added up."""
    counted = [days for days, _ in members if days is not None]
    return _Totals(
        counted=counted,
        time_limit=sum(limit for _, limit in members),
        extension_days=sum(days.extension_days for days in counted),
        pending_extension_days=sum(days.pending_extension_days for days in counted),
    )


def deadline(start: date, time_limit: int, day_basis: str, milestones: List[Milestone]) -> date:
    """A legislated phase's END: its start plus the time allowed and the days suspended, less Day One's start day."""
    return limit_end(start, time_limit + _dated_days(milestones, TIME_LIMIT_EXTENSION), day_basis, milestones)


def limit_end(start: date, time_allowed: int, day_basis: str, milestones: List[Milestone],
              later_bases: Sequence[str] = ()) -> date:
    """The last day a time limit's phase can close without an extension, counted as the closing check counts it.

    A suspension's days are on the resumption that ends it; until then, its own days are the estimate. Each later
    phase sharing the limit starts the day after the one before, and only a Day One phase counts that day.
    """
    running = running_suspension(milestones)
    days = (time_allowed + _dated_days(milestones, TIME_LIMIT_RESUMPTION)
            + (running.number_of_days or 0 if running else 0))
    uncounted = sum(1 for basis in later_bases if basis != tpl.DAY_ONE)
    return start + timedelta(days=days + uncounted - (1 if day_basis == tpl.DAY_ONE else 0))


def running_suspension(milestones: List[Milestone]) -> Optional[Milestone]:
    """The dated suspension that no dated resumption has ended."""
    return next((suspension for suspension, resumption in suspension_pairs(milestones) if resumption is None), None)


def suspension_pairs(milestones: List[Milestone]) -> List[Tuple[Milestone, Optional[Milestone]]]:
    """Each dated suspension with the next resumption by date, which ended it, or None while it runs.

    On a day with both, a resumption first ends the suspension already running, then a new one starts.
    """
    pairs, running = [], None
    clock = sorted((m for m in milestones if m.actual_date and m.role in (TIME_LIMIT_SUSPENSION, TIME_LIMIT_RESUMPTION)),
                   key=lambda m: m.actual_date)
    for _, same_day in groupby(clock, key=lambda m: m.actual_date):
        same_day = list(same_day)
        resumptions = [m for m in same_day if m.role == TIME_LIMIT_RESUMPTION]
        if running is not None and resumptions:
            pairs.append((running, resumptions.pop(0)))
            running = None
        for milestone in same_day:
            if milestone.role == TIME_LIMIT_SUSPENSION:
                running = milestone
        if running is not None and resumptions:
            pairs.append((running, resumptions.pop(0)))
            running = None
    if running is not None:
        pairs.append((running, None))
    return pairs


def _dated_days(milestones: List[Milestone], role: str) -> int:
    return sum(m.number_of_days or 0 for m in milestones if m.role == role and m.actual_date is not None)
