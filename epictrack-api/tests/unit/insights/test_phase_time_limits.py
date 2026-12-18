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
"""Phase insights: every completed time limit, whether it went over, and whether an extension covered it."""
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4
from http import HTTPStatus

from sqlalchemy import event as sa_event
from sqlalchemy.engine import Engine

from api.models import Event, EventConfiguration, WorkPhase
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.work import WorkStateEnum
from api.models.work_type import WorkTypeEnum
from api.workplan.core.days import TIME_LIMIT_RESUMPTION
from api.workplan.shared_limits import sharing_phases
from tests.unit.workplan.work_plan_api import (
    DAYS_LATE, add, boundary, close_first_of_pair, close_late, create_work, extension_configuration,
    first_of_a_pair, first_work_with, milestone_request, phase_status, phases, record_responsibility, save, under_way)
from tests.utilities.factory_utils import factory_staff_model, factory_staff_work_role_model

URL = "/api/v1/insights/phase-time-limits"
# Project Notification's Review and Decision share 60 days.
REVIEW_LIMIT, SHARED_LIMIT = 56, 60


def _rows(client, auth_header, session, **query):
    session.expunge_all()
    response = client.get(URL, query_string=query, headers=auth_header)
    assert response.status_code == HTTPStatus.OK, response.json
    return response.json


def _row(client, auth_header, session, phase_id):
    rows = [row for row in _rows(client, auth_header, session) if phase_id in row["work_phase_ids"]]
    assert len(rows) == 1, rows
    return rows[0]


def _close(session, phase_id, days_taken):
    """Close the phase `days_taken` days after its recorded START, straight in the data, as older works were."""
    phase = session.get(WorkPhase, phase_id)
    start, end = boundary(phase, EventPositionEnum.START), boundary(phase, EventPositionEnum.END)
    start.actual_date = start.actual_date or start.anticipated_date
    end.actual_date = end.anticipated_date = start.actual_date + timedelta(days=days_taken)
    phase.is_completed = True
    session.commit()
    return end.actual_date


def _legislated(client, auth_header, session):
    """A legislated phase with a time limit of its own, under way, and its extension configuration."""
    phase_id, extension = under_way(client, auth_header, session, title=f"Work {uuid4().hex[:8]}")
    return phase_id, session.get(EventConfiguration, extension.id), session.get(WorkPhase, phase_id).number_of_days


def test_a_phase_closed_within_its_time_limit_is_within(client, auth_header, session):
    """Five days early, it's five days under its limit, with no extension."""
    phase_id, _, limit = _legislated(client, auth_header, session)
    _close(session, phase_id, limit - 5)

    row = _row(client, auth_header, session, phase_id)

    assert row["status"] == "WITHIN"
    assert (row["time_limit"], row["time_allowed"], row["days_taken"]) == (limit, limit, limit - 5)
    assert (row["days_over_limit"], row["days_over_allowed"], row["extension_days"]) == (-5, -5, 0)
    assert (row["legislated"], row["phase_name"]) == (True, session.get(WorkPhase, phase_id).name)


def test_a_phase_over_its_limit_with_no_extension_is_not_covered(client, auth_header, session):
    """Closed seven days over in older data, with only a note on why."""
    phase_id, _, limit = _legislated(client, auth_header, session)
    session.get(WorkPhase, phase_id).responsibility_notes = "Waiting on the proponent's survey."
    end = _close(session, phase_id, limit + 7)

    row = _row(client, auth_header, session, phase_id)

    assert row["status"] == "NOT_COVERED"
    assert (row["days_over_limit"], row["days_over_allowed"]) == (7, 7)
    assert (row["responsibilities"], row["responsibility_notes"]) == ([], ["Waiting on the proponent's survey."])
    assert (row["end_date"], row["year_closed"]) == (end.date().isoformat(), end.year)


def test_a_phase_over_its_limit_with_an_extension_awaiting_approval(client, auth_header, session):
    """Closed late with an undated extension of the days needed, and its responsibility."""
    phase_id, extension, _ = _legislated(client, auth_header, session)
    *_, recorded = close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json

    row = _row(client, auth_header, session, phase_id)

    assert row["status"] == "AWAITING_APPROVAL"
    assert row["days_over_limit"] > 0
    assert (row["extension_days"], row["awaiting_extension_days"]) == (0, row["days_over_allowed"])
    assert row["responsibilities"] == ["Proponent"]


def test_a_phase_over_its_limit_stays_listed_as_over_once_an_extension_covers_it(client, auth_header, session):
    """Dating the extension covers the days over, but the phase still went over its original limit."""
    phase_id, extension, limit = _legislated(client, auth_header, session)
    _, late, extension_id, _, recorded = close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json
    days = session.get(Event, extension_id).number_of_days
    dated = save(client, auth_header, session, extension_id, milestone_request(extension, late, late, days=days))
    assert dated.status_code == HTTPStatus.OK, dated.json

    row = _row(client, auth_header, session, phase_id)

    assert row["status"] == "EXTENDED"
    assert (row["time_limit"], row["time_allowed"]) == (limit, limit + days)
    assert (row["extension_days"], row["awaiting_extension_days"]) == (days, 0)
    assert row["days_over_limit"] == days
    assert row["days_over_allowed"] == 0
    assert row["extensions"] == [{"days": days, "actual_date": late.date().isoformat(), "act_section": None,
                                  "reason": None}]


def _with_resumption(work_phases):
    """A legislated phase with a time limit of its own and a Time Limit Resumption milestone."""
    for phase in work_phases:
        resumption = EventConfiguration.query.filter_by(
            work_phase_id=phase.id, is_active=True, visibility=EventTemplateVisibilityEnum.OPTIONAL,
            role=TIME_LIMIT_RESUMPTION).first()
        if phase.legislated and len(sharing_phases(phase, work_phases)) == 1 and resumption and \
                extension_configuration(phase):
            return phase, resumption
    return None


def test_suspended_days_leave_the_days_taken(client, auth_header, session):
    """Ten days suspended in a phase that ran its limit plus ten is within it."""
    phase_id, extension = under_way(client, auth_header, session, _with_resumption)
    phase = session.get(WorkPhase, phase_id)
    resumption = _with_resumption(phases(phase.work))[1]
    limit = phase.number_of_days
    end = _close(session, phase_id, limit + 10)
    session.add(Event(name=resumption.name, event_configuration_id=resumption.id, work_id=phase.work_id,
                      anticipated_date=end, actual_date=end, number_of_days=10))
    session.commit()
    assert extension

    row = _row(client, auth_header, session, phase_id)

    assert (row["suspended_days"], row["days_taken"], row["status"]) == (10, limit, "WITHIN")


def _pair_closed(client, auth_header, session, review_days, decision_days):
    """A Notification Review and Decision, both closed; returns their ids and the review's extension configuration."""
    review_id, review_extension = under_way(client, auth_header, session, first_of_a_pair)
    decision_id = close_first_of_pair(session, review_id, review_days)
    _close(session, decision_id, decision_days)
    return review_id, decision_id, session.get(EventConfiguration, review_extension.id)


def test_a_shared_time_limit_is_one_row(client, auth_header, session):
    """The review's three days over and the decision's four are one 60-day limit, seven days over."""
    review_id, decision_id, _ = _pair_closed(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE, 4)
    review, decision = (session.get(WorkPhase, i) for i in (review_id, decision_id))
    names = f"{review.name} + {decision.name}"

    work_rows = [row for row in _rows(client, auth_header, session) if row["work_id"] == review.work_id]

    assert [(row["work_phase_ids"], row["phase_name"]) for row in work_rows] == [([review_id, decision_id], names)]
    row = work_rows[0]
    assert (row["time_limit"], row["days_taken"]) == (SHARED_LIMIT, REVIEW_LIMIT + DAYS_LATE + 4)
    assert (row["days_over_limit"], row["status"]) == (DAYS_LATE + 4 - (SHARED_LIMIT - REVIEW_LIMIT), "NOT_COVERED")


def test_an_extension_in_either_phase_covers_the_shared_limit(client, auth_header, session):
    """A dated extension in the review covers the days over the pair."""
    review_id, decision_id, review_extension = _pair_closed(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE, 4)
    review_end = boundary(session.get(WorkPhase, review_id), EventPositionEnum.END).actual_date
    over = DAYS_LATE + 4 - (SHARED_LIMIT - REVIEW_LIMIT)
    added = add(client, auth_header, session, review_id,
                milestone_request(review_extension, review_end, review_end, days=over))
    assert added.status_code == HTTPStatus.CREATED, added.json

    row = _row(client, auth_header, session, decision_id)

    assert (row["status"], row["extension_days"]) == ("EXTENDED", over)
    assert (row["time_limit"], row["time_allowed"]) == (SHARED_LIMIT, SHARED_LIMIT + over)
    assert (row["days_over_limit"], row["days_over_allowed"]) == (over, 0)


def test_a_shared_limit_s_responsibilities_and_notes_come_from_both_phases(client, auth_header, session):
    """Recorded on the review or on the decision, each counts for the pair."""
    review_id, decision_id, _ = _pair_closed(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE, 4)
    record_responsibility(client, auth_header, session, review_id, "EAO")
    record_responsibility(client, auth_header, session, decision_id, "PROPONENT")
    session.get(WorkPhase, review_id).responsibility_notes = "Waited on the ministry."
    session.get(WorkPhase, decision_id).responsibility_notes = "Waited on the proponent."
    session.commit()

    row = _row(client, auth_header, session, decision_id)

    assert row["responsibilities"] == ["Proponent", "EAO"]
    assert row["responsibility_notes"] == ["Waited on the ministry.", "Waited on the proponent."]


def test_a_shared_time_limit_under_way_isn_t_listed(client, auth_header, session):
    """With only the review closed, the pair hasn't closed its limit yet."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    close_first_of_pair(session, review_id, REVIEW_LIMIT + DAYS_LATE)
    work_id = session.get(WorkPhase, review_id).work_id

    assert [row for row in _rows(client, auth_header, session) if row["work_id"] == work_id] == []


def test_a_skipped_phase_keeps_its_days_in_the_shared_limit(client, auth_header, session):
    """When the CEAO decides, the Decision is skipped, and the review alone has the pair's 60 days."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    next(p for p in phases(review.work) if p.sort_order > review.sort_order).is_active = False
    name = review.name
    _close(session, review_id, SHARED_LIMIT - 2)

    row = _row(client, auth_header, session, review_id)

    assert (row["work_phase_ids"], row["phase_name"]) == ([review_id], name)
    assert (row["time_limit"], row["days_over_limit"], row["status"]) == (SHARED_LIMIT, -2, "WITHIN")


def _first_phase_of(client, auth_header, session, work_type_id, title):
    work = create_work(client, auth_header, session, work_type_id, title)
    return work, phases(work)[0]


def test_only_completed_phases_that_need_an_overage_responsibility_count(client, auth_header, session):
    """Amendment phases count; a non-legislated phase, an open phase and a withdrawn work's phase don't."""
    _, amendment_phase = _first_phase_of(client, auth_header, session, WorkTypeEnum.AMENDMENT.value, "Amendment")
    amendment = (amendment_phase.id, amendment_phase.requires_overage_responsibility, amendment_phase.legislated)
    _close(session, amendment_phase.id, 10)
    work, (legislated, _) = first_work_with(client, auth_header, session, first_of_a_pair)
    intake_id = next(p.id for p in phases(work) if not p.legislated and not p.requires_overage_responsibility)
    review_id = legislated.id
    _close(session, intake_id, 10)
    open_id, _, _ = _legislated(client, auth_header, session)
    withdrawn_id, _, _ = _legislated(client, auth_header, session)
    _close(session, withdrawn_id, 10)
    session.get(WorkPhase, withdrawn_id).work.work_state = WorkStateEnum.WITHDRAWN
    session.commit()

    listed = {i for row in _rows(client, auth_header, session) for i in row["work_phase_ids"]}

    assert amendment[1:] == (True, False)
    assert amendment[0] in listed
    assert not listed & {intake_id, open_id, withdrawn_id, review_id}


def test_my_insights_lists_only_the_staff_member_s_works(client, auth_header, session):
    """With a staff id, only works the staff member is on."""
    mine, _, limit = _legislated(client, auth_header, session)
    theirs, _, _ = _legislated(client, auth_header, session)
    for phase_id in (mine, theirs):
        _close(session, phase_id, limit)
    staff = factory_staff_model()
    factory_staff_work_role_model(work_id=session.get(WorkPhase, mine).work_id, staff_id=staff.id)

    listed = [row["work_phase_ids"] for row in _rows(client, auth_header, session, staff_id=staff.id)]

    assert listed == [[mine]]


def test_the_figures_match_the_phase_screens(client, auth_header, session, phase_engine):
    """A phase closed late counts as its panel does, under either engine."""
    phase_id, extension, _ = _legislated(client, auth_header, session)
    *_, recorded = close_late(client, auth_header, session, phase_id, extension)
    assert recorded.status_code == HTTPStatus.OK, recorded.json

    row = _row(client, auth_header, session, phase_id)
    status = phase_status(client, auth_header, session, phase_id)

    assert (row["time_allowed"], row["days_taken"], row["days_over_limit"], row["awaiting_extension_days"]) == (
        status["total_number_of_days"], status["days_taken"], status["days_over_limit"],
        status["pending_extension_days"])


def test_a_shared_limit_s_days_over_match_its_closing_phase_s(client, auth_header, session, phase_engine):
    """The pair's days over its limit are what the Decision's panel shows."""
    _, decision_id, _ = _pair_closed(client, auth_header, session, REVIEW_LIMIT + DAYS_LATE, 4)

    row = _row(client, auth_header, session, decision_id)

    assert row["days_over_limit"] == phase_status(client, auth_header, session, decision_id)["days_over_limit"]


@contextmanager
def _count_statements():
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):  # pylint: disable=too-many-arguments,unused-argument
        statements.append(statement)

    sa_event.listen(Engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        sa_event.remove(Engine, "before_cursor_execute", record)


def _closed_late(client, auth_header, session):
    phase_id, extension, _ = _legislated(client, auth_header, session)
    close_late(client, auth_header, session, phase_id, extension)


def test_the_count_reads_in_bulk(client, auth_header, session):
    """Three works take no more statements than one."""
    counts = []
    for added in (1, 2):
        for _ in range(added):
            _closed_late(client, auth_header, session)
        with _count_statements() as statements:
            listed = len(_rows(client, auth_header, session))
        counts.append((listed, len(statements)))

    assert [listed for listed, _ in counts] == [1, 3]
    assert counts[0][1] == counts[1][1]


def test_the_endpoint_answers_the_browser_s_preflight(client):
    """The web calls it with a token, so the browser asks first."""
    response = client.options(URL, headers={
        "Origin": "https://track.example", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization"})

    assert response.status_code == HTTPStatus.OK
    assert "GET" in response.headers.get("Access-Control-Allow-Methods", "")
    assert "authorization" in response.headers.get("Access-Control-Allow-Headers", "").lower()
