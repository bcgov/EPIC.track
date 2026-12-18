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
"""Helpers for driving work plans through the API in tests."""
from datetime import timedelta
from http import HTTPStatus
from types import SimpleNamespace

from api.models import Event, EventConfiguration, Work, WorkPhase, WorkTemplate
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.phase_code import PhaseVisibilityEnum
from api.workplan.core.days import TIME_LIMIT_EXTENSION
from api.workplan.shared_limits import sharing_phases
from tests.utilities.helpers import prepare_work_payload

WORK_START = "2024-01-01T00:00:00-08:00"
DAYS_LATE = 3


def create_work(client, auth_header, session, work_type_id, title):
    """Create a work of this type through the API, starting on WORK_START."""
    payload = {**prepare_work_payload(), "work_type_id": work_type_id, "start_date": WORK_START, "simple_title": title}
    response = client.post("/api/v1/works", json=payload, headers=auth_header)
    assert response.status_code == HTTPStatus.CREATED, response.json
    return session.get(Work, response.json["id"])


def first_work(client, auth_header, session, title):
    """A work from the first template."""
    return create_work(client, auth_header, session, WorkTemplate.query.order_by(WorkTemplate.work_type_id).first()
                       .work_type_id, title)


def phases(work):
    """The work's regular phases, in order."""
    return WorkPhase.query.filter_by(work_id=work.id, visibility=PhaseVisibilityEnum.REGULAR).order_by(
        WorkPhase.sort_order).all()


def events(phase):
    """The phase's active milestones, by planned date."""
    return Event.query.join(EventConfiguration).filter(
        EventConfiguration.work_phase_id == phase.id, Event.is_active.is_(True)).order_by(Event.anticipated_date).all()


def boundary(phase, position):
    """The phase's START or END milestone."""
    return next(e for e in events(phase) if e.event_configuration.event_position == position)


def first_work_with(client, auth_header, session, wanted, title="Work plan"):
    """A work from the first template whose regular phases give `wanted(phases)` something."""
    for index, template in enumerate(WorkTemplate.query.order_by(WorkTemplate.work_type_id)):
        work = create_work(client, auth_header, session, template.work_type_id, f"{title} {index}")
        found = wanted(phases(work))
        if found:
            return work, found
    raise AssertionError("no test template has what the test needs")


def extension_configuration(phase):
    """The phase's Time Limit Extension configuration, if it has one."""
    return EventConfiguration.query.filter_by(
        work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
        role=TIME_LIMIT_EXTENSION).order_by(EventConfiguration.id).first()


def first_legislated_with_extension(work_phases):
    """The first legislated phase with a time limit of its own that can take a Time Limit Extension, with its configuration."""
    return next(((phase, extension_configuration(phase)) for phase in work_phases
                 if phase.legislated and len(sharing_phases(phase, work_phases)) == 1 and extension_configuration(phase)),
                None)


def under_way(client, auth_header, session, wanted=first_legislated_with_extension, title="Work plan"):
    """The phase `wanted` picks, with every phase before it completed and every milestone before its END dated."""
    work, (phase, extension) = first_work_with(client, auth_header, session, wanted, title)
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


def first_of_a_pair(work_phases):
    """The legislated phase whose time limit the next phase shares, with its extension configuration."""
    return next(((phase, extension_configuration(phase)) for phase, after in zip(work_phases, work_phases[1:])
                 if phase.legislated and after.shares_previous_time_limit), None)


def close_first_of_pair(session, review_id, review_days, gap_days=0):
    """Close the pair's first phase `review_days` after it started, with the second under way `gap_days` after the next day; returns the second's id."""
    review = session.get(WorkPhase, review_id)
    decision = next(p for p in phases(review.work) if p.sort_order > review.sort_order)
    start, end = boundary(review, EventPositionEnum.START), boundary(review, EventPositionEnum.END)
    end.actual_date = end.anticipated_date = start.actual_date + timedelta(days=review_days)
    review.is_completed = True
    decision_start, decision_end = boundary(decision, EventPositionEnum.START), boundary(decision, EventPositionEnum.END)
    decision_start.actual_date = decision_start.anticipated_date = end.actual_date + timedelta(days=1 + gap_days)
    decision_end.anticipated_date = decision_start.actual_date + timedelta(days=3)
    for event in events(decision):
        if event.event_configuration.event_position == EventPositionEnum.INTERMEDIATE:
            event.actual_date = decision_start.actual_date
    review.work.current_work_phase_id = decision.id
    session.commit()
    return decision.id


def milestone_request(configuration, planned, actual=None, days=0):
    """Add or save a milestone of this configuration."""
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": planned.isoformat(), "number_of_days": days}
    if actual is not None:
        request["actual_date"] = actual.isoformat()
    return request


def end_request(end, actual):
    """Record the END on this day."""
    return {"name": end.name, "event_configuration_id": end.event_configuration_id,
            "anticipated_date": end.anticipated_date.isoformat(), "actual_date": actual.isoformat()}


def check(client, auth_header, session, request, event_id=None):
    """The dry run's answer."""
    session.expunge_all()
    query = f"?event_id={event_id}" if event_id else ""
    response = client.post(f"/api/v1/milestones/check-events{query}", json=request, headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return response.json


def add(client, auth_header, session, phase_id, request):
    """Add a milestone, with a push."""
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=true",
                       json=request, headers=auth_header)


def save(client, auth_header, session, event_id, request, push=False):
    """Save a milestone."""
    session.expunge_all()
    return client.put(f"/api/v1/milestones/events/{event_id}?push_events={str(push).lower()}",
                      json=request, headers=auth_header)


def record_responsibility(client, auth_header, session, phase_id, party="PROPONENT"):
    """Record who's responsible for the phase going over its time limit."""
    session.expunge_all()
    response = client.post("/api/v1/overage-responsibilities", headers=auth_header, json={
        "work_phase_id": phase_id, "responsibility": party, "work_id": session.get(WorkPhase, phase_id).work_id})
    assert response.status_code == HTTPStatus.CREATED, response.json
    return response.json["id"]


def close_late(client, auth_header, session, phase_id, extension, pending_short_by=0, planned_before_end=0):
    """Record the END late, with its responsibility and an extension awaiting approval of the days asked for, less some."""
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    end_id, planned_end, late = end.id, end.anticipated_date, end.anticipated_date + timedelta(days=DAYS_LATE)
    request = end_request(end, late)
    needed = check(client, auth_header, session, request, end_id)["extension_days_required"]
    record_responsibility(client, auth_header, session, phase_id)
    added = add(client, auth_header, session, phase_id,
                milestone_request(extension, planned_end - timedelta(days=planned_before_end),
                                  days=needed - pending_short_by))
    assert (needed > 0, added.status_code) == (True, HTTPStatus.CREATED), added.json
    remaining = check(client, auth_header, session, request, end_id)["extension_days_required"]
    return end_id, late, added.json["id"], remaining, save(client, auth_header, session, end_id, request)


def phase_status(client, auth_header, session, phase_id):
    """The phase's entry in GET /works/<id>/phases."""
    session.expunge_all()
    work_id = session.get(WorkPhase, phase_id).work_id
    response = client.get(f"/api/v1/works/{work_id}/phases", headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return next(item for item in response.json if item["work_phase"]["id"] == phase_id)
