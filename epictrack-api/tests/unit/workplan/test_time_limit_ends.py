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
"""When a phase's time limit ends, as the extension form shows it: the last day its END closes without an extension."""
from datetime import date, timedelta
from http import HTTPStatus

from api.models import WorkPhase
from api.models.event_template import EventPositionEnum
from tests.unit.workplan.work_plan_api import (
    add, boundary, check, close_first_of_pair, end_request, first_of_a_pair, milestone_request, phase_status, phases,
    record_responsibility, under_way)

DATED, AWAITING, GAP = 12, 7, 6


def _ends(status):
    return date.fromisoformat(status["time_limit_ends"])


def _extension_needed(client, auth_header, session, phase_id, closing):
    """The dry run's extension days for recording the END on the `closing` day."""
    phase = session.get(WorkPhase, phase_id)
    start, end = boundary(phase, EventPositionEnum.START).actual_date, boundary(phase, EventPositionEnum.END)
    request = end_request(end, start + timedelta(days=(closing - start.date()).days))
    return check(client, auth_header, session, request, end.id)["extension_days_required"]


def test_a_phase_closing_on_its_time_limit_s_end_needs_no_extension(client, auth_header, session, phase_engine):
    """A day later it needs one; a dated extension moves the end and one awaiting approval doesn't."""
    phase_id, extension = under_way(client, auth_header, session)
    start = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.START).actual_date
    before = phase_status(client, auth_header, session, phase_id)
    record_responsibility(client, auth_header, session, phase_id)
    for days, actual in ((DATED, start), (AWAITING, None)):
        added = add(client, auth_header, session, phase_id, milestone_request(extension, start, actual, days=days))
        assert added.status_code == HTTPStatus.CREATED, added.json

    after = phase_status(client, auth_header, session, phase_id)
    needed = [_extension_needed(client, auth_header, session, phase_id, _ends(after) + timedelta(days=late))
              for late in (0, 1)]

    assert (before["extension_days"], before["awaiting_extension_days"]) == (0, 0)
    assert (after["extension_days"], after["awaiting_extension_days"]) == (DATED, AWAITING)
    assert _ends(after) == _ends(before) + timedelta(days=DATED)
    # The extension awaiting approval counts toward closing, so the first day over needs none.
    assert needed == [0, 0]
    assert _extension_needed(client, auth_header, session, phase_id,
                             _ends(after) + timedelta(days=AWAITING + 1)) == 1


def test_a_phase_with_no_extension_needs_one_the_day_after_its_time_limit_ends(
        client, auth_header, session, phase_engine):
    """Counted from the START's actual date, not its planned one, by the phase's own day basis."""
    phase_id, _ = under_way(client, auth_header, session)
    start = boundary(session.get(WorkPhase, phase_id), EventPositionEnum.START)
    start.anticipated_date = start.actual_date - timedelta(days=5)
    session.commit()

    ends = _ends(phase_status(client, auth_header, session, phase_id))

    assert [_extension_needed(client, auth_header, session, phase_id, ends + timedelta(days=late))
            for late in (0, 1)] == [0, 1]


def test_both_phases_of_a_pair_show_the_end_its_second_can_close_on(client, auth_header, session, phase_engine):
    """While the first is under way the end is counted from it; once it closes early, the end stays."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    decision_id = next(p.id for p in phases(review.work) if p.sort_order > review.sort_order)
    during = [_ends(phase_status(client, auth_header, session, i)) for i in (review_id, decision_id)]

    close_first_of_pair(session, review_id, 20)
    after = [_ends(phase_status(client, auth_header, session, i)) for i in (review_id, decision_id)]
    needed = [_extension_needed(client, auth_header, session, decision_id, after[1] + timedelta(days=late))
              for late in (0, 1)]

    assert during[0] == during[1] == after[0] == after[1]
    assert needed == [0, 1]


def test_a_pair_s_end_is_counted_from_its_phase_still_open(client, auth_header, session, phase_engine):
    """Days between the two phases aren't taken, so a second phase starting late ends that much later."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair)
    before = _ends(phase_status(client, auth_header, session, review_id))

    decision_id = close_first_of_pair(session, review_id, 20, gap_days=GAP)
    ends = _ends(phase_status(client, auth_header, session, decision_id))
    needed = [_extension_needed(client, auth_header, session, decision_id, ends + timedelta(days=late))
              for late in (0, 1)]

    assert ends == before + timedelta(days=GAP)
    assert needed == [0, 1]


def test_a_pair_s_extensions_count_for_both_its_phases(client, auth_header, session, phase_engine):
    """One dated in the first phase moves the pair's end; one awaiting approval shows on both phases."""
    review_id, extension = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    decision_id = next(p.id for p in phases(review.work) if p.sort_order > review.sort_order)
    start = boundary(review, EventPositionEnum.START).actual_date
    before = _ends(phase_status(client, auth_header, session, decision_id))
    record_responsibility(client, auth_header, session, review_id)
    for days, actual in ((DATED, start), (AWAITING, None)):
        added = add(client, auth_header, session, review_id, milestone_request(extension, start, actual, days=days))
        assert added.status_code == HTTPStatus.CREATED, added.json

    statuses = [phase_status(client, auth_header, session, i) for i in (review_id, decision_id)]

    assert [(s["extension_days"], s["awaiting_extension_days"]) for s in statuses] == [(DATED, AWAITING)] * 2
    assert [_ends(s) for s in statuses] == [before + timedelta(days=DATED)] * 2


def test_the_days_a_planned_end_needs_are_net_of_those_awaiting_approval(client, auth_header, session, phase_engine):
    """Counted from the closing phase's planned END, so both phases of a pair show the same days, and none within it."""
    review_id, extension = under_way(client, auth_header, session, first_of_a_pair)
    review = session.get(WorkPhase, review_id)
    decision_id = next(p.id for p in phases(review.work) if p.sort_order > review.sort_order)
    start = boundary(review, EventPositionEnum.START).actual_date
    ends = _ends(phase_status(client, auth_header, session, review_id))

    def planned():
        return [phase_status(client, auth_header, session, i)["planned_extension_days"] for i in (review_id, decision_id)]

    within = planned()
    end = boundary(session.get(WorkPhase, decision_id), EventPositionEnum.END)
    end.anticipated_date += timedelta(days=(ends - end.anticipated_date.date()).days + 9)
    session.commit()
    past = planned()
    record_responsibility(client, auth_header, session, review_id)
    added = add(client, auth_header, session, review_id, milestone_request(extension, start, None, days=AWAITING))
    assert added.status_code == HTTPStatus.CREATED, added.json

    assert within == [0, 0]
    assert past == [9, 9]
    assert planned() == [9 - AWAITING] * 2


def test_a_phase_with_no_legislated_time_limit_has_no_end(client, auth_header, session, phase_engine):
    """The form shows only the days for its extensions."""
    phase_id, _ = under_way(client, auth_header, session)
    intake_id = next(p.id for p in phases(session.get(WorkPhase, phase_id).work) if not p.legislated)

    status = phase_status(client, auth_header, session, intake_id)

    assert (status["time_limit_ends"], status["extension_days"], status["awaiting_extension_days"]) == (None, 0, 0)
