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
"""Tests for the read-only work template endpoints."""
import os
from http import HTTPStatus

from api.models import (
    EAAct, EventCategory, EventType, FederalInvolvement, Position, ProjectState, WorkTemplate, WorkType, db)
from api.workplan.rules import get_rule_set

API_BASE_URL = "/api/v1/work-templates"
TEMPLATES = os.path.join(os.path.dirname(__file__), "../../../src/api/templates/event_templates")


def _options(client, auth_header):
    template = WorkTemplate.query.order_by(WorkTemplate.id).first()
    response = client.get(f"{API_BASE_URL}/{template.id}/options", headers=auth_header)
    assert response.status_code == HTTPStatus.OK
    return template, response.json


def _kinds(body):
    return {kind["name"]: kind for kind in body["effect_kinds"]}


def _records(model):
    rows = model.query.filter_by(is_deleted=False).order_by(model.sort_order, model.id)
    return [{"value": row.id, "label": row.name, "is_active": row.is_active} for row in rows]


def test_every_template_is_listed_with_its_versions(client, auth_header):
    """Each uploaded template is listed, with the version 1 the migration built from it."""
    response = client.get(API_BASE_URL, headers=auth_header)

    assert response.status_code == HTTPStatus.OK
    assert len(response.json) == len(os.listdir(TEMPLATES))
    assert {(t["versions"][0]["version"], t["versions"][0]["status"]) for t in response.json} == {(1, "PUBLISHED")}


def test_a_version_comes_with_its_phases_milestones_and_effects(client, auth_header):
    """Anchors and effect targets refer to milestones by key, and phases by phase code, as the core does."""
    template = WorkTemplate.query.order_by(WorkTemplate.id).first()

    response = client.get(f"{API_BASE_URL}/{template.id}/versions/1", headers=auth_header)

    assert response.status_code == HTTPStatus.OK
    body = response.json
    assert (body["work_type_id"], body["version"], body["status"], body["rule_set"]) == (
        template.work_type_id, 1, "PUBLISHED", "EAO")
    assert (body["work_template_name"], body["ea_act_name"]) == (
        template.name, db.session.get(EAAct, template.ea_act_id).name)
    phase_codes = {phase["phase_code_id"] for phase in body["phases"]}
    events = [event for phase in body["phases"] for event in phase["events"]]
    keys = {event["key"] for event in events}
    effects = [effect for event in events for outcome in event["outcomes"] for effect in outcome["effects"]]
    assert {event["anchor_key"] for event in events} - {None} <= keys
    assert effects
    assert {effect["target_event_key"] for effect in effects} - {None} <= keys
    assert {effect["target_phase_code_id"] for effect in effects} - {None} <= phase_codes


def test_a_missing_version_is_not_found(client, auth_header):
    """A version the template doesn't have is a 404."""
    template = WorkTemplate.query.order_by(WorkTemplate.id).first()

    response = client.get(f"{API_BASE_URL}/{template.id}/versions/99", headers=auth_header)

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_templates_need_a_token(client):
    """Reading templates needs a signed-in user."""
    assert client.get(API_BASE_URL).status_code == HTTPStatus.UNAUTHORIZED
    template = WorkTemplate.query.order_by(WorkTemplate.id).first()
    assert client.get(f"{API_BASE_URL}/{template.id}/options").status_code == HTTPStatus.UNAUTHORIZED


def test_each_template_names_its_act(client, auth_header):
    """The list names each template's EA Act."""
    acts = {act.id: act.name for act in EAAct.query.all()}

    response = client.get(API_BASE_URL, headers=auth_header)

    assert response.json
    assert all(template["ea_act_name"] == acts[template["ea_act_id"]] for template in response.json)


def test_a_template_s_options_come_from_its_work_type_s_rule_set(client, auth_header):
    """Its roles and effect kinds, each kind with its target and params, required ones first."""
    template, body = _options(client, auth_header)
    rule_set = get_rule_set(db.session.get(WorkType, template.work_type_id).rule_set)

    assert body["rule_set"] == rule_set.name
    assert body["roles"] == sorted(rule_set.roles)
    assert [kind["name"] for kind in body["effect_kinds"]] == list(rule_set.effect_kinds)
    kinds = _kinds(body)
    occurrence = kinds["ADD_OCCURRENCE"]
    assert (occurrence["target"], occurrence["target_required"]) == ("event", True)
    assert [(p["name"], p["types"], p["required"]) for p in occurrence["params"]] == [
        ("offset_days", ["int"], True), ("visibility", ["str"], True),
        ("from_phase_start", ["bool"], False), ("name", ["str"], False)]
    assert (kinds["SKIP_PHASES"]["target"], kinds["SKIP_PHASES"]["target_required"]) == ("phase", False)
    assert kinds["SET_WORK_STATE"]["target"] is None
    assert kinds["SET_FEDERAL_INVOLVEMENT"]["params"][0]["types"] == ["int", "null"]


def test_a_param_naming_a_record_or_a_fixed_value_offers_them(client, auth_header):
    """Inactive records are offered too, so older versions still read."""
    _, body = _options(client, auth_header)
    params = {param["name"]: param for kind in body["effect_kinds"] for param in kind["params"]}

    assert params["position_id"]["choices"] == _records(Position)
    assert params["work_type_id"]["choices"] == _records(WorkType)
    assert params["project_state_id"]["choices"] == _records(ProjectState)
    assert params["federal_involvement_id"]["choices"] == _records(FederalInvolvement)
    assert {"value": "IN_PROGRESS", "label": "In progress", "is_active": True} in params["work_state"]["choices"]
    assert [choice["value"] for choice in params["visibility"]["choices"]] == [
        "MANDATORY", "SUGGESTED", "OPTIONAL", "HIDDEN"]
    assert [choice["value"] for choice in params["time_limit_kind"]["choices"]] == ["FREE", "SET", "LEGISLATED"]
    assert "choices" not in params["offset_days"]


def test_the_options_name_every_milestone_type_and_category(client, auth_header):
    """The template refers to them by id, and they have no lookup of their own."""
    _, body = _options(client, auth_header)

    for key, model in (("event_types", EventType), ("event_categories", EventCategory)):
        rows = model.query.filter_by(is_deleted=False).order_by(model.sort_order, model.id)
        assert body[key] == [{"id": row.id, "name": row.name, "is_active": row.is_active} for row in rows]


def test_a_missing_template_has_no_options(client, auth_header):
    """A template that doesn't exist is a 404."""
    assert client.get(f"{API_BASE_URL}/9999/options", headers=auth_header).status_code == HTTPStatus.NOT_FOUND
