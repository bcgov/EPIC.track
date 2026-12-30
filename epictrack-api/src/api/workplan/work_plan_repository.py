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
"""Writes a new work's rows from its template version and plan, in Track's tables.

Only this module knows how a new work's rows are laid out, so another store, such as DEMI, can replace it.
Until the legacy tables go (S8), it also writes the legacy columns and copies the legacy actions, so the current
engine can run the work if an environment switches back.
"""
import dataclasses
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import or_

from api.models import (
    PRIMARY_CATEGORIES, ActionConfiguration, CalendarEvent, Event, EventConfiguration, OutcomeConfiguration,
    OutcomeEffect, TaskEvent, TemplatePhase, Work, WorkCalendarEvent, WorkPhase, WorkTemplateVersion, db)
from api.models.action_template import ActionTemplate
from api.models.event_category import EventCategoryEnum
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.outcome_template import OutcomeTemplate
from api.models.phase_code import PhaseVisibilityEnum
from api.models.template_event import AnchorPoint
from api.models.template_phase import DayBasis, TimeLimitKind
from api.schemas.request import ActionConfigurationBodyParameterSchema
from api.schemas.response import ActionTemplateResponseSchema
from api.workplan.core import template as tpl
from api.workplan.core.change import Addition, Changeset
from api.workplan.core.effects import ADD_OCCURRENCE, ADD_PHASES, PhaseToAdd, PlanEffect
from api.workplan.core.new_work import PlannedPhase, plan_phase
from api.workplan.core.work_plan import Key, PlanCalendarEntry, PlanMilestone, PlanPhase, WorkPlan
from api.workplan.engine import count_basis
from api.workplan.shared_limits import limit_phases, sharing_phases
from api.workplan.template_repository import Lineage, TemplateRepository
from api.workplan.work_backfill import backfill_work_effects
from api.workplan.work_gateway import WorkGateway


# The temporary key of the milestone a caller adds.
NEW_MILESTONE = "new"


class WorkPlanRepository:  # pylint: disable=too-few-public-methods
    """New works' rows in Track's tables."""

    @staticmethod
    def create(work: Work, record: WorkTemplateVersion, version: tpl.Version, plan: List[PlannedPhase]) -> List[WorkPhase]:
        """Write the work's phases, milestones, outcomes and dated events, and return its phases in order."""
        writer = _Writer(work, record, version)
        phases = [
            writer.phase(phase, planned, order)
            for order, (phase, planned) in enumerate(zip(version.phases, plan), start=1)
        ]
        if not uses_legacy(record):
            _effects_from_version(work.id)
        return phases

    @staticmethod
    def refresh_effects(work_id: int) -> None:
        """Bring the work's outcome effects up to date once an outcome added phases or occurrences."""
        if _work_uses_legacy(work_id):
            backfill_work_effects(work_id)
        else:
            _effects_from_version(work_id)

    @staticmethod
    def load(work_id: int) -> WorkPlan:
        """Return the work's plan: its active regular phases, their milestones, and the calendar entries."""
        work = db.session.get(Work, work_id)
        visible = limit_phases(work_id)
        phases = [phase for phase in visible if phase.is_active]
        after_day_zero = {row.id for row in db.session.query(TemplatePhase.id).filter(
            TemplatePhase.id.in_([phase.template_phase_id for phase in phases if phase.template_phase_id]),
            TemplatePhase.starts_after_day_zero.is_(True))}
        plan_phases = {
            phase.id: PlanPhase(
                id=phase.id, time_limit=phase.number_of_days or 0, day_basis=phase.day_basis.value,
                legislated=bool(phase.legislated), completed=bool(phase.is_completed),
                start=phase.start_date.date(), end=phase.end_date.date(),
                count_basis=count_basis(phase.day_basis.value),
                suspended_since=phase.suspended_date.date() if phase.is_suspended and phase.suspended_date else None,
                starts_after_day_zero=phase.template_phase_id in after_day_zero,
            )
            for phase in phases
        }
        _share_time_limits(visible, plan_phases)
        events = Event.query.join(EventConfiguration).filter(
            Event.work_id == work_id, Event.is_active.is_(True), Event.is_deleted.is_(False),
            EventConfiguration.is_active.is_(True), EventConfiguration.work_phase_id.in_(list(plan_phases)),
        ).order_by(Event.id).all()
        by_configuration = {}
        for event in events:
            by_configuration.setdefault(event.event_configuration_id, event.id)
        milestones = {}
        for event in events:
            configuration = event.event_configuration
            milestones[event.id] = PlanMilestone(
                id=event.id, phase_id=configuration.work_phase_id, position=configuration.event_position.value,
                name=event.name, anticipated=(event.anticipated_date or event.actual_date).date(),
                actual=event.actual_date.date() if event.actual_date else None,
                number_of_days=event.number_of_days or 0, role=configuration.role,
                anchor_id=_anchor(event, configuration, by_configuration),
                anchor_point=configuration.anchor_point.value, offset_days=configuration.offset_days,
                in_cascade=configuration.event_category_id in _PRIMARY, configuration_id=configuration.id,
            )
            plan_phases[configuration.work_phase_id].milestone_ids.append(event.id)
        calendar = [
            PlanCalendarEntry(
                id=entry.id, anchor_id=link.source_event_id, anchor_point=link.event_configuration.anchor_point.value,
                offset_days=link.event_configuration.offset_days, anticipated=entry.anticipated_date.date(),
            )
            for link, entry in db.session.query(WorkCalendarEvent, CalendarEvent).join(
                CalendarEvent, CalendarEvent.id == WorkCalendarEvent.calendar_event_id).filter(
                WorkCalendarEvent.source_event_id.in_(list(milestones)), WorkCalendarEvent.is_active.is_(True),
                CalendarEvent.is_active.is_(True)).order_by(CalendarEvent.id)
        ]
        return WorkPlan(
            work_id=work_id, current_phase_id=work.current_work_phase_id, phases=list(plan_phases.values()),
            milestones=milestones, calendar=calendar, work_start=work.start_date.date(),
            work_start_locked=bool(work.start_date_locked),
        )

    @staticmethod
    def addition(  # pylint: disable=too-many-arguments
            configuration: EventConfiguration, name: str, anticipated: date, actual: Optional[date],
            number_of_days: int, key: Key = NEW_MILESTONE, children: bool = True) -> Addition:
        """The milestone being added from this configuration, with every child configuration dated from it."""
        milestone = PlanMilestone(
            id=key, phase_id=configuration.work_phase_id, position=configuration.event_position.value,
            anticipated=anticipated, name=name, actual=actual, number_of_days=number_of_days, role=configuration.role,
            in_cascade=configuration.event_category_id in _PRIMARY, configuration_id=configuration.id,
        )
        addition = Addition(milestone)
        if children:
            _add_children(addition, configuration, key, anticipated)
        return addition

    @staticmethod
    def outcome_effects(configuration_id: int, outcome_id: Optional[int]) -> Tuple[List[PlanEffect], List[OutcomeEffect]]:
        """The chosen outcome's effects, or the milestone's first outcome's: as the planner takes them, and every row.

        An effect whose target is in a phase the same outcome adds has no row to target yet, so it's left for
        `deferred_effects` once that phase is written.
        """
        if outcome_id is None:
            outcome = OutcomeConfiguration.query.filter_by(
                event_configuration_id=configuration_id, is_active=True, is_deleted=False,
            ).order_by(OutcomeConfiguration.sort_order, OutcomeConfiguration.id).first()
            outcome_id = outcome.id if outcome else None
        rows = OutcomeEffect.query.filter_by(
            outcome_configuration_id=outcome_id, is_active=True, is_deleted=False,
        ).order_by(OutcomeEffect.sort_order, OutcomeEffect.id).all() if outcome_id else []
        effects = [
            _plan_effect(row, row.target_event_configuration_id, number)
            for number, row in enumerate(rows, start=1) if not _deferred(row)
        ]
        return effects, rows

    @staticmethod
    def deferred_effects(work_id: int, rows: List[OutcomeEffect]) -> List[PlanEffect]:
        """The effects that target a milestone in a phase the outcome added, now that its rows exist."""
        effects = []
        for number, row in enumerate(rows, start=1):
            if not _deferred(row):
                continue
            target = EventConfiguration.query.join(WorkPhase).filter(
                WorkPhase.work_id == work_id, EventConfiguration.template_event_id == row.target_template_event_id,
                EventConfiguration.is_active.is_(True),
            ).order_by(EventConfiguration.id.desc()).first()
            if target is not None:
                effects.append(_plan_effect(row, target.id, number))
        return effects

    @staticmethod
    def save(work_id: int, changes: Changeset, created: Optional[Dict[Key, int]] = None) -> None:
        """Write what a change set, moved or added; `created` maps added milestones the caller made to their ids."""
        added_phases = _add_phases(work_id, changes)
        if changes.current_phase_id in added_phases:
            changes.current_phase_id = added_phases[changes.current_phase_id]
        configurations = _create_added(work_id, changes, dict(created or {}))
        events = {event.id: event for event in Event.query.filter(Event.id.in_(list(changes.milestones)))}
        for event_id, change in changes.milestones.items():
            event = events[event_id]
            if "anticipated" in change:
                event.anticipated_date = _on(change["anticipated"], event.anticipated_date or event.actual_date)
            if "actual" in change:
                event.actual_date = _on(change["actual"], event.actual_date or event.anticipated_date)
            if "number_of_days" in change:
                event.number_of_days = change["number_of_days"]
        phases = {phase.id: phase for phase in WorkPhase.query.filter(WorkPhase.id.in_(list(changes.phases)))}
        for phase_id, change in changes.phases.items():
            phase = phases[phase_id]
            if "start" in change:
                phase.start_date = _on(change["start"], phase.start_date)
            if "end" in change:
                phase.end_date = _on(change["end"], phase.end_date)
            if "completed" in change:
                phase.is_completed = change["completed"]
            if "day_basis" in change:
                phase.day_basis = DayBasis(change["day_basis"])
            if "suspended_since" in change:
                since = change["suspended_since"]
                phase.is_suspended = since is not None
                if since is not None:
                    phase.suspended_date = _on(since, phase.suspended_date or phase.start_date)
        for entry in CalendarEvent.query.filter(CalendarEvent.id.in_(list(changes.calendar))):
            entry.anticipated_date = _on(changes.calendar[entry.id], entry.anticipated_date)
        _delete(changes)
        _skip(changes)
        _reshape(changes, configurations)
        WorkGateway.apply(work_id, changes)


class _Writer:  # pylint: disable=too-few-public-methods
    """Writes a work's rows from its version. Version 1's works also get the legacy rows, so v1 can run them."""

    def __init__(self, work: Work, record: WorkTemplateVersion, version: tpl.Version):
        self.work = work
        self.lineage = TemplateRepository.lineage(record)
        self.legacy = _LegacyOutcomes(version) if uses_legacy(record) else None

    def _date(self, day: int) -> datetime:
        return self.work.start_date + timedelta(days=day)

    def phase(self, phase: tpl.Phase, planned: PlannedPhase, order: int) -> WorkPhase:
        """Write one phase with its milestones, outcomes and dated events."""
        work_phase = WorkPhase(
            work_id=self.work.id, phase_id=phase.phase_code_id, name=phase.name, sort_order=order,
            start_date=self._date(planned.start_day), end_date=self._date(planned.end_day),
            number_of_days=phase.number_of_days, legislated=phase.time_limit_kind == tpl.LEGISLATED,
            visibility=PhaseVisibilityEnum(phase.visibility), template_phase_id=self.lineage.phases[phase.phase_code_id],
            time_limit_kind=TimeLimitKind(phase.time_limit_kind), day_basis=DayBasis(phase.day_basis),
            is_intake=phase.is_intake, requires_overage_responsibility=phase.requires_overage_responsibility,
            shares_previous_time_limit=phase.shares_previous_time_limit and phase.time_limit_kind == tpl.LEGISLATED,
        )
        db.session.add(work_phase)
        db.session.flush()
        configurations = {
            event.key: self._configuration(work_phase, event, place) for place, event in enumerate(phase.events, start=1)
        }
        db.session.flush()
        for event in phase.events:
            if event.anchor_key is not None:
                anchor_id = configurations[event.anchor_key].id
                configurations[event.key].anchor_configuration_id = anchor_id
                configurations[event.key].parent_id = anchor_id
            self._outcomes(configurations[event.key], event)
        self._events(phase, planned, configurations)
        return work_phase

    def _configuration(self, work_phase: WorkPhase, event: tpl.Event, place: int) -> EventConfiguration:
        configuration = EventConfiguration(
            work_phase_id=work_phase.id, name=event.name, event_type_id=event.event_type_id,
            event_category_id=event.event_category_id, event_position=EventPositionEnum(event.event_position),
            visibility=EventTemplateVisibilityEnum(event.visibility), number_of_days=event.number_of_days,
            multiple_days=event.multiple_days, sort_order=place, repeat_count=1,
            template_event_id=self.lineage.events[event.key], role=event.role,
            anchor_point=AnchorPoint(event.anchor_point), offset_days=event.offset_days, repeatable=event.repeatable,
            sets_work_start=event.sets_work_start, sets_official_start=event.sets_official_start,
            template_id=event.legacy_event_template_id, start_at=_legacy_start_at(event),
        )
        db.session.add(configuration)
        return configuration

    def _outcomes(self, configuration: EventConfiguration, event: tpl.Event):
        for place, outcome in enumerate(event.outcomes, start=1):
            legacy = self.legacy.named(event.legacy_event_template_id, outcome.name) if self.legacy else None
            outcome_configuration = OutcomeConfiguration(
                event_configuration_id=configuration.id, name=outcome.name, sort_order=place,
                template_outcome_id=self.lineage.outcomes[(event.key, place)],
                outcome_template_id=legacy.id if legacy else None,
            )
            db.session.add(outcome_configuration)
            db.session.flush()
            for action in self.legacy.actions(legacy) if self.legacy else []:
                # Copied the way the current engine copies them.
                db.session.add(ActionConfiguration(**ActionConfigurationBodyParameterSchema().load({
                    **ActionTemplateResponseSchema().dump(action),
                    "outcome_configuration_id": outcome_configuration.id, "action_template_id": action.id,
                })))

    def _events(self, phase: tpl.Phase, planned: PlannedPhase, configurations: Dict[uuid.UUID, EventConfiguration]):
        events_by_key = {event.key: event for event in phase.events}
        dated = [milestone for milestone in planned.milestones if milestone.dated]
        created: Dict[uuid.UUID, Event] = {}
        # Top-level milestones first, since their children are dated from their events.
        for milestone in sorted(dated, key=lambda m: m.source_key is not None):
            event, configuration = events_by_key[milestone.key], configurations[milestone.key]
            source = created[milestone.source_key].id if milestone.source_key else None
            if source and event.event_category_id == EventCategoryEnum.CALENDAR.value:
                _add_calendar_entry(configuration, self._date(milestone.day), source)
                continue
            created[milestone.key] = Event(
                name=event.name, anticipated_date=self._date(milestone.day), number_of_days=event.number_of_days,
                event_configuration_id=configuration.id, source_event_id=source, work_id=self.work.id,
            )
            db.session.add(created[milestone.key])
            db.session.flush()


class _Targets:  # pylint: disable=too-few-public-methods
    """A version's effect targets as a work's rows: the latest active copy of the phase code, in a regular phase.

    A target in a phase an earlier effect adds stays on the template, unless a copy follows the milestone's phase.
    An effect with nothing else to aim at, as when its phase was skipped, is dropped, as on version 1.
    """

    def __init__(self, work_id: int, lineage: Lineage):
        self.lineage = lineage
        codes = {template_id: code for code, template_id in lineage.phases.items()}
        keys = {template_id: key for key, template_id in lineage.events.items()}
        self.phases = defaultdict(list)
        for phase in WorkPhase.query.filter_by(work_id=work_id, is_active=True, is_deleted=False):
            self.phases[codes.get(phase.template_phase_id)].append(phase)
        self.configurations = defaultdict(list)
        for configuration, phase in db.session.query(EventConfiguration, WorkPhase).join(WorkPhase).filter(
                WorkPhase.work_id == work_id, WorkPhase.is_active.is_(True), WorkPhase.is_deleted.is_(False),
                EventConfiguration.is_active.is_(True), EventConfiguration.is_deleted.is_(False)):
            self.configurations[keys.get(configuration.template_event_id)].append((phase, configuration))

    def of(self, effect: tpl.Effect, source: WorkPhase, added: set, version: tpl.Version) -> Optional[dict]:
        """The effect's target columns, or None if it has nothing to aim at."""
        targets = {"target_work_phase_id": None, "target_event_configuration_id": None,
                   "target_template_phase_id": None, "target_template_event_id": None}
        code = effect.target_phase_code_id
        if code is not None and effect.kind == ADD_PHASES:
            targets["target_template_phase_id"] = self.lineage.phases[code]
        elif code is not None:
            phase = self._latest([(p, p) for p in self.phases[code]], source, code in added)
            if phase is None:
                return None
            targets["target_work_phase_id"] = phase.id
        key = effect.target_event_key
        if key is not None:
            phase_code = version.event_by_key(key)[0].phase_code_id
            configuration = self._latest(self.configurations[key], source, phase_code in added)
            if configuration is not None:
                targets["target_event_configuration_id"] = configuration.id
            elif phase_code in added:
                targets["target_template_event_id"] = self.lineage.events[key]
            else:
                return None
        return targets

    @staticmethod
    def _latest(rows: list, source: WorkPhase, outcome_adds: bool):
        rows = [(phase, row) for phase, row in rows if phase.visibility == PhaseVisibilityEnum.REGULAR]
        if outcome_adds and all(phase.sort_order <= source.sort_order for phase, _ in rows):
            return None
        if not rows:
            return None
        return max(rows, key=lambda pair: (pair[0].sort_order, pair[1].id))[1]


def _effects_from_version(work_id: int) -> None:
    """Write or update a later version's work's outcome effects from its version."""
    db.session.flush()
    work = db.session.get(Work, work_id)
    record = db.session.get(WorkTemplateVersion, work.template_version_id)
    version, lineage = TemplateRepository.load(record), TemplateRepository.lineage(record)
    outcomes = {template_id: version.event_by_key(key)[1].outcomes[place - 1]
                for (key, place), template_id in lineage.outcomes.items()}
    targets = _Targets(work_id, lineage)
    for outcome_configuration, work_phase in db.session.query(OutcomeConfiguration, WorkPhase).join(
            EventConfiguration, OutcomeConfiguration.event_configuration_id == EventConfiguration.id).join(
            WorkPhase, EventConfiguration.work_phase_id == WorkPhase.id).filter(WorkPhase.work_id == work_id):
        outcome = outcomes.get(outcome_configuration.template_outcome_id)
        if outcome is None:
            continue
        current = {row.sort_order: row for row in OutcomeEffect.query.filter_by(
            outcome_configuration_id=outcome_configuration.id)}
        added = set()
        for order, effect in enumerate(outcome.effects, start=1):
            aimed = targets.of(effect, work_phase, added, version)
            if effect.kind == ADD_PHASES:
                added.add(effect.target_phase_code_id)
            row = current.get(order)
            if aimed is None:
                if row is not None:
                    db.session.delete(row)
                continue
            columns = {"kind": effect.kind, "params": dict(effect.params), **aimed}
            if row is None:
                db.session.add(OutcomeEffect(outcome_configuration_id=outcome_configuration.id, sort_order=order,
                                             **columns))
            for column, value in columns.items() if row is not None else ():
                if getattr(row, column) != value:
                    setattr(row, column, value)
    db.session.flush()


def uses_legacy(record: Optional[WorkTemplateVersion]) -> bool:
    """Whether a version's works have legacy rows: version 1's do, and works with no version."""
    return record is None or record.version == 1


class _LegacyOutcomes:
    """The legacy outcome and action templates a version 1 milestone came from."""

    def __init__(self, version: tpl.Version):
        legacy_ids = [event.legacy_event_template_id for _, event in version.events() if event.legacy_event_template_id]
        self.outcomes = defaultdict(list)
        for outcome in OutcomeTemplate.query.filter(
                OutcomeTemplate.event_template_id.in_(legacy_ids), OutcomeTemplate.is_active.is_(True)
        ).order_by(OutcomeTemplate.sort_order, OutcomeTemplate.id):
            self.outcomes[outcome.event_template_id].append(outcome)
        self.actions_by_outcome = defaultdict(list)
        outcome_ids = [outcome.id for outcomes in self.outcomes.values() for outcome in outcomes]
        for action in sorted(ActionTemplate.find_by_outcome_ids(outcome_ids), key=lambda a: (a.sort_order, a.id)):
            self.actions_by_outcome[action.outcome_id].append(action)

    def named(self, legacy_event_template_id, name):
        """Return the legacy outcome with this name, if the milestone has one."""
        return next((o for o in self.outcomes.get(legacy_event_template_id, []) if o.name == name), None)

    def actions(self, legacy_outcome) -> List[ActionTemplate]:
        """Return the legacy outcome's active actions, in order."""
        return self.actions_by_outcome.get(legacy_outcome.id, []) if legacy_outcome else []


def _legacy_start_at(event: tpl.Event) -> str:
    """The milestone's anchor and offset the way the current engine writes start_at."""
    if event.anchor_point == tpl.END:
        return f"number_of_days{event.offset_days:+d}"
    return str(event.offset_days)


_PRIMARY = {category.value for category in PRIMARY_CATEGORIES}


def _add_children(addition: Addition, configuration: EventConfiguration, key: Key, day: date):
    children = EventConfiguration.query.filter_by(
        anchor_configuration_id=configuration.id, is_active=True, is_deleted=False,
    ).order_by(EventConfiguration.sort_order, EventConfiguration.id)
    for child in children:
        child_key = f"{key}:{child.id}"
        if child.event_category_id == EventCategoryEnum.CALENDAR.value:
            addition.calendar.append(PlanCalendarEntry(
                id=child_key, anchor_id=key, anchor_point=child.anchor_point.value, offset_days=child.offset_days,
                anticipated=day, configuration_id=child.id,
            ))
            continue
        addition.children.append(PlanMilestone(
            id=child_key, phase_id=child.work_phase_id, position=child.event_position.value, anticipated=day,
            name=child.name, number_of_days=child.number_of_days or 0, role=child.role, anchor_id=key,
            anchor_point=child.anchor_point.value, offset_days=child.offset_days,
            in_cascade=child.event_category_id in _PRIMARY, configuration_id=child.id,
        ))
        _add_children(addition, child, child_key, day)


def _create_added(work_id: int, changes: Changeset, ids: Dict[Key, int]) -> Dict[Key, int]:
    """Create the added milestones, and return the configurations made for occurrences, by key."""
    configurations = {}
    # Children come after their source, so it exists by then.
    for key, milestone in changes.added.items():
        if key in ids:
            db.session.get(Event, ids[key]).number_of_days = milestone.number_of_days
            continue
        if key in changes.occurrences:
            configuration = _occurrence(changes.occurrences[key])
            configurations[key] = configuration.id
            work = db.session.get(Work, work_id)
            event = Event(
                name=configuration.name, anticipated_date=_on(milestone.anticipated, work.start_date),
                number_of_days=milestone.number_of_days, event_configuration_id=configuration.id, work_id=work_id,
            )
            db.session.add(event)
            db.session.flush()
            ids[key] = event.id
            continue
        source = db.session.get(Event, ids[milestone.anchor_id])
        event = Event(
            name=milestone.name, anticipated_date=_on(milestone.anticipated, _when(source)),
            number_of_days=milestone.number_of_days, event_configuration_id=milestone.configuration_id,
            source_event_id=source.id, work_id=work_id,
        )
        db.session.add(event)
        db.session.flush()
        ids[key] = event.id
    for entry in changes.added_calendar.values():
        source = db.session.get(Event, ids[entry.anchor_id])
        configuration = db.session.get(EventConfiguration, entry.configuration_id)
        _add_calendar_entry(configuration, _on(entry.anticipated, _when(source)), source.id)
    return configurations


def _deferred(row: OutcomeEffect) -> bool:
    return row.target_event_configuration_id is None and row.target_template_event_id is not None


def _plan_effect(row: OutcomeEffect, target_configuration_id: Optional[int], number: int) -> PlanEffect:
    effect = PlanEffect(row.kind, dict(row.params or {}), target_phase_id=row.target_work_phase_id,
                        target_configuration_id=target_configuration_id)
    if row.kind == ADD_PHASES and row.target_template_phase_id:
        phase = db.session.get(TemplatePhase, row.target_template_phase_id)
        effect.phase_to_add = PhaseToAdd(phase.id, phase.name, phase.time_limit_kind.value, phase.number_of_days,
                                         phase.starts_after_day_zero)
    if row.kind == ADD_OCCURRENCE and target_configuration_id:
        # As v1 copies only the configuration, an occurrence has no children; the planner dates it.
        target = db.session.get(EventConfiguration, target_configuration_id)
        effect.occurrence = WorkPlanRepository.addition(
            target, effect.params.get("name") or target.name, date.min, None, target.number_of_days or 0,
            key=f"occurrence:{number}", children=False)
    return effect


def _add_phases(work_id: int, changes: Changeset) -> Dict[Key, int]:
    """Write the phases an outcome adds, from the work's template version, and return their ids by key."""
    if not changes.added_phases:
        return {}
    work = db.session.get(Work, work_id)
    record = db.session.get(WorkTemplateVersion, work.template_version_id)
    version = TemplateRepository.load(record)
    writer, ids = _Writer(work, record, version), {}
    by_template_phase = {writer.lineage.phases[phase.phase_code_id]: phase for phase in version.phases}
    for spec in changes.added_phases:
        after = db.session.get(WorkPhase, ids.get(spec["after"], spec["after"]))
        for later in WorkPhase.query.filter(WorkPhase.work_id == work_id, WorkPhase.sort_order > after.sort_order):
            later.sort_order += 1
        phase = dataclasses.replace(
            by_template_phase[spec["template_phase_id"]], name=spec["name"], time_limit_kind=spec["time_limit_kind"],
            day_basis=spec["day_basis"], visibility=tpl.REGULAR)
        start, end = ((spec[name] - work.start_date.date()).days for name in ("start", "end"))
        ids[spec["key"]] = writer.phase(phase, plan_phase(phase, start, end), after.sort_order + 1).id
    return ids


def _work_uses_legacy(work_id: int) -> bool:
    work = db.session.get(Work, work_id)
    return uses_legacy(db.session.get(WorkTemplateVersion, work.template_version_id)
                       if work.template_version_id else None)


def _occurrence(spec: dict) -> EventConfiguration:
    """Another occurrence of a milestone's configuration, with its outcomes and their legacy actions."""
    original = db.session.get(EventConfiguration, spec["configuration_id"])
    repeat_count = max(c.repeat_count or 1 for c in EventConfiguration.query.filter_by(
        work_phase_id=original.work_phase_id, name=original.name))
    fields = {
        name: value for name, value in original.as_dict(recursive=False).items()
        if name not in ("id", "created_at", "updated_at", "created_by", "updated_by")
    }
    configuration = EventConfiguration(**{
        **fields, "repeat_count": repeat_count + 1, "name": spec["name"] or original.name,
        "visibility": EventTemplateVisibilityEnum(spec["visibility"]),
    })
    db.session.add(configuration)
    db.session.flush()
    for outcome in OutcomeConfiguration.query.filter_by(event_configuration_id=original.id, is_active=True):
        copy = OutcomeConfiguration(
            event_configuration_id=configuration.id, name=outcome.name, sort_order=outcome.sort_order,
            template_outcome_id=outcome.template_outcome_id, outcome_template_id=outcome.outcome_template_id,
        )
        db.session.add(copy)
        db.session.flush()
        for action in ActionConfiguration.query.filter_by(outcome_configuration_id=outcome.id, is_active=True):
            db.session.add(ActionConfiguration(
                outcome_configuration_id=copy.id, action_id=action.action_id, sort_order=action.sort_order,
                additional_params=action.additional_params, action_template_id=action.action_template_id))
    return configuration


def _skip(changes: Changeset):
    skipped, calendar, phases = list(changes.skipped), list(changes.skipped_calendar), list(changes.skipped_phases)
    for row in [*Event.query.filter(Event.id.in_(skipped)),
                *WorkCalendarEvent.query.filter(WorkCalendarEvent.calendar_event_id.in_(calendar)),
                *CalendarEvent.query.filter(CalendarEvent.id.in_(calendar)),
                *WorkPhase.query.filter(WorkPhase.id.in_(phases)),
                *TaskEvent.query.filter(TaskEvent.work_phase_id.in_(phases))]:
        row.is_active = False


def _reshape(changes: Changeset, occurrences: Dict[Key, int]):
    positions = {occurrences.get(key, key): position for key, position in changes.positions.items()}
    anchors = {occurrences.get(key, key): anchor for key, anchor in changes.anchors.items()}
    for configuration in EventConfiguration.query.filter(EventConfiguration.id.in_(list(positions))):
        configuration.event_position = EventPositionEnum(positions[configuration.id])
    for configuration in EventConfiguration.query.filter(EventConfiguration.id.in_(list(anchors))):
        anchor_id, offset = anchors[configuration.id]
        configuration.anchor_configuration_id = configuration.parent_id = anchor_id
        configuration.anchor_point, configuration.offset_days = AnchorPoint.START, offset
        configuration.start_at = str(offset)


def _share_time_limits(visible: List[WorkPhase], plan_phases: Dict[int, PlanPhase]):
    """Mark which plan phases share a time limit; the plan has only active phases, so the last carries skipped days."""
    for phase in visible:
        sharing = sharing_phases(phase, visible)
        if len(sharing) < 2 or sharing[0] is not phase:
            continue
        active = [plan_phases[member.id] for member in sharing if member.id in plan_phases]
        for position, member in enumerate(active):
            member.shares_previous_time_limit = position > 0
        if active:
            active[-1].skipped_time_limit = sum(
                member.number_of_days or 0 for member in sharing if member.id not in plan_phases)


def _anchor(event: Event, configuration: EventConfiguration, by_configuration: Dict[int, int]) -> Optional[int]:
    """The event a child is dated from: its source, or the first event of its anchor's configuration."""
    if configuration.anchor_configuration_id is None:
        return None
    if event.source_event_id is not None and by_configuration.get(configuration.anchor_configuration_id):
        return event.source_event_id
    return by_configuration.get(configuration.anchor_configuration_id)


def _delete(changes: Changeset):
    deleted, deleted_calendar = list(changes.deleted), list(changes.deleted_calendar)
    for row in [*Event.query.filter(or_(Event.id.in_(deleted), Event.source_event_id.in_(deleted))),
                *WorkCalendarEvent.query.filter(WorkCalendarEvent.calendar_event_id.in_(deleted_calendar)),
                *CalendarEvent.query.filter(CalendarEvent.id.in_(deleted_calendar))]:
        row.is_active, row.is_deleted = False, True


def _add_calendar_entry(configuration: EventConfiguration, when: datetime, source_event_id: int):
    calendar_event = CalendarEvent(
        name=configuration.name, anticipated_date=when, number_of_days=configuration.number_of_days)
    db.session.add(calendar_event)
    db.session.flush()
    db.session.add(WorkCalendarEvent(
        calendar_event_id=calendar_event.id, source_event_id=source_event_id, event_configuration_id=configuration.id))


def _when(event: Event) -> datetime:
    return event.anticipated_date or event.actual_date


def _on(day: date, like: datetime) -> datetime:
    """The day, at the stored value's time of day."""
    return like + timedelta(days=(day - like.date()).days)
