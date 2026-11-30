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
"""Tests for the outcome that sets a work's start, under the v2 engine, and for the migration that adds it."""
from datetime import timedelta
from http import HTTPStatus

import pytest

from api.models import OutcomeConfiguration, OutcomeEffect, TemplateOutcome, Work
from api.models.event_template import EventPositionEnum
from api.models.template_outcome import TemplateOutcomeEffect
from tests.unit.workplan.work_plan_api import boundary, create_work, phases
from tests.utilities.migrations import load_migration

APPROVES = "CEAO Approves Submitted IPD/EP"
REVISE = "CEAO Requires the Proponent to Submit a Revised IPD/EP"
CONTINUES = "Submission continues to CEAO's Designation Application Review"


def _record_first_end(client, auth_header, session, work_type_id, outcome_name):
    """Record the first phase's END on its planned date, with the outcome; return the work and that date."""
    work = create_work(client, auth_header, session, work_type_id, outcome_name)
    first = phases(work)[0]
    start, end = boundary(first, EventPositionEnum.START), boundary(first, EventPositionEnum.END)
    start.actual_date = start.anticipated_date
    session.commit()
    outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=end.event_configuration_id,
                                                   name=outcome_name).one()
    request = {"name": end.name, "event_configuration_id": end.event_configuration_id,
               "anticipated_date": end.anticipated_date.isoformat(), "actual_date": end.anticipated_date.isoformat(),
               "outcome_id": outcome.id}
    work_id, day = work.id, end.anticipated_date
    session.expunge_all()
    saved = client.put(f"/api/v1/milestones/events/{end.id}?push_events=false", json=request, headers=auth_header)
    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    return session.get(Work, work_id), day


@pytest.mark.usefixtures("v2")
@pytest.mark.parametrize("work_type_id, outcome, days_after", [(6, APPROVES, 0), (3, CONTINUES, 1)])
def test_the_outcome_that_locks_the_work_start_sets_it(client, auth_header, session, work_type_id, outcome,
                                                       days_after):
    """As v1's LockWorkStartDate: the work starts on the milestone's date, or the day after for CEAO's Designation."""
    work, day = _record_first_end(client, auth_header, session, work_type_id, outcome)

    assert (work.start_date.date(), work.start_date_locked) == ((day + timedelta(days=days_after)).date(), True)


@pytest.mark.usefixtures("v2")
def test_another_outcome_of_the_same_milestone_leaves_the_work_start(client, auth_header, session):
    """Asking for a revised IPD/EP doesn't start the work."""
    work, _ = _record_first_end(client, auth_header, session, 6, REVISE)

    assert (work.start_date.date().isoformat(), work.start_date_locked) == ("2024-01-01", False)


@pytest.mark.usefixtures("v2")
def test_once_locked_the_first_start_no_longer_moves_the_work_start(client, auth_header, session):
    """A correction to the first phase's START, which would otherwise move it, leaves the start the outcome set."""
    work, day = _record_first_end(client, auth_header, session, 6, APPROVES)
    start = boundary(phases(work)[0], EventPositionEnum.START)
    request = {"name": start.name, "event_configuration_id": start.event_configuration_id,
               "anticipated_date": start.anticipated_date.isoformat(),
               "actual_date": (start.actual_date - timedelta(days=1)).isoformat()}
    start_id, work_id = start.id, work.id
    session.expunge_all()

    corrected = client.put(f"/api/v1/milestones/events/{start_id}?push_events=false", json=request,
                           headers=auth_header)

    assert corrected.status_code == HTTPStatus.OK, corrected.json
    session.expire_all()
    assert session.get(Work, work_id).start_date.date() == day.date()


def test_the_migration_puts_the_effect_first_in_version_one_s_locking_outcomes(session):
    """With version 1 built from the legacy templates, it re-adds exactly what the converter makes."""
    effects = TemplateOutcomeEffect.query.filter_by(kind="SET_WORK_START").all()
    expected = {
        TemplateOutcome.query.get(e.template_outcome_id).name: (e.sort_order, e.params["offset_days"]) for e in effects
    }
    for effect in effects:
        for later in TemplateOutcomeEffect.query.filter(
                TemplateOutcomeEffect.template_outcome_id == effect.template_outcome_id,
                TemplateOutcomeEffect.sort_order > effect.sort_order):
            later.sort_order -= 1
        session.delete(effect)
    session.flush()

    added = load_migration("36c73504c4a6_add_set_work_start_effects.py").add_template_effects(session.connection())

    session.expire_all()
    readded = {
        TemplateOutcome.query.get(e.template_outcome_id).name: (e.sort_order, e.params["offset_days"])
        for e in TemplateOutcomeEffect.query.filter_by(kind="SET_WORK_START")
    }
    assert (added, readded) == (len(effects), expected)
    assert {APPROVES: (1, 0), CONTINUES: (1, 1)}.items() <= expected.items()


def test_the_migration_puts_the_effect_before_the_outcome_s_others(session):
    """The outcome's other effects move down one."""
    effect = TemplateOutcomeEffect.query.join(TemplateOutcome).filter(
        TemplateOutcomeEffect.kind == "SET_WORK_START", TemplateOutcome.name == CONTINUES).first()
    outcome_id = effect.template_outcome_id
    session.delete(effect)
    session.add(TemplateOutcomeEffect(template_outcome_id=outcome_id, sort_order=1, kind="SKIP_EVENTS", params={}))
    session.flush()

    load_migration("36c73504c4a6_add_set_work_start_effects.py").add_template_effects(session.connection())

    session.expire_all()
    effects = TemplateOutcomeEffect.query.filter_by(template_outcome_id=outcome_id).order_by(
        TemplateOutcomeEffect.sort_order)
    assert [(e.sort_order, e.kind) for e in effects] == [(1, "SET_WORK_START"), (2, "SKIP_EVENTS")]


def test_a_new_work_gets_the_effect_from_its_copied_action(client, auth_header, session):
    """The S2b converter carries the action's start_at, so the work's own effect has the offset."""
    work = create_work(client, auth_header, session, 3, "CEAO's Designation")
    screening = boundary(phases(work)[0], EventPositionEnum.END)
    outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=screening.event_configuration_id,
                                                   name=CONTINUES).one()

    effects = OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id).order_by(OutcomeEffect.sort_order)

    assert [(e.kind, e.params) for e in effects][:1] == [("SET_WORK_START", {"offset_days": 1})]
