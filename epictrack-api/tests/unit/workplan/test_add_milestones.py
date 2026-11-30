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
"""Tests for adding milestones through the API, as the v2 engine plans them."""
from datetime import datetime, timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import ActionConfiguration, CalendarEvent, Event, EventConfiguration, OutcomeConfiguration, Work
from api.models import WorkCalendarEvent
from api.models.action import ActionEnum
from api.models.event_category import EventCategoryEnum
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.work import WorkStateEnum
from api.utils.constants import CANADA_TIMEZONE
from api.workplan.core.change import plan_change
from tests.unit.workplan.work_plan_api import boundary, events, first_work, first_work_with, phases

pytestmark = pytest.mark.usefixtures("v2")


def _optional(phase, wanted=lambda configuration: True):
    """The phase's first top-level OPTIONAL milestone that has what the test needs."""
    return next((
        configuration for configuration in EventConfiguration.query.filter_by(
            work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
            anchor_configuration_id=None, event_position=EventPositionEnum.INTERMEDIATE,
        ).order_by(EventConfiguration.id)
        if wanted(configuration)
    ), None)


def _children(configuration):
    return EventConfiguration.query.filter_by(anchor_configuration_id=configuration.id, is_active=True).all()


def _midway(phase):
    start, end = boundary(phase, EventPositionEnum.START), boundary(phase, EventPositionEnum.END)
    return start.anticipated_date + (end.anticipated_date - start.anticipated_date) / 2


def _request(configuration, day, actual=None):
    return {
        "name": configuration.name, "event_configuration_id": configuration.id, "anticipated_date": day.isoformat(),
        "number_of_days": configuration.number_of_days or 0, **({"actual_date": actual.isoformat()} if actual else {}),
    }


def _add(client, auth_header, session, phase_id, request, push=False):
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events={str(push).lower()}",
                       json=request, headers=auth_header)


def _phase_with(wanted):
    """A phase whose first OPTIONAL milestone has what `wanted` asks for, and that milestone."""
    def find(work_phases):
        for phase in work_phases:
            configuration = _optional(phase, wanted)
            if configuration:
                return phase, configuration
        return None
    return find


def _has_child(calendar):
    def wanted(configuration):
        return any((child.event_category_id == EventCategoryEnum.CALENDAR.value) == calendar
                   for child in _children(configuration))
    return wanted


@pytest.mark.parametrize("calendar", [True, False], ids=["calendar entries", "milestones"])
def test_an_optional_milestone_is_added_with_its_children(client, auth_header, session, calendar):
    """Its children and calendar entries are created and dated from it, from its end when they're anchored there."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _phase_with(_has_child(calendar)))
    day, days = _midway(phase), configuration.number_of_days or 0
    expected = {
        child.id: (day + timedelta(days=child.offset_days + (days if child.anchor_point.value == "END" else 0))).date()
        for child in _children(configuration)
    }
    request = _request(configuration, day)

    response = _add(client, auth_header, session, phase.id, request)

    assert response.status_code == HTTPStatus.CREATED, response.json
    new_id = response.json["id"]
    dated = {
        link.event_configuration_id: session.get(CalendarEvent, link.calendar_event_id).anticipated_date.date()
        for link in WorkCalendarEvent.query.filter_by(source_event_id=new_id)
    }
    dated.update({e.event_configuration_id: e.anticipated_date.date() for e in Event.query.filter_by(source_event_id=new_id)})
    assert dated == expected


def test_the_same_optional_milestone_can_be_added_twice(client, auth_header, session):
    """An OPTIONAL milestone can happen more than once in a phase."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _phase_with(lambda c: True))
    phase_id, configuration_id, request = phase.id, configuration.id, _request(configuration, _midway(phase))

    added = [_add(client, auth_header, session, phase_id, request).status_code for _ in range(2)]

    assert added == [HTTPStatus.CREATED, HTTPStatus.CREATED]
    assert Event.query.filter_by(event_configuration_id=configuration_id, is_active=True).count() == 2


def test_an_added_milestone_can_t_be_outside_its_phase_or_done_in_the_future(client, auth_header, session):
    """The date rules apply to a new milestone as they do to an edited one."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _phase_with(lambda c: True))
    beyond = boundary(phase, EventPositionEnum.END).anticipated_date + timedelta(days=5)
    tomorrow = datetime.now(CANADA_TIMEZONE) + timedelta(days=1)
    outside, future = _request(configuration, beyond), _request(configuration, _midway(phase), actual=tomorrow)

    refused = [_add(client, auth_header, session, phase.id, request) for request in (outside, future)]

    assert [r.status_code for r in refused] == [HTTPStatus.UNPROCESSABLE_ENTITY] * 2
    assert "outside its phase" in refused[0].get_data(as_text=True)
    assert "future" in refused[1].get_data(as_text=True)


def _unaddable(work_phases):
    """Milestones the add form never offers, one of each kind, with the phase each is posted to."""
    first, second = work_phases[:2]
    found = {
        "start": (first, boundary(first, EventPositionEnum.START).event_configuration),
        "other phase": (first, _optional(second)),
    }
    for phase in work_phases:
        for configuration in EventConfiguration.query.filter_by(work_phase_id=phase.id, is_active=True).order_by(
                EventConfiguration.id):
            if configuration.anchor_configuration_id:
                found.setdefault("child", (phase, configuration))
            elif configuration.event_position != EventPositionEnum.INTERMEDIATE:
                continue
            elif configuration.visibility == EventTemplateVisibilityEnum.MANDATORY:
                found.setdefault("mandatory", (phase, configuration))
            elif configuration.visibility == EventTemplateVisibilityEnum.SUGGESTED and Event.query.filter_by(
                    event_configuration_id=configuration.id, is_active=True).first():
                found.setdefault("suggested already there", (phase, configuration))
    return found if len(found) == 5 and all(configuration for _, configuration in found.values()) else None


def test_milestones_the_form_doesn_t_offer_can_t_be_added(client, auth_header, session):
    """A START or END, a MANDATORY milestone, a SUGGESTED one already there, a child, or another phase's milestone."""
    _, found = first_work_with(client, auth_header, session, _unaddable)
    requests = {kind: (phase.id, _request(configuration, _midway(phase))) for kind, (phase, configuration) in found.items()}

    refused = {kind: _add(client, auth_header, session, phase_id, request) for kind, (phase_id, request) in requests.items()}

    assert {kind: r.status_code for kind, r in refused.items()} == {kind: HTTPStatus.UNPROCESSABLE_ENTITY for kind in requests}
    assert "this phase" in refused.pop("other phase").get_data(as_text=True)
    for kind, response in refused.items():
        assert f"'{requests[kind][1]['name']}'" in response.get_data(as_text=True), kind


def _sets_work_state(configuration):
    return ActionConfiguration.query.join(OutcomeConfiguration).filter(
        OutcomeConfiguration.event_configuration_id == configuration.id,
        ActionConfiguration.action_id == ActionEnum.SET_WORK_STATE.value, ActionConfiguration.is_active.is_(True),
    ).first()


def test_a_dated_addition_runs_its_outcome(client, auth_header, session):
    """Adding a milestone that has happened runs its outcome's actions, as the current engine does."""
    work, (phase, configuration) = first_work_with(client, auth_header, session, _phase_with(_sets_work_state))
    state = WorkStateEnum(_sets_work_state(configuration).additional_params["work_state"])
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=1)
    work_id, request = work.id, _request(configuration, day, actual=day)

    response = _add(client, auth_header, session, phase.id, request)

    assert response.status_code == HTTPStatus.CREATED, response.json
    assert session.get(Work, work_id).work_state == state


def test_the_dry_run_for_an_addition_says_nothing_moves(client, auth_header, session):
    """The check says no push is needed, and the save leaves every other milestone where it was."""
    work = first_work(client, auth_header, session, "Add a milestone")
    phase, configuration = _phase_with(lambda c: True)(phases(work))
    before = {e.id: e.anticipated_date for p in phases(work) for e in events(p)}
    phase_id, request = phase.id, _request(configuration, _midway(phase))

    session.expunge_all()
    with patch("api.services.event.plan_change", wraps=plan_change) as planner:
        check = client.post("/api/v1/milestones/check-events", json=request, headers=auth_header)
    saved = _add(client, auth_header, session, phase_id, request, push=True)

    assert check.status_code == HTTPStatus.OK, check.json
    assert planner.call_args.args[1].adding is not None
    assert (check.json["subsequent_event_push_required"], check.json["days_pushed"]) == (False, 0)
    assert saved.status_code == HTTPStatus.CREATED, saved.json
    assert {event_id: session.get(Event, event_id).anticipated_date for event_id in before} == before
