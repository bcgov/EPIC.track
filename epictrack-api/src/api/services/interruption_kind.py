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
"""The kinds of extension and suspension a work's rule set has."""
from typing import List

from api.exceptions import ResourceNotFoundError, UnprocessableEntityError
from api.models import EventConfiguration, InterruptionKind, Work, WorkType, db


class InterruptionKindService:
    """Interruption kinds, by the rule set of a work type."""

    @staticmethod
    def find_by_work_type(work_type_id: int) -> List[InterruptionKind]:
        """Return the kinds of the work type's rule set, in order."""
        work_type = db.session.get(WorkType, work_type_id)
        if work_type is None:
            raise ResourceNotFoundError("Work type not found")
        return InterruptionKind.query.filter_by(rule_set=work_type.rule_set).order_by(InterruptionKind.sort_order).all()

    @staticmethod
    def check_fits(kind_id: int, configuration: EventConfiguration) -> None:
        """Refuse a kind that isn't for this milestone's role, or not in its work's rule set."""
        kind = db.session.get(InterruptionKind, kind_id)
        work = db.session.get(Work, configuration.work_phase.work_id)
        rule_set = db.session.get(WorkType, work.work_type_id).rule_set
        if kind is None or kind.role != configuration.role or kind.rule_set != rule_set:
            raise UnprocessableEntityError(f"That kind of extension or suspension doesn't apply to '{configuration.name}'.")
