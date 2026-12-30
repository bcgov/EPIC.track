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
"""Reads work template versions."""
from types import NoneType
from typing import List, Tuple

from api.exceptions import ResourceNotFoundError
from api.models import (
    EventCategory, EventType, FederalInvolvement, Position, ProjectState, WorkTemplate, WorkTemplateVersion, WorkType,
    db)
from api.models.work import WorkStateEnum
from api.workplan.core import template as tpl
from api.workplan.core.registry import EffectKind
from api.workplan.rules import get_rule_set
from api.workplan.template_repository import TemplateRepository

# A param with one of these names offers its records by id, or its fixed values.
_RECORD_PARAMS = {
    "position_id": Position,
    "work_type_id": WorkType,
    "project_state_id": ProjectState,
    "federal_involvement_id": FederalInvolvement,
}
_VALUE_PARAMS = {
    "work_state": tuple(state.value for state in WorkStateEnum),
    "visibility": tpl.EVENT_VISIBILITIES,
    "time_limit_kind": tpl.TIME_LIMIT_KINDS,
}


class WorkTemplateService:
    """Work template versions."""

    @classmethod
    def find_all(cls) -> List[WorkTemplate]:
        """Return every work template, with its versions."""
        return WorkTemplate.query.order_by(WorkTemplate.work_type_id, WorkTemplate.ea_act_id).all()

    @classmethod
    def find_version(cls, template_id: int, version: int) -> Tuple[WorkTemplateVersion, tpl.Version]:
        """Return one version of a template, and its phases, milestones, outcomes and effects."""
        record = TemplateRepository.find(template_id, version)
        if record is None:
            raise ResourceNotFoundError(f"Work template {template_id} has no version {version}")
        return record, TemplateRepository.load(record)

    @classmethod
    def find_options(cls, template_id: int) -> dict:
        """Return its rule set's roles and effect kinds, and the milestone lookups."""
        template = db.session.get(WorkTemplate, template_id)
        if template is None:
            raise ResourceNotFoundError(f"Work template {template_id} not found")
        rule_set = get_rule_set(db.session.get(WorkType, template.work_type_id).rule_set)
        return {
            "rule_set": rule_set.name,
            "roles": sorted(rule_set.roles),
            "effect_kinds": [_effect_kind(kind) for kind in rule_set.effect_kinds.values()],
            "event_types": [_lookup(row) for row in _rows(EventType)],
            "event_categories": [_lookup(row) for row in _rows(EventCategory)],
        }


def _effect_kind(kind: EffectKind) -> dict:
    params = [(name, types, True) for name, types in kind.params.items()]
    params += [(name, types, False) for name, types in kind.optional_params.items()]
    return {
        "name": kind.name,
        "target": kind.target,
        "target_required": kind.target_required,
        "params": [_param(*param) for param in params],
    }


def _param(name: str, types: tuple, required: bool) -> dict:
    param = {
        "name": name,
        "types": ["null" if type_ is NoneType else type_.__name__ for type_ in types],
        "required": required,
    }
    if name in _RECORD_PARAMS:
        param["choices"] = [
            {"value": row.id, "label": row.name, "is_active": row.is_active} for row in _rows(_RECORD_PARAMS[name])
        ]
    elif name in _VALUE_PARAMS:
        param["choices"] = [
            {"value": value, "label": value.replace("_", " ").capitalize(), "is_active": True}
            for value in _VALUE_PARAMS[name]
        ]
    return param


def _lookup(row) -> dict:
    return {"id": row.id, "name": row.name, "is_active": row.is_active}


# Inactive rows too, so a version that uses one still reads.
def _rows(model) -> list:
    return model.query.filter_by(is_deleted=False).order_by(model.sort_order, model.id).all()
