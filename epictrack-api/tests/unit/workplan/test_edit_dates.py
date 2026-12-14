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
"""Tests for editing milestone dates through the API, as the v2 engine plans them."""
from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import CalendarEvent, Event, EventConfiguration, WorkCalendarEvent, WorkPhase, Work
from api.models.event_category import EventCategoryEnum
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from tests.unit.workplan.work_plan_api import boundary, events, first_work, first_work_with, phases


def _request(event, anticipated=None, actual=None):
    return {
        "name": event.name, "event_configuration_id": event.event_configuration_id,
        "anticipated_date": (anticipated or event.anticipated_date).isoformat(),
        **({"actual_date": actual.isoformat()} if actual else {}),
    }


def _save(client, auth_header, session, event, push=False, **dates):
    request = _request(event, **dates)
    session.expunge_all()
    return client.put(f"/api/v1/milestones/events/{event.id}?push_events={str(push).lower()}", json=request,
                      headers=auth_header)


def _check(client, auth_header, session, event, **dates):
    request = _request(event, **dates)
    session.expunge_all()
    response = client.post(f"/api/v1/milestones/check-events?event_id={event.id}", json=request, headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return response.json


def _pushable(work_phases):
    """A non-legislated phase's planned top-level milestone with planned milestones after it, and the next phase."""
    for phase, after in zip(work_phases, work_phases[1:]):
        if phase.legislated:
            continue
        top_level = [e for e in events(phase) if e.event_configuration.anchor_configuration_id is None]
        for event in top_level:
            later = [e for e in top_level if e.anticipated_date > event.anticipated_date]
            if event.event_configuration.event_position == EventPositionEnum.INTERMEDIATE and later:
                return phase, after, event
    return None


@pytest.mark.usefixtures("v2")
def test_the_dry_run_says_what_the_save_does(client, auth_header, session):
    """The check offers a push of the days the save then moves, through the end of the phase and the phases after."""
    work, (phase, after, event) = first_work_with(client, auth_header, session, _pushable)
    before = {e.id: e.anticipated_date for p in phases(work) for e in events(p)}
    end, next_start, moved = boundary(phase, EventPositionEnum.END), boundary(after, EventPositionEnum.START), event.id
    end_id, next_start_id = end.id, next_start.id

    check = _check(client, auth_header, session, event, anticipated=event.anticipated_date + timedelta(days=3))
    saved = _save(client, auth_header, session, session.get(Event, moved), push=True,
                  anticipated=before[moved] + timedelta(days=3))

    assert (check["subsequent_event_push_required"], check["days_pushed"]) == (True, 3)
    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    for event_id in (moved, end_id, next_start_id):
        assert session.get(Event, event_id).anticipated_date.date() == (before[event_id] + timedelta(days=3)).date()


@pytest.mark.usefixtures("v2")
def test_recording_an_end_opens_the_next_phase(client, auth_header, session):
    """The next phase's START is recorded the day after, the phase completes, and the work moves on."""
    work = first_work(client, auth_header, session, "Record an end")
    first, second = phases(work)[:2]
    end, start = boundary(first, EventPositionEnum.END), boundary(second, EventPositionEnum.START)
    end_date, start_id, first_id, second_id, work_id = end.anticipated_date, start.id, first.id, second.id, work.id

    saved = _save(client, auth_header, session, end, actual=end_date)

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    assert session.get(Event, start_id).actual_date == end_date + timedelta(days=1)
    assert session.get(WorkPhase, first_id).is_completed
    assert session.get(Work, work_id).current_work_phase_id == second_id


@pytest.mark.usefixtures("v2")
def test_skipping_the_date_logic_saves_only_the_milestone(app, client, auth_header, session):
    """With SKIP_EVENT_LOGIC set, moving an END leaves the next phase where it was."""
    work = first_work(client, auth_header, session, "Skip the date logic")
    first, second = phases(work)[:2]
    end, start = boundary(first, EventPositionEnum.END), boundary(second, EventPositionEnum.START)
    end_id, end_date, start_id, start_date = end.id, end.anticipated_date, start.id, start.anticipated_date

    with patch.dict(app.config, {"SKIP_EVENT_LOGIC": True}):
        saved = _save(client, auth_header, session, end, anticipated=end_date + timedelta(days=5))

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    assert session.get(Event, start_id).anticipated_date == start_date
    assert session.get(Event, end_id).anticipated_date.date() == (end_date + timedelta(days=5)).date()


@pytest.mark.usefixtures("v2")
def test_a_milestone_can_t_be_dated_outside_its_phase(client, auth_header, session):
    """The save says to move the phase's end first."""
    _, (phase, _, event) = first_work_with(client, auth_header, session, _pushable)
    beyond = boundary(phase, EventPositionEnum.END).anticipated_date + timedelta(days=5)

    refused = _save(client, auth_header, session, event, anticipated=beyond)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "outside its phase" in refused.get_data(as_text=True)


def _push_past_the_end(work_phases):
    """A legislated phase's planned milestone, and how far to move it so a push carries a later one past the END."""
    for phase in work_phases:
        if not phase.legislated:
            continue
        end = boundary(phase, EventPositionEnum.END).anticipated_date
        top_level = [
            e for e in events(phase)
            if e.event_configuration.anchor_configuration_id is None and e.number_of_days == 0
            and e.event_configuration.event_position == EventPositionEnum.INTERMEDIATE
            and e.event_configuration.event_category_id != EventCategoryEnum.CALENDAR.value
            and e.event_configuration.role is None and e.anticipated_date < end
        ]
        for event, later in zip(top_level, top_level[1:]):
            if later.anticipated_date > event.anticipated_date:
                return phase, event, (end - later.anticipated_date).days + 1
    return None


@pytest.mark.usefixtures("v2")
def test_a_push_past_a_legislated_end_is_offered_and_then_refused(client, auth_header, session):
    """The check still offers the push, so the save can say why it can't, and the milestone can move alone."""
    _, (_, event, days) = first_work_with(client, auth_header, session, _push_past_the_end)
    event_id, moved = event.id, event.anticipated_date + timedelta(days=days)

    check = _check(client, auth_header, session, event, anticipated=moved)
    pushed = _save(client, auth_header, session, session.get(Event, event_id), push=True, anticipated=moved)
    alone = _save(client, auth_header, session, session.get(Event, event_id), anticipated=moved)

    assert (check.get("subsequent_event_push_required"), check.get("days_pushed")) == (True, days)
    assert pushed.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "outside its phase" in pushed.get_data(as_text=True)
    assert alone.status_code == HTTPStatus.OK, alone.json
    session.expire_all()
    assert session.get(Event, event_id).anticipated_date.date() == moved.date()


@pytest.mark.usefixtures("v2")
def test_the_check_leaves_a_change_refused_either_way_to_the_save(client, auth_header, session):
    """A legislated phase's milestone past its END is refused with the push or without, so the check offers nothing."""
    _, (phase, event, _) = first_work_with(client, auth_header, session, _push_past_the_end)
    event_id = event.id
    beyond = boundary(phase, EventPositionEnum.END).anticipated_date + timedelta(days=5)

    check = _check(client, auth_header, session, event, anticipated=beyond)
    refused = _save(client, auth_header, session, session.get(Event, event_id), anticipated=beyond)

    assert not check.get("subsequent_event_push_required")
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def _calendar_child(work_phases):
    """A calendar entry dated from a planned milestone, and that milestone."""
    for phase in work_phases:
        for event in events(phase):
            link = WorkCalendarEvent.query.filter_by(source_event_id=event.id, is_active=True).first()
            dated = event.event_configuration.visibility in (
                EventTemplateVisibilityEnum.MANDATORY, EventTemplateVisibilityEnum.SUGGESTED)
            if link and dated and event.event_configuration.event_position == EventPositionEnum.INTERMEDIATE:
                return event, link
    return None


@pytest.mark.usefixtures("v2")
def test_calendar_entries_follow_their_milestone(client, auth_header, session):
    """Moving a milestone re-dates its calendar entries, which the current engine never saves."""
    _, (event, link) = first_work_with(client, auth_header, session, _calendar_child)
    configuration = link.event_configuration
    expected = event.anticipated_date + timedelta(days=1 + configuration.offset_days + (
        event.number_of_days if configuration.anchor_point.value == "END" else 0))
    entry_id = link.calendar_event_id

    saved = _save(client, auth_header, session, event, anticipated=event.anticipated_date + timedelta(days=1))

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    assert session.get(CalendarEvent, entry_id).anticipated_date == expected


def _repeatable_with_child(work_phases):
    """A phase's OPTIONAL top-level milestone that has a child milestone, and the phase."""
    for phase in work_phases:
        for configuration in EventConfiguration.query.filter_by(
                work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
                anchor_configuration_id=None, event_position=EventPositionEnum.INTERMEDIATE):
            if EventConfiguration.query.filter(
                    EventConfiguration.anchor_configuration_id == configuration.id, EventConfiguration.is_active,
                    EventConfiguration.event_category_id != EventCategoryEnum.CALENDAR.value).first():
                return phase, configuration
    return None


@pytest.mark.usefixtures("v2")
def test_a_repeated_milestone_s_children_follow_their_own_parent(client, auth_header, session):
    """With a milestone added twice, moving the second moves its children, not the first one's."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _repeatable_with_child)
    start = boundary(phase, EventPositionEnum.START).anticipated_date
    added = []
    for day in (start + timedelta(days=2), start + timedelta(days=3)):
        request = {"name": configuration.name, "event_configuration_id": configuration.id,
                   "anticipated_date": day.isoformat(), "number_of_days": configuration.number_of_days or 0}
        session.expunge_all()
        response = client.post(f"/api/v1/milestones/workphases/{phase.id}/events", json=request, headers=auth_header)
        assert response.status_code == HTTPStatus.CREATED, response.json
        added.append(response.json["id"])
    children = {parent: [e.id for e in Event.query.filter_by(source_event_id=parent)] for parent in added}
    before = {child: session.get(Event, child).anticipated_date for ids in children.values() for child in ids}
    second = session.get(Event, added[1])

    saved = _save(client, auth_header, session, second, anticipated=second.anticipated_date + timedelta(days=2))

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    assert {c: session.get(Event, c).anticipated_date - before[c] for c in children[added[0]]} == {
        c: timedelta() for c in children[added[0]]}
    assert {c: session.get(Event, c).anticipated_date - before[c] for c in children[added[1]]} == {
        c: timedelta(days=2) for c in children[added[1]]}
