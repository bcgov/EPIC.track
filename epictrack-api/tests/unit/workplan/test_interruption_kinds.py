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
"""Tests for the kinds of extension and suspension, and when a milestone needs one."""
from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import Event, EventConfiguration, InterruptionKind, WorkType
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.workplan import engine
from tests.unit.workplan.work_plan_api import boundary, first_work_with

EXTENSION, SUSPENSION = "TIME_LIMIT_EXTENSION", "TIME_LIMIT_SUSPENSION"


def _with_role(role):
    """A phase with an OPTIONAL milestone of this role, and that milestone."""
    def find(work_phases):
        for phase in work_phases:
            configuration = EventConfiguration.query.filter_by(
                work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
                anchor_configuration_id=None, role=role).first()
            if configuration:
                return phase, configuration
        return None
    return find


def _kind(code):
    return InterruptionKind.query.filter_by(code=code).one().id


def _request(configuration, phase, dated=True, **fields):
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=2)
    return {"name": configuration.name, "event_configuration_id": configuration.id, "anticipated_date": day.isoformat(),
            "number_of_days": 5, **({"actual_date": day.isoformat()} if dated else {}), **fields}


def _add(client, auth_header, session, phase_id, request):
    session.expunge_all()
    return client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=false", json=request,
                       headers=auth_header)


def test_the_kinds_are_the_work_type_s_rule_set_s(client, auth_header):
    """Each kind comes with the milestone role it applies to, in order."""
    work_type = WorkType.query.order_by(WorkType.id).first()

    response = client.get(f"/api/v1/interruption-kinds?work_type_id={work_type.id}", headers=auth_header)

    assert response.status_code == HTTPStatus.OK, response.json
    assert [(kind["code"], kind["role"]) for kind in response.json] == [
        ("EAO_EXTENSION", EXTENSION), ("PROPONENT_EXTENSION", EXTENSION),
        ("PROPONENT_SUSPENSION", SUSPENSION), ("FORCE_MAJEURE_SUSPENSION", SUSPENSION)]


@pytest.mark.usefixtures("v2")
@pytest.mark.parametrize("role, code", [(EXTENSION, "PROPONENT_EXTENSION"), (SUSPENSION, "FORCE_MAJEURE_SUSPENSION")])
def test_under_v2_a_dated_extension_or_suspension_needs_its_kind(client, auth_header, session, role, code):
    """It's refused without one, and saved with the kind it was given."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _with_role(role))
    without, kind = _request(configuration, phase), _kind(code)
    phase_id, with_kind = phase.id, {**without, "interruption_kind_id": kind}

    refused = _add(client, auth_header, session, phase_id, without)
    saved = _add(client, auth_header, session, phase_id, with_kind)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "Choose the kind of" in refused.get_data(as_text=True)
    assert saved.status_code == HTTPStatus.CREATED, saved.json
    assert session.get(Event, saved.json["id"]).interruption_kind_id == kind


def _other_rule_set_s_extension_kind(session):
    kind = InterruptionKind(rule_set="OTHER", code="OTHER_EXTENSION", name="Other extension", role=EXTENSION,
                            sort_order=9)
    session.add(kind)
    session.commit()
    return kind.id


@pytest.mark.parametrize("phase_engine", [engine.V1, engine.V2])
@pytest.mark.parametrize("kind", [lambda session: _kind("PROPONENT_SUSPENSION"), _other_rule_set_s_extension_kind],
                         ids=["another role", "another rule set"])
def test_a_kind_has_to_fit_the_milestone(app, client, auth_header, session, phase_engine, kind):
    """An extension can't take a suspension's kind, or one from another rule set, under either engine."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _with_role(EXTENSION))
    request = _request(configuration, phase, dated=False, interruption_kind_id=kind(session))

    with patch.dict(app.config, {"PHASE_ENGINE": phase_engine}):
        refused = _add(client, auth_header, session, phase.id, request)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "doesn't apply to" in refused.get_data(as_text=True)


def test_v1_dates_an_extension_without_a_kind_and_v2_still_edits_it(app, client, auth_header, session):
    """Only dating one under v2 needs the kind, so milestones dated before keep saving."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _with_role(EXTENSION))
    request = _request(configuration, phase)

    # v1's date rules want the earlier phases complete, which isn't what this tests.
    with patch.dict(app.config, {"SKIP_EVENT_LOGIC": True}):
        added = _add(client, auth_header, session, phase.id, request)
    with patch.dict(app.config, {"PHASE_ENGINE": engine.V2}):
        edited = client.put(f"/api/v1/milestones/events/{added.json['id']}?push_events=false",
                            json={**request, "notes": "Order received"}, headers=auth_header)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert edited.status_code == HTTPStatus.OK, edited.json


@pytest.mark.usefixtures("v2")
def test_under_v2_the_kind_can_t_be_cleared_as_the_milestone_is_dated(client, auth_header, session):
    """Dating a planned extension keeps the kind it has, but not when the same save clears it."""
    _, (phase, configuration) = first_work_with(client, auth_header, session, _with_role(EXTENSION))
    planned = _request(configuration, phase, dated=False, interruption_kind_id=_kind("EAO_EXTENSION"))
    dated = {**_request(configuration, phase), "interruption_kind_id": None}
    added = _add(client, auth_header, session, phase.id, planned)

    session.expunge_all()
    url = f"/api/v1/milestones/events/{added.json['id']}?push_events=false"
    cleared = client.put(url, json=dated, headers=auth_header)
    kept = client.put(url, json={k: v for k, v in dated.items() if k != "interruption_kind_id"}, headers=auth_header)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert cleared.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "Choose the kind of" in cleared.get_data(as_text=True)
    assert kept.status_code == HTTPStatus.OK, kept.json
