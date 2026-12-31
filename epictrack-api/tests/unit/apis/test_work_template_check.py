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
"""Tests for checking a work template draft's unsaved tree."""
import copy
import uuid
from http import HTTPStatus

import pytest

from api.models import Event, EventConfiguration, WorkCalendarEvent, WorkPhase, WorkTemplate
from api.models.phase_code import PhaseVisibilityEnum
from api.workplan import engine
from tests.unit.workplan.work_plan_api import create_work
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import factory_auth_header

API = "/api/v1/work-templates"
START = "2024-01-01"


@pytest.fixture
def v2(app):
    """Create works under the v2 engine, from their template version."""
    app.config["PHASE_ENGINE"] = engine.V2
    yield
    app.config["PHASE_ENGINE"] = engine.V1


def _template():
    return WorkTemplate.query.order_by(WorkTemplate.id).first()


def _draft(client, header, template):
    response = client.post(f"{API}/{template.id}/drafts", headers=header)
    assert response.status_code == HTTPStatus.CREATED, response.json
    return response.json


def _check(client, header, template, version, phases, start_date=START):
    body = {"phases": phases} if start_date is None else {"phases": phases, "start_date": start_date}
    return client.post(f"{API}/{template.id}/versions/{version}/check", json=body, headers=header)


def _intermediate(phases):
    return next((phase, event) for phase in phases for event in phase["events"]
                if event["event_position"] == "INTERMEDIATE" and event["anchor_key"] is None)


def test_the_check_needs_manage_templates(client, jwt):
    """Checking a draft is for template managers."""
    header = factory_auth_header(jwt=jwt, claims=TestJwtClaims.manage_user_role)

    assert _check(client, header, _template(), 1, []).status_code == HTTPStatus.FORBIDDEN


def test_only_a_draft_is_checked(client, auth_header):
    """A published version never changes, so there's nothing to check."""
    template = _template()
    published = client.get(f"{API}/{template.id}/versions/1", headers=auth_header).json

    assert _check(client, auth_header, template, 1, published["phases"]).status_code == HTTPStatus.CONFLICT


def test_a_tree_the_save_would_refuse_is_refused_the_same_way(client, auth_header):
    """A malformed tree is a 400, and one the tables can't hold a 422, with the save's messages."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    phases[1]["name"] = ""
    blank = _check(client, auth_header, template, draft["version"], phases)
    undated = _check(client, auth_header, template, draft["version"], draft["phases"], start_date=None)
    phases = copy.deepcopy(draft["phases"])
    _, event = _intermediate(phases)
    event["anchor_key"] = str(uuid.uuid4())
    dangling = _check(client, auth_header, template, draft["version"], phases)

    assert (blank.status_code, blank.json["message"]) == (
        HTTPStatus.BAD_REQUEST, "Phases 2 name: Length must be between 1 and 250.")
    assert (undated.status_code, undated.json["message"]) == (
        HTTPStatus.BAD_REQUEST, "Start date: Missing data for required field.")
    assert (dangling.status_code, dangling.json["message"]) == (
        HTTPStatus.UNPROCESSABLE_ENTITY, f"{event['name']} is dated from a milestone that isn't in the draft.")


def test_a_start_date_too_late_to_plan_from_is_refused(client, auth_header):
    """Dates past the last one a date can hold are a 400, not a 500."""
    template = _template()
    draft = _draft(client, auth_header, template)

    response = _check(client, auth_header, template, draft["version"], draft["phases"], start_date="9999-12-31")

    assert (response.status_code, response.json["message"]) == (
        HTTPStatus.BAD_REQUEST, "Start date: its planned dates fall outside the dates that can be stored.")


def test_the_check_gives_the_unsaved_tree_s_problems_and_saves_nothing(client, auth_header):
    """The problems are the tree's as sent, and the draft is left as it was."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    phases[0].update(name="Renamed", number_of_days=-1)

    response = _check(client, auth_header, template, draft["version"], phases)

    assert response.status_code == HTTPStatus.OK, response.json
    assert {
        "message": "Renamed: number_of_days is negative", "phase_code_id": phases[0]["phase_code_id"],
        "event_key": None, "outcome_index": None, "effect_index": None, "field": "number_of_days",
    } in response.json["problems"]
    again = client.get(f"{API}/{template.id}/versions/{draft['version']}", headers=auth_header).json
    assert (again["phases"], again["updated_at"]) == (draft["phases"], draft["updated_at"])


def test_the_check_lists_the_changes_from_the_version_the_draft_is_based_on(client, auth_header):
    """An unchanged copy changes nothing; a changed phase gives each field's old and new value."""
    template = _template()
    draft = _draft(client, auth_header, template)
    unchanged = _check(client, auth_header, template, draft["version"], draft["phases"]).json
    phases = copy.deepcopy(draft["phases"])
    old_days = phases[0]["number_of_days"]
    phases[0].update(name="Renamed", number_of_days=old_days + 5)

    changed = _check(client, auth_header, template, draft["version"], phases).json

    assert unchanged["changes"] == []
    assert changed["changes"] == [{
        "action": "CHANGED", "item": "PHASE", "label": "Renamed", "phase_code_id": phases[0]["phase_code_id"],
        "event_key": None, "outcome_index": None, "effect_index": None, "moved": False,
        "fields": [{"field": "name", "old": draft["phases"][0]["name"], "new": "Renamed"},
                   {"field": "number_of_days", "old": old_days, "new": old_days + 5}],
    }]


def test_planned_dates_wait_until_every_milestone_is_dated_from_its_own_phase(client, auth_header):
    """A milestone dated from another phase's can't be planned, so the dates give way to a note."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    phase, event = _intermediate(phases)
    other = next(each for each in phases if each is not phase)
    event["anchor_key"] = other["events"][0]["key"]

    body = _check(client, auth_header, template, draft["version"], phases).json

    assert (body["planned"], body["planned_note"]) == (
        None, "Planned dates need every milestone dated from one in its own phase, with no loops.")
    assert any(problem["field"] == "anchor_key" for problem in body["problems"])


def test_an_optional_milestone_is_counted_not_dated(client, auth_header):
    """A new work leaves it undated until it's added, so it's counted, not listed."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    before = _check(client, auth_header, template, draft["version"], phases).json["planned"][0]
    existing = phases[0]["events"][0]
    phases[0]["events"].insert(1, {
        "key": str(uuid.uuid4()), "name": "Optional visit", "event_type_id": existing["event_type_id"],
        "event_category_id": existing["event_category_id"], "visibility": "OPTIONAL"})

    after = _check(client, auth_header, template, draft["version"], phases).json["planned"][0]

    assert after["undated"] == before["undated"] + 1
    assert after["milestones"] == before["milestones"]


def test_a_hidden_phase_isn_t_planned(client, auth_header):
    """A new work keeps a hidden phase out of sight, so the dates leave it out."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    phases[1]["visibility"] = "HIDDEN"

    planned = _check(client, auth_header, template, draft["version"], phases).json["planned"]

    assert phases[1]["phase_code_id"] not in [phase["phase_code_id"] for phase in planned]
    assert len(planned) == len([phase for phase in phases if phase["visibility"] == "REGULAR"])


def test_planned_dates_are_a_new_work_s_dates(client, auth_header, session, v2):
    """The check plans what creating a work from the version writes: phases, then milestones by name and date."""
    template = _template()
    draft = _draft(client, auth_header, template)

    planned = _check(client, auth_header, template, draft["version"], draft["phases"]).json["planned"]
    work = create_work(client, auth_header, session, template.work_type_id, "Checked work")

    work_phases = WorkPhase.query.filter_by(work_id=work.id, visibility=PhaseVisibilityEnum.REGULAR).order_by(
        WorkPhase.sort_order).all()
    assert [(p["name"], p["start_date"], p["end_date"]) for p in planned] == [
        (p.name, p.start_date.date().isoformat(), p.end_date.date().isoformat()) for p in work_phases]
    for planned_phase, work_phase in zip(planned, work_phases):
        written = Event.query.join(EventConfiguration).filter(EventConfiguration.work_phase_id == work_phase.id)
        assert sorted((m["name"], m["date"]) for m in planned_phase["milestones"]) == sorted(
            (e.name, e.anticipated_date.date().isoformat()) for e in written)
        configurations = {c.id for c in EventConfiguration.query.filter_by(work_phase_id=work_phase.id)}
        dated = {e.event_configuration_id for e in written} | {
            entry.event_configuration_id for entry in WorkCalendarEvent.query.filter(
                WorkCalendarEvent.event_configuration_id.in_(configurations))}
        assert planned_phase["undated"] == len(configurations - dated)
