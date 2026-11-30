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
"""Tests for the commands run at the switch to v2, and for v2 counting each phase by its own basis."""
from datetime import timedelta

import pytest
import sqlalchemy as sa

from api.models import EventConfiguration, OutcomeConfiguration, OutcomeEffect
from api.models.event_template import EventPositionEnum
from api.models.template_phase import DayBasis
from api.models.work import WorkStateEnum
from api.services.work_phase import WorkPhaseService
from api.workplan import commands, engine
from api.workplan.commands import backfill_works, replan_works
from api.workplan.core import template as tpl
from api.workplan.work_plan_repository import WorkPlanRepository
from tests.unit.workplan.work_plan_api import boundary, create_work, events, first_work_with, phases

START, END = EventPositionEnum.START, EventPositionEnum.END


def _day_one_end_on_day_zero_deadline(work_phases):
    """A Day One phase whose END v1 planned on START + its time limit, and the phase after it."""
    for phase, after in zip(work_phases, work_phases[1:]):
        if phase.day_basis != DayBasis.ONE or not phase.number_of_days:
            continue
        start, end = boundary(phase, START), boundary(phase, END)
        if end.anticipated_date == start.anticipated_date + timedelta(days=phase.number_of_days):
            return phase, after
    return None


def _v1_work(client, auth_header, session):
    """A work v1 planned, with a Day One phase to re-plan."""
    return first_work_with(client, auth_header, session, _day_one_end_on_day_zero_deadline)


def test_the_preview_saves_nothing_and_apply_re_plans_only_the_works_named(
        app, client, auth_header, session, history):
    """The Day One END moves a day earlier and the next phase follows, with history written."""
    work, (phase, after) = _v1_work(client, auth_header, session)
    other = create_work(client, auth_header, session, work.work_type_id, "Left alone")
    end, start = boundary(phase, END), boundary(after, START)
    planned = end.anticipated_date, start.anticipated_date
    other_events = [e for other_phase in phases(other) for e in events(other_phase)]
    other_planned = {e.id: e.anticipated_date for e in other_events}
    runner = app.test_cli_runner()

    preview = runner.invoke(replan_works, ["--work-ids", str(work.id)])

    assert preview.exit_code == 0, preview.output
    assert "(Day One end)" in preview.output and "Preview, nothing saved: 1 works, 1 re-planned" in preview.output
    session.expire_all()
    assert (end.anticipated_date, start.anticipated_date) == planned

    applied = runner.invoke(replan_works, ["--apply", "--work-ids", str(work.id)])

    assert applied.exit_code == 0, applied.output
    session.expire_all()
    day = timedelta(days=1)
    assert (end.anticipated_date, start.anticipated_date) == (planned[0] - day, planned[1] - day)
    assert phase.end_date == end.anticipated_date and after.start_date == start.anticipated_date
    assert {e.id: e.anticipated_date for e in other_events} == other_planned
    assert session.execute(sa.text("SELECT count(*) FROM events_history WHERE id = :id"), {"id": end.id}).scalar()
    again = runner.invoke(replan_works, ["--work-ids", str(work.id)])
    assert "1 works, 0 re-planned" in again.output


@pytest.mark.parametrize("column, value", [("work_state", WorkStateEnum.COMPLETED), ("is_deleted", True)])
def test_only_running_works_are_re_planned(app, client, auth_header, session, column, value):
    """A work that has ended or been deleted keeps its plan, even when it's named."""
    work, (phase, _) = _v1_work(client, auth_header, session)
    setattr(work, column, value)
    session.flush()
    planned = boundary(phase, END).anticipated_date

    result = app.test_cli_runner().invoke(replan_works, ["--apply", "--work-ids", str(work.id)])

    assert "Saved: 0 works" in result.output
    session.expire_all()
    assert boundary(phase, END).anticipated_date == planned


def test_apply_sends_demi_what_changed(app, client, auth_header, session, monkeypatch):
    """Each saved work's changes go to DEMI, as a request's would."""
    work, (phase, _) = _v1_work(client, auth_header, session)
    monkeypatch.setitem(app.config, "DEMI_PUSH_URL", "http://demi.invalid")
    monkeypatch.setitem(app.config, "DEMI_PUSH_KEY", "test-subscription-key")
    sent = []
    monkeypatch.setattr(commands, "send_marks", lambda _app, marks: sent.append(marks))

    result = app.test_cli_runner().invoke(replan_works, ["--apply", "--work-ids", str(work.id)])

    assert result.exit_code == 0, result.output
    assert [("events", boundary(phase, END).id) in marks.rows for marks in sent] == [True]
    assert ("work_phases", phase.id) in sent[0].rows


def test_backfill_works_brings_settings_then_effects_up_to_date(app, client, auth_header, session):
    """A missing role and a missing outcome effect are written again."""
    work, _ = _v1_work(client, auth_header, session)
    in_work = EventConfiguration.work_phase_id.in_([p.id for p in phases(work)])
    configuration = EventConfiguration.query.filter(in_work, EventConfiguration.role.isnot(None)).first()
    effect = OutcomeEffect.query.join(
        OutcomeConfiguration, OutcomeConfiguration.id == OutcomeEffect.outcome_configuration_id).join(
        EventConfiguration, EventConfiguration.id == OutcomeConfiguration.event_configuration_id).filter(in_work).first()
    role, effects = configuration.role, OutcomeEffect.query.count()
    configuration.role = None
    session.delete(effect)
    session.flush()

    result = app.test_cli_runner().invoke(backfill_works)

    assert result.exit_code == 0, result.output
    assert "Backfilled:" in result.output
    session.expire_all()
    assert (configuration.role, OutcomeEffect.query.count()) == (role, effects)


def test_v2_counts_a_day_one_phase_from_its_start_day_and_v1_counts_day_zero(
        app, client, auth_header, session, monkeypatch):
    """The phase screens, the END-date gate and the planner all count the same way."""
    work, (phase, _) = _v1_work(client, auth_header, session)
    start = boundary(phase, START)
    start.actual_date = start.anticipated_date
    session.flush()
    ended = start.actual_date + timedelta(days=10)

    def counted():
        load = WorkPlanRepository.load(work.id)
        return (WorkPhaseService.phase_days(phase, events(phase), ended).days_taken,
                load.phase(phase.id).count_basis)

    assert counted() == (10, tpl.DAY_ZERO)
    monkeypatch.setitem(app.config, "PHASE_ENGINE", engine.V2)
    assert counted() == (11, tpl.DAY_ONE)
