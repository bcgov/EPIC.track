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
"""Phase insights: each completed time limit, whether it went over, and whether an extension covered it."""
from collections import defaultdict
from typing import Dict, List, Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import contains_eager, joinedload

from api.models import PRIMARY_CATEGORIES, Event, EventConfiguration, WorkPhase, db
from api.models.event_template import EventPositionEnum
from api.models.phase_overage_responsibility import OverageResponsibilityEnum, PhaseOverageResponsibility
from api.models.work import Work, WorkStateEnum
from api.services.common_service import event_sort_key
from api.services.work_phase import WorkPhaseService, actual_date_at
from api.utils.helpers import filter_query_by_staff
from api.workplan.core.days import TIME_LIMIT_EXTENSION, TIME_LIMIT_RESUMPTION, TIME_LIMIT_SUSPENSION, limit_days
from api.workplan.shared_limits import closing_phase, limit_groups, limit_phases_by_work

_COUNTED_ROLES = (TIME_LIMIT_EXTENSION, TIME_LIMIT_SUSPENSION, TIME_LIMIT_RESUMPTION)
_RESPONSIBILITY_ORDER = {member.value: index for index, member in enumerate(OverageResponsibilityEnum)}


def phase_time_limits(staff_id: Optional[int] = None) -> List[dict]:
    """Every completed time limit that needs an overage responsibility, counted as the phase screens count it.

    A time limit is a phase, or the phases sharing one, listed once its closing phase is complete.
    """
    works = _works(staff_id)
    phases = limit_phases_by_work([work.id for work in works])
    limits = {work.id: _completed_limits(phases.get(work.id, [])) for work in works}
    member_ids = [phase.id for work_limits in limits.values() for sharing in work_limits for phase in sharing]
    events = _events(member_ids)
    responsibilities = _responsibilities(member_ids)
    return [_row(work, sharing, events, responsibilities) for work in works for sharing in limits[work.id]]


def _works(staff_id: Optional[int]) -> List[Work]:
    query = Work.query.options(
        joinedload(Work.work_type), joinedload(Work.ea_act), joinedload(Work.work_lead), joinedload(Work.eao_team),
    ).filter(Work.is_deleted.is_(False), Work.work_state != WorkStateEnum.WITHDRAWN)
    if staff_id:
        on_staff = filter_query_by_staff(db.session.query(Work.id), staff_id).subquery()
        query = query.filter(Work.id.in_(select(on_staff.c.id)))
    return sorted(query.all(), key=lambda work: (work.title or "", work.id))


def _events(phase_ids: List[int]) -> Dict[int, List[Event]]:
    """The START, END and clock milestones of each phase, in the order the phase screens sort them."""
    events = defaultdict(list)
    if not phase_ids:
        return events
    query = db.session.query(Event).join(
        EventConfiguration, Event.event_configuration_id == EventConfiguration.id,
    ).options(
        contains_eager(Event.event_configuration), joinedload(Event.act_section),
    ).filter(
        Event.is_active.is_(True), Event.is_deleted.is_(False), EventConfiguration.is_active.is_(True),
        EventConfiguration.work_phase_id.in_(phase_ids),
        EventConfiguration.event_category_id.in_([category.value for category in PRIMARY_CATEGORIES]),
        or_(EventConfiguration.event_position.in_([EventPositionEnum.START, EventPositionEnum.END]),
            EventConfiguration.role.in_(_COUNTED_ROLES)),
    )
    for event in query:
        events[event.event_configuration.work_phase_id].append(event)
    for found in events.values():
        found.sort(key=event_sort_key)
    return events


def _responsibilities(phase_ids: List[int]) -> Dict[int, List[PhaseOverageResponsibility]]:
    responsibilities = defaultdict(list)
    if not phase_ids:
        return responsibilities
    for responsibility in PhaseOverageResponsibility.query.filter(
        PhaseOverageResponsibility.work_phase_id.in_(phase_ids),
        PhaseOverageResponsibility.is_active.is_(True), PhaseOverageResponsibility.is_deleted.is_(False),
    ):
        responsibilities[responsibility.work_phase_id].append(responsibility)
    return responsibilities


def _completed_limits(work_phases: List[WorkPhase]) -> List[List[WorkPhase]]:
    """The work's time limits whose closing phase is complete and needs an overage responsibility."""
    return [sharing for sharing in limit_groups(work_phases) if _completed(closing_phase(sharing))]


def _completed(phase: WorkPhase) -> bool:
    return phase.is_active and phase.is_completed and phase.requires_overage_responsibility


def _row(work: Work, sharing: List[WorkPhase], events: Dict[int, List[Event]],
         responsibilities: Dict[int, List[PhaseOverageResponsibility]]) -> dict:
    active = [phase for phase in sharing if phase.is_active]
    days = limit_days(WorkPhaseService.limit_members(sharing, lambda phase: events.get(phase.id, [])))
    start = actual_date_at(events.get(active[0].id, []), EventPositionEnum.START)
    end = actual_date_at(events.get(active[-1].id, []), EventPositionEnum.END)
    parties = {r.responsibility.value for phase in sharing for r in responsibilities.get(phase.id, [])}
    extensions = [event for phase in sharing for event in events.get(phase.id, [])
                  if event.event_configuration.role == TIME_LIMIT_EXTENSION]
    return {
        "work_id": work.id,
        "work_title": work.title,
        "work_type_name": work.work_type.name if work.work_type else None,
        "ea_act_name": work.ea_act.name if work.ea_act else None,
        "work_lead_name": work.work_lead.full_name if work.work_lead else None,
        "eao_team_name": work.eao_team.name if work.eao_team else None,
        "work_is_active": work.is_active,
        "work_phase_ids": [phase.id for phase in active],
        "phase_name": " + ".join(phase.name for phase in active),
        "legislated": bool(active[-1].legislated),
        "start_date": start.isoformat() if start else None,
        "end_date": end.isoformat() if end else None,
        "year_closed": end.year if end else None,
        "time_limit": days.time_limit,
        "extension_days": days.extension_days,
        "awaiting_extension_days": days.pending_extension_days,
        "suspended_days": days.suspended_days,
        "time_allowed": days.time_allowed,
        "days_taken": days.days_taken,
        "days_over_limit": days.days_over_limit,
        "days_over_allowed": days.days_over,
        "status": days.limit_status,
        "responsibilities": sorted(parties, key=_RESPONSIBILITY_ORDER.get),
        "responsibility_notes": [phase.responsibility_notes for phase in sharing if phase.responsibility_notes],
        "extensions": [{
            "days": event.number_of_days,
            "actual_date": event.actual_date.date().isoformat() if event.actual_date else None,
            "act_section": event.act_section.name if event.act_section else None,
            "reason": event.reason,
        } for event in extensions],
    }
