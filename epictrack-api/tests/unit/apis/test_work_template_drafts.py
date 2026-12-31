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
"""Tests for making, saving and discarding a work template draft."""
import copy
import uuid
from http import HTTPStatus

import pytest
from sqlalchemy import event as sa_event

from api.models import PhaseCode, WorkTemplate, db
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import factory_auth_header

API = "/api/v1/work-templates"


def _template():
    return WorkTemplate.query.order_by(WorkTemplate.id).first()


def _draft(client, header, template):
    response = client.post(f"{API}/{template.id}/drafts", headers=header)
    assert response.status_code == HTTPStatus.CREATED, response.json
    return response.json


def _save(client, header, template, draft, **changes):
    return client.put(f"{API}/{template.id}/versions/{draft['version']}", json={**draft, **changes}, headers=header)


def _without_legacy(phases):
    phases = copy.deepcopy(phases)
    for phase in phases:
        for event in phase["events"]:
            event["legacy_event_template_id"] = None
    return phases


def _new_phase(phases, **fields):
    """A phase the draft adds, with a START and an END of an existing milestone type."""
    existing = phases[0]["events"][0]
    milestones = [
        {"key": str(uuid.uuid4()), "name": f"Extra {position}", "event_type_id": existing["event_type_id"],
         "event_category_id": existing["event_category_id"], "visibility": "MANDATORY", "event_position": position}
        for position in ("START", "END")
    ]
    return {"phase_code_id": -1, "name": "Extra Review", "visibility": "HIDDEN", "in_default_sequence": False,
            "events": milestones, **fields}


def _first_outcome(phases):
    return next(outcome for phase in phases for event in phase["events"] for outcome in event["outcomes"])


def _code(phase_code_id):
    return PhaseCode.query.filter_by(id=phase_code_id).one_or_none()


def test_a_draft_starts_as_a_copy_of_the_latest_published_version(client, auth_header):
    """The next version, based on the published one, with its phases and milestone keys but no legacy ids."""
    template = _template()
    published = client.get(f"{API}/{template.id}/versions/1", headers=auth_header).json

    draft = _draft(client, auth_header, template)

    assert (draft["version"], draft["status"], draft["based_on_version_id"], draft["problems"]) == (
        2, "DRAFT", published["id"], [])
    assert draft["phases"] == _without_legacy(published["phases"])


def test_a_template_has_one_draft_at_a_time(client, auth_header):
    """Another draft waits until this one is published or discarded."""
    template = _template()
    _draft(client, auth_header, template)

    assert client.post(f"{API}/{template.id}/drafts", headers=auth_header).status_code == HTTPStatus.CONFLICT


def test_saving_a_draft_keeps_it_with_its_problems_located(client, auth_header):
    """An incomplete draft still saves, and the version GET gives back what was saved."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    phases[0].update(name="Renamed", number_of_days=-1)
    phases[0]["events"][1]["name"] = "Moved"

    response = _save(client, auth_header, template, draft, phases=phases)

    assert response.status_code == HTTPStatus.OK, response.json
    body = response.json
    assert (body["phases"][0]["name"], body["phases"][0]["events"][1]["name"]) == ("Renamed", "Moved")
    assert {
        "message": "Renamed: number_of_days is negative", "phase_code_id": phases[0]["phase_code_id"],
        "event_key": None, "outcome_index": None, "effect_index": None, "field": "number_of_days",
    } in body["problems"]
    assert body["updated_at"] != draft["updated_at"]
    again = client.get(f"{API}/{template.id}/versions/{draft['version']}", headers=auth_header).json
    assert (again["phases"], again["problems"], again["updated_at"]) == (
        body["phases"], body["problems"], body["updated_at"])


def test_a_draft_changed_since_it_was_opened_isn_t_overwritten(client, auth_header):
    """A save from an editor that loaded an older copy is refused."""
    template = _template()
    draft = _draft(client, auth_header, template)

    assert _save(client, auth_header, template, draft).status_code == HTTPStatus.OK
    assert _save(client, auth_header, template, draft).status_code == HTTPStatus.CONFLICT


def test_a_published_version_can_t_be_saved_or_discarded(client, auth_header):
    """Works use it, so it never changes."""
    template = _template()
    published = client.get(f"{API}/{template.id}/versions/1", headers=auth_header).json

    assert _save(client, auth_header, template, published).status_code == HTTPStatus.CONFLICT
    assert client.delete(f"{API}/{template.id}/versions/1", headers=auth_header).status_code == HTTPStatus.CONFLICT


def test_a_new_phase_has_its_own_phase_code_until_the_draft_drops_it(client, auth_header):
    """Inactive until published, it follows the phase's name, and an effect can target it before it has one."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    _first_outcome(phases)["effects"].append({"kind": "ADD_PHASES", "target_phase_code_id": -1, "params": {}})

    added = _save(client, auth_header, template, draft, phases=[*phases, _new_phase(phases)]).json
    code_id = added["phases"][-1]["phase_code_id"]
    code = _code(code_id)

    assert code_id > 0 and _first_outcome(added["phases"])["effects"][-1]["target_phase_code_id"] == code_id
    assert (code.name, code.is_active, code.work_type_id, code.ea_act_id, code.color) == (
        "Extra Review", False, template.work_type_id, template.ea_act_id, "#6d7274")

    added["phases"][-1]["name"] = "Further Review"
    renamed = _save(client, auth_header, template, added).json
    assert _code(code_id).name == "Further Review"

    assert _save(client, auth_header, template, renamed, phases=draft["phases"]).status_code == HTTPStatus.OK
    assert _code(code_id) is None


def test_discarding_a_draft_deletes_it_and_its_new_phase_codes(client, auth_header):
    """The template's next draft then takes its version number."""
    template = _template()
    draft = _draft(client, auth_header, template)
    saved = _save(client, auth_header, template, draft,
                  phases=[*draft["phases"], _new_phase(draft["phases"], color="#3eb1d7")]).json
    code_id = saved["phases"][-1]["phase_code_id"]
    assert _code(code_id).color == "#3eb1d7"

    response = client.delete(f"{API}/{template.id}/versions/{draft['version']}", headers=auth_header)

    assert response.status_code == HTTPStatus.NO_CONTENT
    assert client.get(f"{API}/{template.id}/versions/2", headers=auth_header).status_code == HTTPStatus.NOT_FOUND
    assert _code(code_id) is None
    assert {code.id for code in PhaseCode.query.filter(PhaseCode.id.in_([p["phase_code_id"] for p in draft["phases"]]))} == {
        p["phase_code_id"] for p in draft["phases"]}
    assert _draft(client, auth_header, template)["version"] == 2


def test_an_effect_aimed_at_what_isn_t_in_the_draft_has_no_target(client, auth_header):
    """An effect aimed at a removed milestone or phase is saved with no target."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    _first_outcome(phases)["effects"].append({"kind": "SKIP_PHASES", "target_phase_code_id": 999999, "params": {}})

    body = _save(client, auth_header, template, draft, phases=phases).json

    assert _first_outcome(body["phases"])["effects"][-1]["target_phase_code_id"] is None
    assert any(problem["field"] == "target" for problem in body["problems"])


def _anchor_elsewhere(_, phases):
    next(event for phase in phases for event in phase["events"] if event["anchor_key"])["anchor_key"] = str(uuid.uuid4())


def _intermediates(phases):
    return next(events for events in ([e for e in phase["events"] if e["event_position"] == "INTERMEDIATE"]
                                      for phase in phases) if len(events) > 1)


def test_a_draft_whose_anchors_form_a_cycle_saves_and_discards(client, auth_header):
    """An anchor cycle saves with a problem, and saves and discards again."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    first, second = _intermediates(phases)[:2]
    first["anchor_key"], second["anchor_key"] = second["key"], first["key"]

    saved = _save(client, auth_header, template, draft, phases=phases)
    assert saved.status_code == HTTPStatus.OK
    assert any("cycle" in problem["message"] for problem in saved.json["problems"])
    assert _save(client, auth_header, template, saved.json).status_code == HTTPStatus.OK
    assert client.delete(f"{API}/{template.id}/versions/2", headers=auth_header).status_code == HTTPStatus.NO_CONTENT


def test_a_phase_code_another_version_uses_isn_t_the_draft_s_own(client, auth_header):
    """Renaming or dropping the phase leaves a published version's code alone."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    code = _code(phases[0]["phase_code_id"])
    name, code.is_active = code.name, False
    db.session.flush()
    phases[0]["name"] = "Draft name"

    assert _save(client, auth_header, template, draft, phases=phases).status_code == HTTPStatus.OK
    assert _code(code.id).name == name
    assert client.delete(f"{API}/{template.id}/versions/2", headers=auth_header).status_code == HTTPStatus.NO_CONTENT
    assert _code(code.id) is not None


@pytest.mark.parametrize("call", ["put", "delete"])
def test_a_save_or_discard_waits_for_one_under_way(client, auth_header, call):
    """The version row is locked, so a second save gets a 409, not a 500."""
    template = _template()
    draft = _draft(client, auth_header, template)
    statements = []

    def record(conn, cursor, statement, *args):  # pylint: disable=unused-argument
        statements.append(statement)

    sa_event.listen(db.engine, "before_cursor_execute", record)
    try:
        if call == "put":
            _save(client, auth_header, template, draft)
        else:
            client.delete(f"{API}/{template.id}/versions/2", headers=auth_header)
    finally:
        sa_event.remove(db.engine, "before_cursor_execute", record)

    assert any("FROM work_template_versions" in sql and "FOR UPDATE" in sql for sql in statements)


def _other_template_s_code(template, phases):
    phases[0]["phase_code_id"] = PhaseCode.query.filter(PhaseCode.work_type_id != template.work_type_id).first().id


@pytest.mark.parametrize("break_it, status", [
    (lambda t, p: p[1].__setitem__("phase_code_id", p[0]["phase_code_id"]), HTTPStatus.UNPROCESSABLE_ENTITY),
    (lambda t, p: p[0]["events"][1].__setitem__("key", p[0]["events"][0]["key"]), HTTPStatus.UNPROCESSABLE_ENTITY),
    (lambda t, p: p[0]["events"][0].__setitem__("event_type_id", 999999), HTTPStatus.UNPROCESSABLE_ENTITY),
    (lambda t, p: p[0]["events"][0].__setitem__("event_category_id", 999999), HTTPStatus.UNPROCESSABLE_ENTITY),
    (_other_template_s_code, HTTPStatus.UNPROCESSABLE_ENTITY),
    (_anchor_elsewhere, HTTPStatus.UNPROCESSABLE_ENTITY),
    (lambda t, p: p[0].__setitem__("time_limit_kind", "SOMETIMES"), HTTPStatus.BAD_REQUEST),
    (lambda t, p: p[0].__setitem__("number_of_days", 99999999999), HTTPStatus.BAD_REQUEST),
    (lambda t, p: _intermediates(p)[0].__setitem__("offset_days", -99999999999), HTTPStatus.BAD_REQUEST),
], ids=["phase code twice", "milestone key twice", "unknown type", "unknown category", "another template's code",
        "anchor not in the draft", "unknown time limit kind", "too many days", "too big an offset"])
def test_a_draft_that_can_t_be_stored_is_refused(client, auth_header, break_it, status):
    """What the tables can't hold is refused, and the draft stays as it was."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    break_it(template, phases)

    assert _save(client, auth_header, template, draft, phases=phases).status_code == status
    assert client.get(f"{API}/{template.id}/versions/2", headers=auth_header).json["phases"] == draft["phases"]


def test_a_refusal_says_where_the_problem_is(client, auth_header):
    """The message names the milestone or field in words, for the editor to show."""
    template = _template()
    draft = _draft(client, auth_header, template)
    phases = copy.deepcopy(draft["phases"])
    _anchor_elsewhere(template, phases)
    anchored = next(event for phase in phases for event in phase["events"] if event["anchor_key"])

    unstorable = _save(client, auth_header, template, draft, phases=phases).json["message"]
    phases = copy.deepcopy(draft["phases"])
    phases[1]["name"] = ""
    invalid = _save(client, auth_header, template, draft, phases=phases).json["message"]

    assert unstorable == f"{anchored['name']} is dated from a milestone that isn't in the draft."
    assert invalid == "Phases 2 name: Length must be between 1 and 250."


def test_the_draft_endpoints_need_manage_templates(client, jwt):
    """Making, saving and discarding a draft are for template managers."""
    template = _template()
    header = factory_auth_header(jwt=jwt, claims=TestJwtClaims.manage_user_role)

    assert client.post(f"{API}/{template.id}/drafts", headers=header).status_code == HTTPStatus.FORBIDDEN
    assert client.put(f"{API}/{template.id}/versions/1", json={"phases": []}, headers=header).status_code == \
        HTTPStatus.FORBIDDEN
    assert client.delete(f"{API}/{template.id}/versions/1", headers=header).status_code == HTTPStatus.FORBIDDEN
