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
"""Service to manage Event."""
import copy
import functools
import re
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple
from flask import current_app

import pytz

from sqlalchemy import and_, extract, func, or_
from sqlalchemy.orm import contains_eager, joinedload

from api.actions.action_handler import ActionHandler
from api.models.dashboard_search_options import EventCalendarSearchOptions
from api.exceptions import ResourceNotFoundError, UnprocessableEntityError, UnprocessableEventError, UnprocessableEndEventError
from api.models import (
    PRIMARY_CATEGORIES,
    CalendarEvent,
    Event,
    EventCategoryEnum,
    EventConfiguration,
    EventTypeEnum,
    OutcomeConfiguration,
    OutcomeEffect,
    Work,
    WorkCalendarEvent,
    WorkPhase,
    WorkStateEnum,
    db,
)
from api.models.action import Action, ActionEnum
from api.models.action_configuration import ActionConfiguration
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.phase_code import PhaseCode, PhaseVisibilityEnum
from api.models.project import Project
from api.models.work import EndingWorkStateEnum
from api.models.work_type import WorkType
from api.schemas.response import EventResponseSchema
from api.services.interruption_kind import InterruptionKindService
from api.services.outcome_effect import OutcomeEffectService
from api.services.outcome_configuration import OutcomeConfigurationService
from api.services.phase_overage_responsibility_service import PhaseOverageResponsibilityService
from api.services.work_phase import WorkPhaseService, actual_date_at
from api.utils import demi_marks, util
from api.utils.constants import CANADA_TIMEZONE
from api.workplan.core.change import ChangeRefusedError, ChangeRequest, Changeset, plan_change
from api.workplan.core.days import PhaseDays
from api.workplan.core.effects import ADD_PHASES, SET_WORK_STATE, PlanEffect
from api.workplan.rules import get_rule_set
from api.workplan.core.work_plan import WorkPlan
from api.workplan.engine import runs_v2
from api.workplan.shared_limits import closing_phase, limit_phases, sharing_phases
from api.workplan.work_backfill import backfill_work
from api.workplan.work_plan_repository import NEW_MILESTONE, WorkPlanRepository
from api.application_constants import MIN_WORK_START_DATE

from ..utils.roles import Membership
from ..utils.roles import Role as KeycloakRole
from . import authorisation
from .event_configuration import EventConfigurationService
from .common_service import find_event_date, event_compare_func


@contextmanager
def _all_or_nothing():
    """A refusal after the save has started rolls back everything it wrote."""
    savepoint = db.session.begin_nested()
    try:
        yield
    except UnprocessableEntityError:
        savepoint.rollback()
        raise


def _day_basis(work_id: int):
    """The rule set's day basis for a phase an outcome adds to this work."""
    work = db.session.get(Work, work_id)
    return get_rule_set(db.session.get(WorkType, work.work_type_id).rule_set).default_day_basis


def _with_effects(work_id: int, effects: Optional[List[PlanEffect]]) -> dict:
    """A change request's effects, with the day basis for any phase they add."""
    return {"effects": effects or [], "day_basis": _day_basis(work_id) if effects else None}


def _in_phase(events: List[Event], phase_id: int) -> List[Event]:
    """The events in this phase, in the order given."""
    return [e for e in events if e.event_configuration.work_phase_id == phase_id]


# Withdrawn and terminated works end early rather than complete.
COMPLETING_STATES = (EndingWorkStateEnum.COMPLETED.value, EndingWorkStateEnum.CLOSED.value)


# The milestone roles that take an interruption kind, and what the user calls them.
_EXTENSION = "TIME_LIMIT_EXTENSION"
_SUSPENSION = "TIME_LIMIT_SUSPENSION"


# pylint:disable=not-callable, too-many-lines
class EventService:
    """Service to manage event related operations."""

    @classmethod
    def create_event(
        cls, data: dict, work_phase_id: int, push_events: bool, commit: bool = True
    ) -> Event:
        """Create milestone event"""
        current_work_phase = WorkPhase.find_by_id(work_phase_id)

        one_of_roles = (
            Membership.TEAM_MEMBER.value,
            KeycloakRole.CREATE.value,
        )
        authorisation.check_auth(
            one_of_roles=one_of_roles, work_id=current_work_phase.work_id
        )
        if runs_v2():
            return cls._create_event_from_plan(data, current_work_phase, push_events, commit)
        configuration = EventConfiguration.find_by_id(data.get("event_configuration_id"))
        cls._check_cause(configuration, data)

        all_work_events = cls.find_events(
            current_work_phase.work_id, None, PRIMARY_CATEGORIES
        )
        if data.get("actual_date") and cls._completes_work(configuration, current_work_phase, data.get("outcome_id")):
            cls._check_nothing_awaits_approval(all_work_events)
        data["work_id"] = current_work_phase.work_id
        event = Event(**data)
        event.flush()

        event = (
            db.session.query(Event)
            .options(joinedload(Event.event_configuration))
            .filter_by(id=event.id)
            .one()
        )
        if not current_app.config["SKIP_EVENT_LOGIC"]:
            cls._process_events(
                current_work_phase, event, all_work_events, push_events, None
            )
        cls._process_actions(event, data.get("outcome_id", None))
        cls._post_process_actions(event)

        # Find the last event in the current phase with actual_date set and END position
        last_event = next(
            (
                e
                for e in _in_phase(all_work_events, current_work_phase.id)
                if e.actual_date is not None
                and e.event_configuration.event_position.value == EventPositionEnum.END.value
            ),
            None,
        )
        if last_event:
            last_event = (
                db.session.query(Event)
                .options(joinedload(Event.work))
                .get(last_event.id)
            )

        all_work_phases = WorkPhase.find_by_params(
            {
                "work_id": current_work_phase.work_id,
                "visibility": PhaseVisibilityEnum.REGULAR.value,
            }
        )
        # Check if current phase is the last phase, current phase is not yet complete, last event exists that has actual date,
        # and no further extensions are required to complete the work phase.
        # This will occur when the end event for a legislated phase had an actual date entered but the work phase could not be completed as there
        # was remaining overage to deal with. In this case we check if the newly created event allows the work phase to be completed now.
        if (
            cls._is_last_phase(current_work_phase, all_work_phases)
            and current_work_phase.is_completed is False
            and last_event
            and cls._validate_no_extension_required_to_complete_work(
                last_event, current_work_phase, all_work_phases, throw_error=False
            )
        ):
            if not current_app.config["SKIP_EVENT_LOGIC"]:
                cls._process_events(
                    current_work_phase, last_event, all_work_events, push_events, None
                )
            cls._process_actions(last_event, last_event.outcome_id)
            cls._post_process_actions(last_event)

        if commit:
            db.session.commit()
        return event

    @classmethod
    def update_event(
        cls, data: dict, event_id: int, push_events: bool, commit: bool = True
    ) -> Event:
        """Update the event"""
        event = Event.find_by_id(event_id)
        if not event:
            raise ResourceNotFoundError("Event not found")
        event_old_data = event.as_dict_snapshot(recursive=False)
        current_work_phase = WorkPhase.find_by_id(
            event.event_configuration.work_phase_id
        )
        work_id = current_work_phase.work_id
        one_of_roles = (
            Membership.TEAM_MEMBER.value,
            KeycloakRole.EDIT.value,
        )
        authorisation.check_auth(
            one_of_roles=one_of_roles, work_id=work_id
        )
        all_work_events = cls.find_events(
            work_id, None, PRIMARY_CATEGORIES
        )
        if not event.is_active:
            raise UnprocessableEntityError("Event is inactive and cannot be updated")
        cls._check_cause(event.event_configuration, data, event)
        if runs_v2():
            return cls._update_event_from_plan(event, data, push_events, commit)

        if event.actual_date is None and data.get("actual_date"):
            completing = cls._completes_work(event.event_configuration, current_work_phase, data.get("outcome_id"))
            if event.event_position == EventPositionEnum.END.value:
                cls._check_phase_can_close(current_work_phase, all_work_events, data.get("actual_date"),
                                           completing=completing)
            elif completing:
                cls._check_nothing_awaits_approval(all_work_events)

        event = event.update(data, commit=False)

        all_work_phases = WorkPhase.find_by_params(
            {
                "work_id": work_id,
                "visibility": PhaseVisibilityEnum.REGULAR.value,
            }
        )

        all_work_phases = sorted(all_work_phases, key=lambda x: x.sort_order)

        # Do not process the date logic and actions if the event is already locked (has actual date entered) or an extension is required
        if not event_old_data.get("actual_date") and cls._validate_no_extension_required_to_complete_work(event, current_work_phase, all_work_phases, data.get("outcome_id"), throw_error=False):
            if not current_app.config["SKIP_EVENT_LOGIC"]:
                cls._process_events(
                    current_work_phase,
                    event,
                    all_work_events,
                    push_events,
                    event_old_data,
                )
            cls._process_actions(event, data.get("outcome_id", None))
            cls._post_process_actions(event, work_id)

        if commit:
            db.session.commit()

        return event

    @classmethod
    def _check_phase_can_close(cls, work_phase: WorkPhase, work_events: List[Event], end_date: datetime,
                               phases: Optional[List[WorkPhase]] = None, completing: bool = False) -> None:
        """Refuse an end date that the phase's overage rules don't allow."""
        refusal = cls._closing_refusal(work_phase, work_events, end_date, phases, completing)
        if refusal:
            raise UnprocessableEntityError(refusal)

    @classmethod
    def _check_nothing_awaits_approval(cls, work_events: List[Event]) -> None:
        """Refuse completing the work while an extension in it awaits approval."""
        refusal = cls._awaiting_refusal(work_events)
        if refusal:
            raise UnprocessableEntityError(refusal)

    @staticmethod
    def _awaiting_refusal(work_events: List[Event]) -> Optional[str]:
        """Why the work can't complete yet, if an extension in it awaits approval."""
        awaiting = WorkPhaseService.extensions_awaiting_approval(work_events)
        if not awaiting:
            return None
        listed = ", ".join(
            f"{e.number_of_days} day{'s' if e.number_of_days != 1 else ''} in {e.event_configuration.work_phase.name}"
            for e in awaiting)
        return (
            f"The work can't be completed while a Time Limit Extension is awaiting approval ({listed}). "
            "Enter its actual date once it's approved, or delete it if it was refused."
        )

    @classmethod
    def _closing_refusal(  # pylint: disable=too-many-arguments
            cls, work_phase: WorkPhase, work_events: List[Event], end_date: datetime,
            phases: Optional[List[WorkPhase]] = None, completing: bool = False) -> Optional[str]:
        """Over its time, a legislated phase needs extensions covering it (the law); over its original limit, a responsibility.

        An undated extension awaits approval and covers its days, but the work can't complete while one does.
        A time limit shared with earlier phases is checked when its last phase closes.
        """
        refusal = cls._awaiting_refusal(work_events) if completing else None
        if refusal:
            return refusal
        days = cls._limit_days(work_phase, work_events, end_date, phases)
        if days is None:
            current_app.logger.info("No start event found in the phase. Cannot calculate days taken or check overage responsibility.")
            return None
        if work_phase.legislated:
            needed = days.extension_days_needed
            if needed > 0:
                return (
                    "A legislated phase can't be completed over its time limit. Add a Time Limit Extension of "
                    f"at least {needed} day{'s' if needed != 1 else ''} first"
                    f"{'' if completing else ', dated or awaiting approval'}. It can have the same date as the end."
                )
        if WorkPhaseService.lacks_overage_responsibility(work_phase, days):
            return (
                "Cannot complete this phase over its time without an Overage Responsibility. "
                "Select a responsibility first."
            )
        return None

    @classmethod
    def _update_event_from_plan(cls, event: Event, data: dict, push_events: bool, commit: bool) -> Event:
        """Save a milestone's dates through the v2 planner, with everything they move."""
        dating = event.actual_date is None and data.get("actual_date") is not None
        if cls._is_correction(event, data):
            authorisation.check_auth(one_of_roles=(KeycloakRole.CORRECT_DATES.value,), work_id=event.work_id)
        effects, rows = WorkPlanRepository.outcome_effects(
            event.event_configuration_id, data.get("outcome_id")) if dating else ([], [])
        changes = None if current_app.config["SKIP_EVENT_LOGIC"] else cls._plan_change(
            event, data, push_events, effects)
        return cls._save_planned(event.work_id, changes, commit, lambda: event.update(data, commit=False),
                                 outcome=(effects, rows) if dating else None)

    @classmethod
    def _create_event_from_plan(cls, data: dict, work_phase: WorkPhase, push_events: bool, commit: bool) -> Event:
        """Add a milestone through the v2 planner, with the children dated from it."""
        configuration = cls._addable_configuration(data.get("event_configuration_id"), work_phase)
        cls._check_cause(configuration, data)
        dated = bool(data.get("actual_date"))
        effects, rows = WorkPlanRepository.outcome_effects(configuration.id, data.get("outcome_id")) if dated else ([], [])
        changes = None if current_app.config["SKIP_EVENT_LOGIC"] else cls._plan_addition(
            configuration, data, push_events, effects)
        data["work_id"] = work_phase.work_id

        def write():
            event = Event(**data)
            event.flush()
            return event
        return cls._save_planned(work_phase.work_id, changes, commit, write, adding=True,
                                 outcome=(effects, rows) if dated else None)

    @classmethod
    def _save_planned(  # pylint: disable=too-many-arguments
            cls, work_id: int, changes: Optional[Changeset], commit: bool,
            write: Callable[[], Optional[Event]] = lambda: None, adding: bool = False,
            outcome: Optional[Tuple[List[PlanEffect], List[OutcomeEffect]]] = None) -> Optional[Event]:
        """Check what the change closes, then write the milestone, the plan and its outcome together, or none of them.

        `write` saves the milestone's row; `adding` maps the planner's new milestone to it.
        """
        cls._check_phases_can_close(work_id, changes)
        overages = cls._overages(work_id, changes.recounted if changes else set())
        with _all_or_nothing():
            event = write()
            if changes is not None:
                WorkPlanRepository.save(work_id, changes, created={NEW_MILESTONE: event.id} if adding else None)
            cls._check_recounted(work_id, overages)
            if outcome is not None:
                cls._finish_outcome(event, *outcome, changes)
            cls._finish_recorded_starts(changes)
        if commit:
            db.session.commit()
        return event

    @staticmethod
    def _addable_configuration(configuration_id: int, work_phase: WorkPhase) -> EventConfiguration:
        """The configuration being added, if the add form would offer it for this phase."""
        configuration = EventConfiguration.find_by_id(configuration_id) if configuration_id else None
        if configuration is None or not configuration.is_active or configuration.work_phase_id != work_phase.id:
            raise UnprocessableEntityError("Choose a milestone from this phase.")
        if (configuration.event_position != EventPositionEnum.INTERMEDIATE
                or configuration.anchor_configuration_id is not None
                or configuration.visibility not in (EventTemplateVisibilityEnum.OPTIONAL,
                                                    EventTemplateVisibilityEnum.SUGGESTED)):
            raise UnprocessableEntityError(f"'{configuration.name}' can't be added to the phase.")
        if configuration.visibility == EventTemplateVisibilityEnum.SUGGESTED and Event.query.filter_by(
                event_configuration_id=configuration.id, is_active=True, is_deleted=False).first():
            raise UnprocessableEntityError(f"'{configuration.name}' is already in the phase.")
        return configuration

    @staticmethod
    def _check_cause(configuration: Optional[EventConfiguration], data: dict, event: Optional[Event] = None) -> None:
        """A kind given has to fit the milestone; under v2 a suspension or extension needs its cause.

        A dated suspension's is its kind; an added or dated extension's is its phase's Overage Responsibility.
        """
        if configuration is None:
            return
        if data.get("interruption_kind_id") is not None:
            InterruptionKindService.check_fits(data["interruption_kind_id"], configuration)
        dating = data.get("actual_date") and not (event and event.actual_date)
        if not runs_v2():
            return
        if configuration.role == _EXTENSION and (event is None or dating):
            if not PhaseOverageResponsibilityService.find_by_work_phase_id(configuration.work_phase_id,
                                                                           is_deleted=False):
                raise UnprocessableEntityError(
                    "Select the phase's Overage Responsibility before adding or dating a Time Limit Extension.")
        if configuration.role != _SUSPENSION or data.get("interruption_kind_id") is not None:
            return
        # The kind the save leaves: a request can clear the stored one.
        if "interruption_kind_id" not in data and event and event.interruption_kind_id is not None:
            return
        if dating:
            raise UnprocessableEntityError("Choose the kind of suspension before entering its actual date.")

    @classmethod
    def _check_phases_can_close(cls, work_id: int, changes: Optional[Changeset]) -> None:
        """Every phase a change completes has to pass the overage rules."""
        if changes is None or not changes.closed_phases:
            return
        work_events, phases = cls.find_events(work_id, None, PRIMARY_CATEGORIES), limit_phases(work_id)
        for phase_id, end_date in changes.closed_phases.items():
            cls._check_phase_can_close(
                WorkPhase.find_by_id(phase_id), work_events, datetime.combine(end_date, datetime.min.time()), phases,
                completing=changes.completes_work)

    @classmethod
    def _finish_outcome(cls, event: Event, effects: List[PlanEffect], rows: List[OutcomeEffect],
                        changes: Optional[Changeset]) -> None:
        """After the plan is saved: effects aimed at a phase the outcome added, then the work's own fields."""
        if changes is None and effects:
            # With the date logic off, or for a START another change recorded, the effects get a pass of their own.
            changes = cls._effects_pass(event, effects)
        if changes is not None:
            deferred = WorkPlanRepository.deferred_effects(event.work_id, rows)
            if deferred:
                cls._effects_pass(event, deferred)
            if changes.added_phases or changes.occurrences:
                WorkPlanRepository.refresh_effects(event.work_id)
        OutcomeEffectService.apply_work_fields(event, rows)
        event.effects_applied_at = datetime.now(pytz.utc)

    @classmethod
    def _finish_recorded_starts(cls, changes: Optional[Changeset]) -> None:
        """Run the outcome of each START the change recorded, as recording it directly does."""
        if changes is None or not changes.recorded_starts:
            return
        for start in Event.query.filter(Event.id.in_(changes.recorded_starts)).all():
            effects, rows = WorkPlanRepository.outcome_effects(start.event_configuration_id, start.outcome_id)
            cls._finish_outcome(start, effects, rows, None)

    @classmethod
    def _effects_pass(cls, event: Event, effects: List[PlanEffect]) -> Optional[Changeset]:
        """Plan and save the effects on their own, the milestone's dates as they are; None if it's outside the plan."""
        plan = WorkPlanRepository.load(event.work_id)
        if event.id not in plan.milestones:
            return None
        changes = cls._planned(plan, cls._as_it_is(plan, event.id, **_with_effects(event.work_id, effects)))
        cls._check_phases_can_close(event.work_id, changes)
        WorkPlanRepository.save(event.work_id, changes)
        cls._finish_recorded_starts(changes)
        return changes

    @classmethod
    def _plan_change(cls, event: Event, data: dict, push_events: bool,
                     effects: Optional[List[PlanEffect]] = None) -> Changeset:
        """Plan the change, or None for a milestone outside the work's sequence, which moves nothing else."""
        plan = WorkPlanRepository.load(event.work_id)
        if event.id not in plan.milestones:
            return None
        anticipated = data.get("anticipated_date") or event.anticipated_date or data.get("actual_date")
        actual = data.get("actual_date") if "actual_date" in data else event.actual_date
        request = ChangeRequest(
            milestone_id=event.id, anticipated=anticipated.date(), actual=actual.date() if actual else None,
            number_of_days=data.get("number_of_days", event.number_of_days) or 0, push=bool(push_events),
            correcting=cls._is_correction(event, data), **_with_effects(event.work_id, effects),
        )
        return cls._planned(plan, request)

    @staticmethod
    def _as_it_is(plan: WorkPlan, event_id: int, **change) -> ChangeRequest:
        """A request keeping the milestone's dates, for its effects or its delete."""
        milestone = plan.milestones[event_id]
        return ChangeRequest(milestone_id=event_id, anticipated=milestone.anticipated, actual=milestone.actual,
                             number_of_days=milestone.number_of_days, push=False, **change)

    @staticmethod
    def _is_correction(event: Event, data: dict) -> bool:
        """A change to a dated milestone's actual date, or to a dated extension's days."""
        if event.actual_date is None:
            return False
        actual = data.get("actual_date") if "actual_date" in data else event.actual_date
        if actual is None or actual.date() != event.actual_date.date():
            return True
        days = data.get("number_of_days", event.number_of_days) or 0
        return event.event_configuration.role == _EXTENSION and days != (event.number_of_days or 0)

    @classmethod
    def _overages(cls, work_id: int, phase_ids) -> Dict[int, int]:
        """Days over its time each completed phase is, by its recorded dates; a shared limit counts on its closing phase."""
        if not phase_ids:
            return {}
        work_events, phases = cls.find_events(work_id, None, PRIMARY_CATEGORIES), limit_phases(work_id)
        return {
            phase.id: cls._overage_days_if_ended(phase, work_events, end, phases) or 0
            for phase, end in cls._recorded_ends(work_events, phases, phase_ids)
        }

    @staticmethod
    def _recorded_ends(work_events: List[Event], phases: List[WorkPhase], phase_ids) -> List[Tuple[WorkPhase, datetime]]:
        """Each phase closing these phases' time limits, with its END's actual date; unended ones are left out."""
        closing = {}
        for phase_id in phase_ids:
            phase = closing_phase(sharing_phases(WorkPhase.find_by_id(phase_id), phases))
            closing[phase.id] = phase
        ends = []
        for phase in closing.values():
            end = actual_date_at(_in_phase(work_events, phase.id), EventPositionEnum.END)
            if end is not None:
                ends.append((phase, datetime.combine(end, datetime.min.time())))
        return ends

    @classmethod
    def _check_recounted(cls, work_id: int, before: Dict[int, int]) -> None:
        """A correction can't leave a completed phase further over its time than the overage rules allow."""
        if not before:
            return
        db.session.flush()
        work_events, phases = cls.find_events(work_id, None, PRIMARY_CATEGORIES), limit_phases(work_id)
        for phase, end in cls._recorded_ends(work_events, phases, before):
            if (cls._overage_days_if_ended(phase, work_events, end, phases) or 0) > max(before[phase.id], 0):
                cls._check_phase_can_close(phase, work_events, end, phases)

    @classmethod
    def _plan_addition(cls, configuration: EventConfiguration, data: dict, push_events: bool,
                       effects: Optional[List[PlanEffect]] = None) -> Changeset:
        """Plan adding a milestone from this configuration."""
        plan = WorkPlanRepository.load(configuration.work_phase.work_id)
        if all(phase.id != configuration.work_phase_id for phase in plan.phases):
            raise UnprocessableEntityError("Milestones can only be added to the work's active phases.")
        anticipated = data.get("anticipated_date") or data.get("actual_date")
        if anticipated is None:
            raise UnprocessableEntityError("Give the milestone a date.")
        actual = data.get("actual_date").date() if data.get("actual_date") else None
        addition = WorkPlanRepository.addition(
            configuration, data.get("name") or configuration.name, anticipated.date(), actual,
            data.get("number_of_days") or 0,
        )
        request = ChangeRequest(
            milestone_id=addition.milestone.id, anticipated=addition.milestone.anticipated, actual=actual,
            number_of_days=addition.milestone.number_of_days, push=bool(push_events), adding=addition,
            **_with_effects(plan.work_id, effects),
        )
        return cls._planned(plan, request)

    @staticmethod
    def _planned(plan: WorkPlan, request: ChangeRequest) -> Changeset:
        try:
            return plan_change(plan, request, datetime.now(CANADA_TIMEZONE).date())
        except ChangeRefusedError as error:
            raise UnprocessableEntityError(error.message) from error

    @classmethod
    def check_event(cls, data: dict, event_id: int = None):
        """Check to see if the event goes beyond the existing phase end dates"""
        result = {
            "subsequent_event_push_required": False,
            "phase_end_push_required": False,
            "days_pushed": 0,
            "extension_days_required": 0,
            "overage_responsibility_required": False,
            "completes_work": False,
            "extension_awaiting_approval": False,
        }
        if current_app.config["SKIP_EVENT_LOGIC"]:
            return result
        event_old_data = None
        if event_id:
            event = Event.find_by_id(event_id)
            event_old_data = event.as_dict(recursive=False)
        event_to_check = Event(**data)
        if event_id:
            event_to_check.event_configuration = event.event_configuration
        else:
            event_configuration = EventConfiguration.find_by_id(
                event_to_check.event_configuration_id
            )
            event_to_check.event_configuration = event_configuration
        current_work_phase = WorkPhase.find_by_id(
            event_to_check.event_configuration.work_phase_id
        )
        number_of_days_to_be_pushed = cls._get_number_of_days_to_be_pushed(
            event_to_check, event_old_data, current_work_phase
        )
        if runs_v2():
            result.update(cls._dry_run(event if event_id else None, data, current_work_phase))
        elif number_of_days_to_be_pushed != 0:
            all_work_events = cls.find_events(
                current_work_phase.work_id, None, PRIMARY_CATEGORIES
            )
            result = cls._validate_event_effect_on_dates(
                current_work_phase,
                event_to_check,
                all_work_events,
                number_of_days_to_be_pushed,
                event_old_data,
            )
            result["subsequent_event_push_required"] = True
            result["days_pushed"] = number_of_days_to_be_pushed
        result.update(cls._closing_needs(
            event_to_check, event_old_data, data.get("actual_date"), current_work_phase, data.get("outcome_id")))
        return result

    @classmethod
    def _dry_run(cls, event: Optional[Event], data: dict, work_phase: WorkPhase) -> dict:
        """What saving would do with and without the push, by the save's planner. A refusal is left to the save."""
        def plan(push: bool) -> Optional[Changeset]:
            try:
                if event is not None:
                    return cls._plan_change(event, data, push_events=push)
                configuration = cls._addable_configuration(data.get("event_configuration_id"), work_phase)
                return cls._plan_addition(configuration, data, push_events=push)
            except UnprocessableEntityError:
                return None

        pushed = plan(push=True)
        # Only the push may be refused: still offer it, so the save says why and the milestone can move alone.
        alone = plan(push=False) if pushed is None or pushed.asks_to_push else pushed
        changes = pushed if pushed is not None else alone
        if changes is None:
            return {}
        return {
            "subsequent_event_push_required": changes.asks_to_push,
            "phase_end_push_required": changes.past_deadline,
            "days_pushed": changes.days_moved,
            "phase_moves": cls._phase_moves(alone) if alone is not None else [],
            "phase_moves_with_push": cls._phase_moves(pushed) if pushed is not None and pushed.asks_to_push else [],
        }

    @staticmethod
    def _phase_moves(changes: Changeset) -> List[dict]:
        """Each phase whose START or END the change moves, in order, with what its dates were and become."""
        names = dict(db.session.query(WorkPhase.id, WorkPhase.name).filter(
            WorkPhase.id.in_(list(changes.boundaries_moved))).all()) if changes.boundaries_moved else {}
        return [
            {"work_phase_id": phase_id, "name": names.get(phase_id),
             **{f"{name}_{end}": day for name, days in moved.items() for end, day in zip(("from", "to"), days)}}
            for phase_id, moved in changes.boundaries_moved.items()
        ]

    @classmethod
    def _closing_needs(  # pylint: disable=too-many-arguments
            cls, event: Event, event_old_data: dict, actual_date, current_work_phase: WorkPhase,
            outcome_id: Optional[int] = None) -> dict:
        """What dating this milestone for the first time needs: whether it completes the work, and an END's overage."""
        needs = {"extension_days_required": 0, "overage_responsibility_required": False,
                 "completes_work": False, "extension_awaiting_approval": False}
        if (event_old_data or {}).get("actual_date") or not actual_date:
            return needs
        work_events = cls.find_events(current_work_phase.work_id, None, PRIMARY_CATEGORIES)
        if cls._completes_work(event.event_configuration, current_work_phase, outcome_id):
            needs["completes_work"] = True
            needs["extension_awaiting_approval"] = bool(WorkPhaseService.extensions_awaiting_approval(work_events))
        if event.event_position != EventPositionEnum.END.value:
            return needs
        days = cls._limit_days(current_work_phase, work_events, actual_date)
        if days is not None:
            needs["extension_days_required"] = days.extension_days_needed if current_work_phase.legislated else 0
            needs["overage_responsibility_required"] = WorkPhaseService.lacks_overage_responsibility(
                current_work_phase, days)
        return needs

    @staticmethod
    def _limit_days(work_phase: WorkPhase, work_events: List[Event], end_date,
                    phases: Optional[List[WorkPhase]] = None) -> Optional[PhaseDays]:
        """The phase's days if it ended on end_date, against the time limit it may share with other phases.

        Pass `phases` (limit_phases) if already read.
        """
        own = WorkPhaseService.phase_days(work_phase, _in_phase(work_events, work_phase.id), end_date)
        sharing = sharing_phases(work_phase, phases)
        if own is None or len(sharing) == 1:
            return own
        return WorkPhaseService.shared_limit_days(work_phase, own, sharing, work_events)

    @classmethod
    def _overage_days_if_ended(cls, work_phase: WorkPhase, work_events: List[Event], end_date,
                               phases: Optional[List[WorkPhase]] = None):
        """Days over its time the phase would be if it ended on end_date, or None until its START has happened."""
        days = cls._limit_days(work_phase, work_events, end_date, phases)
        return None if days is None else days.days_over

    @classmethod
    def _validate_event_effect_on_dates(
        cls,
        current_work_phase: WorkPhase,
        event: Event,
        all_work_events: List[Event],
        number_of_days_to_be_pushed: int,
        event_old_data: dict = None,
    ):
        # pylint: disable=too-many-arguments,too-many-locals
        """Validate the existing event to see which phase end date does it cause this event or any other event to go"""
        event_old_copy = Event(**event_old_data) if event_old_data else None
        result = {"phase_end_push_required": False}
        legislated_phase_end_push_can_happen = (
            event.event_configuration.event_position.value
            == EventPositionEnum.START.value
            or event.event_configuration.event_category_id
            in [
                EventCategoryEnum.EXTENSION.value,
                EventCategoryEnum.SUSPENSION.value,
            ]
        )
        if current_work_phase.legislated and not legislated_phase_end_push_can_happen:
            return result
        all_work_phases = WorkPhase.find_by_params(
            {"work_id": current_work_phase.work_id}
        )
        current_work_phase_index = util.find_index_in_array(
            all_work_phases, current_work_phase
        )
        current_event_index = cls.find_event_index(
            all_work_events, event_old_copy if event_old_copy else event, current_work_phase
        )
        work_phases_to_be_checked = [all_work_phases[current_work_phase_index]]
        if current_work_phase.legislated:
            phase_events = cls._find_work_phase_events(
                all_work_events, current_work_phase.id
            )
            if legislated_phase_end_push_can_happen:
                if find_event_date(event) >= current_work_phase.end_date:
                    end_event = next(
                        filter(
                            lambda x: x.event_configuration.event_position.value
                            == EventPositionEnum.END.value,
                            phase_events,
                        )
                    )
                    current_event_index = util.find_index_in_array(
                        phase_events, end_event
                    )
        for work_phase in work_phases_to_be_checked:
            phase_events_to_be_checked = cls._find_work_phase_events(
                all_work_events, work_phase.id
            )
            if current_work_phase.id == work_phase.id:
                phase_events_to_be_checked = phase_events_to_be_checked[
                    current_event_index:
                ]
                for each_event in phase_events_to_be_checked:
                    if each_event.id:
                        if each_event.actual_date:
                            each_event.actual_date = each_event.actual_date + timedelta(
                                days=number_of_days_to_be_pushed
                            )
                        elif each_event.anticipated_date:
                            each_event.anticipated_date = (
                                each_event.anticipated_date
                                + timedelta(days=number_of_days_to_be_pushed)
                            )
                    days_diff = (
                        work_phase.end_date.date()
                        - find_event_date(each_event).date()
                    ).days
                    if days_diff < 0:
                        result["phase_end_push_required"] = True
                        result["work_phase_to_be_exceeded"] = work_phase
                        result["event"] = each_event
                        return result
        return result

    @classmethod
    def find_all_calendar_events(
            cls,
            search_options: EventCalendarSearchOptions):
        """Fetch all events for all works."""
        works, _ = Work.fetch_all_works_by_calendar_search_criteria(search_options)
        work_ids = [work.id for work in works]
        work_events, _ = Event.fetch_all_events_by_calendar_search_criteria(work_ids, search_options)

        serialized = [cls._serialize_event(event) for event in work_events]

        return {"items": serialized, "total": len(serialized)}

    @staticmethod
    def _serialize_event(event: Event) -> Dict:
        """Serialize the event info."""
        return {
            "work_name": event.work.title if event.work else None,
            "work_id": event.work_id if event.work else None,
            "phase_name": event.event_configuration.work_phase.name if event.event_configuration and event.event_configuration.work_phase else None,
            "phase_id": event.event_configuration.work_phase_id if event.event_configuration else None,
            "event": EventResponseSchema(many=False).dump(event),
        }

    @classmethod
    def find_milestone_event(cls, event_id: int) -> Event:
        """Get the milestone event"""
        one_of_roles = (
            KeycloakRole.VIEW.value,
        )
        authorisation.check_auth(one_of_roles=one_of_roles)
        m_event = Event.find_by_id(event_id)
        if not m_event or not m_event.is_active:
            raise ResourceNotFoundError("Milestone event either not found or inactive")
        return m_event

    @classmethod
    def find_milestone_progress_by_work_phase_id(cls, work_phase_id: int) -> float:
        """Find the percentage of milestone events completed for given work_id"""
        one_of_roles = (
            KeycloakRole.VIEW.value,
        )
        authorisation.check_auth(one_of_roles=one_of_roles)
        events_query = Event.query.join(
            EventConfiguration,
            and_(
                Event.event_configuration_id == EventConfiguration.id,
                EventConfiguration.work_phase_id == work_phase_id,
                EventConfiguration.parent_id.is_(None),
            ),
        )
        events_total = events_query.count()
        events_completed = events_query.filter(Event.actual_date.is_not(None)).count()
        return (events_completed / events_total) * 100

    @classmethod
    def find_milestone_events_by_work_phase(cls, work_phase_id: int):
        """Find all milestone events by work id and phase id"""
        return Event.find_milestone_events_by_work_phase(work_phase_id)

    @classmethod
    def _process_events(
        cls,
        current_work_phase: WorkPhase,
        event: Event,
        all_work_events: List[Event],
        push_events: bool,
        event_old_data: Event = None,
    ) -> None:
        # pylint: disable=too-many-arguments
        """Process the event date logic"""
        all_work_phases = WorkPhase.find_by_params(
            {
                "work_id": current_work_phase.work_id,
                "visibility": PhaseVisibilityEnum.REGULAR.value,
            }
        )
        all_work_phases = sorted(all_work_phases, key=lambda x: x.sort_order)
        current_work_phase_index = util.find_index_in_array(
            all_work_phases, current_work_phase
        )
        cls._validate_dates(event, current_work_phase, all_work_phases)
        cls._validate_no_extension_required_to_complete_work(event, current_work_phase, all_work_phases, event.outcome_id)
        cls._previous_event_actual_date_rule(
            all_work_events, all_work_phases, current_work_phase_index, event, event_old_data
        )
        cls._handle_work_start_date_for_start_event_start_phase(
            event, current_work_phase_index
        )
        number_of_days_to_be_pushed = cls._get_number_of_days_to_be_pushed(
            event, event_old_data, current_work_phase
        )
        cls._handle_work_phase_for_end_phase_end_event(
            all_work_phases, current_work_phase_index, event, current_work_phase
        )
        cls._handle_end_event_date_when_start_event_changed(
            current_work_phase,
            event,
            all_work_events,
            number_of_days_to_be_pushed,
            push_events,
        )
        cls._handle_work_phase_for_start_event(
            event, current_work_phase, number_of_days_to_be_pushed, push_events
        )
        cls._handle_work_phase_for_suspension(event, current_work_phase)
        cls._handle_work_phase_for_resumption(
            event, current_work_phase, number_of_days_to_be_pushed
        )
        cls._handle_work_phase_for_extension_without_push_events(
            event, current_work_phase, push_events, number_of_days_to_be_pushed
        )
        if number_of_days_to_be_pushed != 0 and push_events:
            cls._push_subsequent_events(
                event,
                all_work_phases,
                all_work_events,
                current_work_phase_index,
                current_work_phase,
                number_of_days_to_be_pushed,
                event_old_data,
            )
        else:
            all_work_event_configurations = (
                EventConfigurationService.find_all_configurations_by_work(event.work_id)
            )
            cls._handle_child_events(all_work_event_configurations, event)

    @classmethod
    def _push_subsequent_events(
        cls,
        event: Event,
        all_work_phases: List[WorkPhase],
        all_work_events: List[Event],
        current_work_phase_index: int,
        current_work_phase: WorkPhase,
        number_of_days_to_be_pushed: int,
        event_old_data: dict = None,
    ):
        # pylint: disable=too-many-arguments
        """Push the subsequent events or phases if push_events flag is set"""
        event_old_copy = Event(**event_old_data) if event_old_data else None
        all_work_event_configurations = (
            EventConfigurationService.find_all_configurations_by_work(event.work_id)
        )

        cls._handle_child_events(all_work_event_configurations, event)

        # At this point, all_work_events includes the updated event's new dates,
        # temporarily restore the updated event's old values to get the original index
        if event_old_copy:
            new_anticipated_date = event.anticipated_date
            new_actual_date = event.actual_date

            # Temporarily restore old values to find the correct index for push calculation
            event.anticipated_date = event_old_copy.anticipated_date
            event.actual_date = event_old_copy.actual_date

        current_event_index = cls.find_event_index(
            all_work_events, event, current_work_phase
        )

        current_future_work_phases = all_work_phases[current_work_phase_index:]
        # if the phase is legislated, only start event, extension or suspension can push
        # all the subsequent events in all the subsequent phases
        if current_work_phase.legislated:
            phase_events = cls._find_work_phase_events(
                all_work_events, current_work_phase.id
            )
            if (
                event.event_configuration.event_position.value
                == EventPositionEnum.START.value
                or event.event_configuration.event_position.value
                == EventPositionEnum.END.value
                or event.event_configuration.event_category_id
                in [
                    EventCategoryEnum.EXTENSION.value,
                    EventCategoryEnum.SUSPENSION.value,
                ]
            ):
                end_event_index = None
                if event.event_configuration.event_category_id in [
                    EventCategoryEnum.EXTENSION.value,
                    EventCategoryEnum.SUSPENSION.value,
                ]:
                    end_event = next(
                        filter(
                            lambda x: x.event_configuration.event_position.value
                            == EventPositionEnum.END.value,
                            phase_events,
                        )
                    )
                    end_event_index = util.find_index_in_array(phase_events, end_event)
                    # In this case, we will be extending the end event as well
                    # Index is decremented by one to include the end event also to be pushed
                    if end_event_index > 0:
                        end_event_index = end_event_index - 1
                cls._push_work_phases(
                    current_future_work_phases,
                    all_work_events,
                    all_work_event_configurations,
                    number_of_days_to_be_pushed,
                    event,
                    current_work_phase,
                    end_event_index if end_event_index else current_event_index,
                )
            else:
                phase_events = list(
                    filter(
                        lambda x: x.event_configuration.event_position.value
                        != EventPositionEnum.END.value,
                        phase_events,
                    )
                )
                cls._push_events(
                    phase_events[current_event_index:],
                    number_of_days_to_be_pushed,
                    event,
                    all_work_event_configurations,
                )
        if not current_work_phase.legislated:
            cls._push_work_phases(
                current_future_work_phases,
                all_work_events,
                all_work_event_configurations,
                number_of_days_to_be_pushed,
                event,
                current_work_phase,
                current_event_index,
            )
        # Restore the updated date values after pushing subsequent events/phases
        if event_old_copy:
            event.anticipated_date = new_anticipated_date
            event.actual_date = new_actual_date

    @classmethod
    def _validate_dates(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        all_work_phases: List[WorkPhase],
    ):
        """Perform date validations for the min and max dates for events"""
        if event.actual_date:
            actual_min_date = cls._find_actual_date_min(
                event, current_work_phase, all_work_phases
            )
            if event.actual_date.date() < actual_min_date.date():
                raise UnprocessableEntityError(
                    f"Actual date should be greater than {actual_min_date}"
                )
        if not event.actual_date:
            anticipated_min_date = cls._find_anticipated_date_min(
                event, current_work_phase, all_work_phases
            )
            if event.anticipated_date < anticipated_min_date:
                raise UnprocessableEntityError(
                    f"Anticipdated date should be greater than {anticipated_min_date}"
                )

    @classmethod
    def _find_anticipated_date_min(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        all_work_phases: List[WorkPhase],
    ):
        """Return the min date of anticipated date"""
        anticipated_date_min = (
            datetime.strptime(MIN_WORK_START_DATE, "%Y-%m-%d").replace(tzinfo=pytz.utc)
            if cls._is_start_event(event)
            and cls._is_start_phase(current_work_phase, all_work_phases)
            else current_work_phase.work.start_date
        )
        return anticipated_date_min

    @classmethod
    def _find_actual_date_min(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        all_work_phases: List[WorkPhase],
    ):
        """Return the min date of actual date"""
        actual_date_min = (
            datetime.strptime(MIN_WORK_START_DATE, "%Y-%m-%d").replace(tzinfo=pytz.utc)
            if cls._is_start_event(event)
            and cls._is_start_phase(current_work_phase, all_work_phases)
            else current_work_phase.start_date
        )
        return actual_date_min

    @classmethod
    def _is_start_event(cls, event):
        """Return true if the given event is start event"""
        return (
            event.event_configuration.event_position.value
            == EventPositionEnum.START.value
        )

    @classmethod
    def _is_start_phase(
        cls, current_work_phase: WorkPhase, all_work_phases: List[WorkPhase]
    ):
        """Return true if the current phase is start phase"""
        return all_work_phases[0].id == current_work_phase.id

    @classmethod
    def _is_last_phase(
        cls, current_work_phase: WorkPhase, all_work_phases: List[WorkPhase]
    ):
        """Return true if the current phase is the last phase"""
        return bool(all_work_phases) and all_work_phases[-1].id == current_work_phase.id

    @classmethod
    def _completes_work(cls, configuration: Optional[EventConfiguration], work_phase: WorkPhase,
                        outcome_id: Optional[int]) -> bool:
        """Whether dating this milestone completes the work, as v2's planner finds.

        Its outcome sets the work Completed or Closed, from any phase, or it's the last phase's END and its outcome
        adds no phase. Withdrawing or terminating isn't completing it.
        """
        if configuration is None:
            return False
        actions = cls._outcome_actions(configuration.id, outcome_id)
        effects = cls._outcome_effects(configuration.id, outcome_id)
        if any(action.action_id == ActionEnum.SET_WORK_STATE.value
               and (action.additional_params or {}).get("work_state") in COMPLETING_STATES for action in actions) or any(
                   effect.kind == SET_WORK_STATE and (effect.params or {}).get("work_state") in COMPLETING_STATES
                   for effect in effects):
            return True
        if getattr(configuration.event_position, "value", configuration.event_position) != EventPositionEnum.END.value:
            return False
        phases = sorted(
            WorkPhase.find_by_params({"work_id": work_phase.work_id, "visibility": PhaseVisibilityEnum.REGULAR.value}),
            key=lambda phase: phase.sort_order)
        return cls._is_last_phase(work_phase, phases) and not cls._adds_a_phase(actions, effects)

    @classmethod
    def _will_action_add_a_phase(cls, event: Event, outcome_id: int = None) -> bool:
        """Determine if processing the event's actions will add an upcoming phase

        If processing this event's action will add a phase, this current phase
        is not the last phase.
        """
        # Actions won't run without an actual_date
        if not event.actual_date:
            return False
        return cls._outcome_adds_a_phase(event.event_configuration_id, outcome_id)

    @classmethod
    def _outcome_adds_a_phase(cls, event_configuration_id: int, outcome_id: Optional[int] = None) -> bool:
        """Whether the outcome, or the configuration's first if none is chosen, adds a phase."""
        return cls._adds_a_phase(cls._outcome_actions(event_configuration_id, outcome_id),
                                 cls._outcome_effects(event_configuration_id, outcome_id))

    @staticmethod
    def _adds_a_phase(actions: List[ActionConfiguration], effects: List[OutcomeEffect]) -> bool:
        # A later template version's works have effects and no actions.
        return any(action.action_id == ActionEnum.ADD_PHASE.value for action in actions) or any(
            effect.kind == ADD_PHASES for effect in effects)

    @staticmethod
    def _chosen_outcome_id(event_configuration_id: int, outcome_id: Optional[int]) -> Optional[int]:
        if outcome_id is not None:
            return outcome_id
        outcomes = OutcomeConfigurationService.find_by_configuration_id(event_configuration_id)
        return outcomes[0].id if outcomes and outcomes[0] is not None else None

    @classmethod
    def _outcome_effects(cls, event_configuration_id: int, outcome_id: Optional[int] = None) -> List[OutcomeEffect]:
        """The active effects of the outcome, or of the configuration's first if none is chosen."""
        outcome_id = cls._chosen_outcome_id(event_configuration_id, outcome_id)
        if outcome_id is None:
            return []
        return (
            db.session.query(OutcomeEffect)
            .join(OutcomeConfiguration, OutcomeEffect.outcome_configuration_id == OutcomeConfiguration.id)
            .filter(
                OutcomeConfiguration.event_configuration_id == event_configuration_id,
                OutcomeEffect.outcome_configuration_id == outcome_id,
                OutcomeEffect.is_active.is_(True),
                OutcomeEffect.is_deleted.is_(False),
            )
            .all()
        )

    @classmethod
    def _outcome_actions(cls, event_configuration_id: int, outcome_id: Optional[int] = None) -> List[ActionConfiguration]:
        """The active actions of the outcome, or of the configuration's first if none is chosen."""
        outcome_id = cls._chosen_outcome_id(event_configuration_id, outcome_id)
        if outcome_id is None:
            return []
        return (
            db.session.query(ActionConfiguration)
            .join(OutcomeConfiguration, ActionConfiguration.outcome_configuration_id == OutcomeConfiguration.id)
            .filter(
                OutcomeConfiguration.event_configuration_id == event_configuration_id,
                ActionConfiguration.outcome_configuration_id == outcome_id,
                ActionConfiguration.is_active.is_(True),
                ActionConfiguration.is_deleted.is_(False),
            )
            .all()
        )

    @classmethod
    def _validate_no_extension_required_to_complete_work( # pylint: disable=too-many-arguments
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        all_work_phases: List[WorkPhase],
        outcome_id: int = None,
        throw_error: bool = True,
    ):
        """The last phase completes the work once its own overage rules allow its end date."""
        if not cls._is_last_phase(current_work_phase, all_work_phases) or cls._will_action_add_a_phase(event, outcome_id): # not last phase
            return True
        if event.event_configuration.event_position.value != EventPositionEnum.END.value: # not end event
            return True
        if not event.actual_date: # event is not completed
            return True
        work_events = cls.find_events(event.work_id, None, PRIMARY_CATEGORIES)
        refusal = cls._closing_refusal(current_work_phase, work_events, event.actual_date, completing=True)
        if refusal is None:
            return True
        if throw_error:
            raise UnprocessableEntityError(refusal)
        return False

    @classmethod
    def _handle_work_phase_for_start_event(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        number_of_days_to_be_pushed: int,
        push_events: bool,
    ) -> None:
        """Update the work phase's start and end date if the start event's date changed"""
        if event.event_position == EventPositionEnum.START.value:
            current_work_phase.start_date = find_event_date(event)
            # Adjust the phase end date when START event's date changed in a legislated phase
            # This section executes if the user opt not to push the events
            if current_work_phase.legislated and not push_events:
                current_work_phase.end_date = current_work_phase.end_date + timedelta(
                    days=number_of_days_to_be_pushed
                )

    @classmethod
    def _handle_work_start_date_for_start_event_start_phase(
        cls, event: Event, current_phase_index: int
    ):
        """Update the work start date to the event's actual if the event is start event and the phase is start phase"""
        if (
            event.actual_date
            and event.event_position == EventPositionEnum.START.value
            and current_phase_index == 0
        ):
            work = event.work
            work.start_date = event.actual_date

    @classmethod
    def _handle_end_event_date_when_start_event_changed(
        cls,
        current_work_phase: WorkPhase,
        event: Event,
        all_work_events: List[Event],
        number_of_days_to_be_pushed: int,
        push_events: bool,
    ):
        # pylint: disable=too-many-arguments
        """END event date change according to start event when the no-push subsequent events requested"""
        # In legislated phases, when the START event date changes and push_events=False,
        # shift the END event by the same delta to preserve the total phase duration.

        if (
            current_work_phase.legislated
            and event.event_position == EventPositionEnum.START.value
            and not push_events
        ):
            phase_events = cls._find_work_phase_events(
                all_work_events, event.event_configuration.work_phase_id
            )
            end_event = next(
                (
                    phase_event
                    for phase_event in phase_events
                    if phase_event.event_position == EventPositionEnum.END.value
                ),
                None,
            )
            end_event.anticipated_date += timedelta(days=number_of_days_to_be_pushed)

    @classmethod
    def _handle_work_phase_for_suspension(
        cls, event: Event, current_work_phase: WorkPhase
    ) -> None:
        """Update the work phase if the phase is suspended"""
        if (
            event.event_configuration.event_type_id
            == EventTypeEnum.TIME_LIMIT_SUSPENSION.value
            and event.actual_date
        ):
            current_work_phase.suspended_date = event.actual_date
            current_work_phase.is_suspended = True

    @classmethod
    def _handle_work_phase_for_resumption(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        number_of_days_to_be_pushed: int,
    ) -> None:
        """Update the work phase if the phase is resumed"""
        if (
            event.event_configuration.event_type_id
            == EventTypeEnum.TIME_LIMIT_RESUMPTION.value
            and event.actual_date
        ):
            event.number_of_days = number_of_days_to_be_pushed
            current_work_phase.is_suspended = False

    @classmethod
    def _handle_work_phase_for_end_phase_end_event(
        cls,
        all_work_phases: List[WorkPhase],
        current_work_phase_index: int,
        event: Event,
        current_work_phase: WorkPhase,
    ) -> None:
        """Mark the current work phase complete and set the next work phase as the current one in the work"""
        if (
            event.actual_date
            and event.event_configuration.event_position.value
            == EventPositionEnum.END.value
        ):
            current_work_phase.is_completed = True
            current_work_phase.end_date = event.actual_date

            work: Work = Work.find_by_id(current_work_phase.work_id)
            if current_work_phase_index == len(all_work_phases) - 1:
                work.work_state = WorkStateEnum.COMPLETED
            else:
                work.current_work_phase_id = all_work_phases[
                    current_work_phase_index + 1
                ].id

    @classmethod
    def _handle_work_phase_for_extension_without_push_events(
        cls,
        event: Event,
        current_work_phase: WorkPhase,
        push_events: bool,
        number_of_days_to_be_pushed: int,
    ) -> None:
        """Update the work phase for extension with actual date and push events option as false"""
        if (
            event.event_configuration.event_category_id
            == EventCategoryEnum.EXTENSION.value
            and event.actual_date
            and not push_events
        ):
            current_work_phase.end_date = current_work_phase.end_date + timedelta(
                days=number_of_days_to_be_pushed
            )

    @classmethod
    def find_event_index(
        cls, all_work_events: List[Event], event: Event, current_work_phase: WorkPhase
    ):
        """Find the index of given event in the list of existing events"""
        all_phase_events = cls._find_work_phase_events(all_work_events, current_work_phase.id)
        event_index_if_existing = cls._find_event_index_in_array(
            all_phase_events, event
        )
        if event_index_if_existing != -1:
            return event_index_if_existing
        copy_of_all_phase_events: List[Event] = copy.copy(all_phase_events)
        copy_of_all_phase_events.append(event)
        copy_of_all_phase_events = sorted(
            copy_of_all_phase_events,
            key=functools.cmp_to_key(event_compare_func),
        )
        return cls._find_event_index_in_array(copy_of_all_phase_events, event)

    @classmethod
    def _find_event_index_in_array(cls, events: List[Event], event_to_find: Event):
        """Find the index of the event in the given array"""
        index = -1
        for i, event in enumerate(events):
            if event.id == event_to_find.id:
                index = i
                break
        return index

    @classmethod
    def _get_number_of_days_to_be_pushed(
        cls, event: Event, event_old_data: dict, current_work_phase: WorkPhase
    ) -> int:
        # pylint: disable=too-many-return-statements
        """Returns the number of days to be pushed"""
        event_old_copy = Event(**event_old_data) if event_old_data else None
        delta = (
            (
                find_event_date(event).date()
                - find_event_date(event_old_copy).date()
            ).days
            if event_old_copy
            else 0
        )  # used to have the difference
        number_of_days = event.number_of_days
        if (
            event.event_configuration.event_category_id
            == EventCategoryEnum.EXTENSION.value
        ):
            # Nothing to push until it's dated, nor once its phase is complete: then it only adds to the time allowed.
            return 0 if not event.actual_date or current_work_phase.is_completed else event.number_of_days
        if (
            event.event_configuration.event_category_id
            == EventCategoryEnum.SUSPENSION.value
            and event.event_configuration.event_type_id
            == EventTypeEnum.TIME_LIMIT_SUSPENSION.value
        ):
            # always return 0 as suspension does not push the number of days
            return 0
        if (
            event.event_configuration.event_category_id
            == EventCategoryEnum.SUSPENSION.value
            and event.event_configuration.event_type_id
            == EventTypeEnum.TIME_LIMIT_RESUMPTION.value
        ):
            if event.actual_date:
                return (event.actual_date - current_work_phase.suspended_date).days
            return 0
        if event.event_configuration.multiple_days and event_old_copy:
            number_of_days = (
                (event.number_of_days - event_old_copy.number_of_days)
                if event_old_copy
                else event.number_of_days
            )
            return number_of_days + delta
        return delta

    @classmethod
    def _push_events(
        cls,
        phase_events: List[Event],
        number_of_days_to_be_pushed: int,
        event: Event,
        all_work_event_configurations: List[EventConfiguration],
    ) -> None:
        """Push events the given number of days"""
        for event_to_update in phase_events:
            if event_to_update.id != event.id:
                # Skip locked milestones
                if event_to_update.actual_date:
                    continue
                # Push anticipated date
                event_to_update.anticipated_date += timedelta(days=number_of_days_to_be_pushed)
                # Handle child events
                cls._handle_child_events(all_work_event_configurations, event_to_update)

    @classmethod
    def _push_work_phases(
        cls,
        work_phases: List[WorkPhase],
        all_work_events: List[Event],
        all_work_event_configurations: List[EventConfiguration],
        number_of_days_to_be_pushed: int,
        event: Event,
        current_work_phase: WorkPhase,
        current_event_index: int = None,
    ) -> None:
        # pylint: disable=too-many-arguments
        """Push all the events and work phases"""
        for each_work_phase in work_phases:
            phase_events = cls._find_work_phase_events(
                all_work_events, each_work_phase.id
            )
            _current_event_index = (
                -1
                if each_work_phase.id != current_work_phase.id
                else current_event_index
            )
            cls._push_events(
                phase_events[_current_event_index + 1:],
                number_of_days_to_be_pushed,
                event,
                all_work_event_configurations,
            )
            if each_work_phase.id != current_work_phase.id:
                each_work_phase.start_date = each_work_phase.start_date + timedelta(
                    days=number_of_days_to_be_pushed
                )
            # work phase end date is handled in _handle_work_phase_for_end_phase_end_event,
            # if the event has actual and if event is end event
            # . This code has to be invoked only if the work phase is not current phase and doesn't have
            # actual date on the event
            # event.actual_date still holds the old value here (see _push_subsequent_events),
            # so check the completed flag set by _handle_work_phase_for_end_phase_end_event
            if (
                each_work_phase.id != current_work_phase.id
                or not current_work_phase.is_completed
                or not event.event_position == EventPositionEnum.END.value
            ):
                each_work_phase.end_date = each_work_phase.end_date + timedelta(
                    days=number_of_days_to_be_pushed
                )

    @classmethod
    def _find_work_phase_events(
        cls, all_work_events: List[Event], work_phase_id: int
    ) -> List[Event]:
        """Filter the work events to find the phase event"""
        return sorted(_in_phase(all_work_events, work_phase_id), key=functools.cmp_to_key(event_compare_func))

    @classmethod
    def _previous_event_actual_date_rule(  # pylint: disable=too-many-arguments
        cls,
        all_work_events: List[Event],
        all_work_phases: List[WorkPhase],
        current_work_phase_index: int,
        event: Event,
        event_old_data,
    ) -> None:
        """Check to see if the previous event has actual date present

        When you put actual date of an event, it is mandatory to
        have actual dates in all the previous events.

        For legislated phases: checks if setting an actual date would cause
        a MANDATORY event to occur after the END event, requiring the END event's
        anticipated date to be updated first.
        """
        event_old_copy = Event(**event_old_data) if event_old_data else None
        all_work_phases = sorted(all_work_phases, key=lambda x: x.sort_order)

        if event.actual_date:
            if current_work_phase_index > 0:
                previous_work_phase = all_work_phases[current_work_phase_index - 1]
                if not previous_work_phase.is_completed:
                    raise UnprocessableEntityError(
                        "Previous phase should be completed to proceed"
                    )
            if (
                event.event_configuration.event_category_id
                != EventCategoryEnum.EXTENSION.value
            ):
                event_index = cls.find_event_index(
                    all_work_events,
                    event_old_copy if event_old_copy else event,
                    all_work_phases[current_work_phase_index],
                )
                phase_events = cls._find_work_phase_events(
                    all_work_events, event.event_configuration.work_phase_id
                )
                phase_events = sorted(
                    phase_events, key=functools.cmp_to_key(event_compare_func)
                )
                # For legislated phases check if a mandatory event would occur after the END event
                current_work_phase = all_work_phases[current_work_phase_index]
                if current_work_phase.legislated:
                    end_event = next(
                        (
                            e for e in phase_events
                            if e.event_position == EventPositionEnum.END.value
                        ),
                        None
                    )
                    if (
                        end_event and
                        event.event_configuration.visibility.value == EventTemplateVisibilityEnum.MANDATORY.value and
                        event.id != end_event.id
                    ):
                        # Check if this event would occur after the END event
                        end_event_index = next(
                            (i for i, e in enumerate(phase_events) if e.id == end_event.id),
                            None
                        )
                        if end_event_index is not None and event_index > end_event_index:
                            # This mandatory event is being set to occur after the END event
                            if end_event.anticipated_date:
                                raise UnprocessableEndEventError(
                                    f"This milestone must occur before the end event '{end_event.name}'. Please update the anticipated date of '{end_event.name}' before proceeding."
                                )
                # Default check for previous events. An extension awaiting approval holds nothing up.
                earlier = [
                    e for e in phase_events[:event_index]
                    if e.actual_date or e.event_configuration.role != _EXTENSION
                ]
                previous_event = earlier[-1] if earlier else None
                if previous_event and not previous_event.actual_date:
                    raise UnprocessableEventError(
                        f"This milestone must occur before '{previous_event.name}'. Please change the anticipated date of that milestone before proceeding."
                    )

    @classmethod
    def _handle_child_events(
        cls, event_configurations: List[EventConfiguration], event: List[Event]
    ) -> None:
        """Create events based on the child event configurations"""
        child_configurations = list(
            filter(
                lambda x, p_id=event.event_configuration_id: x.parent_id == p_id,
                event_configurations,
            )
        )
        for c_event_conf in child_configurations:
            c_event_start_date = find_event_date(event) + timedelta(
                days=cls._find_start_at_value(
                    c_event_conf.start_at, event.number_of_days
                )
            )
            if c_event_conf.event_category_id == EventCategoryEnum.CALENDAR.value:
                work_calendar_event = (
                    db.session.query(WorkCalendarEvent)
                    .filter(
                        WorkCalendarEvent.event_configuration_id == c_event_conf.id,
                        WorkCalendarEvent.source_event_id == event.id,
                        WorkCalendarEvent.is_active.is_(True),
                    )
                    .scalar()
                )
                if work_calendar_event:
                    cal_event = CalendarEvent.find_by_id(
                        work_calendar_event.calendar_event_id
                    )
                    cal_event.anticipated = c_event_start_date
                else:
                    cal_event = CalendarEvent.flush(
                        CalendarEvent(
                            **{
                                "name": c_event_conf.name,
                                "anticipated_date": c_event_start_date,
                                "number_of_days": c_event_conf.number_of_days,
                            }
                        )
                    )
                    WorkCalendarEvent.flush(
                        WorkCalendarEvent(
                            **{
                                "calendar_event_id": cal_event.id,
                                "source_event_id": event.id,
                                "event_configuration_id": c_event_conf.id,
                            }
                        )
                    )
            else:
                existing_event = (
                    db.session.query(Event)
                    .filter(
                        Event.source_event_id == event.id, Event.is_active.is_(True)
                    )
                    .first()
                )
                if existing_event:
                    existing_event.anticipated_date = c_event_start_date
                else:
                    Event.flush(
                        Event(
                            **cls._prepare_regular_event(
                                c_event_conf.name,
                                str(c_event_start_date),
                                c_event_conf.number_of_days,
                                c_event_conf.id,
                                event.work_id,
                                event.id,
                            )
                        )
                    )

    @classmethod
    def find_events(
        cls,
        work_id: int,
        work_phase_id: int = None,
        event_categories: List[EventCategoryEnum] = [],
    ) -> List[Event]:
        # pylint: disable=dangerous-default-value
        """Find all events by work"""
        events_query = (
            db.session.query(Event)
            .join(
                EventConfiguration,
                Event.event_configuration_id == EventConfiguration.id,
            )
            .options(contains_eager(Event.event_configuration))
            .filter(
                Event.is_active.is_(True),
                Event.is_deleted.is_(False),
                Event.work_id == work_id,
                EventConfiguration.is_active.is_(True),
            )
            .order_by(Event.actual_date, Event.anticipated_date)
        )
        if len(event_categories) > 0:
            category_ids = list(map(lambda x: x.value, event_categories))
            events_query = events_query.filter(
                EventConfiguration.event_category_id.in_(category_ids)
            )
        if work_phase_id:
            events_query = events_query.filter(
                EventConfiguration.work_phase_id == work_phase_id
            )
        return events_query.all()

    @classmethod
    def _find_start_at_value(cls, start_at: str, number_of_days: int) -> int:
        """Calculate the start at value.

        Accepts a plain integer string or one of:
          number_of_days
          number_of_days [+|-|*|/] <positive integer>

        Anything that doesn't match these forms is rejected to prevent code
        injection via a template-supplied expression.
        """
        plain_int_re = re.compile(r"^\s*-?\d+\s*$")
        nod_expr_re = re.compile(
            r"^\s*number_of_days\s*([+\-*/])\s*(\d+)\s*$"
        )

        if plain_int_re.match(start_at):
            return int(start_at)

        m = nod_expr_re.match(start_at)
        if m:
            op, operand = m.group(1), int(m.group(2))
            if op == "+":
                return number_of_days + operand
            if op == "-":
                return number_of_days - operand
            if op == "*":
                return number_of_days * operand
            # op == "/"
            return number_of_days / operand

        if start_at.strip() == "number_of_days":
            return number_of_days

        raise ValueError(
            f"Invalid start_at expression {start_at!r}. "
            "Only plain integers or 'number_of_days [+|-|*|/] N' are allowed."
        )

    @classmethod
    def _prepare_regular_event(  # pylint: disable=too-many-arguments
        cls,
        name: str,
        start_date: str,
        number_of_days: int,
        ev_config_id: int,
        work_id: int,
        source_e_id: int = None,
    ) -> dict:
        """Prepare the event object"""
        return {
            "name": name,
            "anticipated_date": f"{start_date}",
            "number_of_days": number_of_days,
            "event_configuration_id": ev_config_id,
            "source_event_id": source_e_id,
            "work_id": work_id,
        }

    @classmethod
    def find_next_milestone_event_by_work_phase_id(cls, work_phase_id: int) -> Event:
        """Find the next milestone event for given work id"""
        event = (
            Event.query.join(
                EventConfiguration,
                and_(
                    Event.event_configuration_id == EventConfiguration.id,
                    EventConfiguration.work_phase_id == work_phase_id,
                    EventConfiguration.parent_id.is_(None),
                ),
            )
            .filter(Event.anticipated_date >= datetime.utcnow().date())
            .order_by(Event.anticipated_date)
            .first()
        )
        return event

    @classmethod
    def bulk_delete_milestones(cls, milestone_ids: List):
        """Mark milestones as deleted.

        Enforces the same DELETE/TEAM_MEMBER check that delete_event applies,
        once per unique work to avoid per-row overhead.
        """
        events_query = db.session.query(Event).filter(
            or_(
                Event.id.in_(milestone_ids),
                Event.source_event_id.in_(milestone_ids),
            )
        )
        events = events_query.all()
        one_of_roles = (
            Membership.TEAM_MEMBER.value,
            KeycloakRole.DELETE.value,
        )
        checked_work_ids: set = set()
        for event in events:
            if event.work_id not in checked_work_ids:
                authorisation.check_auth(
                    one_of_roles=one_of_roles, work_id=event.work_id
                )
                checked_work_ids.add(event.work_id)
        cls._check_no_required_milestones(events_query)
        if any(event.actual_date for event in events):
            raise UnprocessableEntityError("Locked events cannot be deleted")

        for event in events:
            event.is_active = False
            event.is_deleted = True
        db.session.commit()
        return "Deleted successfully"

    @classmethod
    def delete_event(cls, event_id: int):
        """Mark milestone as deleted by id"""
        event = Event.find_by_id(event_id)
        if not event:
            raise ResourceNotFoundError("No event found with given id")

        one_of_roles = (
            Membership.TEAM_MEMBER.value,
            KeycloakRole.DELETE.value,
        )
        authorisation.check_auth(one_of_roles=one_of_roles, work_id=event.work_id)

        events = db.session.query(Event).filter(
            or_(Event.id == event_id, Event.source_event_id == event_id)
        )
        cls._check_no_required_milestones(events)
        if event.actual_date:
            if not runs_v2():
                raise UnprocessableEntityError("Locked events cannot be deleted")
            authorisation.check_auth(one_of_roles=(KeycloakRole.CORRECT_DATES.value,), work_id=event.work_id)
            return cls._delete_event_from_plan(event)
        demi_marks.mark_rows(events, demi_marks.DELETE)
        events.update({"is_active": False, "is_deleted": True})
        db.session.commit()
        return "Deleted successfully"

    @classmethod
    def _delete_event_from_plan(cls, event: Event) -> str:
        """Delete a dated milestone through the v2 planner, which re-plans what it counted for."""
        plan = WorkPlanRepository.load(event.work_id)
        if event.id not in plan.milestones:
            raise UnprocessableEntityError("Locked events cannot be deleted")
        cls._save_planned(event.work_id, cls._planned(plan, cls._as_it_is(plan, event.id, deleting=True)), commit=True)
        return "Deleted successfully"

    @staticmethod
    def _check_no_required_milestones(events_query):
        """Refuse a delete that would remove a phase's start or end milestone, or one its template makes mandatory."""
        if (
            events_query.join(EventConfiguration, EventConfiguration.id == Event.event_configuration_id)
            .filter(
                or_(
                    EventConfiguration.event_position.in_([EventPositionEnum.START, EventPositionEnum.END]),
                    EventConfiguration.visibility == EventTemplateVisibilityEnum.MANDATORY,
                )
            )
            .first()
        ):
            raise UnprocessableEntityError("A phase's start, end and required milestones can't be deleted.")

    @classmethod
    def _process_actions(cls, event: Event, outcome_id: int = None) -> None:
        if event.actual_date is None:
            return
        cls._run_actions(event, outcome_id)
        # Keeps the work's template settings and outcome effects current while this engine runs.
        backfill_work(event.work_id)

    @classmethod
    def _run_actions(cls, event: Event, outcome_id: int = None) -> None:
        if outcome_id is None:
            outcomes = OutcomeConfigurationService.find_by_configuration_id(
                event.event_configuration_id
            )
            if not outcomes or outcomes[0] is None:
                return
            outcome_id = outcomes[0].id
        action_configurations = (
            db.session.query(ActionConfiguration)
            .join(Action, Action.id == ActionConfiguration.action_id)
            .filter(
                ActionConfiguration.outcome_configuration_id == outcome_id,
                ActionConfiguration.is_active.is_(True),
                ActionConfiguration.is_deleted.is_(False)
            )
            .order_by(ActionConfiguration.sort_order)
            .all()
        )
        for action_configuration in action_configurations:
            action_handler = ActionHandler(ActionEnum(action_configuration.action_id))
            action_handler.apply(event, action_configuration.additional_params)

    @classmethod
    def _post_process_actions(cls, source_event: Event, work_id: int = None):
        """After regular actions, update the work's current phase and state"""
        current_and_upcoming_work_phases = WorkPhase.find_by_params(
            {
                "work_id": work_id if work_id else source_event.event_configuration.work_phase.work_id,
                "visibility": PhaseVisibilityEnum.REGULAR.value,
                "is_completed": False,
            }
        )
        current_and_upcoming_work_phases = sorted(current_and_upcoming_work_phases, key=lambda x: x.sort_order or 0)
        work = source_event.work
        # if it is same, no need to do unwanted update
        if (
            len(current_and_upcoming_work_phases) > 0
            and work.current_work_phase_id != current_and_upcoming_work_phases[0].id
        ):
            work.current_work_phase_id = current_and_upcoming_work_phases[0].id
            work.work_state = WorkStateEnum.IN_PROGRESS
            work.is_completed = False

    @classmethod
    def find_events_by_date(cls, from_date: datetime) -> List[Event]:
        """Returns the future events based on given date.

        To be used for event calendar.
        """
        events = (
            db.session.query(CalendarEvent)
            .filter(
                extract(
                    "YEAR",
                    func.coalesce(
                        CalendarEvent.actual_date, CalendarEvent.anticipated_date
                    ),
                )
                == from_date.year
            )
            .outerjoin(
                WorkCalendarEvent,
                WorkCalendarEvent.calendar_event_id == CalendarEvent.id,
            )
            .outerjoin(
                EventConfiguration,
                EventConfiguration.id == WorkCalendarEvent.event_configuration_id,
            )
            .outerjoin(WorkPhase, WorkPhase.id == EventConfiguration.work_phase_id)
            .outerjoin(Work, Work.id == WorkPhase.work_id)
            .outerjoin(Project, Project.id == Work.project_id)
            .outerjoin(WorkType, WorkType.id == Work.work_type_id)
            .outerjoin(PhaseCode, PhaseCode.id == WorkPhase.phase_id)
            .add_columns(
                Project.name.label("project"),
                Project.description.label("project_description"),
                Project.address.label("project_address"),
                Project.abbreviation.label("project_short_code"),
                WorkPhase.name.label("phase"),
                PhaseCode.color.label("color"),
                WorkType.name.label("work_type"),
                func.coalesce(
                    CalendarEvent.actual_date, CalendarEvent.anticipated_date
                ).label("start_date"),
                CalendarEvent.number_of_days.label("duration"),
                CalendarEvent.name.label("name"),
                CalendarEvent.id.label("id"),
            )
            .all()
        )
        return events
