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
"""The phase's Overage Responsibility is the cause of its going over its original time limit, extended or not."""
from datetime import timedelta
from http import HTTPStatus

import pytest

from api.models import Event, WorkPhase
from api.models.event_template import EventPositionEnum
from tests.unit.workplan.work_plan_api import (
    DAYS_LATE, add, boundary, check, end_request, milestone_request, phase_status, record_responsibility, save,
    under_way)


def _remove_responsibility(client, auth_header, session, phase_id, responsibility_id):
    session.expunge_all()
    work_id = session.get(WorkPhase, phase_id).work_id
    response = client.delete(f"/api/v1/overage-responsibilities/{responsibility_id}?work_id={work_id}",
                             headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.get_data(as_text=True)


def _end_late(session, phase_id):
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    return end.id, end.anticipated_date, end_request(end, end.anticipated_date + timedelta(days=DAYS_LATE))


def test_closing_over_the_original_limit_needs_a_responsibility_even_with_an_extension(
        client, auth_header, session, phase_engine):
    """An extension covering the days over doesn't stand in for who's responsible for them."""
    phase_id, extension = under_way(client, auth_header, session)
    end_id, planned_end, request = _end_late(session, phase_id)
    needed = check(client, auth_header, session, request, end_id)["extension_days_required"]
    responsibility_id = record_responsibility(client, auth_header, session, phase_id)
    added = add(client, auth_header, session, phase_id, milestone_request(extension, planned_end, days=needed))
    assert added.status_code == HTTPStatus.CREATED, added.json
    _remove_responsibility(client, auth_header, session, phase_id, responsibility_id)

    without = check(client, auth_header, session, request, end_id)
    refused = save(client, auth_header, session, end_id, request)
    record_responsibility(client, auth_header, session, phase_id, "NATION")
    with_one = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert (without["extension_days_required"], without["overage_responsibility_required"]) == (0, True)
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "Overage Responsibility" in refused.get_data(as_text=True)
    assert with_one["overage_responsibility_required"] is False
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    session.expire_all()
    assert session.get(WorkPhase, phase_id).is_completed


def test_a_phase_within_its_original_limit_needs_no_responsibility(client, auth_header, session, phase_engine):
    """Recorded on its planned END, the phase closes with nothing more to say."""
    phase_id, _ = under_way(client, auth_header, session)
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    end_id, request = end.id, end_request(end, end.anticipated_date)

    dry_run = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert (dry_run["extension_days_required"], dry_run["overage_responsibility_required"]) == (0, False)
    assert recorded.status_code == HTTPStatus.OK, recorded.json


@pytest.mark.usefixtures("v2")
def test_under_v2_an_extension_takes_its_cause_from_the_phase_s_responsibility(client, auth_header, session):
    """Adding or dating one needs the phase's responsibility, and no kind of its own."""
    phase_id, extension = under_way(client, auth_header, session)
    start = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.START).anticipated_date
    planned, dated = milestone_request(extension, start, days=5), milestone_request(extension, start, start, days=5)

    refused = [add(client, auth_header, session, phase_id, request) for request in (planned, dated)]
    responsibility_id = record_responsibility(client, auth_header, session, phase_id)
    added = [add(client, auth_header, session, phase_id, request) for request in (planned, dated)]
    _remove_responsibility(client, auth_header, session, phase_id, responsibility_id)
    dating = save(client, auth_header, session, added[0].json["id"], dated)

    assert [r.status_code for r in refused] == [HTTPStatus.UNPROCESSABLE_ENTITY] * 2
    assert "Overage Responsibility" in refused[1].get_data(as_text=True)
    assert [r.status_code for r in added] == [HTTPStatus.CREATED] * 2, [r.json for r in added]
    assert session.get(Event, added[1].json["id"]).interruption_kind_id is None
    assert dating.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_v1_adds_an_extension_before_its_responsibility(client, auth_header, session):
    """Only v2's API asks; under v1 the form does."""
    phase_id, extension = under_way(client, auth_header, session)
    planned_end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END).anticipated_date

    added = add(client, auth_header, session, phase_id, milestone_request(extension, planned_end, days=5))

    assert added.status_code == HTTPStatus.CREATED, added.json


def test_the_phases_say_when_a_responsibility_is_needed(client, auth_header, session, phase_engine):
    """The current phase, as if it ended today, is over its original limit whatever its extensions; recording one ends the need."""
    phase_id, extension = under_way(client, auth_header, session)
    planned_end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END).anticipated_date
    before = phase_status(client, auth_header, session, phase_id)
    record_responsibility(client, auth_header, session, phase_id)
    add(client, auth_header, session, phase_id,
        milestone_request(extension, planned_end, days=before["extension_days_needed"]))

    after = phase_status(client, auth_header, session, phase_id)

    assert (before["overage_responsibility_needed"], after["overage_responsibility_needed"]) == (True, False)
    assert before["days_over_limit"] > 0
    assert (after["extension_days_needed"], after["days_over_limit"]) == (0, before["days_over_limit"])
