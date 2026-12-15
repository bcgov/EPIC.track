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
"""Tests for planning what a change to a milestone's dates does."""
from datetime import date, timedelta

import pytest

from api.workplan.core import template as tpl
from api.workplan.core.change import Addition, ChangeRefusedError, ChangeRequest, plan_change
from api.workplan.core.days import TIME_LIMIT_EXTENSION, TIME_LIMIT_RESUMPTION, TIME_LIMIT_SUSPENSION
from api.workplan.core.work_plan import PlanCalendarEntry, PlanMilestone, PlanPhase, WorkPlan

DAY_0 = date(2026, 1, 1)
LATER = DAY_0 + timedelta(days=365)


def _day(number):
    return DAY_0 + timedelta(days=number)


def _milestone(milestone_id, phase_id, position, day, **fields):
    return PlanMilestone(
        id=milestone_id, phase_id=phase_id, position=position, anticipated=_day(day), name=f"Milestone {milestone_id}",
        **fields)


def _work():
    """Phase 1 (days 0-10), legislated phase 2 (11-40, a 29-day limit, its END on the deadline), phase 3 (41-60)."""
    milestones = [
        _milestone(11, 1, tpl.START, 0), _milestone(12, 1, tpl.INTERMEDIATE, 5, number_of_days=4),
        _milestone(13, 1, tpl.END, 10),
        _milestone(14, 1, tpl.INTERMEDIATE, 7, anchor_id=12, offset_days=2),
        _milestone(15, 1, tpl.INTERMEDIATE, 8, anchor_id=12, anchor_point=tpl.END, offset_days=-1),
        _milestone(21, 2, tpl.START, 11), _milestone(22, 2, tpl.INTERMEDIATE, 20),
        _milestone(24, 2, tpl.INTERMEDIATE, 30), _milestone(23, 2, tpl.END, 40),
        _milestone(31, 3, tpl.START, 41), _milestone(32, 3, tpl.INTERMEDIATE, 50), _milestone(33, 3, tpl.END, 60),
    ]
    phases = [
        PlanPhase(1, 10, tpl.DAY_ZERO, False, False, _day(0), _day(10), [11, 12, 13, 14, 15]),
        PlanPhase(2, 29, tpl.DAY_ZERO, True, False, _day(11), _day(40), [21, 22, 24, 23]),
        PlanPhase(3, 19, tpl.DAY_ZERO, False, False, _day(41), _day(60), [31, 32, 33]),
    ]
    return WorkPlan(
        work_id=1, current_phase_id=1, phases=phases, milestones={m.id: m for m in milestones},
        calendar=[PlanCalendarEntry(91, 12, tpl.END, -1, _day(8))], work_start=_day(0),
    )


def _change(plan, milestone_id, day=None, actual=None, push=False, days=None, today=LATER, correcting=False,
            deleting=False):
    milestone = plan.milestones[milestone_id]
    request = ChangeRequest(
        milestone_id=milestone_id, anticipated=_day(day) if day is not None else milestone.anticipated,
        actual=_day(actual) if actual is not None else milestone.actual,
        number_of_days=milestone.number_of_days if days is None else days, push=push, correcting=correcting,
        deleting=deleting,
    )
    return plan_change(plan, request, today)


def _planned(changes):
    return {i: (c["anticipated"] - DAY_0).days for i, c in changes.milestones.items() if "anticipated" in c}


def _actual(changes):
    return {i: (c["actual"] - DAY_0).days for i, c in changes.milestones.items() if c.get("actual")}


def test_an_actual_date_can_t_be_in_the_future():
    """Nothing is recorded as done before it happens."""
    with pytest.raises(ChangeRefusedError, match="future"):
        _change(_work(), 12, actual=6, today=_day(5))


def test_an_entered_actual_date_isn_t_changed_here():
    """Correcting an actual date is its own change, with its own permission."""
    plan = _work()
    plan.milestones[12].actual = _day(5)

    with pytest.raises(ChangeRefusedError, match="already entered"):
        _change(plan, 12, actual=6)


def test_moving_an_end_moves_every_later_phase():
    """The next phase starts the day after, and the phases after it keep their places."""
    changes = _change(_work(), 13, day=15)

    assert _planned(changes) == {13: 15, 21: 16, 22: 25, 24: 35, 23: 45, 31: 46, 32: 55, 33: 65}
    assert changes.phases[2] == {"start": _day(16), "end": _day(45)}
    assert (changes.days_moved, changes.asks_to_push) == (5, False)


def test_recording_an_end_completes_the_phase_and_opens_the_next():
    """The next phase's START is recorded the day after, and the work moves on to it."""
    changes = _change(_work(), 13, actual=12)

    assert _actual(changes) == {13: 12, 21: 13}
    assert _planned(changes) == {22: 22, 24: 32, 23: 42, 31: 43, 32: 52, 33: 62}
    assert (changes.closed_phases, changes.current_phase_id) == ({1: _day(12)}, 2)


def test_moving_a_start_moves_the_previous_end_and_a_legislated_end_on_its_deadline():
    """The phase before ends the day before; an END on the deadline follows it, and so do the phases after."""
    changes = _change(_work(), 21, day=14)

    assert _planned(changes) == {21: 14, 13: 13, 23: 43, 31: 44, 32: 53, 33: 63}
    assert (changes.days_moved, changes.asks_to_push, changes.past_deadline) == (3, True, False)


def test_a_legislated_end_planned_off_its_deadline_stays():
    """A Lead's plan for the END is kept, and the warning says it's past the deadline."""
    plan = _work()
    plan.milestones[23].anticipated = _day(45)

    changes = _change(plan, 21, day=14)

    assert 23 not in changes.milestones
    assert changes.past_deadline


def test_a_day_one_deadline_counts_the_start_day():
    """A Day One phase's END on its deadline follows the START one day sooner than a Day Zero one."""
    plan = _work()
    plan.phases[1].day_basis = tpl.DAY_ONE
    plan.milestones[23].anticipated = _day(39)

    assert _planned(_change(plan, 21, day=14))[23] == 42


def test_a_legislated_end_planned_the_v1_way_still_follows_its_start():
    """Until running works are re-planned, a Day One phase counts Day Zero, and an END on either deadline follows."""
    plan = _work()
    plan.phases[1].day_basis, plan.phases[1].count_basis = tpl.DAY_ONE, tpl.DAY_ZERO

    changes = _change(plan, 21, day=14)
    assert (_planned(changes)[23], changes.past_deadline) == (43, False)
    plan.milestones[23].anticipated = _day(39)
    assert _planned(_change(plan, 21, day=14))[23] == 42


def test_recording_a_start_closes_the_phase_before_it():
    """Recording the next phase's start backdates the earlier phase's end and completes it."""
    changes = _change(_work(), 21, actual=11)

    assert _actual(changes) == {21: 11, 13: 10}
    assert (changes.closed_phases, changes.current_phase_id) == ({1: _day(10)}, 2)


def test_phases_complete_in_order():
    """A phase's END can't be recorded while an earlier phase is open."""
    with pytest.raises(ChangeRefusedError, match="in order"):
        _change(_work(), 23, actual=40)


def test_a_push_moves_the_later_milestones_and_the_phases_after():
    """In a non-legislated phase the END moves with the push, and the later phases follow it."""
    changes = _change(_work(), 12, day=7, push=True)

    assert _planned(changes) == {12: 7, 13: 12, 14: 9, 15: 10, 21: 13, 22: 22, 24: 32, 23: 42, 31: 43, 32: 52, 33: 62}
    assert changes.calendar == {91: _day(10)}


def test_without_a_push_only_children_follow():
    """Children follow their anchor's date, or its end, and calendar entries too."""
    changes = _change(_work(), 12, day=6)

    assert _planned(changes) == {12: 6, 14: 8, 15: 9}
    assert changes.calendar == {91: _day(9)}


def test_a_push_can_t_carry_a_milestone_past_a_legislated_end():
    """The legislated END doesn't move with a push, so a milestone pushed past it is refused."""
    assert _planned(_change(_work(), 22, day=28, push=True)) == {22: 28, 24: 38}
    with pytest.raises(ChangeRefusedError, match="'Milestone 24' can't be dated outside its phase"):
        _change(_work(), 22, day=32, push=True)


def test_an_end_can_t_come_before_its_start():
    """A phase can't end before it starts."""
    with pytest.raises(ChangeRefusedError, match="before its start"):
        _change(_work(), 13, day=-1)


def test_only_new_problems_block_a_change():
    """A date already outside its phase doesn't block a change that moves it, but a date being set can't be outside."""
    plan = _work()
    plan.milestones[32].anticipated = _day(70)

    assert _planned(_change(plan, 13, day=15))[32] == 75
    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _change(plan, 32, day=72)


def test_a_phase_already_ending_before_its_start_doesn_t_block_a_change():
    """The phases can still move when one of them already ends before it starts."""
    plan = _work()
    plan.milestones[33].anticipated = _day(40)
    plan.phases[2].end = _day(40)

    assert _planned(_change(plan, 13, day=15))[33] == 45


def test_the_last_end_completes_the_work():
    """With every phase done, the work is completed."""
    plan = _work()
    for milestone_id in (11, 13, 21, 23, 31):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    plan.phases[0].completed = plan.phases[1].completed = True
    plan.current_phase_id = 3

    changes = _change(plan, 33, actual=60)

    assert (changes.closed_phases, changes.current_phase_id, changes.work_completed) == ({3: _day(60)}, None, True)


def test_editing_an_ended_work_leaves_its_state():
    """A work whose phases are all complete isn't completed again when a planned date moves."""
    plan = _work()
    for phase in plan.phases:
        phase.completed = True
    plan.current_phase_id = 3

    changes = _change(plan, 32, day=51)

    assert (changes.current_phase_id, changes.work_completed) == (None, False)


def test_the_first_start_sets_the_work_start():
    """The work starts when its first phase does."""
    assert _change(_work(), 11, day=-3).work_start == _day(-3)


def test_a_planned_move_keeps_a_gap_the_work_already_has():
    """Moving a planned END moves the later phases by the same days, without closing an earlier gap."""
    plan = _work()
    for milestone_id in (21, 22, 24, 23, 31, 32, 33):
        plan.milestones[milestone_id].anticipated += timedelta(days=30)

    assert _planned(_change(plan, 13, day=13))[21] == 44


def test_recording_an_end_aligns_the_next_start_even_across_a_gap():
    """Once the end is recorded, the next phase starts the day after it."""
    plan = _work()
    for milestone_id in (21, 22, 24, 23, 31, 32, 33):
        plan.milestones[milestone_id].anticipated += timedelta(days=30)

    assert _actual(_change(plan, 13, actual=10))[21] == 11


def test_recording_an_end_today_plans_the_next_start_for_tomorrow():
    """A next START that hasn't come yet is planned, not recorded."""
    changes = _change(_work(), 13, actual=9, today=_day(9))

    assert (_actual(changes), _planned(changes)[21]) == ({13: 9}, 10)


def test_an_actual_date_already_saved_isn_t_checked_again():
    """Saving a milestone whose stored actual date is later than today doesn't fail on it."""
    plan = _work()
    plan.milestones[21].actual = _day(11)

    assert _change(plan, 21, day=11, today=_day(10)).milestones == {}


def test_a_milestone_outside_the_cascade_moves_only_its_children():
    """A calendar milestone neither pushes nor is pushed, but its children follow it and it stays inside its phase."""
    plan = _work()
    plan.milestones[16] = _milestone(16, 1, tpl.INTERMEDIATE, 6, in_cascade=False)
    plan.milestones[17] = _milestone(17, 1, tpl.INTERMEDIATE, 8, anchor_id=16, offset_days=2)
    plan.phases[0].milestone_ids += [16, 17]

    assert 16 not in _planned(_change(plan, 12, day=7, push=True))
    assert _planned(_change(plan, 16, day=7, push=True)) == {16: 7, 17: 9}
    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _change(plan, 16, day=12)


def test_an_end_on_the_same_day_is_still_later():
    """A phase's END comes after the other milestones on its day, so a push moves it."""
    plan = _work()
    plan.milestones[32].anticipated = _day(60)

    assert _planned(_change(plan, 32, day=62, push=True))[33] == 62


def _add(plan, day, actual=None, days=0, push=False, today=LATER):
    """Add milestone "new" to phase 1, with an END-anchored child and a calendar entry the day before it."""
    milestone = _milestone("new", 1, tpl.INTERMEDIATE, day, number_of_days=days, configuration_id=81,
                           actual=_day(actual) if actual is not None else None)
    child = PlanMilestone(id="new:82", phase_id=1, position=tpl.INTERMEDIATE, anticipated=_day(day), anchor_id="new",
                          anchor_point=tpl.END, offset_days=1, configuration_id=82)
    entry = PlanCalendarEntry("new:83", "new", tpl.START, -1, _day(day), configuration_id=83)
    request = ChangeRequest("new", milestone.anticipated, milestone.actual, days, push,
                            adding=Addition(milestone, [child], [entry]))
    return plan_change(plan, request, today)


def test_an_added_milestone_dates_its_children_and_moves_nothing_else():
    """Its children are dated from it, from its end when anchored there, and a push has nothing to move."""
    changes = _add(_work(), 5, days=2, push=True)

    assert {key: (m.anticipated - DAY_0).days for key, m in changes.added.items()} == {"new": 5, "new:82": 8}
    assert {key: (e.anticipated - DAY_0).days for key, e in changes.added_calendar.items()} == {"new:83": 4}
    assert (changes.milestones, changes.days_moved, changes.asks_to_push) == ({}, 0, False)


def test_a_push_of_no_days_leaves_the_later_phases_alone():
    """Nothing moves, so a later legislated END already past its deadline isn't reported as this change's doing."""
    plan = _work()
    plan.milestones[23].anticipated = _day(45)

    assert _add(plan, 5, push=True).past_deadline is False


def test_an_added_milestone_keeps_to_the_date_rules():
    """It can't be dated outside its phase, or done in the future."""
    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _add(_work(), 12)
    with pytest.raises(ChangeRefusedError, match="future"):
        _add(_work(), 5, actual=5, today=_day(4))


def _on_clock(plan, milestone_id, role, day, days, actual=True, phase_id=2):
    """Put an extension, suspension or resumption in the plan."""
    plan.milestones[milestone_id] = _milestone(
        milestone_id, phase_id, tpl.INTERMEDIATE, day, number_of_days=days, role=role,
        actual=_day(day) if actual else None)
    plan.phase(phase_id).milestone_ids.append(milestone_id)
    return plan


def _add_on_clock(plan, role, day, days, actual=True, push=False, phase_id=2, today=LATER):
    milestone = _milestone("new", phase_id, tpl.INTERMEDIATE, day, number_of_days=days, role=role,
                           actual=_day(day) if actual else None)
    request = ChangeRequest("new", milestone.anticipated, milestone.actual, days, push, adding=Addition(milestone))
    return plan_change(plan, request, today)


@pytest.mark.parametrize("push, pushed", [(False, {}), (True, {22: 25, 24: 35})], ids=["no push", "push"])
def test_a_dated_extension_moves_a_legislated_end_on_its_deadline(push, pushed):
    """The END follows the deadline with or without a push, and the later phases follow the END."""
    changes = _add_on_clock(_work(), TIME_LIMIT_EXTENSION, 15, 5, push=push)

    assert _planned(changes) == {23: 45, 31: 46, 32: 55, 33: 65, **pushed}
    assert (changes.days_moved, changes.asks_to_push, changes.past_deadline) == (5, True, False)


def test_dating_a_planned_extension_moves_the_deadline():
    """An extension already in the plan counts once its actual date is entered."""
    plan = _on_clock(_work(), 25, TIME_LIMIT_EXTENSION, 15, 5, actual=False)

    assert _planned(_change(plan, 25, actual=15)) == {23: 45, 31: 46, 32: 55, 33: 65}


def test_an_undated_extension_moves_nothing_but_its_children():
    """Its days don't count until it's dated, and moving its planned date pushes nothing."""
    plan = _on_clock(_work(), 25, TIME_LIMIT_EXTENSION, 15, 5, actual=False)
    plan.milestones[26] = _milestone(26, 2, tpl.INTERMEDIATE, 16, anchor_id=25, offset_days=1)
    plan.phases[1].milestone_ids.append(26)

    added = _add_on_clock(_work(), TIME_LIMIT_EXTENSION, 15, 5, actual=False, push=True)
    moved = _change(plan, 25, day=17, push=True)

    assert (added.milestones, added.days_moved) == ({}, 0)
    assert (_planned(moved), moved.days_moved) == ({25: 17, 26: 18}, 0)


def _ended(plan, *phase_ids):
    """Record each phase's START and END on their planned dates, and the next START the day after, as closing does."""
    for phase_id in phase_ids:
        phase = plan.phase(phase_id)
        for milestone in (plan.milestones[i] for i in phase.milestone_ids):
            milestone.actual = milestone.anticipated
        phase.completed = True
        later = plan.phases[plan.phases.index(phase) + 1]
        start = plan.milestones[later.milestone_ids[0]]
        start.actual = start.anticipated
    return plan


@pytest.mark.parametrize("phase_id, end_day", [(2, 40), (1, 10)], ids=["legislated", "not legislated"])
def test_an_extension_approved_after_its_phase_ended_moves_nothing(phase_id, end_day):
    """Awaiting approval when the phase closed, it's dated after the END: it only adds to the time allowed."""
    plan = _on_clock(_ended(_work(), 1, 2), 25, TIME_LIMIT_EXTENSION, end_day, 5, actual=False, phase_id=phase_id)

    dated = _change(plan, 25, actual=end_day + 4, push=True)
    added = _add_on_clock(_ended(_work(), 1, 2), TIME_LIMIT_EXTENSION, end_day + 4, 5, push=True, phase_id=phase_id)

    assert (dated.milestones, dated.days_moved, dated.asks_to_push) == ({25: {"actual": _day(end_day + 4)}}, 0, False)
    assert (dated.phases, added.phases, added.milestones, added.days_moved) == ({}, {}, {}, 0)


def test_only_an_extension_can_be_dated_after_its_phase_ended():
    """Any other milestone still has to be inside its phase, and an extension can't come before its START."""
    plan = _ended(_work(), 1, 2)
    plan.milestones[22].actual = None

    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _change(plan, 22, actual=44)
    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _add_on_clock(_ended(_work(), 1, 2), TIME_LIMIT_EXTENSION, 9, 5)


def test_an_end_off_its_deadline_stays_when_the_deadline_moves():
    """The Lead's plan for the END is kept, and the warning says whether it's still past the deadline."""
    plan = _work()
    plan.milestones[23].anticipated = _day(45)

    short, enough = (_add_on_clock(plan, TIME_LIMIT_EXTENSION, 15, days) for days in (3, 10))

    assert (23 in short.milestones, 23 in enough.milestones) == (False, False)
    assert (short.past_deadline, enough.past_deadline) == (True, False)


@pytest.mark.parametrize("push, pushed", [
    (False, {}),
    (True, {12: 9, 13: 14, 14: 11, 15: 12, 21: 15, 22: 24, 24: 34, 23: 44, 31: 45, 32: 54, 33: 64}),
], ids=["no push", "push"])
def test_an_extension_in_a_phase_without_a_deadline_is_a_push(push, pushed):
    """With no legislated deadline, its days move only what a push moves, the END and the later phases included."""
    changes = _add_on_clock(_work(), TIME_LIMIT_EXTENSION, 3, 4, push=push, phase_id=1)

    assert _planned(changes) == pushed


def test_a_dated_extension_s_days_are_part_of_the_record():
    """They can't be changed once it's dated, though the rest of it can be saved."""
    plan = _on_clock(_work(), 25, TIME_LIMIT_EXTENSION, 15, 5)

    with pytest.raises(ChangeRefusedError, match="extension's days"):
        _change(plan, 25, days=7)
    assert _change(plan, 25).milestones == {}


def test_a_suspension_moves_the_plan_by_its_estimate():
    """The phase is suspended, and the END on its deadline and the later phases move by the estimate."""
    changes = _add_on_clock(_work(), TIME_LIMIT_SUSPENSION, 15, 6, push=True)

    assert _planned(changes) == {22: 26, 24: 36, 23: 46, 31: 47, 32: 56, 33: 66}
    assert changes.phases[2] == {"end": _day(46), "suspended_since": _day(15)}


def _suspended():
    """Phase 2 suspended on day 15 with a 6-day estimate, its END on the deadline that gives."""
    plan = _on_clock(_work(), 25, TIME_LIMIT_SUSPENSION, 15, 6)
    for milestone_id in (23, 31, 32, 33):
        plan.milestones[milestone_id].anticipated += timedelta(days=6)
    plan.phases[1].end, plan.phases[1].suspended_since = _day(46), _day(15)
    plan.phases[2].start, plan.phases[2].end = _day(47), _day(66)
    return plan


def test_revising_a_suspension_s_estimate_moves_the_plan_by_the_difference():
    """Until the resumption, the Lead can revise the estimate."""
    changes = _change(_suspended(), 25, days=9)

    assert _planned(changes) == {23: 49, 31: 50, 32: 59, 33: 69}
    assert changes.days_moved == 3


def test_the_resumption_replaces_the_estimate_with_the_days_suspended():
    """It records the days since the suspension, the plan moves by what the estimate missed, and the phase resumes."""
    changes = _add_on_clock(_suspended(), TIME_LIMIT_RESUMPTION, 25, 3)

    assert changes.added["new"].number_of_days == 10
    assert _planned(changes) == {23: 50, 31: 51, 32: 60, 33: 70}
    assert (changes.days_moved, changes.phases[2]["suspended_since"]) == (4, None)


def _resumed():
    """Phase 2 resumed on day 25 after 10 days suspended, its END on the deadline that gives."""
    plan = _on_clock(_suspended(), 26, TIME_LIMIT_RESUMPTION, 25, 10)
    for milestone_id in (23, 31, 32, 33):
        plan.milestones[milestone_id].anticipated += timedelta(days=4)
    plan.phases[1].end, plan.phases[1].suspended_since = _day(50), None
    plan.phases[2].start, plan.phases[2].end = _day(51), _day(70)
    return plan


def test_a_phase_can_be_suspended_again_the_day_it_resumes():
    """The new suspension is the running one, so its estimate moves the plan."""
    changes = _add_on_clock(_resumed(), TIME_LIMIT_SUSPENSION, 25, 4)

    assert _planned(changes) == {23: 54, 31: 55, 32: 64, 33: 74}
    assert changes.phases[2]["suspended_since"] == _day(25)


def _suspended_again(day):
    """Phase 2 suspended again on `day` with a 4-day estimate, after resuming on day 25."""
    plan = _on_clock(_resumed(), 27, TIME_LIMIT_SUSPENSION, day, 4)
    plan.phases[1].suspended_since = _day(day)
    return plan


def test_a_suspension_started_the_day_the_last_one_resumed_can_be_revised():
    """It's the running suspension, so revising its estimate moves the plan."""
    assert _change(_suspended_again(25), 27, days=6).days_moved == 2


def _completed(plan):
    """The plan with phases 1 and 2 recorded and complete."""
    for milestone_id in (11, 13, 21, 23):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    plan.phases[0].completed = plan.phases[1].completed = True
    plan.current_phase_id = 3
    return plan


def _closing_while_suspended():
    plan = _suspended()
    for milestone_id in (11, 13):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    plan.phases[0].completed = True
    return _change(plan, 23, actual=46)


@pytest.mark.parametrize("change, refusal", [
    (lambda: _add_on_clock(_suspended(), TIME_LIMIT_SUSPENSION, 20, 3), "already suspended"),
    (lambda: _add_on_clock(_work(), TIME_LIMIT_RESUMPTION, 20, 0), "no suspension"),
    (lambda: _add_on_clock(_suspended(), TIME_LIMIT_RESUMPTION, 12, 0), "before its suspension"),
    (lambda: _change(_resumed(), 25, days=8), "has ended"),
    (lambda: _change(_suspended_again(30), 25, days=8), "has ended"),
    (lambda: _change(_suspended_again(30), 26, actual=35, correcting=True), "reorder"),
    (lambda: _change(_suspended_again(30), 27, actual=20, correcting=True), "reorder"),
    (lambda: _change(_completed(_resumed()), 26, deleting=True), "can't be left suspended"),
    (_closing_while_suspended, "suspended phase"),
], ids=["second suspension", "nothing to resume", "resumed first", "estimate after resuming",
        "estimate of an earlier suspension", "resumption corrected past the next suspension",
        "suspension corrected before the last resumption", "resumption of a completed phase deleted", "closing"])
def test_the_suspension_rules(change, refusal):
    """One suspension at a time, each resumed after it starts, and a phase resumes before it completes."""
    with pytest.raises(ChangeRefusedError, match=refusal):
        change()


def test_a_dated_resumption_s_days_are_part_of_the_record():
    """They're the days it recorded, so they can't be changed, though the rest of it can be saved."""
    with pytest.raises(ChangeRefusedError, match="resumption's days"):
        _change(_resumed(), 26, days=3)
    assert _change(_resumed(), 26).milestones == {}


def _recorded(through_phase=1):
    """Phase 1 recorded on days 0-10, phase 2 started on day 11, and phase 2 ended on day 40 if asked."""
    plan = _work()
    for milestone_id in (11, 13, 21) + ((23, 31) if through_phase == 2 else ()):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    for phase in plan.phases[:through_phase]:
        phase.completed = True
    plan.current_phase_id = through_phase + 1
    return plan


def test_correcting_an_end_moves_the_start_dated_with_it():
    """The next phase's recorded START moves to the day after, and the planned phases after it follow."""
    changes = _change(_recorded(), 13, actual=12, correcting=True)

    assert _actual(changes) == {13: 12, 21: 13}
    assert _planned(changes) == {24: 32, 23: 42, 31: 43, 32: 52, 33: 62, 22: 22}
    assert changes.recounted == {1}


def test_only_a_correction_changes_an_entered_actual_date_and_never_removes_one():
    """A plain change is refused, and so is a correction that takes the date away."""
    with pytest.raises(ChangeRefusedError, match="already entered"):
        _change(_recorded(), 13, actual=12)
    plan = _recorded()
    request = ChangeRequest(13, plan.milestones[13].anticipated, None, 0, False, correcting=True)
    with pytest.raises(ChangeRefusedError, match="can't remove"):
        plan_change(plan, request, LATER)


def test_correcting_a_start_moves_the_end_dated_with_it():
    """The previous phase's recorded END moves to the day before, and a legislated END on its deadline follows."""
    changes = _change(_recorded(), 21, actual=9, correcting=True)

    assert _actual(changes) == {21: 9, 13: 8}
    assert _planned(changes) == {23: 38, 31: 39, 32: 48, 33: 58}


def _moved(changes):
    return {phase_id: {name: tuple((day - DAY_0).days for day in days) for name, days in moved.items()}
            for phase_id, moved in changes.boundaries_moved.items()}


def test_the_changeset_names_the_phase_boundaries_a_corrected_end_moves():
    """The next phase's START and the phases after it, but not the END being corrected."""
    changes = _change(_recorded(), 13, actual=12, correcting=True)

    assert _moved(changes) == {2: {"start": (11, 13), "end": (40, 42)}, 3: {"start": (41, 43), "end": (60, 62)}}
    assert list(changes.boundaries_moved) == [2, 3]


def test_the_changeset_names_the_phase_boundaries_a_corrected_start_moves():
    """The previous phase's END, and this phase's END on its deadline, but not the START being corrected."""
    changes = _change(_recorded(), 21, actual=9, correcting=True)

    assert _moved(changes) == {1: {"end": (10, 8)}, 2: {"end": (40, 38)}, 3: {"start": (41, 39), "end": (60, 58)}}


def test_a_change_inside_a_phase_moves_no_boundary():
    """Moving an intermediate milestone alone leaves every START and END where it was."""
    assert not _change(_work(), 22, day=25).boundaries_moved


def test_a_correction_never_moves_another_actual_date():
    """One the correction would leave outside its phase is named, so the Lead corrects it too."""
    plan = _recorded()
    plan.milestones[22].actual = plan.milestones[22].anticipated = _day(12)

    with pytest.raises(ChangeRefusedError, match="'Milestone 22' can't be dated outside its phase"):
        _change(plan, 13, actual=12, correcting=True)


def test_a_correction_stops_at_a_completed_phase():
    """Its recorded END holds the phases after it, and both completed phases are counted again."""
    changes = _change(_recorded(through_phase=2), 13, actual=12, correcting=True)

    assert (_actual(changes), _planned(changes)) == ({13: 12, 21: 13}, {})
    assert changes.recounted == {1, 2}


def _extended():
    """Phase 2 extended by 5 days on day 15, its END on the deadline that gives."""
    plan = _on_clock(_work(), 25, TIME_LIMIT_EXTENSION, 15, 5)
    for milestone_id in (23, 31, 32, 33):
        plan.milestones[milestone_id].anticipated += timedelta(days=5)
    plan.phases[1].end = _day(45)
    plan.phases[2].start, plan.phases[2].end = _day(46), _day(65)
    return plan


def test_correcting_an_extension_s_days_moves_the_deadline():
    """The END on its deadline moves by the difference."""
    changes = _change(_extended(), 25, days=8, correcting=True)

    assert _planned(changes) == {23: 48, 31: 49, 32: 58, 33: 68}
    assert changes.days_moved == 3


@pytest.mark.parametrize("milestone_id, actual", [(26, 27), (25, 13)], ids=["resumption", "suspension"])
def test_correcting_a_suspension_or_resumption_date_re_derives_the_days_suspended(milestone_id, actual):
    """The resumption's days are the days between them again, and the plan moves by the difference."""
    changes = _change(_resumed(), milestone_id, actual=actual, correcting=True)

    assert changes.milestones[26]["number_of_days"] == 12
    assert _planned(changes) == {23: 52, 31: 53, 32: 62, 33: 72}


def test_deleting_a_dated_extension_shortens_the_deadline():
    """The END on its deadline comes back with the phases after it."""
    changes = _change(_extended(), 25, deleting=True)

    assert (changes.deleted, _planned(changes)) == ({25}, {23: 40, 31: 41, 32: 50, 33: 60})


def test_deleting_a_resumption_lets_its_suspension_run_again():
    """The phase is suspended again, and the deadline counts the estimate instead of the days."""
    changes = _change(_resumed(), 26, deleting=True)

    assert _planned(changes) == {23: 46, 31: 47, 32: 56, 33: 66}
    assert changes.phases[2]["suspended_since"] == _day(15)


def test_deleting_takes_what_is_dated_from_the_milestone():
    """Its children, and theirs, go with it, and so do their calendar entries."""
    changes = _change(_work(), 12, deleting=True)

    assert (changes.deleted, changes.deleted_calendar, changes.milestones) == ({12, 14, 15}, {91}, {})


@pytest.mark.parametrize("plan, milestone_id, refusal", [
    (_resumed, 25, "delete its resumption first"),
    (_work, 13, "start and end can't be deleted"),
], ids=["resumed suspension", "end"])
def test_what_can_t_be_deleted(plan, milestone_id, refusal):
    """A resumed suspension waits for its resumption, and a phase's start and end stay."""
    with pytest.raises(ChangeRefusedError, match=refusal):
        _change(plan(), milestone_id, deleting=True)


def test_a_milestone_already_past_its_end_milestone_doesn_t_block_a_change():
    """A phase is judged by its END milestone, not the stored phase end, which can be later."""
    plan = _work()
    plan.milestones[32].anticipated = _day(62)
    plan.phases[2].end = _day(65)

    assert _planned(_change(plan, 13, day=13))[32] == 65
