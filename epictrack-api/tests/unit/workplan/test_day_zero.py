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
"""Tests for where each legislated phase's Day Zero falls: on its START, or the day before it."""
from datetime import timedelta
from http import HTTPStatus

import pytest

from api.models import OutcomeConfiguration, OutcomeEffect, TemplatePhase, WorkPhase, WorkType
from api.models.event_template import EventPositionEnum
from api.models.template_phase import DayBasis, TimeLimitKind
from api.workplan import engine
from api.workplan.commands import backfill_works, replan_works
from api.workplan.work_plan_repository import WorkPlanRepository
from tests.unit.workplan.work_plan_api import boundary, create_work, end_request, phases, save
from tests.utilities.migrations import load_migration

START, END = EventPositionEnum.START, EventPositionEnum.END
MIGRATION = load_migration("4b7e0d92c6a1_count_four_phases_from_the_day_before_start.py")
# The phases that start on the day a submission arrives.
ON_DAY_ZERO = {
    ("Assessment", "EAC Application Review"),
    ("Minister's Designation", "Minister's Designation Application Review"),
    ("Project Notification", "Notification Review"),
}


@pytest.fixture
def v2(app, monkeypatch):
    """Run the v2 engine for one test."""
    monkeypatch.setitem(app.config, "PHASE_ENGINE", engine.V2)


def _work(client, auth_header, session, work_type, title):
    return create_work(client, auth_header, session, WorkType.query.filter_by(name=work_type).one().id, title)


def _length(phase):
    return (boundary(phase, END).anticipated_date - boundary(phase, START).anticipated_date).days


def test_the_templates_count_each_legislated_phase_as_eao_does(session):
    """Three phases start on their Day Zero and four the day after it; the rest follow a legislated phase."""
    work_types = {work_type.id: work_type.name for work_type in WorkType.query}
    by_basis = {DayBasis.ZERO: set(), DayBasis.ONE: set()}
    after_day_zero = set()
    for phase in TemplatePhase.query.filter_by(time_limit_kind=TimeLimitKind.LEGISLATED):
        name = (work_types[phase.version.work_template.work_type_id], phase.name)
        by_basis[phase.day_basis].add(name)
        if phase.starts_after_day_zero:
            after_day_zero.add(name)

    assert by_basis[DayBasis.ZERO] == ON_DAY_ZERO
    assert after_day_zero == set(MIGRATION.PHASES)
    assert by_basis[DayBasis.ONE] - after_day_zero == {
        ("Assessment", "EAC Decision"), ("Minister's Designation", "Minister's Designation Decision"),
        ("Project Notification", "Notification Decision")}


@pytest.mark.usefixtures("v2")
@pytest.mark.parametrize("work_type, name", MIGRATION.PHASES)
def test_a_time_limit_runs_from_the_decision_the_day_before_the_phase_starts(
        client, auth_header, session, work_type, name):
    """As in EAO's example: with the IPD accepted on March 1, the 90-day Early Engagement's last day is May 30."""
    work_phases = phases(_work(client, auth_header, session, work_type, f"Day Zero {name}"))
    phase = next(phase for phase in work_phases if phase.name == name)
    before = [p for p in work_phases if p.sort_order < phase.sort_order and p.visibility.value == "REGULAR"][-1]

    day_zero, last_day = (boundary(p, END).anticipated_date for p in (before, phase))

    assert last_day - day_zero == timedelta(days=phase.number_of_days)
    assert WorkPlanRepository.load(phase.work_id).phase(phase.id).starts_after_day_zero


@pytest.mark.usefixtures("v2")
def test_a_phase_an_outcome_adds_counts_from_its_template_s_day_zero(client, auth_header, session):
    """A second Early Engagement added after the intake, which has no time limit, still has its Day Zero the day before."""
    work = _work(client, auth_header, session, "Assessment", "Adds an Early Engagement")
    intake, engagement = phases(work)[:2]
    start, end = boundary(intake, START), boundary(intake, END)
    start.actual_date = start.anticipated_date
    outcome = OutcomeConfiguration(event_configuration_id=end.event_configuration_id, name="Engage again", sort_order=99)
    session.add(outcome)
    session.flush()
    session.add(OutcomeEffect(outcome_configuration_id=outcome.id, sort_order=1, kind="ADD_PHASES", params={},
                              target_template_phase_id=engagement.template_phase_id))
    session.commit()
    work_id, sort_order, engagement_id = work.id, intake.sort_order, engagement.id
    request = {**end_request(end, end.anticipated_date), "outcome_id": outcome.id}

    saved = save(client, auth_header, session, end.id, request)

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    added = WorkPhase.query.filter(WorkPhase.work_id == work_id, WorkPhase.sort_order > sort_order).order_by(
        WorkPhase.sort_order).first()
    assert (added.id != engagement_id, added.name) == (True, "Early Engagement")
    assert (added.day_basis, _length(added)) == (DayBasis.ONE, added.number_of_days - 1)


def test_backfill_then_re_plan_moves_a_running_work_s_deadlines_a_day_earlier(app, client, auth_header, session, v2):
    """As on an environment already on v2: the works hold the old count until the two commands run."""
    work = _work(client, auth_header, session, "Assessment", "Already on v2")
    names = {name for work_type, name in MIGRATION.PHASES if work_type == "Assessment"}
    marked = [phase for phase in phases(work) if phase.name in names]
    for phase in marked:
        phase.day_basis = DayBasis.ZERO
        for later in phases(work):
            for position in (START, END):
                if (later.sort_order, position == END) >= (phase.sort_order, True):
                    boundary(later, position).anticipated_date += timedelta(days=1)
    session.flush()
    ids = [phase.id for phase in marked]
    assert [_length(phase) - phase.number_of_days for phase in marked] == [0, 0, 0]
    runner = app.test_cli_runner()

    backfilled = runner.invoke(backfill_works)
    replanned = runner.invoke(replan_works, ["--apply", "--work-ids", str(work.id)])

    assert (backfilled.exit_code, replanned.exit_code) == (0, 0), replanned.output
    session.expire_all()
    marked = [session.get(WorkPhase, phase_id) for phase_id in ids]
    assert {phase.day_basis for phase in marked} == {DayBasis.ONE}
    assert [_length(phase) - phase.number_of_days for phase in marked] == [-1, -1, -1]
