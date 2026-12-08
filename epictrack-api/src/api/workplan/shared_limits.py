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
"""Which of a work's phases share one legislated time limit."""
from typing import List, Optional

from api.models import WorkPhase
from api.models.phase_code import PhaseVisibilityEnum
from api.workplan.core.days import shared_limit


def limit_phases(work_id: int) -> List[WorkPhase]:
    """The work's visible phases in order, skipped ones included, since a skipped phase's time limit still counts."""
    return WorkPhase.query.filter(
        WorkPhase.work_id == work_id, WorkPhase.is_deleted.is_(False),
        WorkPhase.visibility != PhaseVisibilityEnum.HIDDEN.value,
    ).order_by(WorkPhase.sort_order).all()


def sharing_phases(work_phase: WorkPhase, phases: Optional[List[WorkPhase]] = None) -> List[WorkPhase]:
    """The phases sharing this phase's time limit, in order, or just the phase."""
    phases = limit_phases(work_phase.work_id) if phases is None else phases
    ids = [phase.id for phase in phases]
    if work_phase.id not in ids:
        return [work_phase]
    flags = [(bool(phase.legislated), bool(phase.shares_previous_time_limit)) for phase in phases]
    return [phases[index] for index in shared_limit(flags, ids.index(work_phase.id))]


def closing_phase(sharing: List[WorkPhase]) -> WorkPhase:
    """The phase whose END closes the shared limit: the last one not skipped."""
    return next((phase for phase in reversed(sharing) if phase.is_active), sharing[-1])
