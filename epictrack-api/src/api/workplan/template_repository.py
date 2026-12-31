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
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import sqlalchemy as sa

from api.models import (
    AnchorPoint, BoundarySide, DayBasis, PhaseCode, TemplateEvent, TemplateOutcome, TemplateOutcomeEffect,
    TemplatePhase, TimeLimitKind, WorkPhase, WorkTemplate, WorkTemplateVersion, WorkType, db)
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.phase_code import PhaseVisibilityEnum
from api.models.work_template import WorkTemplateVersionStatus
from api.workplan.core import template as tpl

NEW_PHASE_COLOR = "#6d7274"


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
    def find(template_id: int, version: int, lock: bool = False) -> Optional[WorkTemplateVersion]:
        """Return one version of a template, locked for the transaction if asked."""
        query = WorkTemplateVersion.query.filter_by(work_template_id=template_id, version=version)
        if lock:
            query = query.with_for_update().populate_existing()
        return query.one_or_none()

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
        _write_rows(record, version)
        db.session.expire(template, ["versions"])
        return record

    @staticmethod
    def save_draft(record: WorkTemplateVersion, version: tpl.Version, colors: Dict[int, str]) -> None:
        """Replace a draft's rows with the version's.

        A negative phase code is a new phase: it gets an inactive phase code, which its effects then target. The
        draft's own new codes follow their phases and go once the draft drops them.
        """
        template = record.work_template
        own = _own_new_codes(record)
        made = {}
        for order, phase in enumerate(version.phases, start=1):
            code = own.get(phase.phase_code_id)
            if phase.phase_code_id < 0:
                code = made[phase.phase_code_id] = PhaseCode(
                    work_type_id=template.work_type_id, ea_act_id=template.ea_act_id, is_active=False,
                    color=colors.get(phase.phase_code_id) or NEW_PHASE_COLOR)
                db.session.add(code)
            if code is not None:
                _follow_phase(code, phase, order)
        db.session.flush()
        version = _with_codes(version, {key: code.id for key, code in made.items()})
        _delete_rows(record)
        _write_rows(record, version)
        kept = {phase.phase_code_id for phase in version.phases}
        for code_id, code in own.items():
            if code_id not in kept:
                db.session.delete(code)
        record.updated_at = datetime.now(timezone.utc)
        db.session.flush()

    @staticmethod
    def delete_draft(record: WorkTemplateVersion) -> None:
        """Delete a draft, its rows and the phase codes only it used."""
        own = _own_new_codes(record)
        template = record.work_template
        _delete_rows(record)
        db.session.delete(record)
        for code in own.values():
            db.session.delete(code)
        db.session.flush()
        db.session.expire(template, ["versions"])


def _write_rows(record: WorkTemplateVersion, version: tpl.Version) -> None:
    """Write a version's rows. A reference to a phase or milestone the version doesn't have is written as none."""
    phases = {phase.phase_code_id: _phase_row(record, phase, order)
              for order, phase in enumerate(version.phases, start=1)}
    db.session.add_all(phases.values())
    db.session.flush()
    events = {event.key: _event_row(record, phases[phase.phase_code_id], event, order)
              for phase in version.phases for order, event in enumerate(phase.events, start=1)}
    db.session.add_all(events.values())
    db.session.flush()

    def row_id(rows, key):
        row = rows.get(key) if key is not None else None
        return row.id if row is not None else None

    for _, event in version.events():
        row = events[event.key]
        row.anchor_template_event_id = row_id(events, event.anchor_key)
        row.outcomes = [
            TemplateOutcome(name=outcome.name, sort_order=order, effects=[
                TemplateOutcomeEffect(
                    sort_order=effect_order, kind=effect.kind, params=dict(effect.params),
                    target_template_phase_id=row_id(phases, effect.target_phase_code_id),
                    target_template_event_id=row_id(events, effect.target_event_key),
                )
                for effect_order, effect in enumerate(outcome.effects, start=1)
            ])
            for order, outcome in enumerate(event.outcomes, start=1)
        ]
    db.session.flush()


def _delete_rows(record: WorkTemplateVersion) -> None:
    """Delete a version's rows. Only a draft's: works point at published versions' rows."""
    events = sa.select(TemplateEvent.id).where(TemplateEvent.template_version_id == record.id)
    outcomes = sa.select(TemplateOutcome.id).where(TemplateOutcome.template_event_id.in_(events))
    TemplateOutcomeEffect.query.filter(TemplateOutcomeEffect.template_outcome_id.in_(outcomes)).delete(
        synchronize_session=False)
    TemplateOutcome.query.filter(TemplateOutcome.id.in_(outcomes)).delete(synchronize_session=False)
    TemplateEvent.query.filter_by(template_version_id=record.id).delete(synchronize_session=False)
    TemplatePhase.query.filter_by(template_version_id=record.id).delete(synchronize_session=False)
    db.session.expire_all()


def _own_new_codes(record: WorkTemplateVersion) -> Dict[int, PhaseCode]:
    """The draft's new phases' codes: inactive until it's published, and in no other version or work."""
    ids = [phase.phase_code_id for phase in record.phases]
    elsewhere = {row.phase_code_id for row in TemplatePhase.query.filter(
        TemplatePhase.phase_code_id.in_(ids), TemplatePhase.template_version_id != record.id)}
    elsewhere |= {row.phase_id for row in WorkPhase.query.filter(WorkPhase.phase_id.in_(ids))}
    return {code.id: code for code in PhaseCode.query.filter(PhaseCode.id.in_(ids), PhaseCode.is_active.is_(False))
            if code.id not in elsewhere}


def _follow_phase(code: PhaseCode, phase: tpl.Phase, order: int) -> None:
    """Keep a new phase's code, and the legacy columns v1 reads, in step with the phase."""
    code.name, code.number_of_days, code.sort_order = phase.name, phase.number_of_days, order
    code.legislated = phase.time_limit_kind == tpl.LEGISLATED
    code.visibility, code.is_intake = PhaseVisibilityEnum(phase.visibility), phase.is_intake


def _with_codes(version: tpl.Version, codes: Dict[int, int]) -> tpl.Version:
    """The version with new phases' temporary keys replaced by their phase codes, effect targets included."""
    def code(key):
        return codes.get(key, key)

    return replace(version, phases=[
        replace(phase, phase_code_id=code(phase.phase_code_id), events=[
            replace(event, outcomes=[
                replace(outcome, effects=[
                    replace(effect, target_phase_code_id=code(effect.target_phase_code_id))
                    for effect in outcome.effects
                ])
                for outcome in event.outcomes
            ])
            for event in phase.events
        ])
        for phase in version.phases
    ])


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
