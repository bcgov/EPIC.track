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
"""Loads and saves template versions in Track's tables.

Only this module knows the tables, so another store, such as DEMI, can replace it.
"""
import uuid
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import sqlalchemy as sa

from api.models import (
    AnchorPoint, BoundarySide, DayBasis, TemplateEvent, TemplateOutcome, TemplateOutcomeEffect, TemplatePhase,
    TimeLimitKind, WorkTemplate, WorkTemplateVersion, WorkType, db)
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.phase_code import PhaseVisibilityEnum
from api.models.work_template import WorkTemplateVersionStatus
from api.workplan.core import template as tpl


@dataclass
class Lineage:
    """The template rows' ids that a work's rows point back to, by the version's own identities."""

    # template_phases.id by phase code
    phases: Dict[int, int] = field(default_factory=dict)
    # template_events.id by milestone key
    events: Dict[uuid.UUID, int] = field(default_factory=dict)
    # template_outcomes.id by milestone key and the outcome's place, from 1
    outcomes: Dict[Tuple[uuid.UUID, int], int] = field(default_factory=dict)


class TemplateRepository:
    """Template versions in Track's tables."""

    @staticmethod
    def find(template_id: int, version: int) -> Optional[WorkTemplateVersion]:
        """Return one version of a template."""
        return WorkTemplateVersion.query.filter_by(work_template_id=template_id, version=version).one_or_none()

    @staticmethod
    def find_latest_published(work_type_id: int, ea_act_id: int) -> Optional[WorkTemplateVersion]:
        """Return the version new works of this type and Act start from."""
        return (
            WorkTemplateVersion.query.join(WorkTemplate)
            .filter(WorkTemplate.work_type_id == work_type_id, WorkTemplate.ea_act_id == ea_act_id,
                    WorkTemplateVersion.status == WorkTemplateVersionStatus.PUBLISHED)
            .order_by(WorkTemplateVersion.version.desc())
            .first()
        )

    @staticmethod
    def lineage(record: WorkTemplateVersion) -> Lineage:
        """Return the ids of a saved version's rows."""
        lineage = Lineage()
        for phase in record.phases:
            lineage.phases[phase.phase_code_id] = phase.id
            for event in phase.events:
                lineage.events[event.key] = event.id
                for place, outcome in enumerate(event.outcomes, start=1):
                    lineage.outcomes[(event.key, place)] = outcome.id
        return lineage

    @staticmethod
    def load(record: WorkTemplateVersion) -> tpl.Version:
        """Return a saved version as plain data."""
        template = record.work_template
        phase_codes = {phase.id: phase.phase_code_id for phase in record.phases}
        keys = {event.id: event.key for phase in record.phases for event in phase.events}
        return tpl.Version(
            work_type_id=template.work_type_id, ea_act_id=template.ea_act_id,
            rule_set=db.session.get(WorkType, template.work_type_id).rule_set,
            phases=[
                tpl.Phase(
                    phase_code_id=phase.phase_code_id, name=phase.name, time_limit_kind=phase.time_limit_kind.value,
                    number_of_days=phase.number_of_days, day_basis=phase.day_basis.value,
                    start_usually_set_by=phase.start_usually_set_by.value, visibility=phase.visibility.value,
                    in_default_sequence=phase.in_default_sequence, is_intake=phase.is_intake,
                    requires_overage_responsibility=phase.requires_overage_responsibility,
                    shares_previous_time_limit=phase.shares_previous_time_limit,
                    starts_after_day_zero=phase.starts_after_day_zero,
                    events=[_load_event(event, phase_codes, keys) for event in phase.events],
                )
                for phase in record.phases
            ],
        )

    @staticmethod
    def create_version(template: WorkTemplate, version: tpl.Version,
                       based_on: Optional[WorkTemplateVersion] = None) -> WorkTemplateVersion:
        """Save a version as the template's next draft. Its milestones keep no legacy template."""
        latest = db.session.query(sa.func.max(WorkTemplateVersion.version)).filter(
            WorkTemplateVersion.work_template_id == template.id).scalar()
        record = WorkTemplateVersion(
            work_template_id=template.id, version=(latest or 0) + 1,
            status=WorkTemplateVersionStatus.DRAFT, based_on_version_id=based_on.id if based_on else None,
        )
        db.session.add(record)
        db.session.flush()
        phases = {phase.phase_code_id: _phase_row(record, phase, order)
                  for order, phase in enumerate(version.phases, start=1)}
        db.session.add_all(phases.values())
        db.session.flush()
        events = {event.key: _event_row(record, phases[phase.phase_code_id], event, order)
                  for phase in version.phases for order, event in enumerate(phase.events, start=1)}
        db.session.add_all(events.values())
        db.session.flush()
        for _, event in version.events():
            row = events[event.key]
            row.anchor_template_event_id = events[event.anchor_key].id if event.anchor_key else None
            row.outcomes = [
                TemplateOutcome(name=outcome.name, sort_order=order, effects=[
                    TemplateOutcomeEffect(
                        sort_order=effect_order, kind=effect.kind, params=dict(effect.params),
                        target_template_phase_id=phases[effect.target_phase_code_id].id
                        if effect.target_phase_code_id else None,
                        target_template_event_id=events[effect.target_event_key].id
                        if effect.target_event_key else None,
                    )
                    for effect_order, effect in enumerate(outcome.effects, start=1)
                ])
                for order, outcome in enumerate(event.outcomes, start=1)
            ]
        db.session.flush()
        db.session.expire(template, ["versions"])
        return record


def _phase_row(record: WorkTemplateVersion, phase: tpl.Phase, order: int) -> TemplatePhase:
    return TemplatePhase(
        template_version_id=record.id, phase_code_id=phase.phase_code_id, name=phase.name, sort_order=order,
        time_limit_kind=TimeLimitKind(phase.time_limit_kind), number_of_days=phase.number_of_days,
        day_basis=DayBasis(phase.day_basis), start_usually_set_by=BoundarySide(phase.start_usually_set_by),
        visibility=PhaseVisibilityEnum(phase.visibility), in_default_sequence=phase.in_default_sequence,
        is_intake=phase.is_intake, requires_overage_responsibility=phase.requires_overage_responsibility,
        shares_previous_time_limit=phase.shares_previous_time_limit,
        starts_after_day_zero=phase.starts_after_day_zero,
    )


def _event_row(record: WorkTemplateVersion, phase: TemplatePhase, event: tpl.Event, order: int) -> TemplateEvent:
    return TemplateEvent(
        template_version_id=record.id, template_phase_id=phase.id, key=event.key, name=event.name,
        event_type_id=event.event_type_id, event_category_id=event.event_category_id,
        event_position=EventPositionEnum(event.event_position), role=event.role,
        visibility=EventTemplateVisibilityEnum(event.visibility), anchor_point=AnchorPoint(event.anchor_point),
        offset_days=event.offset_days, number_of_days=event.number_of_days, multiple_days=event.multiple_days,
        repeatable=event.repeatable, sets_work_start=event.sets_work_start,
        sets_official_start=event.sets_official_start, sort_order=order,
    )


def _load_event(event: TemplateEvent, phase_codes: dict, keys: dict) -> tpl.Event:
    return tpl.Event(
        key=event.key, name=event.name, event_type_id=event.event_type_id,
        event_category_id=event.event_category_id, visibility=event.visibility.value,
        event_position=event.event_position.value, role=event.role,
        anchor_key=event.anchor.key if event.anchor else None, anchor_point=event.anchor_point.value,
        offset_days=event.offset_days, number_of_days=event.number_of_days, multiple_days=event.multiple_days,
        repeatable=event.repeatable, sets_work_start=event.sets_work_start,
        sets_official_start=event.sets_official_start, legacy_event_template_id=event.legacy_event_template_id,
        outcomes=[
            tpl.Outcome(name=outcome.name, effects=[
                tpl.Effect(
                    kind=effect.kind, target_phase_code_id=phase_codes.get(effect.target_template_phase_id),
                    target_event_key=keys.get(effect.target_template_event_id), params=dict(effect.params),
                )
                for effect in outcome.effects
            ])
            for outcome in event.outcomes
        ],
    )
