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
from http import HTTPStatus

from api.models import Event, EventConfiguration, Work, WorkPhase, WorkTemplate
from api.models.phase_code import PhaseVisibilityEnum
from tests.utilities.helpers import prepare_work_payload

WORK_START = "2024-01-01T00:00:00-08:00"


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


def first_work_with(client, auth_header, session, wanted):
    """A work from the first template whose regular phases give `wanted(phases)` something."""
    for index, template in enumerate(WorkTemplate.query.order_by(WorkTemplate.work_type_id)):
        work = create_work(client, auth_header, session, template.work_type_id, f"Work plan {index}")
        found = wanted(phases(work))
        if found:
            return work, found
    raise AssertionError("no test template has what the test needs")
