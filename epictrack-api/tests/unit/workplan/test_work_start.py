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
from datetime import datetime, timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import Event, EventConfiguration, OutcomeConfiguration, OutcomeEffect, TemplateOutcome, Work
from api.models.event_template import EventPositionEnum
from api.models.template_outcome import TemplateOutcomeEffect
from api.utils.constants import CANADA_TIMEZONE
from tests.unit.workplan.work_plan_api import (
    add, boundary, create_work, end_request, milestone_request, phases, save)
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


def _notification(client, auth_header, session):
    """A Project Notification work: its id, its intake's END, and the Day Zero START that sets the work's start."""
    work = create_work(client, auth_header, session, 1, "Project Notification")
    intake, review = phases(work)[:2]
    return work.id, boundary(intake, EventPositionEnum.END), boundary(review, EventPositionEnum.START)


def _save_end(client, auth_header, session, end_id, day):
    saved = save(client, auth_header, session, end_id, end_request(session.get(Event, end_id), day))
    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()


@pytest.mark.usefixtures("v2")
def test_a_start_recorded_with_the_end_before_it_sets_the_work_start(client, auth_header, session):
    """Recording the intake's END also records Day Zero, which starts the work as recording it directly does."""
    work_id, end, start = _notification(client, auth_header, session)
    start_id, day = start.id, end.anticipated_date

    _save_end(client, auth_header, session, end.id, day)

    work, start, day_zero = session.get(Work, work_id), session.get(Event, start_id), (day + timedelta(days=1)).date()
    assert start.actual_date.date() == day_zero
    assert (work.start_date.date(), work.start_date_locked) == (day_zero, True)
    assert start.effects_applied_at is not None


@pytest.mark.usefixtures("v2")
def test_a_start_recorded_with_the_end_before_it_runs_the_outcome_it_was_given(client, auth_header, session):
    """An outcome chosen while Day Zero was planned runs instead of its first one."""
    work_id, end, start = _notification(client, auth_header, session)
    other = OutcomeConfiguration(name="Not accepted", event_configuration_id=start.event_configuration_id, sort_order=9)
    session.add(other)
    session.flush()
    start.outcome_id, start_id = other.id, start.id
    session.commit()

    _save_end(client, auth_header, session, end.id, end.anticipated_date)

    assert session.get(Event, start_id).actual_date is not None
    assert session.get(Work, work_id).start_date_locked is False


@pytest.mark.usefixtures("v2")
def test_correcting_the_end_leaves_the_work_start_its_outcome_set(client, auth_header, session):
    """Day Zero moves with the corrected END, but its outcome ran once, when it was first dated."""
    work_id, end, start = _notification(client, auth_header, session)
    end_id, start_id, day = end.id, start.id, end.anticipated_date
    _save_end(client, auth_header, session, end_id, day)

    _save_end(client, auth_header, session, end_id, day - timedelta(days=2))

    assert session.get(Event, start_id).actual_date.date() == (day - timedelta(days=1)).date()
    assert session.get(Work, work_id).start_date.date() == (day + timedelta(days=1)).date()


@pytest.mark.usefixtures("v2")
def test_a_start_still_to_come_sets_the_work_start_once_a_correction_records_it(client, auth_header, session):
    """An END recorded today only plans Day Zero for tomorrow; corrected to yesterday, it records Day Zero today."""
    work_id, end, start = _notification(client, auth_header, session)
    end_id, start_id = end.id, start.id
    today = datetime.now(CANADA_TIMEZONE).replace(hour=0, minute=0, second=0, microsecond=0)

    _save_end(client, auth_header, session, end_id, today)

    work, start = session.get(Work, work_id), session.get(Event, start_id)
    assert (start.actual_date, start.effects_applied_at) == (None, None)
    assert (work.start_date.date().isoformat(), work.start_date_locked) == ("2024-01-01", False)

    _save_end(client, auth_header, session, end_id, today - timedelta(days=1))

    work = session.get(Work, work_id)
    assert session.get(Event, start_id).actual_date.date() == today.date()
    assert (work.start_date.date(), work.start_date_locked) == (today.date(), True)


@pytest.mark.usefixtures("v2")
@pytest.mark.parametrize("skip_date_logic", [False, True])
def test_a_start_an_outcome_records_sets_the_work_start(app, client, auth_header, session, skip_date_logic):
    """A direct submission's outcome removes the intake, which records Day Zero for the day after."""
    work_id, end, start = _notification(client, auth_header, session)
    start_id, intake_id, day = start.id, end.event_configuration.work_phase_id, end.anticipated_date
    direct = EventConfiguration.query.filter_by(
        work_phase_id=intake_id, name="Direct Submission of Project Notification - DELETE this Intake Phase!").one()

    with patch.dict(app.config, {"SKIP_EVENT_LOGIC": skip_date_logic}):
        added = add(client, auth_header, session, intake_id, milestone_request(direct, day, actual=day))

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    work, day_zero = session.get(Work, work_id), (day + timedelta(days=1)).date()
    assert session.get(Event, start_id).actual_date.date() == day_zero
    assert (work.start_date.date(), work.start_date_locked) == (day_zero, True)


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
