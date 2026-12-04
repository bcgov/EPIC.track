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
"""A legislated phase closed over its time while its extension awaits the Minister's approval, under both engines."""
from datetime import timedelta
from http import HTTPStatus
from types import SimpleNamespace

import pytest

from api.models import Event, EventConfiguration, InterruptionKind, Work, WorkPhase
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.workplan import engine
from api.workplan.core.days import TIME_LIMIT_EXTENSION
from tests.unit.workplan.work_plan_api import boundary, events, first_work_with, phases

DAYS_LATE = 3


@pytest.fixture(params=[engine.V1, engine.V2])
def phase_engine(app, request):
    """Run the test under each engine."""
    app.config["PHASE_ENGINE"] = request.param
    yield request.param
    app.config["PHASE_ENGINE"] = engine.V1


def _extension(phase):
    return EventConfiguration.query.filter_by(
        work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
        role=TIME_LIMIT_EXTENSION).order_by(EventConfiguration.id).first()


def _first_legislated_with_extension(work_phases):
    return next(((phase, _extension(phase)) for phase in work_phases if phase.legislated and _extension(phase)), None)


def _last_legislated_with_extension(work_phases):
    last = work_phases[-1]
    return (last, _extension(last)) if last.legislated and _extension(last) else None


def _under_way(client, auth_header, session, wanted=_first_legislated_with_extension):
    """The phase `wanted` picks, with every phase before it completed and every milestone before its END dated."""
    work, (phase, extension) = first_work_with(client, auth_header, session, wanted)
    for earlier in phases(work):
        start = boundary(earlier, EventPositionEnum.START)
        start.actual_date = start.anticipated_date
        if earlier.id == phase.id:
            for event in events(earlier):
                if event.event_configuration.event_position == EventPositionEnum.INTERMEDIATE:
                    event.actual_date = start.actual_date
            break
        end = boundary(earlier, EventPositionEnum.END)
        end.actual_date = end.anticipated_date
        earlier.is_completed = True
    work.current_work_phase_id = phase.id
    session.commit()
    return phase.id, SimpleNamespace(id=extension.id, name=extension.name)


def _milestone_request(configuration, planned, actual=None, days=0):
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": planned.isoformat(), "number_of_days": days}
    if actual is not None:
        request["actual_date"] = actual.isoformat()
        kind = InterruptionKind.query.filter_by(role=TIME_LIMIT_EXTENSION).order_by(InterruptionKind.sort_order).first()
        request["interruption_kind_id"] = kind.id
    return request


def _end_request(end, actual):
    return {"name": end.name, "event_configuration_id": end.event_configuration_id,
            "anticipated_date": end.anticipated_date.isoformat(), "actual_date": actual.isoformat()}


def _check(client, auth_header, session, request, event_id=None):
    session.expunge_all()
    query = f"?event_id={event_id}" if event_id else ""
    response = client.post(f"/api/v1/milestones/check-events{query}", json=request, headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return response.json


def _add(client, auth_header, session, phase_id, request):
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=true",
                       json=request, headers=auth_header)


def _save(client, auth_header, session, event_id, request, push=False):
    session.expunge_all()
    return client.put(f"/api/v1/milestones/events/{event_id}?push_events={str(push).lower()}",
                      json=request, headers=auth_header)


def _close_late(client, auth_header, session, phase_id, extension, pending_short_by=0, planned_before_end=0):
    """Record the END late, with an extension awaiting approval of the days the check asks for, less some."""
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    end_id, planned_end, late = end.id, end.anticipated_date, end.anticipated_date + timedelta(days=DAYS_LATE)
    request = _end_request(end, late)
    needed = _check(client, auth_header, session, request, end_id)["extension_days_required"]
    added = _add(client, auth_header, session, phase_id,
                 _milestone_request(extension, planned_end - timedelta(days=planned_before_end),
                                    days=needed - pending_short_by))
    assert (needed > 0, added.status_code) == (True, HTTPStatus.CREATED), added.json
    remaining = _check(client, auth_header, session, request, end_id)["extension_days_required"]
    return end_id, late, added.json["id"], remaining, _save(client, auth_header, session, end_id, request)


def test_an_extension_awaiting_approval_lets_the_phase_close(client, auth_header, session, phase_engine):
    """The undated extension covers the days over, the END saves, and the next phase is under way."""
    phase_id, extension = _under_way(client, auth_header, session)

    _, _, extension_id, remaining, recorded = _close_late(client, auth_header, session, phase_id, extension)

    assert (remaining, recorded.status_code) == (0, HTTPStatus.OK), recorded.json
    session.expire_all()
    phase = session.get(WorkPhase, phase_id)
    assert phase.is_completed
    assert session.get(Event, extension_id).actual_date is None
    assert session.get(Work, phase.work_id).current_work_phase_id != phase_id


def test_an_extension_awaiting_approval_doesn_t_hold_up_the_end_after_it(client, auth_header, session, phase_engine):
    """Planned before the END, its missing actual date doesn't stop the END being recorded."""
    phase_id, extension = _under_way(client, auth_header, session)

    _, _, _, _, recorded = _close_late(client, auth_header, session, phase_id, extension, planned_before_end=1)

    assert recorded.status_code == HTTPStatus.OK, recorded.json


def test_an_extension_awaiting_approval_must_cover_the_days_over(client, auth_header, session, phase_engine):
    """One day short, the END is refused, naming the day still needed."""
    phase_id, extension = _under_way(client, auth_header, session)

    _, _, _, remaining, refused = _close_late(client, auth_header, session, phase_id, extension, pending_short_by=1)

    assert (remaining, refused.status_code) == (1, HTTPStatus.UNPROCESSABLE_ENTITY)
    assert "at least 1 day first" in refused.get_data(as_text=True)
    assert not session.get(WorkPhase, phase_id).is_completed


def _plan_of(session, work_id, but):
    session.expire_all()
    milestones = {
        e.id: (e.anticipated_date, e.actual_date) for e in Event.query.filter_by(work_id=work_id, is_active=True)
        if e.id not in but and e.source_event_id not in but
    }
    work_phases = {p.id: (p.start_date, p.end_date, p.is_completed) for p in WorkPhase.query.filter_by(work_id=work_id)}
    return milestones, work_phases, session.get(Work, work_id).current_work_phase_id


@pytest.mark.parametrize("approved_as", ["the one awaiting approval", "a new one"])
def test_an_extension_approved_after_the_phase_ended_moves_nothing(
        client, auth_header, session, phase_engine, approved_as):
    """Dated after the END, with a push, it only adds to the completed phase's time allowed."""
    phase_id, extension = _under_way(client, auth_header, session)
    end_id, late, pending_id, _, recorded = _close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    work_id = session.get(WorkPhase, phase_id).work_id
    approved = late + timedelta(days=2)
    days = session.get(Event, pending_id).number_of_days
    request = _milestone_request(extension, late - timedelta(days=DAYS_LATE), approved, days)
    before = _plan_of(session, work_id, {pending_id})

    if approved_as == "a new one":
        check = _check(client, auth_header, session, request)
        saved = _add(client, auth_header, session, phase_id, request)
        new_id = saved.json.get("id")
    else:
        check = _check(client, auth_header, session, request, pending_id)
        saved = _save(client, auth_header, session, pending_id, request, push=True)
        new_id = pending_id

    assert saved.status_code in (HTTPStatus.OK, HTTPStatus.CREATED), saved.json
    assert (check["days_pushed"], check["subsequent_event_push_required"]) == (0, False)
    assert _plan_of(session, work_id, {pending_id, new_id}) == before
    assert session.get(Event, new_id).actual_date.date() == approved.date()
    assert session.get(Event, end_id).actual_date.date() == late.date()


def test_the_last_phase_closes_the_work_with_an_extension_awaiting_approval(
        client, auth_header, session, phase_engine):
    """The work's last phase needs only its own days over covered, not every legislated phase's netted together."""
    phase_id, extension = _under_way(client, auth_header, session, _last_legislated_with_extension)

    _, _, _, remaining, recorded = _close_late(client, auth_header, session, phase_id, extension)

    assert (remaining, recorded.status_code) == (0, HTTPStatus.OK), recorded.json
    session.expire_all()
    assert session.get(WorkPhase, phase_id).is_completed


@pytest.mark.parametrize("decision", ["refused", "fewer days"])
def test_the_minister_s_decision_can_be_recorded_after_the_phase_closed(
        client, auth_header, session, phase_engine, decision):
    """Deleting the extension or lowering its days saves; the completed phase then shows its days over."""
    phase_id, extension = _under_way(client, auth_header, session)
    _, _, pending_id, _, recorded = _close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    pending = session.get(Event, pending_id)
    planned, days = pending.anticipated_date, pending.number_of_days

    if decision == "refused":
        session.expunge_all()
        saved = client.delete(f"/api/v1/milestones/events/{pending_id}", headers=auth_header)
    else:
        saved = _save(client, auth_header, session, pending_id, _milestone_request(extension, planned, days=days - 1))

    assert saved.status_code == HTTPStatus.OK, saved.json
    status = _status(client, auth_header, session, phase_id)
    assert status["work_phase"]["is_completed"]
    assert (status["extension_days_needed"], status["pending_extension_days"]) == (
        (days, 0) if decision == "refused" else (1, days - 1))


def _status(client, auth_header, session, phase_id):
    session.expunge_all()
    work_id = session.get(WorkPhase, phase_id).work_id
    response = client.get(f"/api/v1/works/{work_id}/phases", headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return next(item for item in response.json if item["work_phase"]["id"] == phase_id)


def test_the_phases_say_what_extension_is_needed_and_what_awaits_approval(client, auth_header, session, phase_engine):
    """The current phase's need, as if it ended today, drops by an extension awaiting approval; the phase keeps it."""
    phase_id, extension = _under_way(client, auth_header, session)
    before = _status(client, auth_header, session, phase_id)
    planned_end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END).anticipated_date

    added = _add(client, auth_header, session, phase_id, _milestone_request(extension, planned_end, days=4))
    after = _status(client, auth_header, session, phase_id)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert (before["pending_extension_days"], after["pending_extension_days"]) == (0, 4)
    assert before["extension_days_needed"] > 4
    assert after["extension_days_needed"] == before["extension_days_needed"] - 4
    assert after["total_number_of_days"] == before["total_number_of_days"]
