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
"""Two phases sharing one legislated time limit: only the pair's total days count."""
from datetime import date, timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest

from api.models import OutcomeConfiguration, TemplatePhase, Work, WorkPhase, WorkType
from api.models.event_template import EventPositionEnum
from api.services.event import EventService
from api.services.phase_overage_responsibility_service import PhaseOverageResponsibilityService
from api.workplan import engine
from api.workplan.shared_limits import sharing_phases
from api.workplan.work_plan_repository import WorkPlanRepository
from tests.unit.workplan.work_plan_api import (
    DAYS_LATE, add, boundary, check, close_first_of_pair, create_work, end_request, events, extension_configuration,
    first_of_a_pair, milestone_request, phase_status, phases, record_responsibility, save, under_way)
from tests.utilities.migrations import load_migration

MIGRATION = "0fa5e7fdf8af_share_time_limits_across_split_phases.py"
# Project Notification's Review and Decision share 60 days.
REVIEW_LIMIT, SHARED_LIMIT = 56, 60
EARLY, GAP = 20, 6


def _decision_under_way(client, auth_header, session, review_days):
    """The pair's second phase under way, after the first took `review_days`; returns both ids and the first's extension."""
    review_id, review_extension = under_way(client, auth_header, session, first_of_a_pair)
    return review_id, close_first_of_pair(session, review_id, review_days), review_extension


def _record_decision(session, decision_id, days_after_start):
    end = boundary(session.get(WorkPhase, decision_id), EventPositionEnum.END)
    start = boundary(session.get(WorkPhase, decision_id), EventPositionEnum.START)
    return end.id, end_request(end, start.actual_date + timedelta(days=days_after_start))


def _decision_days(phase_engine, days_after_start):
    # v1 still counts every phase from Day Zero; v2 counts the Day One decision's start day too.
    return days_after_start + (1 if phase_engine == engine.V2 else 0)


def test_the_first_phase_of_a_pair_closes_over_its_own_limit(client, auth_header, session, phase_engine):
    """Even past the whole shared limit, its days count only when the pair's last phase closes."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    start, end = boundary(review, EventPositionEnum.START), boundary(review, EventPositionEnum.END)
    end_id, request = end.id, end_request(end, start.actual_date + timedelta(days=SHARED_LIMIT + DAYS_LATE))

    dry_run = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert (dry_run["extension_days_required"], dry_run["overage_responsibility_required"]) == (0, False)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    session.expire_all()
    assert session.get(WorkPhase, review_id).is_completed


def test_the_pair_s_last_phase_needs_the_pair_s_days_over_covered(client, auth_header, session, phase_engine):
    """Three days over in the review and on time in the decision is over the pair; an extension in the review covers it."""
    review_id, decision_id, review_extension = _decision_under_way(
        client, auth_header, session, REVIEW_LIMIT + DAYS_LATE)
    end_id, request = _record_decision(session, decision_id, 3)
    review_end = boundary(session.get(WorkPhase, review_id), EventPositionEnum.END).actual_date

    needed = check(client, auth_header, session, request, end_id)["extension_days_required"]
    refused = save(client, auth_header, session, end_id, request)
    record_responsibility(client, auth_header, session, decision_id)
    added = add(client, auth_header, session, review_id,
                milestone_request(review_extension, review_end, review_end, days=needed))
    after = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert needed == REVIEW_LIMIT + DAYS_LATE + _decision_days(phase_engine, 3) - SHARED_LIMIT
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert f"at least {needed} days first. " in refused.get_data(as_text=True)
    assert added.status_code == HTTPStatus.CREATED, added.json
    assert (after["extension_days_required"], after["overage_responsibility_required"]) == (0, False)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    session.expire_all()
    assert session.get(WorkPhase, decision_id).is_completed
    assert [phase_status(client, auth_header, session, i)["pending_extension_days"] for i in (review_id, decision_id)] == [
        0, 0]


def test_a_pair_within_its_shared_limit_closes_however_the_days_split(client, auth_header, session, phase_engine):
    """A 50-day review leaves the decision ten days, more than its own four."""
    _, decision_id, _ = _decision_under_way(client, auth_header, session, 50)
    end_id, request = _record_decision(session, decision_id, 8)

    dry_run = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert (dry_run["extension_days_required"], dry_run["overage_responsibility_required"]) == (0, False)
    assert recorded.status_code == HTTPStatus.OK, recorded.json


def test_the_phases_show_what_the_shared_limit_leaves_each(client, auth_header, session, phase_engine):
    """The review had all 60 days; the decision has the one the review left, so it carries the pair's days over."""
    review_id, decision_id, _ = _decision_under_way(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE)
    review_name, decision_name = (session.get(WorkPhase, i).name for i in (review_id, decision_id))
    intake_id = next(p.id for p in phases(session.get(WorkPhase, review_id).work))

    review, decision = (phase_status(client, auth_header, session, i) for i in (review_id, decision_id))
    intake = phase_status(client, auth_header, session, intake_id)

    assert (review["total_number_of_days"], review["days_taken"], review["days_over_limit"]) == (
        SHARED_LIMIT, REVIEW_LIMIT + DAYS_LATE, DAYS_LATE - (SHARED_LIMIT - REVIEW_LIMIT))
    assert (review["extension_days_needed"], review["overage_responsibility_needed"]) == (0, False)
    assert (review["shares_time_limit_with"], review["shared_time_limit"]) == ([decision_name], SHARED_LIMIT)
    assert (decision["shares_time_limit_with"], decision["shared_time_limit"]) == ([review_name], SHARED_LIMIT)
    assert decision["total_number_of_days"] == SHARED_LIMIT - REVIEW_LIMIT - DAYS_LATE
    assert decision["days_over_limit"] == REVIEW_LIMIT + DAYS_LATE + decision["days_taken"] - SHARED_LIMIT
    assert decision["extension_days_needed"] == decision["days_over_limit"]
    assert decision["overage_responsibility_needed"] is True
    assert (intake["shares_time_limit_with"], intake["shared_time_limit"]) == ([], None)


def test_the_pair_has_one_overage_responsibility(client, auth_header, session, phase_engine):
    """Recorded on the review, it's the decision's too, so the decision's extension and END need no other."""
    review_id, decision_id, _ = _decision_under_way(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE)
    end_id, request = _record_decision(session, decision_id, 3)
    responsibility_id = record_responsibility(client, auth_header, session, review_id)
    needed = check(client, auth_header, session, request, end_id)["extension_days_required"]
    decision = session.get(WorkPhase, decision_id)
    planned_end = boundary(decision, EventPositionEnum.END).anticipated_date

    listed = client.get(f"/api/v1/works/work-phases/{decision_id}/overage-responsibilities", headers=auth_header)
    added = add(client, auth_header, session, decision_id,
                milestone_request(extension_configuration(session.get(WorkPhase, decision_id)), planned_end,
                                  planned_end, days=needed))
    dry_run = check(client, auth_header, session, request, end_id)
    recorded = save(client, auth_header, session, end_id, request)

    assert [r["id"] for r in listed.json] == [responsibility_id]
    assert added.status_code == HTTPStatus.CREATED, added.json
    assert dry_run["overage_responsibility_required"] is False
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    assert phase_status(client, auth_header, session, decision_id)["overage_responsibility_needed"] is False


def test_a_skipped_second_phase_leaves_the_first_the_whole_limit(client, auth_header, session, phase_engine):
    """When the CEAO decides, the Decision phase is skipped and the review has the pair's 60 days, checked as it closes."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    next(p for p in phases(review.work) if p.sort_order > review.sort_order).is_active = False
    session.commit()
    start, end = boundary(review, EventPositionEnum.START), boundary(review, EventPositionEnum.END)
    end_id, (on_time, late) = end.id, (end_request(end, start.actual_date + timedelta(days=SHARED_LIMIT + days))
                                       for days in (0, DAYS_LATE))

    status = phase_status(client, auth_header, session, review_id)
    within, over = (check(client, auth_header, session, request, end_id) for request in (on_time, late))

    assert (status["total_number_of_days"], status["shares_time_limit_with"], status["shared_time_limit"]) == (
        SHARED_LIMIT, [], SHARED_LIMIT)
    assert (within["extension_days_required"], within["overage_responsibility_required"]) == (0, False)
    assert (over["extension_days_required"], over["overage_responsibility_required"]) == (DAYS_LATE, True)


@pytest.mark.usefixtures("v2")
def test_correcting_a_review_whose_decision_is_skipped_rechecks_it(client, auth_header, session):
    """With the Decision skipped, the review closes the shared limit, so a correction past it needs an extension."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    next(p for p in phases(review.work) if p.sort_order > review.sort_order).is_active = False
    session.commit()
    start, end = boundary(review, EventPositionEnum.START), boundary(review, EventPositionEnum.END)
    end_id, request = end.id, end_request(end, start.actual_date + timedelta(days=SHARED_LIMIT))
    assert save(client, auth_header, session, end_id, request).status_code == HTTPStatus.OK

    corrected = save(client, auth_header, session, end_id, {
        **request, "actual_date": (start.actual_date + timedelta(days=SHARED_LIMIT + DAYS_LATE)).isoformat()})

    assert corrected.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert f"at least {DAYS_LATE} days" in corrected.get_data(as_text=True)


def _with_outcome(session, event_id, request, name):
    configuration_id = request["event_configuration_id"]
    outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=configuration_id, name=name).one()
    return event_id, {**request, "outcome_id": outcome.id}


def test_phases_an_outcome_adds_without_a_legislated_limit_share_none(client, auth_header, session, phase_engine):
    """A revised submission adds the pair's phases back as free phases, so the added decision shares no limit."""
    review_id, decision_id, _ = _decision_under_way(client, auth_header, session, 50)
    work_id, sort_order = session.get(WorkPhase, decision_id).work_id, session.get(WorkPhase, decision_id).sort_order
    end_id, request = _with_outcome(session, *_record_decision(session, decision_id, 8), "Revised PN Submission Required")

    saved = save(client, auth_header, session, end_id, request)

    assert saved.status_code == HTTPStatus.OK, saved.json
    added = WorkPhase.query.filter(WorkPhase.work_id == work_id, WorkPhase.sort_order > sort_order).all()
    assert len(added) == 3
    assert {(phase.legislated, phase.shares_previous_time_limit) for phase in added} == {(False, False)}


@pytest.mark.usefixtures("v2")
def test_after_an_incomplete_application_the_decision_pairs_with_the_second_review(client, auth_header, session):
    """The review the outcome ends keeps its own limit; the Decision shares the review the outcome adds."""
    work_type = WorkType.query.filter_by(name="Minister's Designation").one()
    work = create_work(client, auth_header, session, work_type.id, "Incomplete application")
    intake, review = phases(work)[:2]
    for milestone in (boundary(intake, EventPositionEnum.START), boundary(intake, EventPositionEnum.END),
                      boundary(review, EventPositionEnum.START)):
        milestone.actual_date = milestone.anticipated_date
    intake.is_completed, work.current_work_phase_id = True, review.id
    session.commit()
    screening = next(e for e in events(review) if e.name == "Screening Decision for Minister's Designation Application")
    day = boundary(review, EventPositionEnum.START).actual_date + timedelta(days=1)
    work_id, review_id = work.id, review.id
    screening_id, request = _with_outcome(session, screening.id, {
        "name": screening.name, "event_configuration_id": screening.event_configuration_id,
        "anticipated_date": screening.anticipated_date.isoformat(), "actual_date": day.isoformat()},
        "Draft Minister's Designation Application is \"incomplete\"")

    saved = save(client, auth_header, session, screening_id, request)

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    work_phases = [phase for phase in phases(session.get(Work, work_id)) if phase.is_active]
    first, second, decision = [phase for phase in work_phases if phase.legislated]
    assert first.id == review_id and second.id != review_id
    assert [[phase.id for phase in sharing_phases(phase, work_phases)] for phase in (first, second, decision)] == [
        [first.id], [second.id, decision.id], [second.id, decision.id]]
    assert phase_status(client, auth_header, session, second.id)["shares_time_limit_with"] == [decision.name]


@pytest.mark.usefixtures("v2")
def test_correcting_the_first_phase_rechecks_the_pair(client, auth_header, session):
    """An earlier review START puts the completed pair over its limit, so the correction needs an extension."""
    review_id, decision_id, _ = _decision_under_way(client, auth_header, session, REVIEW_LIMIT)
    end_id, request = _record_decision(session, decision_id, 3)
    assert save(client, auth_header, session, end_id, request).status_code == HTTPStatus.OK
    start = boundary(session.get(WorkPhase, review_id), EventPositionEnum.START)
    corrected = {"name": start.name, "event_configuration_id": start.event_configuration_id,
                 "anticipated_date": start.anticipated_date.isoformat(), "number_of_days": 0,
                 "actual_date": (start.actual_date - timedelta(days=DAYS_LATE)).isoformat()}

    refused = save(client, auth_header, session, start.id, corrected)

    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert f"at least {DAYS_LATE} days" in refused.get_data(as_text=True)


def test_version_one_pairs_the_split_phases(session):
    """Minister's Designation and Project Notification each split one legislated time limit over two phases."""
    paired = {phase.name for phase in TemplatePhase.query.filter_by(shares_previous_time_limit=True)}
    reviews = TemplatePhase.query.filter_by(name="Notification Review").all()

    assert paired == {"Minister's Designation Decision", "Notification Decision"}
    assert reviews and {review.number_of_days for review in reviews} == {REVIEW_LIMIT}


def _notification(client, auth_header, session, title):
    work_type = WorkType.query.filter_by(name="Project Notification").one()
    return create_work(client, auth_header, session, work_type.id, title)


def test_new_works_pair_the_split_phases(client, auth_header, session, phase_engine):
    """A new work's phases carry the pairing and the 56-day review, planned to end on its day 56."""
    work = _notification(client, auth_header, session, "Paired phases")
    _, review, decision = phases(work)

    settings = [(phase.shares_previous_time_limit, phase.number_of_days) for phase in (review, decision)]
    review_start, review_end = (boundary(review, position).anticipated_date
                                for position in (EventPositionEnum.START, EventPositionEnum.END))

    assert settings == [(False, REVIEW_LIMIT), (True, 4)]
    assert review_end - review_start == timedelta(days=REVIEW_LIMIT)
    assert boundary(decision, EventPositionEnum.START).anticipated_date == review_end + timedelta(days=1)


def test_the_migration_pairs_existing_works_and_gives_their_reviews_56_days(client, auth_header, session):
    """A review on 60 days gets 56, completed or not, so with its Decision it has 60; another limit stays."""
    works = [_notification(client, auth_header, session, title) for title in ("Running", "Completed", "Own limit")]
    rows = [phases(work) for work in works]
    for (_, review, decision), days in zip(rows, (60, 60, 55)):
        review.number_of_days, decision.shares_previous_time_limit = days, False
    rows[1][1].is_completed = True
    session.commit()

    load_migration(MIGRATION).share_time_limits(session.connection())
    session.expire_all()

    assert [(review.number_of_days, decision.shares_previous_time_limit) for _, review, decision in rows] == [
        (REVIEW_LIMIT, True), (REVIEW_LIMIT, True), (55, True)]


def test_the_phase_screens_read_the_work_s_responsibilities_once(client, auth_header, session):
    """Each phase of the pair lists the pair's responsibility, read once for the work."""
    review_id, decision_id, _ = _decision_under_way(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE)
    responsibility_id = record_responsibility(client, auth_header, session, review_id)

    with patch.object(PhaseOverageResponsibilityService, "find_by_work_phase_id",
                      wraps=PhaseOverageResponsibilityService.find_by_work_phase_id) as per_phase:
        statuses = [phase_status(client, auth_header, session, i) for i in (review_id, decision_id)]

    per_phase.assert_not_called()
    assert [[r["id"] for r in status["overage_responsibility"]] for status in statuses] == [[responsibility_id]] * 2
    assert statuses[1]["overage_responsibility_needed"] is False


def test_the_pair_s_closing_check_reads_the_work_s_milestones_once(client, auth_header, session):
    """The pair's closing count reads the work's milestones once."""
    _, decision_id, _ = _decision_under_way(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE)
    decision = session.get(WorkPhase, decision_id)
    end, start = boundary(decision, EventPositionEnum.END), boundary(decision, EventPositionEnum.START)

    with patch.object(EventService, "find_events", wraps=EventService.find_events) as reads:
        needs = EventService._closing_needs(  # pylint: disable=protected-access
            end, {}, start.actual_date + timedelta(days=3), decision)

    assert reads.call_count == 1
    assert needs["extension_days_required"] > 0


@pytest.mark.usefixtures("v2")
def test_v2_plans_the_decision_from_what_the_shared_limit_leaves_it(client, auth_header, session):
    """A review closing late leaves the decision's END where the shared limit ends, as the extension form shows it."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    decision_id = next(p.id for p in phases(review.work) if p.sort_order > review.sort_order)
    planned = boundary(session.get(WorkPhase, decision_id), EventPositionEnum.END).anticipated_date
    end = boundary(review, EventPositionEnum.END)
    end_id, request = end.id, end_request(end, end.anticipated_date + timedelta(days=DAYS_LATE))

    assert save(client, auth_header, session, end_id, request).status_code == HTTPStatus.OK
    decision_end = boundary(session.get(WorkPhase, decision_id), EventPositionEnum.END).anticipated_date
    ends = phase_status(client, auth_header, session, decision_id)["time_limit_ends"]

    assert decision_end == planned
    assert decision_end.date() == date.fromisoformat(ends)


@pytest.mark.usefixtures("v2")
@pytest.mark.parametrize("gap_days", [0, GAP], ids=["next day", "after a gap"])
def test_v2_warns_past_the_same_end_the_extension_form_shows(client, auth_header, session, gap_days):
    """The decision's END on the form's "Time limit ends" day isn't past the deadline, and a day later is."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    decision_id = close_first_of_pair(session, review_id, EARLY, gap_days=gap_days)
    ends = date.fromisoformat(phase_status(client, auth_header, session, decision_id)["time_limit_ends"])
    decision = session.get(WorkPhase, decision_id)
    end, start = boundary(decision, EventPositionEnum.END), boundary(decision, EventPositionEnum.START).actual_date
    end_id, name, configuration_id = end.id, end.name, end.event_configuration_id
    requests = [{"name": name, "event_configuration_id": configuration_id, "anticipated_date": (
        start + timedelta(days=(ends - start.date()).days + late)).isoformat()} for late in (0, 1)]

    warnings = [check(client, auth_header, session, request, end_id).get("phase_end_push_required")
                for request in requests]

    assert warnings == [False, True]


def test_the_plan_keeps_a_skipped_phase_s_days_in_the_limit_it_shared(client, auth_header, session):
    """A skipped phase isn't in the plan, so the phase left with the shared limit carries its days."""
    work = _notification(client, auth_header, session, "Skipped phases")
    _, review, decision = phases(work)
    ids = (review.id, decision.id)

    def settings():
        plan = WorkPlanRepository.load(work.id)
        return {p.id: (p.shares_previous_time_limit, p.skipped_time_limit) for p in plan.phases if p.id in ids}

    shared = settings()
    decision.is_active = False
    session.commit()
    review_alone = settings()
    decision.is_active, review.is_active = True, False
    session.commit()
    decision_alone = settings()

    assert shared == {review.id: (False, 0), decision.id: (True, 0)}
    assert review_alone == {review.id: (False, SHARED_LIMIT - REVIEW_LIMIT)}
    assert decision_alone == {decision.id: (False, REVIEW_LIMIT)}
