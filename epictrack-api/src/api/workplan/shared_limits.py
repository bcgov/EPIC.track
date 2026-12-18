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
from collections import defaultdict
from typing import Dict, List, Optional, Sequence

from api.models import WorkPhase
from api.models.phase_code import PhaseVisibilityEnum
from api.workplan.core.days import shared_limit, shared_limit_groups


def limit_phases(work_id: int) -> List[WorkPhase]:
    """The work's visible phases in order, skipped ones included, since a skipped phase's time limit still counts."""
    return limit_phases_by_work([work_id]).get(work_id, [])


def limit_phases_by_work(work_ids: Sequence[int]) -> Dict[int, List[WorkPhase]]:
    """Each work's phases as `limit_phases` reads them, in one query."""
    phases = defaultdict(list)
    if work_ids:
        for phase in WorkPhase.query.filter(
            WorkPhase.work_id.in_(work_ids), WorkPhase.is_deleted.is_(False),
            WorkPhase.visibility != PhaseVisibilityEnum.HIDDEN.value,
        ).order_by(WorkPhase.work_id, WorkPhase.sort_order):
            phases[phase.work_id].append(phase)
    return phases


def sharing_phases(work_phase: WorkPhase, phases: Optional[List[WorkPhase]] = None) -> List[WorkPhase]:
    """The phases sharing this phase's time limit, in order, or just the phase."""
    phases = limit_phases(work_phase.work_id) if phases is None else phases
    ids = [phase.id for phase in phases]
    if work_phase.id not in ids:
        return [work_phase]
    return [phases[index] for index in shared_limit(_flags(phases), ids.index(work_phase.id))]


def limit_groups(phases: List[WorkPhase]) -> List[List[WorkPhase]]:
    """Each time limit among a work's phases (as `limit_phases` reads them) once, as `sharing_phases` gives it."""
    return [[phases[index] for index in group] for group in shared_limit_groups(_flags(phases))]


def _flags(phases: List[WorkPhase]):
    return [(bool(phase.legislated), bool(phase.shares_previous_time_limit)) for phase in phases]


def closing_phase(sharing: List[WorkPhase]) -> WorkPhase:
    """The phase whose END closes the shared limit: the last one not skipped."""
    return next((phase for phase in reversed(sharing) if phase.is_active), sharing[-1])
