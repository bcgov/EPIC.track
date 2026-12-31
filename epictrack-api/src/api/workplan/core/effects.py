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
"""What a milestone's outcome does to the plan when the milestone is first dated."""
import copy
from dataclasses import dataclass, field
from datetime import timedelta
from types import SimpleNamespace
from typing import Dict, List, Optional, Set

from . import template as tpl
from .work_plan import Addition, Key, PlanMilestone, PlanPhase, order_key

END_PHASE_HERE = "END_PHASE_HERE"
SKIP_EVENTS = "SKIP_EVENTS"
SKIP_PHASES = "SKIP_PHASES"
ADD_PHASES = "ADD_PHASES"
ADD_OCCURRENCE = "ADD_OCCURRENCE"
ANCHOR_EVENT = "ANCHOR_EVENT"
SET_WORK_STATE = "SET_WORK_STATE"
SET_WORK_START = "SET_WORK_START"
MANDATORY = "MANDATORY"
# Work states that end the phase at the milestone that sets them.
PHASE_ENDING_STATES = ("TERMINATED", "WITHDRAWN")


@dataclass
class PhaseToAdd:
    """A template phase an outcome adds."""

    template_phase_id: int
    name: str
    time_limit_kind: str
    number_of_days: int
    starts_after_day_zero: bool = False


@dataclass
class PlanEffect:
    """One thing an outcome does, with its targets in the work."""

    kind: str
    params: dict = field(default_factory=dict)
    target_phase_id: Optional[int] = None
    target_configuration_id: Optional[int] = None
    phase_to_add: Optional[PhaseToAdd] = None
    # The milestone ADD_OCCURRENCE adds, on a temporary key.
    occurrence: Optional[Addition] = None


class OutcomeEffects:  # pylint: disable=too-many-instance-attributes,too-few-public-methods,attribute-defined-outside-init
    """The planner's handling of an outcome's effects, run after the change that dates the milestone."""

    def _init_effects(self):
        self.skipped: Set[Key] = set()
        self.skipped_calendar: Set[Key] = set()
        self.skipped_phases: Set[Key] = set()
        self.positions: Dict[int, str] = {}
        self.anchors: Dict[int, tuple] = {}
        self.added_phases: List[dict] = []
        self.occurrences: Dict[Key, dict] = {}
        # An added phase's START and END stand in for the milestones the template gives it.
        self.boundaries: Set[Key] = set()
        # STARTs this change recorded, which an added or skipped phase re-plans.
        self.recorded_starts: Set[Key] = set()
        self.last_added_phase: Optional[PlanPhase] = None
        self.last_occurrence: Optional[PlanMilestone] = None
        # {an occurrence's configuration key: the configuration it copies}
        self.occurrence_of: Dict[Key, int] = {}
        # Phases this change completes and then skips still pass the overage rules: {phase id: its END's date}
        self.closed_then_skipped: Dict[Key, object] = {}
        self.ends_work_early = False

    def _apply_effects(self):
        handlers = {
            END_PHASE_HERE: self._end_phase_here, SKIP_EVENTS: self._skip_events, SKIP_PHASES: self._skip_phases,
            ADD_PHASES: self._add_phase, ADD_OCCURRENCE: self._add_occurrence, ANCHOR_EVENT: self._anchor_event,
            SET_WORK_STATE: self._set_work_state, SET_WORK_START: self._set_work_start,
        }
        for effect in self.request.effects:
            handler = handlers.get(effect.kind)
            if handler is not None:
                handler(effect)

    def _resequenced(self) -> bool:
        return bool(self.skipped_phases or self.added_phases)

    def _effect_changes(self, result):
        for key in self.boundaries:
            result.added.pop(key, None)
        result.skipped, result.skipped_calendar = self.skipped, self.skipped_calendar
        result.skipped_phases, result.positions, result.anchors = self.skipped_phases, self.positions, self.anchors
        result.added_phases, result.occurrences = self.added_phases, self.occurrences
        result.closed_phases.update(self.closed_then_skipped)
        result.ends_work_early = self.ends_work_early

    def _effect_targets(self, effect: PlanEffect) -> List[PlanMilestone]:
        """The target configuration's milestones, the occurrences this outcome added included."""
        target = effect.target_configuration_id
        return [
            m for m in self.plan.milestones.values()
            if m.configuration_id == target or self.occurrence_of.get(m.configuration_id) == target
        ]

    def _set_work_state(self, effect: PlanEffect):
        if effect.params.get("work_state") in PHASE_ENDING_STATES:
            self.ends_work_early = True
            self._end_phase_here(PlanEffect(END_PHASE_HERE))

    def _set_work_start(self, effect: PlanEffect):
        """The work starts from this milestone's date, and from then its first phase's START doesn't move it."""
        if self.milestone.actual is None:
            return
        self.plan.work_start = self.milestone.actual + timedelta(days=effect.params.get("offset_days", 0))
        self.plan.work_start_locked = True

    def _end_phase_here(self, effect: PlanEffect):
        """The target, or this milestone, becomes the phase's END, and every planned milestone after it goes."""
        targets = self._effect_targets(effect) if effect.target_configuration_id else [self.milestone]
        if not targets:
            return
        end = max(targets, key=order_key)
        phase = self.plan.phase(end.phase_id)
        old = self.plan.boundary(phase, tpl.END)
        if old is not end:
            if old is not None:
                old.position = tpl.INTERMEDIATE
                self.positions[old.configuration_id] = tpl.INTERMEDIATE
            end.position = tpl.END
            self.positions[end.configuration_id] = tpl.END
        self._take_out([
            m.id for m in (self.plan.milestones[i] for i in phase.milestone_ids)
            if m is not end and m.actual is None and m.in_cascade and order_key(m) > order_key(end)
        ], skip=True)
        self.reshaped.add(phase.id)
        index = self.plan.phases.index(phase)
        if end.actual and not phase.completed:
            phase.completed = True
            self.closing.add(phase.id)
        elif not end.actual and phase.id in self.closing:
            # An earlier effect closed it at a dated milestone, and this one moves its end to a planned one.
            phase.completed = False
            self.closing.discard(phase.id)
        if index + 1 < len(self.plan.phases):
            self._set_next_start(index + 1, end, 0, align=True)

    def _skip_events(self, effect: PlanEffect):
        self._take_out([m.id for m in self._effect_targets(effect) if m.actual is None], skip=True)

    def _skip_phases(self, effect: PlanEffect):
        """Skipped phases leave the sequence, done or not, and the phases after them close the gap."""
        phases = self.plan.phases
        if effect.params.get("all_later"):
            doomed = phases[phases.index(self.phase) + 1:]
        else:
            doomed = [phase for phase in phases if phase.id == effect.target_phase_id]
        for phase in doomed:
            end = self.plan.boundary(phase, tpl.END)
            if phase.id in self.closing and end is not None and end.actual:
                self.closed_then_skipped[phase.id] = end.actual
            index = phases.index(phase)
            ids = list(phase.milestone_ids)
            for key in ids:
                self.plan.milestones.pop(key)
            self.skipped |= set(ids) - self.added
            self.skipped_calendar |= {entry.id for entry in self.plan.calendar if entry.anchor_id in ids}
            phases.remove(phase)
            self.skipped_phases.add(phase.id)
            self.reshaped.discard(phase.id)
            self._close_gap(index)

    def _add_phase(self, effect: PlanEffect):
        """A phase from the template goes after this one, or after the one the outcome added before it."""
        spec = effect.phase_to_add
        if spec is None:
            return
        previous = self.last_added_phase or self.plan.phase(self.milestone.phase_id)
        index = self.plan.phases.index(previous) + 1
        previous_end = self.plan.boundary(previous, tpl.END)
        start = (previous_end.date if previous_end else previous.end) + timedelta(days=1)
        kind = effect.params.get("time_limit_kind") or spec.time_limit_kind
        basis = self._basis(kind, spec.starts_after_day_zero, previous)
        # A phase with no time limit ends on the day it starts.
        end = start + timedelta(days=max(spec.number_of_days - (1 if basis == tpl.DAY_ONE else 0), 0))
        key = f"phase:{len(self.added_phases) + 1}"
        phase = PlanPhase(
            id=key, time_limit=spec.number_of_days, day_basis=basis, legislated=kind == tpl.LEGISLATED,
            completed=False, start=start, end=end, starts_after_day_zero=spec.starts_after_day_zero,
        )
        for position, day in ((tpl.START, start), (tpl.END, end)):
            boundary = PlanMilestone(id=f"{key}:{position}", phase_id=key, position=position, anticipated=day)
            self.plan.milestones[boundary.id] = boundary
            phase.milestone_ids.append(boundary.id)
            self.added.add(boundary.id)
            self.boundaries.add(boundary.id)
        self.plan.phases.insert(index, phase)
        self.added_phases.append({
            "key": key, "template_phase_id": spec.template_phase_id, "name": effect.params.get("name") or spec.name,
            "time_limit_kind": kind, "day_basis": basis, "after": previous.id, "start": start, "end": end,
        })
        self.last_added_phase = phase
        self.reshaped.add(key)
        self._close_gap(index + 1)

    def _add_occurrence(self, effect: PlanEffect):
        """Another occurrence of a milestone, dated from this one or the last one added, or from its phase's start."""
        if effect.occurrence is None:
            return
        # Its phase was skipped, so it's dropped, as v1's converter drops it.
        if not any(phase.id == effect.occurrence.milestone.phase_id for phase in self.plan.phases):
            return
        addition = copy.deepcopy(effect.occurrence)
        milestone = addition.milestone
        if effect.params.get("from_phase_start"):
            phase = self.plan.phase(milestone.phase_id)
            start = self.plan.boundary(phase, tpl.START)
            base = start.date if start else phase.start
        else:
            base = (self.last_occurrence or self.milestone).date
        milestone.anticipated = base + timedelta(days=effect.params.get("offset_days", 0))
        # Its own configuration is made when it's saved; later effects find it through the one it copies.
        milestone.configuration_id = milestone.id
        self.occurrence_of[milestone.id] = effect.target_configuration_id
        self._insert(addition)
        self.moved.add(milestone.id)
        self.occurrences[milestone.id] = {
            "configuration_id": effect.target_configuration_id,
            "visibility": effect.params.get("visibility", MANDATORY), "name": effect.params.get("name"),
        }
        self.last_occurrence = milestone

    def _anchor_event(self, effect: PlanEffect):
        """The target's latest occurrence is dated from this milestone from now on."""
        targets = self._effect_targets(effect)
        if not targets:
            return
        target, offset = max(targets, key=order_key), effect.params.get("offset_days", 0)
        if target.actual is None:
            target.anchor_id, target.anchor_point, target.offset_days = self.milestone.id, tpl.START, offset
            target.anticipated = self.milestone.date + timedelta(days=offset)
            self.moved.add(target.id)
        self.anchors[target.configuration_id] = (self.milestone.configuration_id, offset)

    def _take_out(self, ids, skip: bool):
        """Take milestones, and everything dated from them, out of the plan, with their calendar entries."""
        doomed = set(ids)
        while True:
            children = {m.id for m in self.plan.milestones.values() if m.anchor_id in doomed} - doomed
            if not children:
                break
            doomed |= children
        for key in doomed:
            gone = self.plan.milestones.pop(key)
            self.plan.phase(gone.phase_id).milestone_ids.remove(key)
        calendar = {entry.id for entry in self.plan.calendar if entry.anchor_id in doomed}
        if skip:
            self.skipped |= doomed - self.added
            self.skipped_calendar |= calendar
        return doomed, calendar

    def _close_gap(self, index: int):
        """The phase at index starts the day after the one before it, and the phases after it follow."""
        phases = self.plan.phases
        if not 0 < index < len(phases):
            return
        end, start = self.plan.boundary(phases[index - 1], tpl.END), self.plan.boundary(phases[index], tpl.START)
        if end is None or start is None:
            return
        if not start.actual or start.id in self.recorded_starts:
            self._set_next_start(index, end, 0, align=True)
        phases[index].day_basis = self._basis(
            tpl.LEGISLATED if phases[index].legislated else tpl.FREE, phases[index].starts_after_day_zero,
            phases[index - 1], phases[index].day_basis)

    def _basis(self, kind: str, starts_after_day_zero: bool, previous: PlanPhase, default: str = tpl.DAY_ONE) -> str:
        if self.request.day_basis is None:
            return default
        return self.request.day_basis(
            SimpleNamespace(time_limit_kind=kind, starts_after_day_zero=starts_after_day_zero),
            SimpleNamespace(time_limit_kind=tpl.LEGISLATED if previous.legislated else tpl.FREE))
