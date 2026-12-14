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
"""Re-plans a running work's planned dates to v2's rules, when its environment switches to v2.

v1 planned every END the Day Zero way and let phases drift apart, so a Day One END planned on its Day Zero deadline
moves a day earlier, each planned START follows the previous END, and planned milestones come inside their phase.
No actual date moves, completed phases aren't touched, and a gap is left if closing it would move planned dates
into the past.
"""
import copy
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from . import template as tpl
from .change import ChangeRequest, Changeset, _Planner
from .days import deadline
from .work_plan import ChangeRefusedError, Key, PlanMilestone, PlanPhase, WorkPlan

FOLLOWS_PREVIOUS_PHASE = "starts the day after the previous phase"
DAY_ONE_END = "Day One end"
PULLED_INSIDE = "pulled inside its phase"
FOLLOWS_ANCHOR = "follows the milestone it's dated from"


@dataclass
class Replan:
    """What re-planning a work changes and why, or why it's left for the Lead."""

    changes: Optional[Changeset] = None
    # {milestone id: the rules that moved it}
    reasons: Dict[Key, List[str]] = field(default_factory=dict)
    refused: Optional[str] = None
    # What's still out of the rules, which only a Lead can fix.
    notes: List[str] = field(default_factory=list)


def replan(plan: WorkPlan, today: date) -> Replan:
    """Re-plan a copy of the work's plan, all or nothing."""
    planner = _Replanner(copy.deepcopy(plan), today)
    try:
        planner.run()
    except ChangeRefusedError as error:
        return Replan(refused=error.message)
    return Replan(planner.changes(plan), planner.reasons, notes=planner.notes())


class _Replanner(_Planner):
    def __init__(self, plan: WorkPlan, today: date):
        super().__init__(plan, ChangeRequest(milestone_id=None, anticipated=today, actual=None, number_of_days=0,
                                             push=False), today)
        self.reasons: Dict[Key, List[str]] = {}
        self.gaps_left: Set[Key] = set()

    def run(self):
        """Sequence and re-plan the open phases in order, then bring their planned milestones inside them."""
        open_phases = [phase for phase in self.plan.phases if not self._done(phase)]
        for phase in open_phases:
            self._follow_previous(phase)
            self._day_one_end(phase)
        for phase in open_phases:
            self._pull_inside(phase, children=False)
        moved = set(self.moved)
        self._date_children()
        for key in self.moved - moved:
            self._because(key, FOLLOWS_ANCHOR)
        for phase in open_phases:
            self._pull_inside(phase, children=True)
        self._settle()

    def _done(self, phase: PlanPhase) -> bool:
        end = self.plan.boundary(phase, tpl.END)
        return phase.completed or bool(end and end.actual)

    def _follow_previous(self, phase: PlanPhase):
        """A planned START is the day after the previous END, and the phase's planned milestones keep their places."""
        index = self.plan.phases.index(phase)
        start = self.plan.boundary(phase, tpl.START)
        previous_end = self.plan.boundary(self.plan.phases[index - 1], tpl.END) if index else None
        if start is None or start.actual or previous_end is None:
            return
        shift = (previous_end.date - start.date).days + 1
        if not shift:
            return
        moving = [milestone for milestone in (self.plan.milestones[i] for i in phase.milestone_ids)
                  if milestone.anchor_id is None and milestone.in_cascade and milestone.actual is None]
        if self._crosses_today(index, moving, shift):
            # Only closing a gap moves dates earlier. Usually the work paused, and the Lead knows when it resumes.
            self.gaps_left.add(phase.id)
            return
        self.reshaped.add(phase.id)
        for milestone in moving:
            self._move(milestone, shift)
            self._because(milestone.id, FOLLOWS_PREVIOUS_PHASE)

    def _crosses_today(self, index: int, moving: List[PlanMilestone], shift: int) -> bool:
        """Whether the move takes a planned date from today or later into the past, counting what's dated from it."""
        # Compared with the gap left as it is: a stale date whose anchor moves anyway is re-dated either way.
        keys = [milestone.id for milestone in moving]
        left = copy.deepcopy(self).finish_phase(index, keys, 0)
        closed = copy.deepcopy(self).finish_phase(index, keys, shift)
        return any(day >= self.today > closed[key] for key, day in left.items())

    def finish_phase(self, index: int, keys: List[Key], shift: int) -> Dict[Tuple[str, Key], date]:
        """Finish the phase as run() would; the planned dates of these milestones and what's dated from them."""
        phase = self.plan.phases[index]
        for key in keys:
            self._move(self.plan.milestones[key], shift)
        self._day_one_end(phase)
        self._pull_inside(phase, children=False)
        self._date_children()
        self._pull_inside(phase, children=True)
        dated = set(keys)
        grown = True
        while grown:
            grown = False
            for child in self.plan.milestones.values():
                if child.anchor_id in dated and child.id not in dated and child.actual is None:
                    dated.add(child.id)
                    grown = True
        dates = {("milestone", key): self.plan.milestones[key].anticipated for key in dated}
        dates.update({("calendar", entry.id): entry.anticipated for entry in self.plan.calendar if entry.anchor_id in dated})
        return dates

    def _day_one_end(self, phase: PlanPhase):
        """A Day One END that v1 planned on the Day Zero deadline moves to the Day One one."""
        start, end = self.plan.boundary(phase, tpl.START), self.plan.boundary(phase, tpl.END)
        if phase.day_basis != tpl.DAY_ONE or not phase.time_limit or start is None or end is None or end.actual:
            return
        facts = self._facts(phase)
        if end.anticipated != deadline(start.date, phase.time_limit, tpl.DAY_ZERO, facts):
            return
        self.reshaped.add(phase.id)
        self._move(end, (deadline(start.date, phase.time_limit, tpl.DAY_ONE, facts) - end.anticipated).days)
        self._because(end.id, DAY_ONE_END)

    def _pull_inside(self, phase: PlanPhase, children: bool):
        """Planned milestones outside the phase move to its nearer end; children once they've followed their anchor."""
        start, end = self._bounds(phase)
        if end < start:
            return
        for milestone in (self.plan.milestones[i] for i in phase.milestone_ids):
            if milestone.position != tpl.INTERMEDIATE or milestone.actual or (milestone.anchor_id is not None) != children:
                continue
            inside = min(max(milestone.anticipated, start), end)
            if inside != milestone.anticipated:
                milestone.anticipated = inside
                self.moved.add(milestone.id)
                self.reshaped.add(phase.id)
                self._because(milestone.id, PULLED_INSIDE)

    def notes(self) -> List[str]:
        """The boundaries still out of step, and open phases that end before they start."""
        notes = []
        for previous, phase in zip(self.plan.phases, self.plan.phases[1:]):
            end, start = self.plan.boundary(previous, tpl.END), self.plan.boundary(phase, tpl.START)
            if end and start and (start.date - end.date).days != 1:
                note = f"'{start.name}' ({start.date}) isn't the day after '{end.name}' ({end.date})."
                if phase.id in self.gaps_left:
                    note += " Closing the gap would move planned dates into the past."
                notes.append(note)
        for phase in self.plan.phases:
            start, end = self._bounds(phase)
            end_milestone = self.plan.boundary(phase, tpl.END)
            if end_milestone and end < start and not self._done(phase):
                notes.append(f"'{end_milestone.name}' ({end}) is before its phase starts ({start}).")
        return notes

    def _because(self, key: Key, reason: str):
        reasons = self.reasons.setdefault(key, [])
        if reason not in reasons:
            reasons.append(reason)
