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
"""Tests for a phase's day counts."""
from datetime import date, timedelta

import pytest

from api.workplan.core import template as tpl
from api.workplan.core.days import (
    AWAITING_APPROVAL, EXTENDED, NOT_COVERED, TIME_LIMIT_EXTENSION, TIME_LIMIT_RESUMPTION, TIME_LIMIT_SUSPENSION, WITHIN,
    Milestone, PhaseDays, PhaseFacts, deadline, limit_days, limit_end, phase_days, running_suspension, shared_days,
    shared_limit, shared_limit_groups)

START = date(2026, 1, 1)
TODAY = date(2026, 1, 31)


def _day(number):
    return START + timedelta(days=number)


def _extension(days, actual_date=_day(2)):
    return Milestone(TIME_LIMIT_EXTENSION, actual_date, days)


def _resumption(days, actual_date=_day(20)):
    return Milestone(TIME_LIMIT_RESUMPTION, actual_date, days)


@pytest.mark.parametrize("day_basis, expected_taken", [(tpl.DAY_ZERO, 10), (tpl.DAY_ONE, 11)])
def test_day_one_counts_the_start_day(day_basis, expected_taken):
    """A phase from day 0 to day 10 has taken 10 days counted from Day Zero, and 11 from Day One."""
    days = phase_days(PhaseFacts(start=START, end=_day(10), time_limit=10, day_basis=day_basis), TODAY)

    assert (days.days_taken, days.days_over) == (expected_taken, expected_taken - 10)


def test_an_extension_counts_once_it_has_an_actual_date():
    """A planned extension doesn't add to the time allowed until it's granted."""
    facts = PhaseFacts(start=START, end=_day(25), time_limit=10, milestones=[
        _extension(10), _extension(30, actual_date=None), Milestone(None, _day(3), 99)])

    assert phase_days(facts, TODAY) == PhaseDays(
        time_allowed=20, extension_days=10, suspended_days=0, days_taken=25, days_left=20, pending_extension_days=30,
        time_limit=10)


@pytest.mark.parametrize("pending, needed", [(0, 5), (3, 2), (5, 0), (9, 0)])
def test_an_extension_awaiting_approval_counts_toward_closing_but_not_the_time_allowed(pending, needed):
    """A phase 5 days over needs that many days of extension, dated or still awaiting approval."""
    facts = PhaseFacts(start=START, end=_day(25), time_limit=10, milestones=[
        _extension(10), _extension(pending, actual_date=None)])

    days = phase_days(facts, TODAY)

    assert (days.time_allowed, days.days_over, days.extension_days_needed) == (20, 5, needed)


def test_a_phase_within_its_time_needs_no_extension():
    """Time left over is never a negative need."""
    days = phase_days(PhaseFacts(start=START, end=_day(5), time_limit=10), TODAY)

    assert (days.days_over, days.extension_days_needed) == (-5, 0)


@pytest.mark.parametrize("facts, over", [
    (PhaseFacts(start=START, end=_day(25), time_limit=10, milestones=[_extension(10), _extension(5, actual_date=None)]),
     15),
    (PhaseFacts(start=START, end=_day(30), time_limit=0, planned_days=25, milestones=[_extension(10)]), 5),
    (PhaseFacts(start=START, end=_day(8), time_limit=10), -2),
], ids=["time limit", "planned length", "within"])
def test_days_over_the_original_limit_leave_extensions_out(facts, over):
    """Over its time limit, or its planned length without one, whatever its extensions allow."""
    assert phase_days(facts, TODAY).days_over_limit == over


def test_a_completed_suspension_pauses_the_clock():
    """A resumed suspension's days leave the days taken, and the time allowed stays."""
    facts = PhaseFacts(start=START, end=_day(25), time_limit=10, milestones=[_resumption(15)])

    assert phase_days(facts, TODAY)[1:4] == (0, 15, 10)


def test_a_running_suspension_pauses_the_current_phase_s_clock():
    """The current phase suspended on day 5 has taken 5 days, however long the suspension runs."""
    facts = PhaseFacts(start=START, time_limit=10, is_current=True, suspended_since=_day(5))

    days = phase_days(facts, TODAY)

    assert (days.suspended_days, days.days_taken, days.days_left) == (25, 5, 5)


def test_a_running_suspension_doesn_t_count_toward_an_end_being_entered():
    """Only resumed suspensions leave the days taken when the phase is ended."""
    facts = PhaseFacts(start=START, end=_day(25), time_limit=10, is_current=True, suspended_since=_day(10),
                       milestones=[_resumption(5, actual_date=None)])

    assert phase_days(facts, TODAY).days_over == 15


def test_the_current_phase_counts_to_today():
    """The current phase has taken the days since it started, and has the rest left."""
    days = phase_days(PhaseFacts(start=START, time_limit=100, is_current=True), TODAY)

    assert (days.days_taken, days.days_left) == (30, 70)


@pytest.mark.parametrize("facts", [
    # Not started yet.
    PhaseFacts(start=_day(40), time_limit=100),
    # Completed without both dates.
    PhaseFacts(start=None, end=None, time_limit=100),
])
def test_a_phase_with_nothing_to_count_has_taken_no_days(facts):
    """A phase that hasn't started, or ended without dates, has all its time left."""
    assert phase_days(facts, TODAY)[3:5] == (0, 100)


def test_a_completed_phase_keeps_its_time_left():
    """A phase that isn't current reports its time allowed as its time left."""
    days = phase_days(PhaseFacts(start=START, end=_day(60), time_limit=100), TODAY)

    assert (days.days_taken, days.days_left) == (60, 100)


def test_a_phase_without_a_time_limit_is_allowed_its_planned_length():
    """With no time limit, the planned length is the time allowed, and extensions don't add to it."""
    facts = PhaseFacts(start=START, end=_day(30), time_limit=0, planned_days=45, milestones=[_extension(10)])

    days = phase_days(facts, TODAY)

    assert (days.time_allowed, days.time_limit, days.extension_days, days.days_over_limit) == (45, 45, 10, -15)


@pytest.mark.parametrize("taken, milestones, status", [
    (10, [], WITHIN),
    (15, [_extension(5)], EXTENDED),
    (15, [_extension(5, actual_date=None)], AWAITING_APPROVAL),
    (15, [_extension(3), _extension(2, actual_date=None)], AWAITING_APPROVAL),
    (15, [_extension(4)], NOT_COVERED),
    (15, [_extension(2), _extension(2, actual_date=None)], NOT_COVERED),
])
def test_a_time_limit_s_status_says_whether_extensions_cover_the_days_over(taken, milestones, status):
    """Within its 10 days, or over them and covered by dated extensions, by ones awaiting approval, or not."""
    days = phase_days(PhaseFacts(start=START, end=_day(taken), time_limit=10, milestones=milestones), TODAY)

    assert days.limit_status == status


def test_days_taken_is_never_below_zero():
    """An end before the start, or more suspended days than days, counts as none taken."""
    before = phase_days(PhaseFacts(start=START, end=_day(-17), time_limit=60), TODAY)
    suspended = phase_days(PhaseFacts(start=START, end=_day(5), time_limit=60, milestones=[_resumption(9)]), TODAY)

    assert (before.days_taken, before.days_over, suspended.days_taken) == (0, -60, 0)


def _suspension(days, actual_date):
    return Milestone(TIME_LIMIT_SUSPENSION, actual_date, days)


def test_a_deadline_counts_suspended_days_and_a_running_suspension_s_estimate():
    """A resumed suspension adds the days on its resumption; a running one adds its estimate; a planned one nothing."""
    resumed = [_suspension(5, _day(3)), _resumption(8, _day(11))]

    assert deadline(START, 30, tpl.DAY_ZERO, resumed) == _day(38)
    assert deadline(START, 30, tpl.DAY_ZERO, [*resumed, _suspension(6, _day(15))]) == _day(44)
    assert deadline(START, 30, tpl.DAY_ZERO, [_suspension(6, None)]) == _day(30)


@pytest.mark.parametrize("day_basis, last_day", [(tpl.DAY_ZERO, 30), (tpl.DAY_ONE, 29)])
def test_closing_on_the_time_limit_s_end_is_on_time_and_the_next_day_is_over(day_basis, last_day):
    """The end counts as the closing check does: by the phase's day basis, with the days suspended added."""
    milestones = [_extension(5), _suspension(3, _day(4)), _resumption(3, _day(7))]

    end = limit_end(START, 35, day_basis, milestones)

    def over(closing):
        facts = PhaseFacts(start=START, end=closing, time_limit=30, day_basis=day_basis, milestones=milestones)
        return phase_days(facts, TODAY).days_over

    assert end == _day(last_day + 5 + 3)
    assert (over(end), over(end + timedelta(days=1))) == (0, 1)


def test_the_time_limit_s_end_counts_a_running_suspension_s_estimate():
    """It's expected to last that long; an undated extension, awaiting approval, adds nothing."""
    assert limit_end(START, 30, tpl.DAY_ZERO, [_suspension(6, _day(15)), _extension(9, None)]) == _day(36)


@pytest.mark.parametrize("later, last_day", [([tpl.DAY_ONE], 60), ([tpl.DAY_ZERO], 61), ([], 60)])
def test_a_shared_limit_ends_where_its_last_phase_can_close(later, last_day):
    """Counted from the first phase, each later one starting the next day; a Day Zero phase doesn't count that day."""
    assert limit_end(START, 60, tpl.DAY_ZERO, [], later) == _day(last_day)


def test_a_resumption_ends_the_suspension_before_it():
    """Each suspension pairs with the next resumption by date, even one on the same day."""
    same_day = [_resumption(0, _day(5)), _suspension(4, _day(5))]
    later = _suspension(2, _day(9))

    assert running_suspension(same_day) is None
    assert running_suspension([*same_day, later]) is later


def test_a_phase_can_be_suspended_again_the_day_it_resumes():
    """The resumption ends the suspension already running, and the new one starts."""
    again = _suspension(4, _day(5))

    assert running_suspension([_suspension(2, _day(1)), _resumption(4, _day(5)), again]) is again


FREE, LEGISLATED, SHARES = (False, False), (True, False), (True, True)


@pytest.mark.parametrize("phases, index, expected", [
    ([FREE, LEGISLATED, SHARES], 1, [1, 2]),
    ([FREE, LEGISLATED, SHARES], 2, [1, 2]),
    ([FREE, LEGISLATED, SHARES], 0, [0]),
    ([FREE, LEGISLATED, LEGISLATED], 2, [2]),
    # An incomplete application adds a development phase and a second review before the decision.
    ([FREE, LEGISLATED, FREE, LEGISLATED, SHARES], 1, [1]),
    ([FREE, LEGISLATED, FREE, LEGISLATED, SHARES], 4, [3, 4]),
    ([FREE, SHARES, LEGISLATED], 1, [1]),
    ([LEGISLATED, (False, True)], 1, [1]),
])
def test_a_phase_shares_the_time_limit_of_the_nearest_earlier_legislated_phase(phases, index, expected):
    """Only a legislated phase shares, and only with a legislated phase before it."""
    assert shared_limit(phases, index) == expected


def test_each_time_limit_is_grouped_once():
    """An incomplete application's phases: each free phase alone, and the second review with the decision."""
    assert shared_limit_groups([FREE, LEGISLATED, FREE, LEGISLATED, SHARES]) == [[0], [1], [2], [3, 4]]


REVIEW_LIMIT, DECISION_LIMIT = 56, 4


def _pair(review_taken, decision_taken, review_milestones=(), decision_milestones=(), decision_current=False):
    """A Day Zero review and the Day One decision after it, each with the days it took."""
    review = phase_days(PhaseFacts(start=START, end=_day(review_taken), time_limit=REVIEW_LIMIT,
                                   milestones=list(review_milestones)), TODAY)
    decision_start = _day(review_taken + 1)
    decision_end = decision_start + timedelta(days=decision_taken - 1)
    decision = phase_days(PhaseFacts(
        start=decision_start, end=None if decision_current else decision_end, time_limit=DECISION_LIMIT,
        day_basis=tpl.DAY_ONE, is_current=decision_current, milestones=list(decision_milestones)), decision_end)
    return [(review, REVIEW_LIMIT), (decision, DECISION_LIMIT)]


def test_each_phase_of_a_pair_has_what_the_shared_limit_left_it():
    """The review may use the whole 60 days; the decision has what the review left, so only the pair can be over."""
    pair = _pair(59, 4)

    review, decision = shared_days(pair, 0), shared_days(pair, 1)

    assert (review.time_allowed, review.days_taken, review.days_over_limit, review.extension_days_needed) == (
        60, 59, -1, 0)
    assert (decision.time_allowed, decision.days_taken, decision.days_over, decision.days_over_limit) == (1, 4, 3, 3)
    assert decision.extension_days_needed == 3


def test_the_split_between_the_two_phases_doesn_t_matter():
    """A short review leaves the decision more than its own limit."""
    pair = _pair(50, 10)

    decision = shared_days(pair, 1)

    assert (decision.time_allowed, decision.days_over, decision.days_over_limit) == (10, 0, 0)
    assert decision.extension_days_needed == 0


@pytest.mark.parametrize("review_taken", [20, 50, 59])
def test_the_pair_s_decision_can_close_on_the_end_counted_from_the_review(review_taken):
    """Wherever the review ends, a decision closing on the pair's end is on time, and a day later is over."""
    end = limit_end(START, REVIEW_LIMIT + DECISION_LIMIT, tpl.DAY_ZERO, [], [tpl.DAY_ONE])
    on_time = (end - _day(review_taken + 1)).days + 1

    assert (shared_days(_pair(review_taken, on_time), 1).days_over,
            shared_days(_pair(review_taken, on_time + 1), 1).days_over) == (0, 1)


def test_the_first_phase_never_needs_an_extension_even_past_the_whole_limit():
    """Its days over are known only once the pair's last phase closes."""
    pair = _pair(70, 4)

    review = shared_days(pair, 0)

    assert (review.days_over, review.days_over_limit, review.extension_days_needed) == (10, 10, 0)


def test_an_extension_in_either_phase_covers_the_pair():
    """Dated ones add to the time allowed and awaiting ones count toward closing, wherever they are."""
    pair = _pair(59, 4, review_milestones=[_extension(2)], decision_milestones=[_extension(1, actual_date=None)])

    decision = shared_days(pair, 1)

    assert (decision.time_allowed, decision.extension_days, decision.pending_extension_days) == (3, 2, 1)
    assert (decision.days_over, decision.extension_days_needed, decision.days_over_limit) == (1, 0, 3)


def test_the_current_phase_s_days_left_are_the_shared_limit_s():
    """Four days into the decision after a 58-day review, the pair is two days past its shared 60."""
    pair = _pair(58, 4, decision_current=True)

    decision = shared_days(pair, 1)

    assert (decision.time_allowed, decision.days_taken, decision.days_left) == (2, 4, -2)


def test_a_skipped_second_phase_leaves_the_first_the_whole_limit():
    """When the CEAO decides, the Decision phase is skipped, so the review has the pair's 60 days and closes them."""
    review, _ = _pair(63, 4)[0]

    days = shared_days([(review, REVIEW_LIMIT), (None, DECISION_LIMIT)], 0)

    assert (days.time_allowed, days.days_over_limit, days.closes_limit) == (60, 3, True)
    assert days.extension_days_needed == 3


def test_a_whole_shared_limit_adds_up_both_phases():
    """The pair's 63 + 4 days against its 60, with a dated extension in one phase and one awaiting approval in the other."""
    pair = _pair(63, 4, review_milestones=[_extension(5), _resumption(2)],
                 decision_milestones=[_extension(1, actual_date=None)])

    days = limit_days(pair)

    assert (days.time_allowed, days.extension_days, days.pending_extension_days, days.suspended_days) == (65, 5, 1, 2)
    assert (days.days_taken, days.days_over_limit, days.days_over) == (65, 5, 0)


def test_a_skipped_phase_keeps_its_limit_in_the_whole():
    """When the CEAO decides, the review alone counts against the pair's 60 days."""
    review, _ = _pair(58, 4)[0]

    days = limit_days([(review, REVIEW_LIMIT), (None, DECISION_LIMIT)])

    assert (days.time_allowed, days.days_taken, days.days_over_limit) == (60, 58, -2)


def test_a_phase_alone_keeps_its_own_days():
    """Without a shared limit, it's the phase's own count, planned length and all."""
    alone = phase_days(PhaseFacts(start=START, end=_day(40), time_limit=None, planned_days=30), TODAY)

    assert limit_days([(alone, 0)]) == alone
