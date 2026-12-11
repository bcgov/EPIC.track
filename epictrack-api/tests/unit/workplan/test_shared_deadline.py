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
"""The v2 planner's deadline for two phases sharing one legislated time limit."""
from datetime import date, timedelta

from api.workplan.core import template as tpl
from api.workplan.core.change import Addition, ChangeRequest, plan_change
from api.workplan.core.days import TIME_LIMIT_EXTENSION
from api.workplan.core.work_plan import PlanMilestone, PlanPhase, WorkPlan

DAY_0 = date(2026, 1, 1)
LATER = DAY_0 + timedelta(days=365)
SHARED_END = 60


def _day(number):
    return DAY_0 + timedelta(days=number)


def _milestone(milestone_id, phase_id, position, day, **fields):
    return PlanMilestone(
        id=milestone_id, phase_id=phase_id, position=position, anticipated=_day(day), name=f"Milestone {milestone_id}",
        **fields)


def _pair(review_end=56, bullet=59):
    """A 56-day Day Zero review from day 0, then a 4-day Day One decision sharing its limit to day 60, then phase 3.

    The decision starts the day after the review and has a planned milestone on `bullet`; phase 3 is days 61-70.
    """
    decision_start = review_end + 1
    milestones = [
        _milestone(11, 1, tpl.START, 0), _milestone(12, 1, tpl.INTERMEDIATE, 10), _milestone(13, 1, tpl.END, review_end),
        _milestone(21, 2, tpl.START, decision_start), _milestone(22, 2, tpl.INTERMEDIATE, bullet),
        _milestone(23, 2, tpl.END, SHARED_END),
        _milestone(31, 3, tpl.START, SHARED_END + 1), _milestone(33, 3, tpl.END, SHARED_END + 10),
    ]
    phases = [
        PlanPhase(1, 56, tpl.DAY_ZERO, True, False, _day(0), _day(review_end), [11, 12, 13]),
        PlanPhase(2, 4, tpl.DAY_ONE, True, False, _day(decision_start), _day(SHARED_END), [21, 22, 23],
                  shares_previous_time_limit=True),
        PlanPhase(3, 9, tpl.DAY_ZERO, False, False, _day(SHARED_END + 1), _day(SHARED_END + 10), [31, 33]),
    ]
    return WorkPlan(work_id=1, current_phase_id=1, phases=phases, milestones={m.id: m for m in milestones},
                    work_start=_day(0))


def _change(plan, milestone_id, day=None, actual=None):
    milestone = plan.milestones[milestone_id]
    request = ChangeRequest(
        milestone_id=milestone_id, anticipated=_day(day) if day is not None else milestone.anticipated,
        actual=_day(actual) if actual is not None else milestone.actual, number_of_days=milestone.number_of_days,
        push=False)
    return plan_change(plan, request, LATER)


def _planned(changes):
    return {i: (c["anticipated"] - DAY_0).days for i, c in changes.milestones.items() if "anticipated" in c}


def _actual(changes):
    return {i: (c["actual"] - DAY_0).days for i, c in changes.milestones.items() if c.get("actual")}


def test_a_review_closing_late_leaves_the_decision_what_the_limit_leaves_it():
    """The decision starts later but still ends with the shared limit, and a milestone planned past that comes to it."""
    changes = _change(_pair(), 13, actual=58)

    assert (_actual(changes), _planned(changes)) == ({13: 58, 21: 59}, {22: SHARED_END})
    assert changes.past_deadline is False


def test_a_decision_s_end_planned_off_the_shared_deadline_moves_with_its_phase():
    """An END the Lead planned a day early isn't held to the deadline, so the warning shows when it passes it."""
    plan = _pair()
    plan.milestones[23].anticipated = plan.phases[1].end = _day(SHARED_END - 1)

    changes = _change(plan, 13, actual=58)

    assert _planned(changes) == {22: 61, 23: 61, 31: 63, 33: 72}
    assert changes.past_deadline is True


def test_a_day_zero_decision_ends_the_shared_limit_a_day_later():
    """A Day Zero phase counts from the day after it starts, so the pair's deadline is day 61, and the END stays on it."""
    plan = _pair()
    plan.phases[1].day_basis = tpl.DAY_ZERO
    for key in (23, 31, 33):
        plan.milestones[key].anticipated += timedelta(days=1)
    plan.phases[1].end, plan.phases[2].start, plan.phases[2].end = _day(61), _day(62), _day(71)

    changes = _change(plan, 13, actual=58)

    assert (_actual(changes), _planned(changes)) == ({13: 58, 21: 59}, {22: 61})
    assert changes.past_deadline is False


def test_a_review_closing_early_leaves_the_decision_the_days_it_saved():
    """Only the pair's total counts, so the decision keeps the end the shared limit gives it."""
    changes = _change(_pair(), 13, actual=50)

    assert (_actual(changes), _planned(changes)) == ({13: 50, 21: 51}, {22: 53})


def test_a_decision_the_limit_can_t_fit_keeps_its_length_and_is_past_the_deadline():
    """The review used more than the whole limit, so the decision is planned as before and the warning shows."""
    changes = _change(_pair(), 13, actual=62)

    assert (_actual(changes), _planned(changes)) == ({13: 62, 21: 63}, {22: 65, 23: 66, 31: 67, 33: 76})
    assert changes.past_deadline is True


def test_an_extension_in_the_review_moves_the_decision_s_end_on_the_shared_deadline():
    """The review's own END is planned early and stays, but the shared limit ends later, and the decision with it."""
    plan = _pair(review_end=50, bullet=53)
    extension = _milestone("new", 1, tpl.INTERMEDIATE, 5, number_of_days=10, role=TIME_LIMIT_EXTENSION, actual=_day(5))

    changes = plan_change(plan, ChangeRequest("new", _day(5), _day(5), 10, False, adding=Addition(extension)), LATER)

    assert _planned(changes) == {23: SHARED_END + 10, 31: 71, 33: 80}
    assert changes.past_deadline is False


def test_deleting_an_extension_in_the_review_brings_the_decision_s_end_back():
    """The decision's END on the extended shared deadline comes back with it when the extension goes."""
    plan = _pair(review_end=50, bullet=53)
    plan.milestones[14] = _milestone(14, 1, tpl.INTERMEDIATE, 5, number_of_days=10, role=TIME_LIMIT_EXTENSION,
                                     actual=_day(5))
    plan.phases[0].milestone_ids.append(14)
    for key in (23, 31, 33):
        plan.milestones[key].anticipated += timedelta(days=10)
    milestone = plan.milestones[14]

    changes = plan_change(plan, ChangeRequest(14, milestone.anticipated, milestone.actual, 10, False, deleting=True),
                          LATER)

    assert (_planned(changes), changes.deleted) == ({23: SHARED_END, 31: 61, 33: 70}, {14})


def test_the_decision_s_end_follows_the_review_s_start():
    """The shared limit is counted from the review's start, while the review's own END stays off its deadline."""
    changes = _change(_pair(review_end=50, bullet=53), 11, day=2)

    assert _planned(changes) == {11: 2, 23: SHARED_END + 2, 31: 63, 33: 72}


def test_only_the_phase_closing_the_shared_limit_warns():
    """The review's planned END past its own share isn't a warning while the pair ends within the limit."""
    changes = _change(_pair(review_end=58, bullet=SHARED_END), 11, day=1)

    assert _planned(changes) == {11: 1, 23: SHARED_END + 1, 31: 62, 33: 71}
    assert changes.past_deadline is False


def test_moving_the_decision_s_start_leaves_the_shared_deadline():
    """The review ends a day later and the decision gets a day less; the pair's end doesn't move."""
    changes = _change(_pair(), 21, day=58)

    assert _planned(changes) == {21: 58, 13: 57}
    assert changes.past_deadline is False


def test_a_lead_s_own_end_for_the_decision_stays():
    """Moving the decision's END by hand isn't undone, and the warning says it's past the deadline."""
    changes = _change(_pair(), 23, day=63)

    assert _planned(changes) == {23: 63, 31: 64, 33: 73}
    assert changes.past_deadline is True


def test_a_skipped_decision_s_days_stay_in_the_review_s_limit():
    """With the decision skipped, the review's END on the pair's 60 days follows its start like any deadline."""
    plan = _pair()
    plan.phases.pop(1)
    for key in (21, 22, 23):
        del plan.milestones[key]
    plan.phases[0].skipped_time_limit = 4
    plan.milestones[13].anticipated = plan.phases[0].end = _day(SHARED_END)

    changes = _change(plan, 11, day=2)

    assert _planned(changes) == {11: 2, 13: SHARED_END + 2, 31: 63, 33: 72}
    assert changes.past_deadline is False
