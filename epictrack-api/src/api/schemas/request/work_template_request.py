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
"""Work template request schemas."""
from marshmallow import EXCLUDE, Schema, fields, validate

from api.workplan.core import template as tpl


# Well inside the integer columns.
_DAYS = validate.Range(min=-100000, max=100000)


class _Part(Schema):
    """Ignores what a save doesn't take, such as legacy template ids."""

    class Meta:  # pylint: disable=too-few-public-methods
        """Meta."""

        unknown = EXCLUDE


class _EffectSchema(_Part):
    kind = fields.Str(required=True, validate=validate.Length(min=1, max=50))
    target_phase_code_id = fields.Int(allow_none=True, load_default=None)
    target_event_key = fields.UUID(allow_none=True, load_default=None)
    params = fields.Dict(keys=fields.Str(), load_default=dict)


class _OutcomeSchema(_Part):
    name = fields.Str(required=True, validate=validate.Length(min=1, max=255))
    effects = fields.List(fields.Nested(_EffectSchema), load_default=list)


class _EventSchema(_Part):
    key = fields.UUID(required=True)
    name = fields.Str(required=True, validate=validate.Length(min=1, max=255))
    event_type_id = fields.Int(required=True)
    event_category_id = fields.Int(required=True)
    visibility = fields.Str(required=True, validate=validate.OneOf(tpl.EVENT_VISIBILITIES))
    event_position = fields.Str(load_default=tpl.INTERMEDIATE, validate=validate.OneOf(tpl.EVENT_POSITIONS))
    role = fields.Str(allow_none=True, load_default=None, validate=validate.Length(max=50))
    anchor_key = fields.UUID(allow_none=True, load_default=None)
    anchor_point = fields.Str(load_default=tpl.START, validate=validate.OneOf(tpl.ANCHOR_POINTS))
    offset_days = fields.Int(load_default=0, validate=_DAYS)
    number_of_days = fields.Int(load_default=0, validate=_DAYS)
    multiple_days = fields.Bool(load_default=False)
    repeatable = fields.Bool(load_default=False)
    sets_work_start = fields.Bool(load_default=False)
    sets_official_start = fields.Bool(load_default=False)
    outcomes = fields.List(fields.Nested(_OutcomeSchema), load_default=list)


class _PhaseSchema(_Part):
    # Negative for a new phase: a temporary key effects can target until it has a code.
    phase_code_id = fields.Int(required=True)
    name = fields.Str(required=True, validate=validate.Length(min=1, max=250))
    time_limit_kind = fields.Str(load_default=tpl.FREE, validate=validate.OneOf(tpl.TIME_LIMIT_KINDS))
    number_of_days = fields.Int(load_default=0, validate=_DAYS)
    day_basis = fields.Str(load_default=tpl.DAY_ONE, validate=validate.OneOf(tpl.DAY_BASES))
    start_usually_set_by = fields.Str(load_default=tpl.PREVIOUS_END, validate=validate.OneOf(tpl.BOUNDARY_SIDES))
    visibility = fields.Str(load_default=tpl.REGULAR, validate=validate.OneOf(tpl.PHASE_VISIBILITIES))
    in_default_sequence = fields.Bool(load_default=True)
    is_intake = fields.Bool(load_default=False)
    requires_overage_responsibility = fields.Bool(load_default=False)
    shares_previous_time_limit = fields.Bool(load_default=False)
    starts_after_day_zero = fields.Bool(load_default=False)
    # Only a new phase's colour is taken.
    color = fields.Str(allow_none=True, load_default=None, validate=validate.Regexp(r"^#[0-9A-Fa-f]{6}$"))
    events = fields.List(fields.Nested(_EventSchema), load_default=list)


class WorkTemplateDraftSchema(_Part):
    """A draft's phases as the version GET gives them, and when the editor loaded it."""

    updated_at = fields.DateTime(allow_none=True, load_default=None)
    phases = fields.List(fields.Nested(_PhaseSchema), required=True)


class WorkTemplateCheckSchema(_Part):
    """An unsaved draft's phases, and the start date to plan a new work from."""

    start_date = fields.Date(required=True)
    phases = fields.List(fields.Nested(_PhaseSchema), required=True)
