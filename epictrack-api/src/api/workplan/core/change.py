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
"""Plans what a change to a milestone's dates does to the work. The save and the dry run share it, so they agree."""
import copy
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Set, Tuple

from . import template as tpl
from .days import (
    TIME_LIMIT_EXTENSION, TIME_LIMIT_RESUMPTION, TIME_LIMIT_SUSPENSION, Milestone, PhaseDays, PhaseFacts, limit_end,
    phase_days, running_suspension, shared_days, shared_limit, suspension_pairs)
from .effects import OutcomeEffects, PlanEffect
from .work_plan import (  # noqa: F401 (ChangeRefusedError and Addition are imported from here)
    Addition, ChangeRefusedError, Key, PlanCalendarEntry, PlanMilestone, PlanPhase, WorkPlan, order_key)


@dataclass
class ChangeRequest:  # pylint: disable=too-many-instance-attributes
    """A milestone's new dates, and whether later planned milestones in its phase move with it."""

    # None for a pass that changes no milestone of its own, such as a re-plan.
    milestone_id: Optional[Key]
    anticipated: date
    actual: Optional[date]
    number_of_days: int
    push: bool
    adding: Optional[Addition] = None
    # A correction may change a dated milestone's actual date or dated days.
    correcting: bool = False
    deleting: bool = False
    # What the outcome does when this change first dates the milestone, and the rule set's day basis for new phases.
    effects: List[PlanEffect] = field(default_factory=list)
    day_basis: Optional[Callable] = None


@dataclass
class Changeset:  # pylint: disable=too-many-instance-attributes
    """What a change sets or moves, and what the dry run tells the user."""

    # {milestone id: {"anticipated": date, "actual": date, "number_of_days": int}}, only what changed
    milestones: Dict[Key, dict] = field(default_factory=dict)
    # {phase id: {"start": date, "end": date, "completed": bool, "suspended_since": date}}, only what changed
    phases: Dict[int, dict] = field(default_factory=dict)
    # {phase id: {"start" or "end": (old date, new date)}} for the START and END milestones it moves, besides its own
    boundaries_moved: Dict[int, dict] = field(default_factory=dict)
    calendar: Dict[Key, date] = field(default_factory=dict)
    # What the change adds, by temporary key.
    added: Dict[Key, PlanMilestone] = field(default_factory=dict)
    added_calendar: Dict[Key, PlanCalendarEntry] = field(default_factory=dict)
    deleted: Set[Key] = field(default_factory=set)
    deleted_calendar: Set[Key] = field(default_factory=set)
    # What an outcome's effects change in the plan's shape.
    skipped: Set[Key] = field(default_factory=set)
    skipped_calendar: Set[Key] = field(default_factory=set)
    skipped_phases: Set[int] = field(default_factory=set)
    # {configuration id, or an occurrence's key: position}
    positions: Dict[Key, str] = field(default_factory=dict)
    # {configuration id, or an occurrence's key: (the configuration it's dated from, offset days)}
    anchors: Dict[Key, tuple] = field(default_factory=dict)
    # The phases an outcome adds, in order: {key, template_phase_id, name, time_limit_kind, day_basis, after, start, end}
    added_phases: List[dict] = field(default_factory=list)
    # {temporary key: {"configuration_id": the occurrence copied, "visibility": str, "name": str}}
    occurrences: Dict[Key, dict] = field(default_factory=dict)
    # A completed work has a phase to do again.
    work_reopened: bool = False
    # Completed phases whose days a correction or deletion changes, for the overage gate.
    recounted: Set[int] = field(default_factory=set)
    current_phase_id: Optional[int] = None
    work_completed: bool = False
    # Withdrawn or terminated, which isn't completing it.
    ends_work_early: bool = False
    work_start: Optional[date] = None
    work_start_locked: bool = False
    # {phase id: its END's actual date} for the phases this change completes, for the overage gate
    closed_phases: Dict[int, date] = field(default_factory=dict)
    # The STARTs recorded with the END before them, whose own outcomes are still to run.
    recorded_starts: Set[Key] = field(default_factory=set)
    days_moved: int = 0
    # Later planned milestones in the phase would move with a push.
    asks_to_push: bool = False
    # A legislated phase's END would be planned past its deadline.
    past_deadline: bool = False

    @property
    def completes_work(self) -> bool:
        """The change finishes the work, rather than withdrawing or terminating it."""
        return self.work_completed and not self.ends_work_early


def plan_change(plan: WorkPlan, request: ChangeRequest, today: date) -> Changeset:
    """Apply the date rules to a copy of the plan, and return what changed."""
    planner = _Planner(copy.deepcopy(plan), request, today)
    planner.run()
    return planner.changes(plan)


def _days(number: int) -> timedelta:
    return timedelta(days=number)


_INTERRUPTIONS = (TIME_LIMIT_SUSPENSION, TIME_LIMIT_RESUMPTION)
_order = order_key


class _Planner(OutcomeEffects):  # pylint: disable=too-many-instance-attributes
    def __init__(self, plan: WorkPlan, request: ChangeRequest, today: date):
        self.plan = plan
        self.request = request
        self.today = today
        # Milestones whose dates this change sets or moves, and phases whose bounds move: only these are checked,
        # so a work with dates outside the rules can still be edited.
        self.moved: Set[Key] = set()
        self.reshaped: Set[int] = set()
        self.closing: Set[int] = set()
        self.outside_before = {m.id for m in plan.milestones.values() if self._outside(m)}
        self.inverted_before = {phase.id for phase in plan.phases if self._bounds(phase)[1] < self._bounds(phase)[0]}
        self.added: Set[Key] = set()
        self.deleted: Set[Key] = set()
        self.deleted_calendar: Set[Key] = set()
        self.days_moved = 0
        self.asks_to_push = False
        self.past_deadline = False
        self._init_effects()
        self.milestone: Optional[PlanMilestone] = None
        self.phase: Optional[PlanPhase] = None
        self.old_deadline: Optional[date] = None
        self.old_deadlines: Set[Optional[date]] = set()
        self.held: Dict[int, Tuple[Key, bool]] = {}
        self.recording = self.aligning = False
        if request.milestone_id is None:
            return
        phase = plan.phase(request.adding.milestone.phase_id if request.adding else
                           plan.milestones[request.milestone_id].phase_id)
        # Taken before an addition goes in, so a new extension moves the deadline.
        self.old_deadline = self._deadline(phase)
        self.old_deadlines = {self.old_deadline, self._deadline(phase, planned=True)}
        self.held = self._on_shared_deadlines()
        if request.adding:
            self._insert(copy.deepcopy(request.adding))
        self.milestone = plan.milestones[request.milestone_id]
        self.phase = plan.phase(self.milestone.phase_id)
        # Only recording a new actual date, or correcting one, aligns a boundary exactly.
        self.recording = request.actual is not None and (request.adding is not None or self.milestone.actual is None)
        self.aligning = self.recording or request.correcting

    def _insert(self, addition: Addition):
        for milestone in [addition.milestone, *addition.children]:
            self.plan.milestones[milestone.id] = milestone
            self.plan.phase(milestone.phase_id).milestone_ids.append(milestone.id)
            self.added.add(milestone.id)
        self.plan.calendar.extend(addition.calendar)

    def run(self):
        """Set the milestone's dates and carry the change through the work."""
        milestone, request = self.milestone, self.request
        if request.deleting:
            self._delete(self.plan.phases.index(self.phase))
            self._hold_shared_deadlines()
            self._settle()
            return
        self._check_request()
        index = self.plan.phases.index(self.phase)
        old_date = milestone.date
        old_end = milestone.date + _days(milestone.number_of_days)
        later = self._later_in_phase(milestone) if milestone.in_cascade else []
        paired = self._pair_ids()
        clock = self._clock_change()
        milestone.anticipated, milestone.actual = request.anticipated, request.actual
        if request.correcting and milestone.role in _INTERRUPTIONS and self._pair_ids() != paired:
            raise ChangeRefusedError("A correction can't reorder the phase's suspensions and resumptions.")
        if milestone.role != TIME_LIMIT_RESUMPTION:
            milestone.number_of_days = request.number_of_days
        self.moved.add(milestone.id)
        # A milestone pushes by how far its end moves; a clock milestone, by the days it adds to the clock.
        self.days_moved = clock if clock is not None else (
            milestone.date + _days(milestone.number_of_days) - old_end).days
        self.asks_to_push = bool(self.days_moved and later)
        position = milestone.position if milestone.in_cascade else None
        if position == tpl.END:
            self._end_set(index, (milestone.date - old_date).days)
        elif position == tpl.START:
            self._start_set(index, (milestone.date - old_date).days, later)
        else:
            if clock is not None:
                self._clock_moved(index)
            if request.push:
                self._push(later, self.days_moved)
        if request.effects:
            self._apply_effects()
        self._hold_shared_deadlines()
        self._date_children()
        self._settle()

    def _check_request(self):
        milestone, request = self.milestone, self.request
        changed = request.adding is not None or request.actual != milestone.actual
        if request.actual and changed and request.actual > self.today:
            raise ChangeRefusedError("An actual date can't be in the future.")
        if milestone.actual and request.actual != milestone.actual:
            if not request.correcting:
                raise ChangeRefusedError("An actual date that's already entered can't be changed yet.")
            if request.actual is None:
                raise ChangeRefusedError("A correction can't remove an actual date.")

    def _clock_change(self) -> Optional[int]:
        """Days the change adds to the phase's clock, or None for a milestone that isn't on it."""
        milestone, request = self.milestone, self.request
        if milestone.role == TIME_LIMIT_EXTENSION:
            if milestone.actual and request.number_of_days != milestone.number_of_days:
                if not request.correcting:
                    raise ChangeRefusedError("An extension's days can't be changed once it's dated.")
                change = request.number_of_days - milestone.number_of_days
            else:
                change = request.number_of_days if self.recording else 0
            # Approved after its phase ended, it only adds to the phase's time allowed.
            return 0 if self._ended(self.phase) else change
        if milestone.role == TIME_LIMIT_SUSPENSION:
            return self._suspension_change()
        if milestone.role == TIME_LIMIT_RESUMPTION:
            return self._resumption_change()
        return None

    def _suspension_change(self) -> int:
        """A suspension adds its estimate, and a revised estimate the difference, until it's resumed."""
        milestone, request = self.milestone, self.request
        if self.recording:
            if running_suspension(self._facts(self.phase, excluding=milestone.id)):
                raise ChangeRefusedError("The phase is already suspended: date its resumption first.")
            return request.number_of_days
        if milestone.actual is None:
            return 0
        change = 0
        if request.number_of_days != milestone.number_of_days:
            running = running_suspension(self._facts(self.phase))
            if running is None or running.actual_date != milestone.actual:
                raise ChangeRefusedError("The suspension has ended, so its days are on the resumption.")
            change = request.number_of_days - milestone.number_of_days
        resumption = self._pairs().get(milestone.id)
        if resumption is not None and request.actual != milestone.actual:
            if resumption.actual < request.actual:
                raise ChangeRefusedError("A suspension can't come after its resumption.")
            change += self._resume(resumption, request.actual, resumption.actual)
        return change

    def _resumption_change(self) -> int:
        """A resumption records the days suspended, which replace the suspension's estimate."""
        milestone, request = self.milestone, self.request
        if not self.recording:
            if milestone.actual and request.number_of_days != milestone.number_of_days:
                raise ChangeRefusedError("A resumption's days are the days suspended, so they can't be changed.")
            if milestone.actual is None or request.actual == milestone.actual:
                return 0
            suspension = next((self.plan.milestones[s] for s, r in self._pairs().items() if r is milestone), None)
            if suspension is None:
                raise ChangeRefusedError("There's no suspension in the phase to resume.")
            if request.actual < suspension.actual:
                raise ChangeRefusedError("A resumption can't come before its suspension.")
            return self._resume(milestone, suspension.actual, request.actual)
        running = running_suspension(self._facts(self.phase, excluding=milestone.id))
        if running is None:
            raise ChangeRefusedError("There's no suspension in the phase to resume.")
        if request.actual < running.actual_date:
            raise ChangeRefusedError("A resumption can't come before its suspension.")
        milestone.number_of_days = (request.actual - running.actual_date).days
        return milestone.number_of_days - (running.number_of_days or 0)

    @staticmethod
    def _resume(resumption: PlanMilestone, suspended: date, resumed: date) -> int:
        """Re-derive the days a resumption recorded, and return how far that moves the clock."""
        old = resumption.number_of_days
        resumption.number_of_days = (resumed - suspended).days
        return resumption.number_of_days - old

    def _pair_ids(self) -> Dict[Key, Optional[Key]]:
        return {suspension: resumption.id if resumption else None for suspension, resumption in self._pairs().items()}

    def _pairs(self) -> Dict[Key, Optional[PlanMilestone]]:
        """The phase's dated suspensions, by id, each with the resumption that ended it."""
        facts: List[Milestone] = []
        milestones: Dict[int, PlanMilestone] = {}
        for milestone in (self.plan.milestones[i] for i in self.phase.milestone_ids):
            fact = Milestone(milestone.role, milestone.actual, milestone.number_of_days)
            facts.append(fact)
            milestones[id(fact)] = milestone
        return {
            milestones[id(suspension)].id: milestones[id(resumption)] if resumption else None
            for suspension, resumption in suspension_pairs(facts)
        }

    def _clock_moved(self, index: int):
        if self.milestone.role != TIME_LIMIT_EXTENSION:
            running = running_suspension(self._facts(self.phase))
            self.phase.suspended_since = running.actual_date if running else None
        self._follow_deadline(index)

    def _facts(self, phase: PlanPhase, excluding: Optional[Key] = None) -> List[Milestone]:
        return [
            Milestone(m.role, m.actual, m.number_of_days)
            for m in (self.plan.milestones[i] for i in phase.milestone_ids) if m.id != excluding
        ]

    def _later_in_phase(self, milestone: PlanMilestone) -> List[PlanMilestone]:
        """The planned top-level milestones after this one in its phase, which a push moves."""
        return [
            m for m in (self.plan.milestones[i] for i in self.phase.milestone_ids)
            if m.id != milestone.id and m.in_cascade and m.actual is None and m.anchor_id is None
            and m.position != tpl.START
            and _order(m) > _order(milestone) and not (m.position == tpl.END and self.phase.legislated)
        ]

    def _deadline(self, phase: PlanPhase, planned: bool = False) -> Optional[date]:
        """The shared limit's end for the phase closing it, else the phase's own; `planned` counts by its END's basis."""
        if not phase.legislated or self.plan.boundary(phase, tpl.START) is None:
            return None
        sharing = self._sharing(phase)
        return self._limit_end(sharing if phase is sharing[-1] else [phase], planned)

    def _sharing(self, phase: PlanPhase) -> List[PlanPhase]:
        """The phases sharing this phase's time limit, in order, or just the phase."""
        phases = self.plan.phases
        flags = [(p.legislated, p.shares_previous_time_limit) for p in phases]
        return [phases[i] for i in shared_limit(flags, phases.index(phase))]

    def _limit_end(self, sharing: List[PlanPhase], planned: bool) -> Optional[date]:
        """The last day the time limit allows, counted as the extension form counts it (`time_limit_end`)."""
        def basis(phase: PlanPhase) -> str:
            return phase.day_basis if planned else phase.count_basis or phase.day_basis
        counting = next((phase for phase in sharing if not self._ended(phase)), sharing[-1])
        start = self.plan.boundary(counting, tpl.START)
        if start is None:
            return None
        index = sharing.index(counting)
        members = [(self._counted(phase, basis(phase)), phase.time_limit + phase.skipped_time_limit)
                   for phase in sharing]
        return limit_end(start.date, shared_days(members, index).time_allowed, basis(counting),
                         self._facts(counting), [basis(phase) for phase in sharing[index + 1:]])

    def _counted(self, phase: PlanPhase, basis: str) -> PhaseDays:
        """The phase's days: what an ended phase took, and the extensions dated in it."""
        start, end = self.plan.boundary(phase, tpl.START), self.plan.boundary(phase, tpl.END)
        done = self._ended(phase) and start is not None and end is not None
        facts = PhaseFacts(start=start.date if done else None, end=end.date if done else None,
                           time_limit=phase.time_limit, day_basis=basis, milestones=self._facts(phase))
        return phase_days(facts, self.today)

    def _on_shared_deadlines(self) -> Dict[int, Tuple[Key, bool]]:
        """For each phase closing a shared time limit with its END planned on the deadline: the END, and which count."""
        held = {}
        for phase in self.plan.phases:
            sharing, end = self._sharing(phase), self.plan.boundary(phase, tpl.END)
            if len(sharing) < 2 or phase is not sharing[-1] or end is None or end.actual:
                continue
            planned = next((p for p in (False, True) if self._deadline(phase, p) == end.anticipated), None)
            if planned is not None:
                held[phase.id] = (end.id, planned)
        return held

    def _hold_shared_deadlines(self):
        """A shared limit's closing END that was on its deadline stays on it, and planned milestones after it come to it.

        Not when the deadline falls before the phase starts, or the Lead moved the END.
        """
        for index, phase in enumerate(self.plan.phases):
            held, end = self.held.get(phase.id), self.plan.boundary(phase, tpl.END)
            if held is None or end is None or end.id != held[0] or end.actual or end is self.milestone:
                continue
            target, start = self._deadline(phase, held[1]), self.plan.boundary(phase, tpl.START)
            if target is None or target == end.anticipated or (start is not None and target < start.date):
                continue
            days = (target - end.anticipated).days
            self._move(end, days)
            self._end_set(index, days)
            for milestone in (self.plan.milestones[i] for i in phase.milestone_ids):
                if (milestone.position == tpl.INTERMEDIATE and milestone.in_cascade and milestone.anchor_id is None
                        and milestone.actual is None and milestone.anticipated > target):
                    milestone.anticipated = target
                    self.moved.add(milestone.id)

    def _move(self, milestone: PlanMilestone, days: int):
        if days and milestone.actual is None:
            milestone.anticipated += _days(days)
            self.moved.add(milestone.id)

    def _push(self, milestones: List[PlanMilestone], days: int):
        if not days:
            return
        for milestone in milestones:
            self._move(milestone, days)
            if milestone.position == tpl.END:
                self._end_set(self.plan.phases.index(self.phase), days)

    def _end_set(self, index: int, days: int):
        """The next phase follows this one's end, and the phases after it keep their places."""
        phase = self.plan.phases[index]
        end = self.plan.boundary(phase, tpl.END)
        self.reshaped.add(phase.id)
        if end.actual and not phase.completed:
            phase.completed = True
            self.closing.add(phase.id)
        if index + 1 < len(self.plan.phases):
            self._set_next_start(index + 1, end, days)

    def _set_next_start(self, index: int, end: PlanMilestone, days: int, align: bool = False):
        phase = self.plan.phases[index]
        start = self.plan.boundary(phase, tpl.START)
        if start is None:
            return
        recorded = align or (self.aligning and end.id == self.milestone.id)
        if start.actual and start.id in self.recorded_starts:
            # This change recorded it from an end that's moved since, so it's planned again from where it was put.
            start.anticipated, start.actual = start.actual, None
            self.recorded_starts.discard(start.id)
        # Recording the end aligns the next start with it; a planned move keeps any gap the work already has.
        target = end.date + _days(1) if recorded else start.date + _days(days)
        if start.actual:
            if start.actual == target:
                return
            if not (recorded and self.request.correcting):
                raise ChangeRefusedError(
                    f"'{start.name}' already has an actual date, so the phase before it can't end on "
                    f"{end.date.isoformat()}.")
            if target > self.today:
                raise ChangeRefusedError(f"'{start.name}' would move to {target.isoformat()}, which hasn't come yet.")
            # The pair was dated together, so the start moves with the corrected end.
            shift = (target - start.actual).days
            start.actual = target
            self.moved.add(start.id)
            self._shift_from(index, shift)
            return
        shift = (target - start.date).days
        if recorded and end.actual and target <= self.today:
            # Recording the end opens the next phase, once that day has come.
            start.actual = target
            self.moved.add(start.id)
            self.recorded_starts.add(start.id)
        self._shift_from(index, shift)

    def _shift_from(self, index: int, shift: int):
        """The later phases keep their places, up to a completed one, whose end holds the phases after it."""
        for later in self.plan.phases[index:]:
            self.reshaped.add(later.id)
            end = self.plan.boundary(later, tpl.END)
            if end is not None and end.actual:
                break
            for milestone in (self.plan.milestones[i] for i in later.milestone_ids):
                if milestone.anchor_id is None and milestone.in_cascade:
                    self._move(milestone, shift)

    def _start_set(self, index: int, days: int, later: List[PlanMilestone]):
        """The previous phase's end follows this start; a legislated END follows its deadline."""
        phase, start = self.phase, self.milestone
        self.reshaped.add(phase.id)
        if index == 0:
            if not self.plan.work_start_locked:
                self.plan.work_start = start.date
        else:
            self._set_previous_end(index - 1, start, days)
        self._follow_deadline(index)
        if self.request.push:
            self._push(later, self.days_moved)

    def _follow_deadline(self, index: int):
        """A legislated END on the deadline it had, counted either way, moves with it, and the later phases follow."""
        new = self._deadline(self.phase)
        if new is None or self.old_deadline is None or new == self.old_deadline:
            return
        self.reshaped.add(self.phase.id)
        end = self.plan.boundary(self.phase, tpl.END)
        if end is not None and end.actual is None and end.anticipated in self.old_deadlines:
            days = (new - self.old_deadline).days
            self._move(end, days)
            self._end_set(index, days)

    def _set_previous_end(self, index: int, start: PlanMilestone, days: int):
        phase = self.plan.phases[index]
        end = self.plan.boundary(phase, tpl.END)
        if end is None:
            return
        recorded = self.aligning and start.id == self.milestone.id
        # Recording the start aligns the previous end with it; a planned move keeps any gap the work already has.
        target = start.date - _days(1) if recorded else end.date + _days(days)
        self.reshaped.add(phase.id)
        if end.actual:
            if end.actual != target:
                if not (recorded and self.request.correcting):
                    raise ChangeRefusedError(
                        f"'{end.name}' already has an actual date, so the next phase can't start on "
                        f"{start.date.isoformat()}.")
                # The pair was dated together, so the end moves with the corrected start.
                end.actual = target
                self.moved.add(end.id)
            return
        if recorded:
            end.actual = target
            phase.completed = True
            self.closing.add(phase.id)
        else:
            end.anticipated = target
        self.moved.add(end.id)

    def _delete(self, index: int):
        """Take the milestone, and everything dated from it, out of the plan; the clock follows."""
        milestone = self.milestone
        if milestone.position != tpl.INTERMEDIATE:
            raise ChangeRefusedError("A phase's start and end can't be deleted.")
        if milestone.role == TIME_LIMIT_SUSPENSION and self._pairs().get(milestone.id) is not None:
            raise ChangeRefusedError("The suspension has been resumed: delete its resumption first.")
        self.deleted, self.deleted_calendar = self._take_out({milestone.id}, skip=False)
        if self.phase.completed and running_suspension(self._facts(self.phase)):
            raise ChangeRefusedError("The phase is complete, so it can't be left suspended: keep the resumption.")
        if milestone.actual and milestone.role in (TIME_LIMIT_EXTENSION, TIME_LIMIT_SUSPENSION, TIME_LIMIT_RESUMPTION):
            self._clock_moved(index)

    def _date_children(self):
        """Children follow the milestone they're dated from, whether or not the change pushes."""
        changed = True
        while changed:
            changed = False
            for child in self.plan.milestones.values():
                if child.anchor_id in self.moved and child.actual is None and child.id not in self.moved:
                    anchor = self.plan.milestones[child.anchor_id]
                    child.anticipated = self._anchored(anchor, child.anchor_point, child.offset_days)
                    self.moved.add(child.id)
                    changed = True
        for entry in self.plan.calendar:
            if entry.anchor_id in self.moved and entry.anchor_id in self.plan.milestones:
                entry.anticipated = self._anchored(self.plan.milestones[entry.anchor_id], entry.anchor_point,
                                                   entry.offset_days)

    @staticmethod
    def _anchored(anchor: PlanMilestone, anchor_point: str, offset_days: int, on: Optional[date] = None) -> date:
        """The date offset_days from the anchor's start or end, with the anchor on its own date or on `on`."""
        return (on or anchor.date) + _days((anchor.number_of_days if anchor_point == tpl.END else 0) + offset_days)

    def _settle(self):
        """Phases take their dates from their START and END, and every moved date has to fit the rules."""
        for phase in self.plan.phases:
            start, end = self.plan.boundary(phase, tpl.START), self.plan.boundary(phase, tpl.END)
            phase.start = start.date if start else phase.start
            phase.end = end.date if end else phase.end
            phase.completed = bool(end and end.actual) or phase.completed
        for phase in self.plan.phases:
            if phase.id not in self.reshaped:
                continue
            if phase.end < phase.start and phase.id not in self.inverted_before:
                raise ChangeRefusedError("A phase's end can't come before its start.")
            end = self.plan.boundary(phase, tpl.END)
            # Only the phase closing a time limit is held to it; an earlier phase sharing it can use more than its share.
            phase_deadline = self._deadline(phase) if phase is self._sharing(phase)[-1] else None
            if phase_deadline and end and end.actual is None and end.anticipated > phase_deadline:
                self.past_deadline = True
        for index, phase in enumerate(self.plan.phases):
            if phase.id not in self.closing:
                continue
            if not all(earlier.completed for earlier in self.plan.phases[:index]):
                raise ChangeRefusedError("Phases are completed in order: complete the earlier phases first.")
            if running_suspension(self._facts(phase)):
                raise ChangeRefusedError("A suspended phase can't be completed: date its resumption first.")
        for milestone in self.plan.milestones.values():
            touched = milestone.id in self.moved or (milestone.actual and milestone.phase_id in self.reshaped)
            # A date that was already outside its phase doesn't block the change, unless it's the one being set.
            new_problem = milestone is self.milestone or milestone.id not in self.outside_before
            if touched and new_problem and self._outside(milestone):
                raise ChangeRefusedError(
                    f"'{milestone.name}' can't be dated outside its phase. Move the phase's end first.")

    def _outside(self, milestone: PlanMilestone) -> bool:
        if milestone.position != tpl.INTERMEDIATE:
            return False
        phase = self.plan.phase(milestone.phase_id)
        start, end = self._bounds(phase)
        if milestone.role == TIME_LIMIT_EXTENSION and milestone.actual and self._ended(phase):
            # The Minister can approve it after the phase ended.
            return milestone.date < start
        return not start <= milestone.date <= end

    def _ended(self, phase: PlanPhase) -> bool:
        end = self.plan.boundary(phase, tpl.END)
        return phase.completed or bool(end and end.actual)

    def _bounds(self, phase: PlanPhase):
        """The phase's start and end, as its START and END milestones have them."""
        start, end = self.plan.boundary(phase, tpl.START), self.plan.boundary(phase, tpl.END)
        return start.date if start else phase.start, end.date if end else phase.end

    def changes(self, before: WorkPlan) -> Changeset:
        """What differs from the plan before the change."""
        result = Changeset(days_moved=self.days_moved, asks_to_push=self.asks_to_push, past_deadline=self.past_deadline)
        for milestone_id, milestone in self.plan.milestones.items():
            if milestone_id in self.added:
                result.added[milestone_id] = milestone
                continue
            old = before.milestones[milestone_id]
            for name in ("anticipated", "actual", "number_of_days"):
                if getattr(milestone, name) != getattr(old, name):
                    result.milestones.setdefault(milestone_id, {})[name] = getattr(milestone, name)
        old_phases = {phase.id: phase for phase in before.phases}
        kept = [(phase, old_phases[phase.id]) for phase in self.plan.phases if phase.id in old_phases]
        for phase, old in kept:
            for name in ("start", "end", "completed", "suspended_since", "day_basis"):
                if getattr(phase, name) != getattr(old, name):
                    result.phases.setdefault(phase.id, {})[name] = getattr(phase, name)
            if phase.completed and not old.completed:
                result.closed_phases[phase.id] = self.plan.boundary(phase, tpl.END).actual
            for position, name in ((tpl.START, "start"), (tpl.END, "end")):
                now, was = self.plan.boundary(phase, position), before.boundary(old, position)
                if now is not None and was is not None and now is not self.milestone and now.date != was.date:
                    result.boundaries_moved.setdefault(phase.id, {})[name] = (was.date, now.date)
        result.deleted, result.deleted_calendar = self.deleted, self.deleted_calendar
        if self.request.correcting or self.request.deleting:
            result.recounted = {
                phase.id for phase, old in kept if phase.id in self.reshaped and phase.completed and old.completed
            }
        for entry, old in zip(self.plan.calendar, before.calendar):
            if entry.id in self.deleted_calendar:
                continue
            if entry.anticipated != old.anticipated:
                result.calendar[entry.id] = entry.anticipated
        for entry in self.plan.calendar[len(before.calendar):]:
            result.added_calendar[entry.id] = entry
        # Only closing, adding or skipping a phase moves the work on: an ended work keeps its current phase and state.
        if result.closed_phases or self._resequenced():
            current = next((phase.id for phase in self.plan.phases if not phase.completed), None)
            if current != before.current_phase_id:
                result.current_phase_id = current
            result.work_completed = current is None
            result.work_reopened = current is not None and all(phase.completed for phase in before.phases)
        if self.plan.work_start != before.work_start:
            result.work_start = self.plan.work_start
        result.work_start_locked = self.plan.work_start_locked and not before.work_start_locked
        # Without those in a phase the outcome skipped or added.
        result.recorded_starts = self.recorded_starts & set(result.milestones)
        self._effect_changes(result)
        return result
