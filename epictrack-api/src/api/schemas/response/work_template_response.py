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
"""Work template response schemas."""
import uuid
from dataclasses import asdict
from typing import List

from marshmallow import Schema, fields

from api.workplan.core import template as tpl
from api.workplan.core.template_diff import Change
from api.workplan.core.validation import Problem


class WorkTemplateVersionSummarySchema(Schema):
    """A template version without its phases."""

    id = fields.Int()
    work_template_id = fields.Int()
    version = fields.Int()
    status = fields.Method("get_status")
    change_note = fields.Str()
    based_on_version_id = fields.Int(allow_none=True)
    published_at = fields.DateTime()
    published_by = fields.Str()
    # Sent back on a save, which is refused if someone saved in between.
    updated_at = fields.DateTime(allow_none=True)

    def get_status(self, obj):
        """Return the status's name."""
        return obj.status.value


class WorkTemplateVersionSchema(WorkTemplateVersionSummarySchema):
    """A template version with its template's name and EA Act."""

    work_template_name = fields.Str(attribute="work_template.name")
    ea_act_name = fields.Str(attribute="work_template.ea_act.name")


class WorkTemplateResponseSchema(Schema):
    """A work template and its versions."""

    id = fields.Int()
    work_type_id = fields.Int()
    ea_act_id = fields.Int()
    ea_act_name = fields.Str(attribute="ea_act.name")
    name = fields.Str()
    versions = fields.Nested(WorkTemplateVersionSummarySchema, many=True)


def version_tree(version: tpl.Version) -> dict:
    """Return a version's phases, milestones, outcomes and effects, keyed as the core keys them."""
    return _jsonable(asdict(version))


def problem_list(problems: List[Problem]) -> List[dict]:
    """Return each problem with where it is."""
    return [_jsonable(asdict(problem)) for problem in problems]


def change_list(changes: List[Change]) -> List[dict]:
    """Return each change with where it is, and its settings' old and new values."""
    return [_jsonable(asdict(change)) for change in changes]


def _jsonable(value):
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    return value
