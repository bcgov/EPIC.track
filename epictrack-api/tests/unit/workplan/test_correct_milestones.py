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
"""Tests for correcting and deleting dated milestones, which correct_dates users do under the v2 engine."""
from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import Event, EventConfiguration, WorkPhase
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.workplan import engine
from api.workplan.shared_limits import sharing_phases
from tests.unit.workplan.work_plan_api import (
    boundary, check, close_late, events, first_work, first_work_with, phases, record_responsibility, under_way)
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import factory_auth_header

EDITOR = {**TestJwtClaims.staff_admin_role, "realm_access": {"roles": ["staff", "create", "edit", "delete", "view"]}}
EXTENDED_EDITOR = {**TestJwtClaims.staff_admin_role,
                   "realm_access": {"roles": ["staff", "create", "edit", "delete", "extended_edit", "view"]}}


def _fields(event, **dates):
    return {
        "name": event.name, "event_configuration_id": event.event_configuration_id,
        "anticipated_date": event.anticipated_date.isoformat(), "number_of_days": event.number_of_days or 0,
        **({"actual_date": event.actual_date.isoformat()} if event.actual_date else {}),
        **{name: day.isoformat() for name, day in dates.items()},
    }


def _save(client, headers, session, event_id, request):
    session.expunge_all()
    return client.put(f"/api/v1/milestones/events/{event_id}?push_events=false", json=request, headers=headers)


def _record_end(client, auth_header, session, phase):
    """Record the phase's END on its planned day, which opens the next phase."""
    end = boundary(phase, EventPositionEnum.END)
    saved = _save(client, auth_header, session, end.id, _fields(end, actual_date=end.anticipated_date))
    assert saved.status_code == HTTPStatus.OK, saved.json
    return session.get(Event, end.id)


def _first_phase_recorded(client, auth_header, session):
    work = first_work(client, auth_header, session, "Correct a milestone")
    first, second = phases(work)[:2]
    end = _record_end(client, auth_header, session, first)
    return work, first, second, end


@pytest.mark.usefixtures("v2")
def test_correcting_an_end_needs_correct_dates_and_moves_the_start_dated_with_it(client, auth_header, jwt, session):
    """extended_edit alone is refused; a correct_dates user's correction moves the next START and the plan after it."""
    _, _, second, end = _first_phase_recorded(client, auth_header, session)
    start, second_end = boundary(second, EventPositionEnum.START), boundary(second, EventPositionEnum.END)
    start_id, second_end_id, planned_end = start.id, second_end.id, second_end.anticipated_date
    corrected = _fields(end, actual_date=end.actual_date + timedelta(days=2))

    refused = _save(client, factory_auth_header(jwt=jwt, claims=EXTENDED_EDITOR), session, end.id, corrected)
    saved = _save(client, auth_header, session, end.id, corrected)

    assert refused.status_code == HTTPStatus.FORBIDDEN
    assert saved.status_code == HTTPStatus.OK, saved.json
    assert session.get(Event, start_id).actual_date.date() == (end.actual_date + timedelta(days=3)).date()
    assert session.get(Event, second_end_id).anticipated_date.date() == (planned_end + timedelta(days=2)).date()


@pytest.mark.usefixtures("v2")
def test_the_check_names_each_phase_a_correction_moves(client, auth_header, session):
    """The next phase is pulled back with the corrected END, which isn't listed itself."""
    work, first, second, end = _first_phase_recorded(client, auth_header, session)
    start = boundary(second, EventPositionEnum.START)
    later = [phase.id for phase in phases(work)[1:]]

    answer = check(client, auth_header, session, _fields(end, actual_date=end.actual_date - timedelta(days=2)), end.id)

    moves = answer["phase_moves"]
    assert moves[0]["work_phase_id"] == second.id and moves[0]["name"] == second.name
    assert (moves[0]["start_from"], moves[0]["start_to"]) == (
        start.actual_date.date().isoformat(), (start.actual_date - timedelta(days=2)).date().isoformat())
    assert [move["work_phase_id"] for move in moves] == later
    assert first.id not in [move["work_phase_id"] for move in moves]


@pytest.mark.usefixtures("v2")
def test_the_check_keeps_apart_the_phases_only_the_push_moves(client, auth_header, session):
    """Correcting the first START moves the later phases only if the later milestones move with it."""
    work = first_work(client, auth_header, session, "Correct the first start")
    start = boundary(phases(work)[0], EventPositionEnum.START)
    saved = _save(client, auth_header, session, start.id, _fields(start, actual_date=start.anticipated_date))
    assert saved.status_code == HTTPStatus.OK, saved.json
    start = session.get(Event, start.id)
    every = [phase.id for phase in phases(work)]

    answer = check(client, auth_header, session, _fields(start, actual_date=start.actual_date + timedelta(days=2)),
                   start.id)

    assert answer["subsequent_event_push_required"]
    assert answer["phase_moves"] == []
    assert [move["work_phase_id"] for move in answer["phase_moves_with_push"]] == every


def _second_phase_milestone(work_phases):
    """The first two phases, and a top-level milestone inside the second."""
    first, second = work_phases[:2]
    dated = next((e for e in events(second) if e.event_configuration.event_position == EventPositionEnum.INTERMEDIATE
                  and e.event_configuration.anchor_configuration_id is None), None)
    return (first, second, dated) if dated else None


@pytest.mark.usefixtures("v2")
def test_a_correction_never_moves_another_actual_date(client, auth_header, session):
    """A recorded milestone the correction would leave outside its phase is named."""
    _, (first, second, dated) = first_work_with(client, auth_header, session, _second_phase_milestone)
    end, start = boundary(first, EventPositionEnum.END), boundary(second, EventPositionEnum.START)
    # Recorded as v1 would leave them, without running the first END's outcome.
    end.actual_date, start.actual_date, dated.actual_date = end.anticipated_date, start.anticipated_date, \
        start.anticipated_date
    first.is_completed = True
    session.commit()
    corrected, name = _fields(end, actual_date=end.actual_date + timedelta(days=3)), dated.name

    refused = _save(client, auth_header, session, end.id, corrected)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert f"'{name}' can't be dated outside its phase" in refused.get_data(as_text=True)


@pytest.mark.usefixtures("v2")
def test_a_corrected_legislated_end_can_t_go_over_its_time(client, auth_header, session):
    """The overage rule runs again, and the refused correction changes nothing."""
    work, (legislated, before) = first_work_with(client, auth_header, session, _legislated_after_another)
    for phase in [before, legislated]:
        end = _record_end(client, auth_header, session, session.get(WorkPhase, phase.id))
    end_id, recorded_on = end.id, end.actual_date

    refused = _save(client, auth_header, session, end_id, _fields(end, actual_date=recorded_on + timedelta(days=5)))

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "at least 5 days" in refused.get_data(as_text=True)
    session.expire_all()
    assert session.get(Event, end_id).actual_date == recorded_on


def _legislated_after_another(work_phases):
    """The second phase, if it's legislated with a time limit of its own, and the phase before it."""
    return next(((phase, previous) for previous, phase in zip(work_phases, work_phases[1:2])
                 if phase.legislated and len(sharing_phases(phase, work_phases)) == 1), None)


def _extension(phase):
    return EventConfiguration.query.filter_by(
        work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
        anchor_configuration_id=None, role="TIME_LIMIT_EXTENSION").first()


def _second_phase_legislated_with_extension(work_phases):
    return next(((phase, None) for phase in work_phases[1:2]
                 if phase.legislated and len(sharing_phases(phase, work_phases)) == 1 and _extension(phase)), None)


def test_deleting_a_dated_extension_needs_correct_dates_and_shortens_the_deadline(
        app, client, auth_header, jwt, session):
    """Under v1 it's locked; under v2 extended_edit alone is refused, and a correct_dates user's delete brings the END back."""
    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        _, (second, _) = first_work_with(client, auth_header, session, _second_phase_legislated_with_extension)
    configuration, end = _extension(second), boundary(second, EventPositionEnum.END)
    end_id, planned_end = end.id, end.anticipated_date
    day = boundary(second, EventPositionEnum.START).anticipated_date + timedelta(days=2)
    request = {"name": configuration.name, "event_configuration_id": configuration.id, "anticipated_date": day.isoformat(),
               "actual_date": day.isoformat(), "number_of_days": 10}

    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        record_responsibility(client, auth_header, session, second.id)
        session.expunge_all()
        added = client.post(f"/api/v1/milestones/workphases/{second.id}/events?push_events=false", json=request,
                            headers=auth_header)
        extended = _planned_end(session, end_id)
        url = f"/api/v1/milestones/events/{added.json['id']}"
        refused = client.delete(url, headers=factory_auth_header(jwt=jwt, claims=EXTENDED_EDITOR))
    locked = client.delete(url, headers=auth_header)
    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        deleted = client.delete(url, headers=auth_header)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert extended == (planned_end + timedelta(days=10)).date()
    assert (refused.status_code, locked.status_code) == (HTTPStatus.FORBIDDEN, HTTPStatus.UNPROCESSABLE_ENTITY)
    assert deleted.status_code == HTTPStatus.OK, deleted.json
    assert _planned_end(session, end_id) == planned_end.date()
    assert session.get(Event, added.json["id"]).is_deleted


@pytest.mark.usefixtures("v2")
def test_deleting_the_extension_a_closed_phase_needed_is_refused(client, auth_header, session):
    """Without it the completed legislated phase would be over its time, so the delete rolls back."""
    phase_id, extension = under_way(client, auth_header, session)
    _, late, extension_id, _, closed = close_late(client, auth_header, session, phase_id, extension)
    dated = _save(client, auth_header, session, extension_id, _fields(session.get(Event, extension_id), actual_date=late))

    refused = client.delete(f"/api/v1/milestones/events/{extension_id}", headers=auth_header)

    assert (closed.status_code, dated.status_code) == (HTTPStatus.OK, HTTPStatus.OK), dated.json
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "Time Limit Extension of at least" in refused.get_data(as_text=True)
    session.expire_all()
    assert not session.get(Event, extension_id).is_deleted


def _planned_end(session, end_id):
    session.expire_all()
    return session.get(Event, end_id).anticipated_date.date()


def _optional_without_role(work_phases):
    """The first phase, and an OPTIONAL top-level milestone in it that takes no interruption kind."""
    configuration = EventConfiguration.query.filter_by(
        work_phase_id=work_phases[0].id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
        anchor_configuration_id=None, event_position=EventPositionEnum.INTERMEDIATE, role=None).first()
    return (work_phases[0], configuration) if configuration else None


@pytest.mark.parametrize("phase_engine", [engine.V1, engine.V2])
def test_bulk_delete_leaves_dated_milestones(app, client, auth_header, session, phase_engine):
    """It's refused for a dated milestone under either engine, as deleting one at a time is."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _optional_without_role)
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=1)
    request = {"name": configuration.name, "event_configuration_id": configuration.id, "anticipated_date": day.isoformat(),
               "actual_date": day.isoformat(), "number_of_days": configuration.number_of_days or 0}
    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        session.expunge_all()
        added = client.post(f"/api/v1/milestones/workphases/{phase.id}/events", json=request, headers=auth_header)

    with patch.dict(app.config, {"PHASE_ENGINE": phase_engine}):
        refused = client.delete(f"/api/v1/milestones/events?milestone_ids={added.json['id']}", headers=auth_header)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    session.expire_all()
    assert session.get(Event, added.json["id"]).is_active


def test_v1_saves_a_corrected_date_without_re_planning(app, client, auth_header, jwt, session):
    """As today: any editor can change a recorded date, and nothing else moves."""
    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        _, _, second, end = _first_phase_recorded(client, auth_header, session)
    start = boundary(second, EventPositionEnum.START)
    start_id, started_on = start.id, start.actual_date

    saved = _save(client, factory_auth_header(jwt=jwt, claims=EDITOR), session, end.id,
                  _fields(end, actual_date=end.actual_date + timedelta(days=2)))

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    assert session.get(Event, start_id).actual_date == started_on


@pytest.mark.parametrize("phase_engine", [engine.V1, engine.V2])
def test_the_api_says_which_engine_runs(app, client, phase_engine):
    """The web offers corrections only under v2."""
    with patch.dict(app.config, {"PHASE_ENGINE": phase_engine}):
        response = client.get("/api/v1/meta/info")

    assert response.json["phase_engine"] == phase_engine
