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
"""Tests for what a milestone's outcome does under the v2 engine, through its outcome effects."""
from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.exceptions import UnprocessableEntityError
from api.models import (
    Event, EventConfiguration, LinkedWork, OutcomeConfiguration, OutcomeEffect, Project, Work, WorkPhase)
from api.models.event_template import EventPositionEnum
from api.models.work import WorkStateEnum
from api.services.outcome_effect import OutcomeEffectService
from api.workplan.core.change import Changeset
from api.workplan.work_gateway import WorkGateway
from tests.unit.workplan.work_plan_api import boundary, create_work, events, phases
from tests.utilities.factory_scenarios import TestStaffInfo
from tests.utilities.factory_utils import factory_staff_model

pytestmark = pytest.mark.usefixtures("v2")


def _configuration(work, name):
    return EventConfiguration.query.join(WorkPhase).filter(
        WorkPhase.work_id == work.id, EventConfiguration.name == name, EventConfiguration.is_active.is_(True),
    ).order_by(EventConfiguration.id).first()


def _outcome(configuration, name):
    return OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id, name=name).one()


def _effects(outcome, kind):
    return OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id, kind=kind).order_by(
        OutcomeEffect.sort_order).all()


def _add(client, auth_header, session, configuration, day, outcome=None):
    """Add the milestone with its actual date, choosing the outcome."""
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": day.isoformat(), "actual_date": day.isoformat(), "number_of_days": 0,
               **({"outcome_id": outcome.id} if outcome else {})}
    phase_id = configuration.work_phase_id
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=false", json=request,
                       headers=auth_header)


def _start(work, sort_order=1):
    return boundary(phases(work)[sort_order - 1], EventPositionEnum.START).anticipated_date


def test_withdrawing_ends_the_phase_and_the_work(client, auth_header, session):
    """The milestone becomes the END, the later phases go, and the work and project end."""
    work = create_work(client, auth_header, session, 1, "Withdrawn")
    configuration = _configuration(work, "Project Notification Withdrawn")
    first, later = phases(work)[0], phases(work)[1:]
    old_end, day = boundary(first, EventPositionEnum.END).id, _start(work) + timedelta(days=1)
    work_id, project_id, first_id, later_ids = work.id, work.project_id, first.id, [p.id for p in later]

    added = _add(client, auth_header, session, configuration, day, _outcome(configuration, "PN Submission Withdrawn"))

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    event, work = session.get(Event, added.json["id"]), session.get(Work, work_id)
    assert event.event_configuration.event_position == EventPositionEnum.END
    assert event.effects_applied_at is not None
    assert session.get(WorkPhase, first_id).is_completed
    assert not session.get(Event, old_end).is_active
    assert not any(session.get(WorkPhase, phase_id).is_active for phase_id in later_ids)
    assert (work.work_state, work.is_completed, work.work_decision_date.date()) == (
        WorkStateEnum.WITHDRAWN, True, day.date())
    assert session.get(Project, project_id).is_active is False


def test_with_the_date_logic_off_the_outcome_still_shapes_the_plan(app, client, auth_header, session):
    """SKIP_EVENT_LOGIC skips the date change's cascade, not the outcome: the work and its phases end together."""
    work = create_work(client, auth_header, session, 1, "Withdrawn, skipping the date logic")
    configuration = _configuration(work, "Project Notification Withdrawn")
    first, later = phases(work)[0], phases(work)[1:]
    work_id, first_id, later_ids, day = work.id, first.id, [p.id for p in later], _start(work) + timedelta(days=1)
    outcome = _outcome(configuration, "PN Submission Withdrawn")

    with patch.dict(app.config, {"SKIP_EVENT_LOGIC": True}):
        added = _add(client, auth_header, session, configuration, day, outcome)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    assert session.get(Work, work_id).work_state == WorkStateEnum.WITHDRAWN
    assert session.get(WorkPhase, first_id).is_completed
    assert not any(session.get(WorkPhase, phase_id).is_active for phase_id in later_ids)


def test_a_finished_work_given_another_phase_is_in_progress_again(client, auth_header, session):
    """The gateway writes back a work the plan reopens."""
    work = create_work(client, auth_header, session, 1, "Reopened")
    work.work_state, work.is_completed = WorkStateEnum.COMPLETED, True
    session.commit()

    WorkGateway.apply(work.id, Changeset(work_reopened=True))

    assert (work.work_state, work.is_completed) == (WorkStateEnum.IN_PROGRESS, False)


def test_a_milestone_can_delete_its_own_intake_phase(client, auth_header, session):
    """The intake phase ends there and leaves the sequence, and the next phase starts the day after."""
    work = create_work(client, auth_header, session, 1, "Direct submission")
    configuration = _configuration(work, "Direct Submission of Project Notification - DELETE this Intake Phase!")
    first, second = phases(work)[:2]
    work_id, first_id, second_id = work.id, first.id, second.id
    next_start, day = boundary(second, EventPositionEnum.START).id, _start(work) + timedelta(days=1)

    added = _add(client, auth_header, session, configuration, day, _outcome(configuration, "Delete the Intake Phase"))

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    assert session.get(WorkPhase, first_id).is_active is False
    assert session.get(Work, work_id).current_work_phase_id == second_id
    assert session.get(Event, next_start).actual_date.date() == (day + timedelta(days=1)).date()


def test_an_outcome_can_start_a_linked_work(client, auth_header, session):
    """The new work is for the same project and starts the day after, with nothing committed along the way."""
    work = create_work(client, auth_header, session, 10, "Needs an extension")
    configuration = _configuration(work, "EAC Extension Required")
    outcome = _outcome(configuration, "Start an EAC Extension WORK")
    [create] = _effects(outcome, "CREATE_LINKED_WORK")
    work_id, project_id, work_type_id, day = work.id, work.project_id, create.params["work_type_id"], \
        _start(work) + timedelta(days=1)

    added = _add(client, auth_header, session, configuration, day, outcome)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    link = LinkedWork.query.filter_by(source_work_id=work_id).one()
    linked = session.get(Work, link.linked_work_id)
    assert (linked.project_id, linked.work_type_id, link.source_event_id) == (project_id, work_type_id, added.json["id"])
    assert linked.start_date.date() == (day + timedelta(days=1)).date()


def test_occurrences_and_skips(client, auth_header, session):
    """Occurrences are added from the phase start, a milestone and a phase are skipped, and the decision maker set."""
    staff_id = factory_staff_model().id
    work = create_work(client, auth_header, session, 1, "CEAO decides")
    configuration = _configuration(work, "Delegation of PN Decision")
    outcome = _outcome(configuration, "CEAO's Decision")
    occurrences = [(e.target_event_configuration_id, e.params["offset_days"]) for e in _effects(outcome, "ADD_OCCURRENCE")]
    [skip_event], [skip_phase] = _effects(outcome, "SKIP_EVENTS"), _effects(outcome, "SKIP_PHASES")
    skipped_events = [e.id for e in Event.query.filter_by(event_configuration_id=skip_event.target_event_configuration_id)]
    skipped_phase, work_id, day = skip_phase.target_work_phase_id, work.id, _start(work) + timedelta(days=1)
    starts = {c: boundary(session.get(WorkPhase, session.get(EventConfiguration, c).work_phase_id),
                          EventPositionEnum.START).anticipated_date for c, _ in occurrences}
    names = {c: session.get(EventConfiguration, c).name for c, _ in occurrences}

    added = _add(client, auth_header, session, configuration, day, outcome)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    for target, offset in occurrences:
        copies = EventConfiguration.query.filter(
            EventConfiguration.name == names[target], EventConfiguration.id != target,
            EventConfiguration.work_phase_id == session.get(EventConfiguration, target).work_phase_id).all()
        dates = {e.anticipated_date.date() for c in copies for e in Event.query.filter_by(event_configuration_id=c.id)}
        assert (starts[target] + timedelta(days=offset)).date() in dates
    assert not any(session.get(Event, event_id).is_active for event_id in skipped_events)
    assert session.get(WorkPhase, skipped_phase).is_active is False
    assert session.get(Work, work_id).decision_by_id == staff_id


def test_an_anchored_milestone_follows_the_outcome_s_milestone(client, auth_header, session):
    """ANCHOR_EVENT dates the target from this milestone, and the configuration keeps the anchor."""
    work = create_work(client, auth_header, session, 6, "Transitions")
    configuration = _configuration(work, "Project Transitioning FROM the EA Act (2002)")
    outcome = _outcome(configuration, "Assessment Transitions to the EA Act (2018) Process Planning PHASE")
    [anchor] = _effects(outcome, "ANCHOR_EVENT")
    target, offset = anchor.target_event_configuration_id, anchor.params["offset_days"]
    name, first_id = session.get(EventConfiguration, target).name, phases(work)[0].id
    source_configuration, day = configuration.id, _start(work) + timedelta(days=1)

    added = _add(client, auth_header, session, configuration, day, outcome)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    # The outcome adds an occurrence of the target, anchors it 28 days on, and makes it the phase's END.
    occurrence = EventConfiguration.query.filter_by(work_phase_id=first_id, name=name).order_by(
        EventConfiguration.id.desc()).first()
    assert (occurrence.anchor_configuration_id, occurrence.offset_days) == (source_configuration, offset)
    assert occurrence.event_position == EventPositionEnum.END
    [event] = Event.query.filter_by(event_configuration_id=occurrence.id).all()
    assert event.anticipated_date.date() == (day + timedelta(days=offset)).date()
    assert session.get(WorkPhase, first_id).is_completed is False


def test_an_outcome_can_add_phases(client, auth_header, session):
    """The phase ends at the milestone, and the added phases follow it in order, the first one current."""
    work = create_work(client, auth_header, session, 2, "Incomplete application")
    first, second = phases(work)[:2]
    for milestone in (boundary(first, EventPositionEnum.START), boundary(first, EventPositionEnum.END),
                      boundary(second, EventPositionEnum.START)):
        milestone.actual_date = milestone.anticipated_date
    first.is_completed = True
    session.commit()
    screening = next(e for e in events(second)
                     if e.name == "Screening Decision for Minister's Designation Application")
    outcome = _outcome(screening.event_configuration, "Draft Minister's Designation Application is \"incomplete\"")
    day = boundary(second, EventPositionEnum.START).actual_date + timedelta(days=1)
    work_id, second_id, sort_order = work.id, second.id, second.sort_order
    request = {"name": screening.name, "event_configuration_id": screening.event_configuration_id,
               "anticipated_date": screening.anticipated_date.isoformat(), "actual_date": day.isoformat(),
               "outcome_id": outcome.id}

    session.expunge_all()
    saved = client.put(f"/api/v1/milestones/events/{screening.id}?push_events=false", json=request,
                       headers=auth_header)

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    added = WorkPhase.query.filter(WorkPhase.work_id == work_id, WorkPhase.sort_order > sort_order).order_by(
        WorkPhase.sort_order).limit(2).all()
    assert session.get(WorkPhase, second_id).is_completed
    assert [p.template_phase_id is not None for p in added] == [True, True]
    assert added[0].start_date.date() == (day + timedelta(days=1)).date()
    assert added[1].start_date.date() == (added[0].end_date + timedelta(days=1)).date()
    assert session.get(Work, work_id).current_work_phase_id == added[0].id


def test_effects_run_once_for_the_first_outcome_when_none_is_chosen(client, auth_header, session):
    """With no outcome chosen the first one runs; a later correction runs nothing again."""
    staff = factory_staff_model()
    other_id = factory_staff_model({**TestStaffInfo.staff1.value, "email": "other@gov.bc.ca"}).id
    work = create_work(client, auth_header, session, 1, "Runs once")
    configuration = _configuration(work, "Delegation of PN Decision")
    first_outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id).order_by(
        OutcomeConfiguration.sort_order, OutcomeConfiguration.id).first()
    [decision] = _effects(first_outcome, "SET_DECISION_MAKER")
    staff.position_id = decision.params["position_id"]
    session.commit()
    work_id, day = work.id, _start(work) + timedelta(days=1)

    added = _add(client, auth_header, session, configuration, day)
    session.get(Work, work_id).decision_by_id = other_id
    session.commit()
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": day.isoformat(), "actual_date": (day + timedelta(days=1)).isoformat()}
    corrected = client.put(f"/api/v1/milestones/events/{added.json['id']}?push_events=false", json=request,
                           headers=auth_header)

    assert (added.status_code, corrected.status_code) == (HTTPStatus.CREATED, HTTPStatus.OK), corrected.json
    session.expire_all()
    assert session.get(Work, work_id).decision_by_id == other_id


def test_a_refused_effect_saves_nothing(client, auth_header, session):
    """With no staff in the decision maker's position, the milestone isn't added either."""
    work = create_work(client, auth_header, session, 1, "No decision maker")
    configuration = _configuration(work, "Delegation of PN Decision")
    outcome = _outcome(configuration, "Minister's Decision")
    configuration_id, day = configuration.id, _start(work) + timedelta(days=1)

    refused = _add(client, auth_header, session, configuration, day, outcome)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "Could not find staff" in refused.get_data(as_text=True)
    assert Event.query.filter_by(event_configuration_id=configuration_id).count() == 0


@pytest.mark.parametrize("kind, params, field", [
    ("SET_FEDERAL_INVOLVEMENT", {"federal_involvement_id": 2}, lambda work, project: work.federal_involvement_id),
    ("SET_PROJECT_STATUS", {"is_active": False}, lambda work, project: project.is_active),
    ("SET_PROJECT_STATE", {"project_state_id": 2}, lambda work, project: project.project_state_id),
], ids=["federal involvement", "project status", "project state"])
def test_work_and_project_fields(client, auth_header, session, kind, params, field):
    """Each effect sets its field, as the action it replaces did."""
    work = create_work(client, auth_header, session, 1, f"Sets {kind}")
    source = events(phases(work)[0])[0]

    OutcomeEffectService.apply_work_fields(source, [OutcomeEffect(kind=kind, params=params)])

    assert field(session.get(Work, work.id), session.get(Project, work.project_id)) == next(iter(params.values()))


def test_a_decision_maker_needs_staff_in_the_position(client, auth_header, session):
    """The effect is refused, as the action was, when nobody holds the position."""
    work = create_work(client, auth_header, session, 1, "Nobody")
    source = events(phases(work)[0])[0]

    with pytest.raises(UnprocessableEntityError, match="Could not find staff"):
        OutcomeEffectService.apply_work_fields(source, [OutcomeEffect(kind="SET_DECISION_MAKER",
                                                                      params={"position_id": 999})])
