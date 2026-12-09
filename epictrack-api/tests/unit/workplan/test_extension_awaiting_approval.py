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
"""A legislated phase closed over its time while its extension awaits the Minister's approval, under both engines."""
from datetime import timedelta
from http import HTTPStatus

import pytest

from api.models import Event, EventConfiguration, OutcomeConfiguration, Work, WorkPhase
from api.models.event_template import EventPositionEnum
from api.models.work import WorkStateEnum
from tests.unit.workplan.work_plan_api import (
    DAYS_LATE, add, boundary, check, close_late, create_work, end_request, events, extension_configuration,
    milestone_request, phase_status, phases, record_responsibility, save, under_way)


def _last_legislated_with_extension(work_phases):
    last = work_phases[-1]
    return (last, extension_configuration(last)) if last.legislated and extension_configuration(last) else None


def test_an_extension_awaiting_approval_lets_the_phase_close(client, auth_header, session, phase_engine):
    """The undated extension covers the days over, the END saves, and the next phase is under way."""
    phase_id, extension = under_way(client, auth_header, session)

    _, _, extension_id, remaining, recorded = close_late(client, auth_header, session, phase_id, extension)

    assert (remaining, recorded.status_code) == (0, HTTPStatus.OK), recorded.json
    session.expire_all()
    phase = session.get(WorkPhase, phase_id)
    assert phase.is_completed
    assert session.get(Event, extension_id).actual_date is None
    assert session.get(Work, phase.work_id).current_work_phase_id != phase_id


def test_an_extension_awaiting_approval_doesn_t_hold_up_the_end_after_it(client, auth_header, session, phase_engine):
    """Planned before the END, its missing actual date doesn't stop the END being recorded."""
    phase_id, extension = under_way(client, auth_header, session)

    _, _, _, _, recorded = close_late(client, auth_header, session, phase_id, extension, planned_before_end=1)

    assert recorded.status_code == HTTPStatus.OK, recorded.json


def test_an_extension_awaiting_approval_must_cover_the_days_over(client, auth_header, session, phase_engine):
    """One day short, the END is refused, naming the day still needed."""
    phase_id, extension = under_way(client, auth_header, session)

    _, _, _, remaining, refused = close_late(client, auth_header, session, phase_id, extension, pending_short_by=1)

    assert (remaining, refused.status_code) == (1, HTTPStatus.UNPROCESSABLE_ENTITY)
    assert "at least 1 day first" in refused.get_data(as_text=True)
    assert not session.get(WorkPhase, phase_id).is_completed


def _plan_of(session, work_id, but):
    session.expire_all()
    milestones = {
        e.id: (e.anticipated_date, e.actual_date) for e in Event.query.filter_by(work_id=work_id, is_active=True)
        if e.id not in but and e.source_event_id not in but
    }
    work_phases = {p.id: (p.start_date, p.end_date, p.is_completed) for p in WorkPhase.query.filter_by(work_id=work_id)}
    return milestones, work_phases, session.get(Work, work_id).current_work_phase_id


@pytest.mark.parametrize("approved_as", ["the one awaiting approval", "a new one"])
def test_an_extension_approved_after_the_phase_ended_moves_nothing(
        client, auth_header, session, phase_engine, approved_as):
    """Dated after the END, with a push, it only adds to the completed phase's time allowed."""
    phase_id, extension = under_way(client, auth_header, session)
    end_id, late, pending_id, _, recorded = close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    work_id = session.get(WorkPhase, phase_id).work_id
    approved = late + timedelta(days=2)
    days = session.get(Event, pending_id).number_of_days
    request = milestone_request(extension, late - timedelta(days=DAYS_LATE), approved, days)
    before = _plan_of(session, work_id, {pending_id})

    if approved_as == "a new one":
        dry_run = check(client, auth_header, session, request)
        saved = add(client, auth_header, session, phase_id, request)
        new_id = saved.json.get("id")
    else:
        dry_run = check(client, auth_header, session, request, pending_id)
        saved = save(client, auth_header, session, pending_id, request, push=True)
        new_id = pending_id

    assert saved.status_code in (HTTPStatus.OK, HTTPStatus.CREATED), saved.json
    assert (dry_run["days_pushed"], dry_run["subsequent_event_push_required"]) == (0, False)
    assert _plan_of(session, work_id, {pending_id, new_id}) == before
    assert session.get(Event, new_id).actual_date.date() == approved.date()
    assert session.get(Event, end_id).actual_date.date() == late.date()


def test_the_work_can_t_complete_until_its_extension_is_approved(client, auth_header, session, phase_engine):
    """Over its time, the END that completes the work is refused while the extension awaits approval, and saves once it's dated."""
    phase_id, extension = under_way(client, auth_header, session, _last_legislated_with_extension)
    end_id, late, pending_id, remaining, refused = close_late(client, auth_header, session, phase_id, extension)
    dry_run = check(client, auth_header, session, end_request(boundary(session.get(WorkPhase, phase_id),
                                                                       EventPositionEnum.END), late), end_id)
    left_open = session.get(Event, end_id).actual_date is None and not session.get(WorkPhase, phase_id).is_completed
    pending = session.get(Event, pending_id)
    approved_on, days = pending.anticipated_date, pending.number_of_days

    approved = save(client, auth_header, session, pending_id, milestone_request(extension, approved_on, approved_on, days))
    recorded = save(client, auth_header, session, end_id,
                    end_request(boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END), late))

    assert (remaining, refused.status_code) == (0, HTTPStatus.UNPROCESSABLE_ENTITY)
    assert "awaiting approval" in refused.get_data(as_text=True)
    assert (dry_run["completes_work"], dry_run["extension_awaiting_approval"]) == (True, True)
    assert left_open
    assert approved.status_code == HTTPStatus.OK, approved.json
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    session.expire_all()
    assert session.get(WorkPhase, phase_id).is_completed


@pytest.mark.parametrize("resolved_by", ["dating it", "deleting it"])
def test_an_extension_awaiting_approval_in_any_phase_holds_up_the_work(
        client, auth_header, session, phase_engine, resolved_by):
    """Even on time, the work's last END waits for an earlier phase's extension to be dated, or deleted if refused."""
    phase_id, _ = under_way(client, auth_header, session, _last_legislated_with_extension)
    last = session.get(WorkPhase, phase_id)
    earlier = next(p for p in reversed(phases(last.work)) if p.sort_order < last.sort_order and extension_configuration(p))
    earlier_id, earlier_name, earlier_extension = earlier.id, earlier.name, extension_configuration(earlier)
    started = boundary(earlier, EventPositionEnum.START).actual_date
    record_responsibility(client, auth_header, session, earlier_id)
    pending = add(client, auth_header, session, earlier_id, milestone_request(earlier_extension, started, days=5))
    assert pending.status_code == HTTPStatus.CREATED, pending.json
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    end_id, request = end.id, end_request(end, end.anticipated_date)

    dry_run = check(client, auth_header, session, request, end_id)
    refused = save(client, auth_header, session, end_id, request)
    statuses = [phase_status(client, auth_header, session, i)["extension_awaiting_approval"] for i in (phase_id, earlier_id)]
    alone = client.get(f"/api/v1/works/{last.work_id}/phase/{earlier_id}/additionalinfo", headers=auth_header).json[0]
    if resolved_by == "dating it":
        resolved = save(client, auth_header, session, pending.json["id"],
                        milestone_request(earlier_extension, started, started, 5))
    else:
        session.expunge_all()
        resolved = client.delete(f"/api/v1/milestones/events/{pending.json['id']}", headers=auth_header)
    recorded = save(client, auth_header, session, end_id, request)

    assert (dry_run["extension_days_required"], dry_run["extension_awaiting_approval"]) == (0, True)
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert f"5 days in {earlier_name}" in refused.get_data(as_text=True)
    assert statuses == [True, False]
    assert (alone["is_last_phase"], alone["extension_awaiting_approval"]) == (False, False)
    assert resolved.status_code == HTTPStatus.OK, resolved.json
    assert recorded.status_code == HTTPStatus.OK, recorded.json


def _last_phase_with_outcome(name):
    def wanted(work_phases):
        last = work_phases[-1]
        end = boundary(last, EventPositionEnum.END)
        outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=end.event_configuration_id, name=name).first()
        return (last, extension_configuration(last)) if outcome and extension_configuration(last) else None
    return wanted


@pytest.mark.parametrize("outcome, completes", [
    ("No Further Review Required", True), ("Revised PN Submission Required", False)])
def test_only_an_end_that_completes_the_work_waits_for_approval(
        client, auth_header, session, phase_engine, outcome, completes):
    """An outcome that adds phases carries the work on, so its extension can still be awaiting approval."""
    phase_id, extension = under_way(client, auth_header, session, _last_phase_with_outcome(outcome))
    planned_end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END).anticipated_date
    record_responsibility(client, auth_header, session, phase_id)
    pending = add(client, auth_header, session, phase_id, milestone_request(extension, planned_end, days=5))
    assert pending.status_code == HTTPStatus.CREATED, pending.json
    end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END)
    chosen = OutcomeConfiguration.query.filter_by(event_configuration_id=end.event_configuration_id, name=outcome).one()
    end_id, request = end.id, {**end_request(end, end.anticipated_date), "outcome_id": chosen.id}

    dry_run = check(client, auth_header, session, request, end_id)
    saved = save(client, auth_header, session, end_id, request)

    assert (dry_run["completes_work"], dry_run["extension_awaiting_approval"]) == (completes, completes)
    assert saved.status_code == (HTTPStatus.UNPROCESSABLE_ENTITY if completes else HTTPStatus.OK), saved.json


SCREENING = "Screening Decision for Minister's Designation Application"
ENDS_THE_WORK = "Project submitted exceeds RPR threshold(s) and is Substantially Started"


def _screening_awaiting_approval(client, auth_header, session):
    """A Minister's Designation Application Review with an extension awaiting approval and its screening undated."""
    work = create_work(client, auth_header, session, 2, "Screened while awaiting approval")
    review = next(p for p in phases(work) if p.name == "Minister's Designation Application Review")
    for phase in phases(work):
        start = boundary(phase, EventPositionEnum.START)
        start.actual_date = start.anticipated_date
        if phase.id == review.id:
            break
        boundary(phase, EventPositionEnum.END).actual_date = boundary(phase, EventPositionEnum.END).anticipated_date
        phase.is_completed = True
    screening = next(e for e in events(review) if e.name == SCREENING)
    for event in events(review):
        if (event.event_configuration.event_position == EventPositionEnum.INTERMEDIATE
                and event.anticipated_date < screening.anticipated_date):
            event.actual_date = start.actual_date
    work.current_work_phase_id = review.id
    session.commit()
    review_id, screening_id, started = review.id, screening.id, start.actual_date
    record_responsibility(client, auth_header, session, review_id)
    pending = add(client, auth_header, session, review_id,
                  milestone_request(extension_configuration(session.get(WorkPhase, review_id)), started, days=5))
    assert pending.status_code == HTTPStatus.CREATED, pending.json
    screening = session.get(Event, screening_id)
    return screening_id, screening.event_configuration, started + timedelta(days=1)


def _decided(configuration, planned, day, outcome):
    chosen = OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id, name=outcome).one()
    return {**milestone_request(configuration, planned, day), "outcome_id": chosen.id}


@pytest.mark.parametrize("outcome, completes", [
    (ENDS_THE_WORK, True), ('Draft Minister\'s Designation Application is for an "eligible" project', False)])
def test_a_decision_that_ends_the_work_early_waits_for_approval(
        client, auth_header, session, phase_engine, outcome, completes):
    """An earlier phase's decision that completes the work waits for the extension, as the last END does."""
    screening_id, configuration, day = _screening_awaiting_approval(client, auth_header, session)
    request = _decided(configuration, session.get(Event, screening_id).anticipated_date, day, outcome)

    dry_run = check(client, auth_header, session, request, screening_id)
    saved = save(client, auth_header, session, screening_id, request)

    assert (dry_run["completes_work"], dry_run["extension_awaiting_approval"]) == (completes, completes)
    assert saved.status_code == (HTTPStatus.UNPROCESSABLE_ENTITY if completes else HTTPStatus.OK), saved.json
    assert ("awaiting approval" in saved.get_data(as_text=True)) == completes


def test_adding_a_milestone_that_ends_the_work_waits_for_approval(client, auth_header, session):
    """v1 adds any configuration dated, so a decision that completes the work is checked when it's added too."""
    screening_id, configuration, day = _screening_awaiting_approval(client, auth_header, session)
    phase_id = configuration.work_phase_id

    added = add(client, auth_header, session, phase_id, _decided(configuration, day, day, ENDS_THE_WORK))

    assert added.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, added.json
    assert "awaiting approval" in added.get_data(as_text=True)
    assert session.get(Event, screening_id).actual_date is None


def test_withdrawing_isn_t_held_up_by_an_extension_awaiting_approval(client, auth_header, session, phase_engine):
    """A withdrawn work ends however its extensions stand: only completing it waits for their approval."""
    work = create_work(client, auth_header, session, 1, "Withdrawn while awaiting approval")
    first, review = phases(work)[:2]
    withdrawn = EventConfiguration.query.filter_by(
        work_phase_id=first.id, name="Project Notification Withdrawn", is_active=True).one()
    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=withdrawn.id, name="PN Submission Withdrawn").one()
    review_id, review_start = review.id, boundary(review, EventPositionEnum.START).anticipated_date
    start = boundary(first, EventPositionEnum.START)
    start.actual_date = start.anticipated_date
    session.commit()
    day = start.actual_date + timedelta(days=1)
    work_id, request = work.id, {**milestone_request(withdrawn, day, day), "outcome_id": outcome.id}
    record_responsibility(client, auth_header, session, review_id)
    pending = add(client, auth_header, session, review_id,
                  milestone_request(extension_configuration(session.get(WorkPhase, review_id)), review_start, days=5))
    assert pending.status_code == HTTPStatus.CREATED, pending.json

    added = add(client, auth_header, session, withdrawn.work_phase_id, request)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    assert session.get(Work, work_id).work_state == WorkStateEnum.WITHDRAWN


@pytest.mark.parametrize("decision", ["refused", "fewer days"])
def test_the_minister_s_decision_can_be_recorded_after_the_phase_closed(
        client, auth_header, session, phase_engine, decision):
    """Deleting the extension or lowering its days saves; the completed phase then shows its days over."""
    phase_id, extension = under_way(client, auth_header, session)
    _, _, pending_id, _, recorded = close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    pending = session.get(Event, pending_id)
    planned, days = pending.anticipated_date, pending.number_of_days

    if decision == "refused":
        session.expunge_all()
        saved = client.delete(f"/api/v1/milestones/events/{pending_id}", headers=auth_header)
    else:
        saved = save(client, auth_header, session, pending_id, milestone_request(extension, planned, days=days - 1))

    assert saved.status_code == HTTPStatus.OK, saved.json
    status = phase_status(client, auth_header, session, phase_id)
    assert status["work_phase"]["is_completed"]
    assert (status["extension_days_needed"], status["pending_extension_days"]) == (
        (days, 0) if decision == "refused" else (1, days - 1))


def test_the_phases_say_what_extension_is_needed_and_what_awaits_approval(client, auth_header, session, phase_engine):
    """The current phase's need, as if it ended today, drops by an extension awaiting approval; the phase keeps it."""
    phase_id, extension = under_way(client, auth_header, session)
    before = phase_status(client, auth_header, session, phase_id)
    planned_end = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.END).anticipated_date
    record_responsibility(client, auth_header, session, phase_id)

    added = add(client, auth_header, session, phase_id, milestone_request(extension, planned_end, days=4))
    after = phase_status(client, auth_header, session, phase_id)

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert (before["pending_extension_days"], after["pending_extension_days"]) == (0, 4)
    assert before["extension_days_needed"] > 4
    assert after["extension_days_needed"] == before["extension_days_needed"] - 4
    assert after["total_number_of_days"] == before["total_number_of_days"]
