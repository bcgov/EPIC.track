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
"""EAO's rule set: what's specific to environmental assessment work."""
from api.workplan.core import template as tpl
from api.workplan.core.registry import EffectKind, make_rule_set


def default_day_basis(phase, previous):
    """Day Zero for a legislated phase that doesn't follow another legislated one, otherwise Day One.

    The basis is how the START counts, so it's Day One when the phase starts the day after its Day Zero.
    """
    follows_legislated = previous is not None and previous.time_limit_kind == tpl.LEGISLATED
    if phase.time_limit_kind != tpl.LEGISLATED or follows_legislated or phase.starts_after_day_zero:
        return tpl.DAY_ONE
    return tpl.DAY_ZERO


RULE_SET = make_rule_set(
    "EAO",
    default_day_basis=default_day_basis,
    effect_kinds=(
        EffectKind("SET_FEDERAL_INVOLVEMENT", params={"federal_involvement_id": (int, type(None))}),
        EffectKind("SET_PROJECT_STATUS", params={"is_active": (bool,)}),
        EffectKind("SET_PROJECT_STATE", params={"project_state_id": (int,)}),
    ),
)
