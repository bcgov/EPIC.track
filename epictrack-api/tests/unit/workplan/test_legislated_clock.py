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
"""Tests for extensions, suspensions and resumptions moving a legislated phase's plan, under the v2 engine."""
from datetime import timedelta
from http import HTTPStatus

import pytest

from api.models import PRIMARY_CATEGORIES, Event, EventConfiguration, InterruptionKind, WorkPhase
from api.models.event_category import EventCategoryEnum
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.workplan.core.days import TIME_LIMIT_EXTENSION, TIME_LIMIT_RESUMPTION, TIME_LIMIT_SUSPENSION
from api.workplan.shared_limits import sharing_phases
from tests.unit.workplan.work_plan_api import boundary, events, first_work_with, record_responsibility
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import factory_auth_header

pytestmark = pytest.mark.usefixtures("v2")

_PRIMARY = {category.value for category in PRIMARY_CATEGORIES}


def _optional(phase, wanted):
    return next((
        configuration for configuration in EventConfiguration.query.filter_by(
            work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
            anchor_configuration_id=None).order_by(EventConfiguration.id)
        if wanted(configuration)
    ), None)


def _legislated_with(wanted):
    """A legislated phase with its own time limit, the next phase, and its OPTIONAL milestone `wanted` picks."""
    def find(work_phases):
        for phase, after in zip(work_phases, work_phases[1:]):
            own_limit = phase.legislated and len(sharing_phases(phase, work_phases)) == 1
            configuration = _optional(phase, wanted) if own_limit else None
            if configuration:
                return phase, after, configuration
        return None
    return find


def _role(role):
    return lambda configuration: configuration.role == role


def _request(configuration, day, days=0, dated=True):
    """The milestone's fields, with the first kind when dating a suspension needs one."""
    request = {
        "name": configuration.name, "event_configuration_id": configuration.id, "anticipated_date": day.isoformat(),
        "number_of_days": days, **({"actual_date": day.isoformat()} if dated else {}),
    }
    if dated and configuration.role == TIME_LIMIT_SUSPENSION:
        kind = InterruptionKind.query.filter_by(role=configuration.role).order_by(InterruptionKind.sort_order).first()
        request["interruption_kind_id"] = kind.id
    return request


def _add(client, auth_header, session, phase_id, request, push=False):
    """Add a milestone. An extension's phase gets its Overage Responsibility first, as the form saves it with one."""
    if session.get(EventConfiguration, request["event_configuration_id"]).role == TIME_LIMIT_EXTENSION:
        record_responsibility(client, auth_header, session, phase_id)
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events={str(push).lower()}",
                       json=request, headers=auth_header)


def _check(client, auth_header, session, request, event_id=None):
    session.expunge_all()
    query = f"?event_id={event_id}" if event_id else ""
    response = client.post(f"/api/v1/milestones/check-events{query}", json=request, headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return response.json


def _save(client, auth_header, session, event_id, request):
    session.expunge_all()
    return client.put(f"/api/v1/milestones/events/{event_id}?push_events=false", json=request, headers=auth_header)


def _planned(event_ids, session):
    session.expire_all()
    return {event_id: session.get(Event, event_id).anticipated_date.date() for event_id in event_ids}


def _later_in_phase(phase, day):
    return [
        e.id for e in events(phase)
        if e.event_configuration.event_position == EventPositionEnum.INTERMEDIATE and e.actual_date is None
        and e.event_configuration.anchor_configuration_id is None
        and e.event_configuration.event_category_id in _PRIMARY and e.anticipated_date > day
    ]


@pytest.mark.parametrize("push", [False, True], ids=["no push", "push"])
def test_a_dated_extension_moves_the_legislated_end_and_the_later_phases(client, auth_header, session, push):
    """The END on its deadline follows the extension's days, with or without a push, and the dry run says so."""
    _, (phase, after, configuration) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_EXTENSION)))
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2)
    end, next_start, later = boundary(phase, EventPositionEnum.END).id, boundary(after, EventPositionEnum.START).id, \
        _later_in_phase(phase, day)
    before = _planned([end, next_start, *later], session)
    phase_id, request = phase.id, _request(configuration, day, days=10)

    check = _check(client, auth_header, session, request)
    added = _add(client, auth_header, session, phase_id, request, push=push)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert (check["days_pushed"], check["subsequent_event_push_required"], check["phase_end_push_required"]) == (
        10, bool(later), False)
    moved = timedelta(days=10)
    assert _planned([end, next_start], session) == {end: before[end] + moved, next_start: before[next_start] + moved}
    assert _planned(later, session) == {i: before[i] + (moved if push else timedelta()) for i in later}


def test_an_extension_s_push_past_an_end_off_its_deadline_is_offered_and_then_refused(client, auth_header, session):
    """The END stays put, so the push would carry a milestone past it: the check still offers it, and the save says why."""
    _, (phase, _, configuration) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_EXTENSION)))
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2)
    later, end = _later_in_phase(phase, day), boundary(phase, EventPositionEnum.END)
    off_deadline = end.anticipated_date + timedelta(days=5)
    end_moved = _save(client, auth_header, session, end.id, {
        "name": end.name, "event_configuration_id": end.event_configuration_id,
        "anticipated_date": off_deadline.isoformat()})
    assert end_moved.status_code == HTTPStatus.OK, end_moved.json
    assert later
    days = (off_deadline.date() - min(_planned(later, session).values())).days + 1
    phase_id, request = phase.id, _request(configuration, day, days=days)

    check = _check(client, auth_header, session, request)
    pushed = _add(client, auth_header, session, phase_id, request, push=True)
    alone = _add(client, auth_header, session, phase_id, request)

    assert (check["subsequent_event_push_required"], check["days_pushed"]) == (True, days)
    assert pushed.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "outside its phase" in pushed.get_data(as_text=True)
    assert alone.status_code == HTTPStatus.CREATED, alone.json


def test_a_comment_period_extension_leaves_the_end_where_it_is(client, auth_header, session):
    """A PCP Time Limit Extension lengthens only the comment period, so the legislated END stays."""
    pcp = lambda c: c.event_category_id == EventCategoryEnum.EXTENSION.value and c.role is None  # noqa: E731
    _, (phase, _, configuration) = first_work_with(client, auth_header, session, _legislated_with(pcp))
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2)
    end = boundary(phase, EventPositionEnum.END).id
    before = _planned([end], session)

    added = _add(client, auth_header, session, phase.id, _request(configuration, day, days=10), push=True)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert _planned([end], session) == before


def test_a_dated_extension_s_days_are_a_correction(client, auth_header, jwt, session):
    """Only a correct_dates user can change them once it's dated, and the END on its deadline moves with them."""
    _, (phase, _, configuration) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_EXTENSION)))
    end = boundary(phase, EventPositionEnum.END).id
    request = _request(configuration, boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2), 10)
    added = _add(client, auth_header, session, phase.id, request)
    extended = _planned([end], session)[end]
    editor = {**TestJwtClaims.staff_admin_role,
              "realm_access": {"roles": ["staff", "create", "edit", "extended_edit", "view"]}}

    refused = _save(client, factory_auth_header(jwt=jwt, claims=editor), session, added.json["id"],
                    {**request, "number_of_days": 12})
    corrected = _save(client, auth_header, session, added.json["id"], {**request, "number_of_days": 12})

    assert refused.status_code == HTTPStatus.FORBIDDEN
    assert corrected.status_code == HTTPStatus.OK, corrected.json
    assert _planned([end], session)[end] == extended + timedelta(days=2)


def test_a_suspension_and_its_resumption_move_the_plan(client, auth_header, session):
    """The estimate moves the END on its deadline; the resumption records the days suspended, which replace it."""
    _, (phase, after, suspension) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_SUSPENSION)))
    resumption = _optional(phase, _role(TIME_LIMIT_RESUMPTION))
    start = boundary(phase, EventPositionEnum.START).anticipated_date
    end, next_start = boundary(phase, EventPositionEnum.END).id, boundary(after, EventPositionEnum.START).id
    before, phase_id = _planned([end, next_start], session), phase.id
    suspended_on, resumed_on = start + timedelta(days=2), start + timedelta(days=12)
    suspend, resume = _request(suspension, suspended_on, days=6), _request(resumption, resumed_on)

    suspended = _add(client, auth_header, session, phase_id, suspend)
    after_suspension = _planned([end, next_start], session)
    work_phase = session.get(WorkPhase, phase_id)
    state = (work_phase.is_suspended, work_phase.suspended_date.date())
    resumed = _add(client, auth_header, session, phase_id, resume)

    assert (suspended.status_code, resumed.status_code) == (HTTPStatus.CREATED, HTTPStatus.CREATED), resumed.json
    assert after_suspension == {i: day + timedelta(days=6) for i, day in before.items()}
    assert state == (True, suspended_on.date())
    assert _planned([end, next_start], session) == {i: day + timedelta(days=10) for i, day in before.items()}
    assert session.get(Event, resumed.json["id"]).number_of_days == 10
    assert session.get(WorkPhase, phase_id).is_suspended is False
    changed = _save(client, auth_header, session, resumed.json["id"], {**resume, "number_of_days": 3})
    assert changed.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert session.get(Event, resumed.json["id"]).number_of_days == 10


def test_a_resumption_needs_a_suspension(client, auth_header, session):
    """There's nothing to resume until a suspension is dated."""
    _, (phase, _, resumption) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_RESUMPTION)))
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2)

    refused = _add(client, auth_header, session, phase.id, _request(resumption, day))

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "no suspension" in refused.get_data(as_text=True)


def _opened(client, auth_header, session):
    """A legislated phase with an extension, opened by recording the end of every phase before it."""
    work, (phase, _, extension) = first_work_with(
        client, auth_header, session, _legislated_with(_role(TIME_LIMIT_EXTENSION)))
    for earlier in WorkPhase.query.filter(
            WorkPhase.work_id == work.id, WorkPhase.sort_order < phase.sort_order).order_by(WorkPhase.sort_order):
        if earlier.is_completed:
            continue
        end = boundary(earlier, EventPositionEnum.END)
        request = {"name": end.name, "event_configuration_id": end.event_configuration_id,
                   "anticipated_date": end.anticipated_date.isoformat(), "actual_date": end.anticipated_date.isoformat()}
        saved = _save(client, auth_header, session, end.id, request)
        assert saved.status_code == HTTPStatus.OK, saved.json
    return session.get(WorkPhase, phase.id), extension


def _record_late(client, auth_header, session, end, late):
    request = {"name": end.name, "event_configuration_id": end.event_configuration_id,
               "anticipated_date": end.anticipated_date.isoformat(), "actual_date": late.isoformat()}
    return request, _check(client, auth_header, session, request, end.id)["extension_days_required"]


def test_an_extension_dated_with_a_late_end_lets_the_phase_close(client, auth_header, session):
    """As the lock dialog does: the extension the gate asks for moves the END to its date, and the END then saves."""
    phase, extension = _opened(client, auth_header, session)
    end = boundary(phase, EventPositionEnum.END)
    end_id, late, phase_id = end.id, end.anticipated_date + timedelta(days=3), phase.id
    request, needed = _record_late(client, auth_header, session, end, late)

    added = _add(client, auth_header, session, phase_id, _request(extension, late, days=needed), push=True)
    recorded = _save(client, auth_header, session, end_id, request)

    assert (needed, added.status_code) == (3, HTTPStatus.CREATED), added.json
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    assert session.get(WorkPhase, phase_id).is_completed


def test_an_extension_after_an_end_planned_before_its_deadline_is_outside_the_phase(client, auth_header, session):
    """That END doesn't follow the deadline, so the Lead moves the phase's end first."""
    phase, extension = _opened(client, auth_header, session)
    end = boundary(phase, EventPositionEnum.END)
    late, phase_id = end.anticipated_date + timedelta(days=3), phase.id
    request = _request(extension, late)
    end.anticipated_date -= timedelta(days=5)
    session.commit()
    _, request["number_of_days"] = _record_late(client, auth_header, session, session.get(Event, end.id), late)

    refused = _add(client, auth_header, session, phase_id, request, push=True)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "outside its phase" in refused.get_data(as_text=True)
