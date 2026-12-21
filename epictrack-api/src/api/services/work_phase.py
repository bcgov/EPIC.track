# Copyright © 2019 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the 'License');
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an 'AS IS' BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Service to manage Work phases."""
import functools
from collections import defaultdict
from datetime import date, datetime, timezone
from operator import or_
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from api.insights.utils import get_days_left_subquery, get_days_taken_subquery, get_extension_days_subquery, get_suspended_days_subquery, get_total_days_subquery, get_work_subquery
from api.models.ea_act import EAAct
from api.models.phase_overage_responsibility import PhaseOverageResponsibility
from api.models import PhaseCode, WorkPhase, PRIMARY_CATEGORIES, db
from api.models.event import Event
from api.models.event_category import EventCategoryEnum
from api.models.staff_work_role import StaffWorkRole
from api.models.phase_code import PhaseVisibilityEnum
from api.models.event_template import EventPositionEnum
from api.services.task_template import TaskTemplateService
from api.services.phase_overage_responsibility_service import PhaseOverageResponsibilityService
from api.models.work import Work, WorkStateEnum
from api.models.phase_code import PhaseCode as Phase
from api.models.work_type import WorkType, WorkTypeEnum
from api.models.project import Project
from api.workplan.core.days import (
    TIME_LIMIT_EXTENSION, Milestone, PhaseDays, PhaseFacts, limit_end, phase_days, shared_days)
from api.workplan.shared_limits import limit_phases, sharing_phases
from api.workplan.engine import count_basis

from .common_service import event_compare_func
from sqlalchemy import func, and_


def actual_date_at(events: List[Event], position: EventPositionEnum) -> Optional[date]:
    """The actual date of the first milestone at this position that has one."""
    found = next(
        (e for e in events if e.event_configuration.event_position == position and e.actual_date is not None), None)
    return found.actual_date.date() if found else None


def date_at(events: List[Event], position: EventPositionEnum) -> Optional[date]:
    """The actual date of the first milestone at this position, else its planned date."""
    found = next((e for e in events if e.event_configuration.event_position == position), None)
    day = (found.actual_date or found.anticipated_date) if found else None
    return day.date() if day else None


class WorkPhaseService:  # pylint: disable=too-few-public-methods
    """Service to manage work phase related operations."""

    @classmethod
    def find_by_work_id(cls, work_id: int):
        """Find work phases by work id"""
        work_phases = (
            db.session.query(WorkPhase)
            .join(PhaseCode, WorkPhase.phase_id == PhaseCode.id)
            .filter(WorkPhase.work_id == work_id, WorkPhase.is_active.is_(True))
            .order_by(WorkPhase.id)
            .all()
        )
        return work_phases

    @classmethod
    def find_by_work_and_phase(cls, work_id: int, phase_id: int, event_service) -> WorkPhase:
        """Find the workphase status by work_id and work_phase id"""
        work_phases_dict = cls.find_work_phases_by_work_ids([work_id])[0]
        work_phase = cls.find_work_phase_status(work_id, phase_id, work_phases_dict.get(work_id, []), event_service)
        return work_phase

    @classmethod
    def get_template_upload_status(cls, work_phase_id: int) -> bool:
        """Check if template can be uploaded for given work phase"""
        result = {}
        work_phase = WorkPhase.find_by_id(work_phase_id)
        result["task_added"] = work_phase.task_added
        template_available = TaskTemplateService.check_template_exists(
            work_type_id=work_phase.work.work_type_id,
            phase_id=work_phase.phase_id,
            ea_act_id=work_phase.work.ea_act_id,
        )
        result["template_available"] = template_available
        return result

    @classmethod
    def find_current_work_phase(cls, work_id: int) -> WorkPhase:
        """Find the current work phase which is in progress"""
        work_phase = (
            db.session.query(WorkPhase)
            .filter(
                WorkPhase.work_id == work_id,
                WorkPhase.visibility == PhaseVisibilityEnum.REGULAR.value,
                WorkPhase.is_completed.is_(False),
            )
            .order_by(WorkPhase.sort_order)
            .first()
        )
        return work_phase

    @classmethod
    def find_work_phases_status(cls, work_id: int, event_service):
        """Return the work phases with additional information"""
        return WorkPhaseService.find_multiple_works_phases_status({work_id: None}, event_service).get(
            work_id, []
        )

    @classmethod
    def find_multiple_works_phases_status(
        cls, work_params_dict: Dict[str, Union[int, None]], event_service
    ) -> Dict[int, List[Dict[str, Any]]]:
        """Return a dictionary with work_id and its work phases with additional information."""
        result_dict = {}
        work_ids = list(work_params_dict.keys())

        work_phases_dict = cls.find_work_phases_by_work_ids(work_ids)[0]

        for work_id, _work_phase_id in work_params_dict.items():
            result_dict[work_id] = cls.find_work_phase_status(
                work_id, None, work_phases_dict.get(work_id, []), event_service
            )

        return result_dict

    @classmethod
    def find_work_phases_by_work_ids(cls, work_ids):
        """Query work phases for given work_ids."""
        work_phases_dict = (
            db.session.query(WorkPhase.work_id, WorkPhase)
            .join(PhaseCode, WorkPhase.phase_id == PhaseCode.id)
            .filter(
                WorkPhase.work_id.in_(work_ids),
                WorkPhase.is_deleted.is_(False),
                WorkPhase.visibility != PhaseVisibilityEnum.HIDDEN.value,
            )
            .order_by(WorkPhase.sort_order)
            .all()
        )
        total_work_phases = len(work_phases_dict)
        work_phases_dict = list(
            filter(lambda x: x[1].is_active is True, work_phases_dict)
        )
        result_dict = defaultdict(list)
        for work_id, work_phase in work_phases_dict:
            result_dict[work_id].append(work_phase)

        return result_dict, total_work_phases

    @classmethod
    def save_notes(cls, work_phase_id: int, notes: str) -> WorkPhase:
        """Save overage responsibility notes in the work phase."""
        work_phase = WorkPhase.find_by_id(work_phase_id)
        work_phase.responsibility_notes = notes
        work_phase.save()
        return work_phase

    @classmethod
    def find_work_phase_status(cls, work_id, work_phase_id, work_phases, event_service):
        """Find work phase status for the work Id.If work_phase_id is passed , only that phase is considered."""
        result = []
        events = event_service.find_events(work_id, event_categories=PRIMARY_CATEGORIES)
        counted = limit_phases(work_id)
        responsibilities = PhaseOverageResponsibilityService.find_by_work_id(work_id)
        awaiting_approval = bool(cls.extensions_awaiting_approval(events))
        last_phase_id = work_phases[-1].id if work_phases else None
        if work_phase_id is not None:
            work_phases = [wp for wp in work_phases if wp.id == work_phase_id]
        for work_phase in work_phases:
            result_item = {"work_phase": work_phase}
            work_phase_events = cls._filter_sort_events(events, work_phase)
            own = cls.phase_days(work_phase, work_phase_events)
            sharing = sharing_phases(work_phase, counted)
            days = cls.shared_limit_days(work_phase, own, sharing, events)
            sharing_ids = {phase.id for phase in sharing}
            shared_responsibilities = [r for r in responsibilities if r.work_phase_id in sharing_ids]
            result_item["total_number_of_days"] = days.time_allowed

            milestone_info = cls._get_milestone_information(work_phase_events)
            result_item = {**result_item, **milestone_info}

            result_item["days_left"] = days.days_left
            result_item["days_taken"] = days.days_taken
            # For the current phase, as if it ended today.
            result_item["extension_days_needed"] = days.extension_days_needed if work_phase.legislated else 0
            result_item["pending_extension_days"] = own.pending_extension_days
            result_item["days_over_limit"] = days.days_over_limit
            result_item["extension_days"] = days.extension_days
            result_item["awaiting_extension_days"] = days.pending_extension_days
            result_item["time_limit_ends"], result_item["planned_extension_days"] = (
                cls.time_limit_end(sharing, events, days.pending_extension_days)
                if work_phase.legislated else (None, 0))
            result_item["overage_responsibility_needed"] = cls.lacks_overage_responsibility(
                work_phase, days, shared_responsibilities)
            result_item["shares_time_limit_with"] = [
                phase.name for phase in sharing if phase.id != work_phase.id and phase.is_active]
            result_item["shared_time_limit"] = (
                sum(phase.number_of_days or 0 for phase in sharing) if len(sharing) > 1 else None)
            result_item["is_last_phase"] = work_phase.id == last_phase_id
            # Only the last phase says so: earlier phases can close with one awaiting approval.
            result_item["extension_awaiting_approval"] = result_item["is_last_phase"] and awaiting_approval
            result_item["overage_responsibility"] = shared_responsibilities
            result.append(result_item)
        return result

    @classmethod
    def _get_milestone_information(cls, work_phase_events):
        result = {}
        completed_milestone_events = [
            event for event in work_phase_events if event.actual_date
        ]
        result["current_milestone"] = (
            completed_milestone_events[-1].name if completed_milestone_events else None
        )

        remaining_milestone_events = [
            event for event in work_phase_events if event.actual_date is None
        ]
        next_milestone = (
            remaining_milestone_events[0] if remaining_milestone_events else None
        )
        end_milestone = next(
            (
                event
                for event in work_phase_events
                if event.event_position == EventPositionEnum.END.value
            ),
            None,
        )
        if next_milestone and end_milestone and next_milestone.id == end_milestone.id:
            if end_milestone.id == remaining_milestone_events[-1].id:
                next_milestone = end_milestone
            else:
                next_milestone = remaining_milestone_events[0]
        result["next_milestone"] = next_milestone.name if next_milestone else None
        result["next_milestone_date"] = (
            remaining_milestone_events[0].anticipated_date
            if remaining_milestone_events
            else None
        )
        result["end_milestone"] = end_milestone

        decision_milestones = cls._decision_milestones(work_phase_events)

        result["decision_milestone"] = (
            decision_milestones[-1].name if decision_milestones else None
        )
        result["decision"] = (
            decision_milestones[-1].outcome.name if decision_milestones and decision_milestones[-1].outcome else None
        )
        result["decision_milestone_date"] = (
            decision_milestones[-1].actual_date if decision_milestones else None
        )

        result["milestone_progress"] = cls._calculate_milestone_progress(
            work_phase_events
        )

        return result

    @classmethod
    def _calculate_milestone_progress(cls, work_phase_events):
        any_incomplete_phase = any(getattr(e.event_configuration.work_phase, 'is_completed', True) is False for e in work_phase_events)
        total_number_of_milestones = len(work_phase_events)
        completed_ones = sum(1 for x in work_phase_events if x.actual_date is not None)
        milestone_progress = (completed_ones / total_number_of_milestones) * 100
        # If all milestones are complete but the phase is not marked complete, cap progress at 90% so progress bar is not full
        if milestone_progress == 100 and any_incomplete_phase:
            milestone_progress = 90
        return milestone_progress

    @staticmethod
    def _decision_milestones(work_phase_events):
        """Completed decision milestones, in the order of the given events."""
        return [
            event
            for event in work_phase_events
            if event.event_configuration.event_category_id
            == EventCategoryEnum.DECISION.value
            and event.actual_date
        ]

    @classmethod
    def find_latest_decisions(cls, work_ids: List[int], event_service) -> Dict[int, Union[str, None]]:
        """Return the outcome of each work's latest decision, or None where it has none.

        Each phase's decision is the outcome of its last completed decision milestone, as in
        find_work_phases_status; the latest is the phase decision with the latest actual date.
        """
        work_phases_dict = cls.find_work_phases_by_work_ids(work_ids)[0]
        decisions = {}
        for work_id in work_ids:
            events = event_service.find_events(work_id, event_categories=[EventCategoryEnum.DECISION])
            latest = None
            for work_phase in work_phases_dict.get(work_id, []):
                decision_milestones = cls._decision_milestones(cls._filter_sort_events(events, work_phase))
                if not decision_milestones:
                    continue
                milestone = decision_milestones[-1]
                if not (milestone.outcome and milestone.outcome.name):
                    continue
                if latest is None or milestone.actual_date > latest.actual_date:
                    latest = milestone
            decisions[work_id] = latest.outcome.name if latest else None
        return decisions

    @classmethod
    def _filter_sort_events(cls, events, work_phase):
        work_phase_events = [
            x for x in events if x.event_configuration.work_phase_id == work_phase.id
        ]
        work_phase_events = sorted(
            work_phase_events, key=functools.cmp_to_key(event_compare_func)
        )
        return work_phase_events

    @classmethod
    def phase_days(cls, work_phase: WorkPhase, events: List[Event], end_date: datetime = None) -> Optional[PhaseDays]:
        """Count the phase's days from its primary-category events, or as if it ended on end_date.

        With end_date, it's None until the phase's START has an actual date.
        """
        start = actual_date_at(events, EventPositionEnum.START)
        is_current = work_phase.work.current_work_phase_id == work_phase.id and work_phase.is_completed is False
        if end_date is not None:
            if start is None:
                return None
            end = end_date.date()
        elif work_phase.is_completed or all(e.actual_date is not None for e in events):
            end = actual_date_at(events, EventPositionEnum.END)
            # A completed phase without both dates has taken no days.
            start = start if end is not None else None
        else:
            start, end = start or work_phase.start_date.date(), None
        planned_days = (
            (work_phase.end_date.date() - work_phase.start_date.date()).days
            if work_phase.start_date and work_phase.end_date else 0
        )
        facts = PhaseFacts(
            start=start, end=end, time_limit=work_phase.number_of_days, planned_days=planned_days,
            day_basis=count_basis(work_phase.day_basis.value), is_current=is_current,
            suspended_since=work_phase.suspended_date.date() if work_phase.is_suspended else None,
            milestones=cls._milestones(events),
        )
        return phase_days(facts, datetime.now(timezone.utc).date())

    @staticmethod
    def _milestones(events: List[Event]) -> List[Milestone]:
        return [Milestone(e.event_configuration.role, e.actual_date.date() if e.actual_date else None, e.number_of_days)
                for e in events]

    @classmethod
    def time_limit_end(cls, sharing: List[WorkPhase], events: List[Event], awaiting: int) -> Tuple[Optional[date], int]:
        """When the time limit ends, as the closing check counts it, and the extension days its planned end needs.

        The end is counted from the first phase sharing the limit that isn't complete, from its START's actual or
        planned date, as if each later phase starts the day after the one before. The days are to the last phase's
        END, actual or planned, less those awaiting approval.
        """
        active = [phase for phase in sharing if phase.is_active]
        if not active:
            return None, 0
        counting = next((phase for phase in active if not phase.is_completed), active[-1])
        phase_events = cls._filter_sort_events(events, counting)
        start = date_at(phase_events, EventPositionEnum.START)
        if start is None:
            return None, 0
        days = cls.shared_limit_days(counting, cls.phase_days(counting, phase_events), sharing, events)
        later = [count_basis(phase.day_basis.value) for phase in active[active.index(counting) + 1:]]
        ends = limit_end(start, days.time_allowed, count_basis(counting.day_basis.value),
                         cls._milestones(phase_events), later)
        end = date_at(cls._filter_sort_events(events, active[-1]), EventPositionEnum.END)
        return ends, max(0, (end - ends).days - awaiting) if end else 0

    @classmethod
    def shared_limit_days(cls, work_phase: WorkPhase, own: Optional[PhaseDays], sharing: List[WorkPhase],
                          events: List[Event]) -> Optional[PhaseDays]:
        """The phase's days against the time limit it shares with the rest of `sharing`, from the work's events."""
        if own is None or len(sharing) == 1:
            return own
        members = cls.limit_members(sharing, lambda phase: cls._filter_sort_events(events, phase), {work_phase.id: own})
        return shared_days(members, [phase.id for phase in sharing].index(work_phase.id))

    @classmethod
    def limit_members(cls, sharing: List[WorkPhase], phase_events: Callable[[WorkPhase], List[Event]],
                      counted: Optional[Dict[int, PhaseDays]] = None) -> List[Tuple[Optional[PhaseDays], int]]:
        """The sharing phases as `shared_days` and `limit_days` take them: each one's days, None if skipped, and limit.

        `phase_events` gives a phase's events in order; `counted` holds days already counted, by phase id.
        """
        counted = counted or {}
        return [
            (counted[phase.id] if phase.id in counted
             else cls.phase_days(phase, phase_events(phase)) if phase.is_active else None,
             phase.number_of_days or 0)
            for phase in sharing
        ]

    @staticmethod
    def extensions_awaiting_approval(events: List[Event]) -> List[Event]:
        """Time Limit Extensions with days but no actual date yet."""
        return [
            e for e in events
            if e.event_configuration.role == TIME_LIMIT_EXTENSION and e.actual_date is None and (e.number_of_days or 0) > 0
        ]

    @staticmethod
    def lacks_overage_responsibility(work_phase: WorkPhase, days: PhaseDays,
                                     responsibilities: Optional[List] = None) -> bool:
        """Over its original time limit, extended or not, a phase closing it needs a responsibility and has none yet.

        A shared limit's responsibility can be on any of its phases; pass them if already read.
        """
        if not (days.closes_limit and days.days_over_limit > 0 and work_phase.requires_overage_responsibility):
            return False
        if responsibilities is None:
            responsibilities = PhaseOverageResponsibilityService.find_by_work_phase_id(work_phase.id, is_deleted=False)
        return not responsibilities

    @classmethod
    def find_all_work_phases_with_additional_info(cls, staff_id: int = None, view_underage: bool = False) -> List[WorkPhase]:
        """Return all work phases.

        Work phase insights and overage/underage data.
        """
        work_subq = get_work_subquery()
        ext_subq = get_extension_days_subquery()
        sus_subq = get_suspended_days_subquery()
        total_days_subq = get_total_days_subquery(ext_subq)
        days_taken_subq = get_days_taken_subquery(sus_subq)
        days_left_subq = get_days_left_subquery(sus_subq, total_days_subq, work_subq, days_taken_subq)
        days_over_expr = days_taken_subq.c.days_taken - total_days_subq.c.total_days

        query = db.session.query(
            Work.id.label("work_id"),
            WorkPhase.id.label("work_phase_id"),
            Work.title.label("work_title"),
            Work.is_active.label("work_is_active"),
            WorkType.name.label("work_type_name"),
            WorkType.id.label("work_type_id"),
            Phase.name.label("phase_name"),
            Phase.id.label("phase_id"),
            # Legislated length with extensions
            (WorkPhase.number_of_days + func.coalesce(ext_subq.c.extension_days, 0)).label("legislated_length"),
            EAAct.name.label("ea_act_name"),
            WorkPhase.start_date.label("work_phase_start_date"),
            WorkPhase.end_date.label("work_phase_end_date"),
            total_days_subq.c.total_days.label("total_days"),
            days_taken_subq.c.days_taken.label("days_taken"),
            days_left_subq.c.days_left.label("days_left"),
            days_over_expr.label("days_over"),
            func.coalesce(
                func.array_agg(
                    PhaseOverageResponsibility.responsibility
                ).filter(
                    PhaseOverageResponsibility.responsibility.isnot(None),
                    PhaseOverageResponsibility.is_active.is_(True),
                    PhaseOverageResponsibility.is_deleted.is_(False)
                ),
                []
            ).label("phase_overage_responsibilities"),
        ).select_from(WorkPhase) \
         .join(Work, WorkPhase.work_id == Work.id) \
         .join(Phase, WorkPhase.phase_id == Phase.id) \
         .join(WorkType, Work.work_type_id == WorkType.id) \
         .join(Project, Work.project_id == Project.id) \
         .join(EAAct, Work.ea_act_id == EAAct.id) \
         .outerjoin(PhaseOverageResponsibility, PhaseOverageResponsibility.work_phase_id == WorkPhase.id)

        query = query \
            .outerjoin(ext_subq, ext_subq.c.work_phase_id == WorkPhase.id) \
            .outerjoin(total_days_subq, total_days_subq.c.work_phase_id == WorkPhase.id) \
            .outerjoin(days_taken_subq, days_taken_subq.c.work_phase_id == WorkPhase.id) \
            .outerjoin(days_left_subq, days_left_subq.c.work_phase_id == WorkPhase.id)

        query = query.filter(
            WorkPhase.is_active.is_(True),
            WorkPhase.is_deleted.is_(False),
            WorkPhase.is_completed.is_(True),  # Only show data for completed phases
            Work.work_state.not_in([WorkStateEnum.WITHDRAWN]),
            or_(
                WorkPhase.legislated.is_(True),
                and_(
                    or_(WorkType.id == WorkTypeEnum.AMENDMENT.value, WorkType.id == WorkTypeEnum.JOINT_COMPLEX_AMENDMENT.value),
                    WorkPhase.visibility == PhaseVisibilityEnum.REGULAR,
                ),
            ),
            days_over_expr < 0 if view_underage else days_over_expr > 0,
        )

        if staff_id:
            query = query.join(
                StaffWorkRole,
                and_(
                    StaffWorkRole.work_id == WorkPhase.work_id,
                    StaffWorkRole.is_active.is_(True),
                    StaffWorkRole.is_deleted.is_(False),
                    StaffWorkRole.staff_id == staff_id
                )
            )

        # Group by necessary fields to use aggregate functions like array_agg for PhaseOverageResponsibility
        query = query.group_by(
            Work.id,
            WorkPhase.id,
            Work.title,
            WorkType.name,
            WorkType.id,
            Phase.name,
            Phase.id,
            EAAct.name,
            WorkPhase.end_date,
            ext_subq.c.extension_days,
            total_days_subq.c.total_days,
            days_taken_subq.c.days_taken,
            days_left_subq.c.days_left
        ).order_by(Work.title)

        data = cls._serialize_work_phases(query)
        return data

    @classmethod
    def _serialize_work_phases(cls, query) -> List[dict]:
        """Serialize work phases from query result."""
        data = []
        for row in query.all():
            item = {
                "work_id": row.work_id,
                "work_type_id": row.work_type_id,
                "work_phase_id": row.work_phase_id,
                "work_title": row.work_title,
                "work_type_name": row.work_type_name,
                "phase_name": row.phase_name,
                "phase_id": row.phase_id,
                "work_phase_start_date": row.work_phase_start_date,
                "work_phase_end_date": row.work_phase_end_date,
                "ea_act_name": row.ea_act_name,
                "phase_overage_responsibilities": [p.value if hasattr(p, 'value') else p for p in row.phase_overage_responsibilities],
                "total_days": row.total_days,
                "days_taken": row.days_taken,
                "days_left": row.days_left,
                "legislated_length": row.legislated_length,
                "days_over": abs(row.days_over),
                "work_is_active": row.work_is_active,
            }
            data.append(item)
        return data
