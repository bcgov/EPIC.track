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
"""A work's plan as plain data: its phases, milestones and calendar entries, with dates to the day."""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Union

from . import template as tpl

# A milestone's id, or a temporary key for one being added.
Key = Union[int, str]


@dataclass
class PlanMilestone:  # pylint: disable=too-many-instance-attributes
    """A milestone of the work."""

    id: Key
    phase_id: int
    position: str
    anticipated: date
    name: str = ""
    actual: Optional[date] = None
    number_of_days: int = 0
    role: Optional[str] = None
    # The milestone a child is dated from, and how.
    anchor_id: Optional[Key] = None
    anchor_point: str = tpl.START
    offset_days: int = 0
    # Only primary-category milestones push others or are pushed.
    in_cascade: bool = True
    configuration_id: Optional[int] = None

    @property
    def date(self) -> date:
        """The actual date once there is one, otherwise the planned one."""
        return self.actual or self.anticipated


@dataclass
class PlanCalendarEntry:
    """A calendar entry dated from a milestone."""

    id: Key
    anchor_id: Key
    anchor_point: str
    offset_days: int
    anticipated: date
    configuration_id: Optional[int] = None


@dataclass
class PlanPhase:  # pylint: disable=too-many-instance-attributes
    """A phase in the work's sequence."""

    id: int
    time_limit: int
    day_basis: str
    legislated: bool
    completed: bool
    start: date
    end: date
    milestone_ids: List[Key] = field(default_factory=list)
    # The basis days are counted on, when it isn't the one the phase's END was planned on.
    count_basis: Optional[str] = None
    suspended_since: Optional[date] = None
    # Shares the nearest earlier legislated phase's time limit; the last phase sharing one closes it.
    shares_previous_time_limit: bool = False
    # The time limits of skipped phases that shared this one's, which still count.
    skipped_time_limit: int = 0
    # Its Day Zero is the last day of the phase before it, so its START is already day 1.
    starts_after_day_zero: bool = False


@dataclass
class WorkPlan:
    """A work's phases in order, with their milestones and calendar entries."""

    work_id: int
    current_phase_id: Optional[int]
    phases: List[PlanPhase]
    milestones: Dict[Key, PlanMilestone]
    calendar: List[PlanCalendarEntry] = field(default_factory=list)
    work_start: Optional[date] = None
    # A milestone's outcome set the work's start, so the first phase's START no longer moves it.
    work_start_locked: bool = False

    def phase(self, phase_id: int) -> PlanPhase:
        """Return the phase with this id."""
        return next(phase for phase in self.phases if phase.id == phase_id)

    def boundary(self, phase: PlanPhase, position: str) -> Optional[PlanMilestone]:
        """Return the phase's START or END milestone."""
        return next((
            self.milestones[i] for i in phase.milestone_ids
            if self.milestones[i].position == position and self.milestones[i].in_cascade
        ), None)


class ChangeRefusedError(Exception):
    """A change the rules don't allow."""

    def __init__(self, message: str):
        """Keep the message the user sees."""
        super().__init__(message)
        self.message = message


@dataclass
class Addition:
    """A milestone being added, with the children dated from it, all on temporary keys."""

    milestone: PlanMilestone
    children: List[PlanMilestone] = field(default_factory=list)
    calendar: List[PlanCalendarEntry] = field(default_factory=list)


_POSITION_ORDER = {tpl.START: 0, tpl.INTERMEDIATE: 1, tpl.END: 2}


def order_key(milestone: PlanMilestone) -> tuple:
    """Milestones by date; on the same day START first, END last, and one being added after the others."""
    added = isinstance(milestone.id, str)
    return milestone.date, _POSITION_ORDER[milestone.position], added, str(milestone.id) if added else milestone.id
