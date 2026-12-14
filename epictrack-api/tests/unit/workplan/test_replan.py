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
"""Tests for re-planning a running work's planned dates to v2's rules."""
import copy

from api.workplan.core import template as tpl
from api.workplan.core.days import TIME_LIMIT_EXTENSION
from api.workplan.core.replan import DAY_ONE_END, FOLLOWS_ANCHOR, FOLLOWS_PREVIOUS_PHASE, PULLED_INSIDE, replan
from api.workplan.core.work_plan import PlanCalendarEntry, PlanMilestone, PlanPhase, WorkPlan
from tests.unit.workplan.test_change import LATER, _day, _planned


def _phase(phase_id, start, end, limit=0, basis=tpl.DAY_ONE, legislated=False, recorded=(), milestones=()):
    """A phase whose START is id * 10 + 1 and END id * 10 + 9; `recorded` names those with an actual date."""
    start_milestone = PlanMilestone(phase_id * 10 + 1, phase_id, tpl.START, _day(start), name=f"Start {phase_id}")
    end_milestone = PlanMilestone(phase_id * 10 + 9, phase_id, tpl.END, _day(end), name=f"End {phase_id}")
    every = [start_milestone, *milestones, end_milestone]
    for milestone in every:
        if milestone.id in recorded:
            milestone.actual = milestone.anticipated
    phase = PlanPhase(phase_id, limit, basis, legislated, end_milestone.actual is not None, _day(start), _day(end),
                      [m.id for m in every])
    return phase, every


def _work(*phases, calendar=()):
    return WorkPlan(
        work_id=1, current_phase_id=phases[0][0].id, phases=[phase for phase, _ in phases],
        milestones={m.id: m for _, milestones in phases for m in milestones}, calendar=list(calendar),
        work_start=phases[0][0].start,
    )


def _milestone(milestone_id, phase_id, day, **fields):
    return PlanMilestone(milestone_id, phase_id, tpl.INTERMEDIATE, _day(day), name=f"Milestone {milestone_id}",
                         **fields)


def test_a_day_one_end_on_its_day_zero_deadline_moves_a_day_earlier_and_the_next_phase_follows():
    """v1 planned it on START + limit; the phases after it keep their places."""
    plan = _work(_phase(1, 0, 30, limit=30, legislated=True),
                 _phase(2, 31, 60, basis=tpl.DAY_ZERO, milestones=[_milestone(25, 2, 40)]))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {19: 29, 21: 30, 25: 39, 29: 59}
    assert result.reasons[19] == [DAY_ONE_END]
    assert result.reasons[21] == [FOLLOWS_PREVIOUS_PHASE]
    assert result.changes.phases == {1: {"end": _day(29)}, 2: {"start": _day(30), "end": _day(59)}}


def test_a_dated_extension_is_part_of_the_day_zero_deadline():
    """END = START + limit + the extension's days, the Day Zero way."""
    extension = _milestone(15, 1, 5, role=TIME_LIMIT_EXTENSION, number_of_days=10, actual=_day(5))
    plan = _work(_phase(1, 0, 40, limit=30, legislated=True, milestones=[extension]))

    assert _planned(replan(plan, LATER).changes) == {19: 39}


def test_a_non_legislated_day_one_end_moves_and_one_planned_elsewhere_keeps_its_distance():
    """Moving the START moves the END with it; only an END on the Day Zero deadline moves a day more."""
    plan = _work(_phase(1, 0, 30, limit=30), _phase(2, 31, 60, limit=20))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {19: 29, 21: 30, 29: 59}
    assert result.reasons[29] == [FOLLOWS_PREVIOUS_PHASE]


def test_day_zero_ends_and_completed_phases_stay():
    """A completed Day One phase isn't touched, even with its END on the Day Zero deadline or a milestone outside."""
    plan = _work(_phase(1, 0, 30, limit=30, recorded={11, 19}, milestones=[_milestone(15, 1, 35)]),
                 _phase(2, 31, 61, limit=30, basis=tpl.DAY_ZERO))

    result = replan(plan, LATER)

    assert (_planned(result.changes), result.changes.phases, result.notes) == ({}, {}, [])


def test_a_phase_with_a_recorded_end_is_left_alone_even_if_not_marked_complete():
    """Its planned milestones stay where they are, and the next phase follows its END."""
    plan = _work(_phase(1, 0, 30, limit=30, recorded={11, 19}, milestones=[_milestone(15, 1, 35)]),
                 _phase(2, 31, 61, limit=30, basis=tpl.DAY_ZERO))
    plan.phases[0].completed = False

    result = replan(plan, LATER)

    assert (_planned(result.changes), result.notes) == ({}, [])


def test_planned_gaps_and_overlaps_close_and_each_phase_moves_with_its_milestones():
    """Children and calendar entries follow the milestones they're dated from."""
    child = _milestone(26, 2, 22, anchor_id=25, offset_days=2)
    plan = _work(
        _phase(1, 0, 10, basis=tpl.DAY_ZERO),
        _phase(2, 15, 30, basis=tpl.DAY_ZERO, milestones=[_milestone(25, 2, 20, number_of_days=3), child]),
        _phase(3, 28, 40, basis=tpl.DAY_ZERO),
        calendar=[PlanCalendarEntry(91, 25, tpl.END, -1, _day(22))],
    )

    result = replan(plan, LATER)

    assert _planned(result.changes) == {21: 11, 25: 16, 26: 18, 29: 26, 31: 27, 39: 39}
    assert result.changes.calendar == {91: _day(18)}
    assert result.reasons[26] == [FOLLOWS_ANCHOR]
    assert result.notes == []


def test_a_recorded_start_stays_and_is_left_for_the_lead():
    """Actual dates never move, so the boundary is noted instead."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO, recorded={11, 19}),
                 _phase(2, 15, 30, basis=tpl.DAY_ZERO, recorded={21}))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {}
    assert result.notes == [f"'Start 2' ({_day(15)}) isn't the day after 'End 1' ({_day(10)})."]


def test_a_recorded_end_with_a_planned_start_closes_the_gap_without_recording_the_start():
    """The re-plan only re-plans: the START stays planned."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO, recorded={11, 19}), _phase(2, 15, 30, basis=tpl.DAY_ZERO))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {21: 11, 29: 26}
    assert all("actual" not in change for change in result.changes.milestones.values())


def test_a_gap_whose_closing_would_move_planned_dates_into_the_past_is_left_for_the_lead():
    """A paused work's plan stays where the Lead put it, and the phase after it still follows it."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO, recorded={11, 19}),
                 _phase(2, 100, 130, basis=tpl.DAY_ZERO, milestones=[_milestone(25, 2, 110)]),
                 _phase(3, 125, 140, basis=tpl.DAY_ZERO))

    result = replan(plan, _day(50))

    assert _planned(result.changes) == {31: 131, 39: 146}
    assert result.notes == [f"'Start 2' ({_day(100)}) isn't the day after 'End 1' ({_day(10)}). "
                            "Closing the gap would move planned dates into the past."]


def test_a_gap_closes_when_its_dates_stay_today_or_later_or_were_already_past():
    """Only a planned date that would cross from today or later into the past keeps the gap."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO), _phase(2, 15, 30, basis=tpl.DAY_ZERO))

    assert _planned(replan(plan, _day(11)).changes) == {21: 11, 29: 26}
    assert _planned(replan(plan, _day(16)).changes) == {21: 11, 29: 26}
    assert _planned(replan(plan, _day(12)).changes) == {}
    assert _planned(replan(plan, _day(15)).changes) == {}


def test_a_child_or_calendar_entry_that_would_cross_into_the_past_keeps_the_gap():
    """The START is already past and the END stays ahead, but what's dated from the START would cross."""
    child = _milestone(25, 2, 47, anchor_id=21, offset_days=32)
    with_child = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO), _phase(2, 15, 75, basis=tpl.DAY_ZERO, milestones=[child]))
    with_entry = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO), _phase(2, 15, 75, basis=tpl.DAY_ZERO),
                       calendar=[PlanCalendarEntry(91, 21, tpl.START, 32, _day(47))])

    assert _planned(replan(with_child, _day(46)).changes) == {}
    assert _planned(replan(with_entry, _day(46)).changes) == {}
    assert _planned(replan(with_child, _day(48)).changes) == {21: 11, 25: 43, 29: 71}


def test_a_stale_child_or_calendar_entry_that_is_re_dated_anyway_does_not_keep_an_overlap():
    """v1 left them on old dates; the Day One END and the pull inside move them into the past either way."""
    child = _milestone(25, 2, 200, anchor_id=21, offset_days=5)
    plan = _work(_phase(1, 0, 30, basis=tpl.DAY_ZERO),
                 _phase(2, 30, 60, limit=30, basis=tpl.DAY_ONE, milestones=[child]),
                 calendar=[PlanCalendarEntry(91, 29, tpl.END, 5, _day(200))])

    result = replan(plan, _day(100))

    assert _planned(result.changes) == {21: 31, 25: 36}
    assert result.changes.calendar == {91: _day(65)}
    assert result.notes == []


def test_a_stale_child_or_calendar_entry_that_would_otherwise_stay_ahead_keeps_the_gap():
    """Left alone it keeps its date from today on, so closing the gap would take it into the past."""
    child = _milestone(25, 2, 200, anchor_id=21, offset_days=5)
    with_child = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO), _phase(2, 50, 300, basis=tpl.DAY_ZERO, milestones=[child]))
    with_entry = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO), _phase(2, 50, 300, basis=tpl.DAY_ZERO),
                       calendar=[PlanCalendarEntry(91, 21, tpl.START, 5, _day(200))])

    for plan in (with_child, with_entry):
        result = replan(plan, _day(100))
        assert (_planned(result.changes), result.changes.calendar) == ({}, {})
        assert result.notes == [f"'Start 2' ({_day(50)}) isn't the day after 'End 1' ({_day(10)}). "
                                "Closing the gap would move planned dates into the past."]


def test_planned_milestones_outside_their_phase_move_to_its_nearer_end():
    """A child that its anchor's new date still leaves outside is pulled in too."""
    plan = _work(_phase(1, 0, 30, basis=tpl.DAY_ZERO, milestones=[
        _milestone(15, 1, -5), _milestone(16, 1, 40), _milestone(17, 1, 43, anchor_id=16, offset_days=3),
        _milestone(18, 1, 10, actual=_day(10)),
    ]))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {15: 0, 16: 30, 17: 30}
    assert result.reasons[16] == [PULLED_INSIDE]
    assert result.reasons[17] == [FOLLOWS_ANCHOR, PULLED_INSIDE]


def test_a_recorded_milestone_the_earlier_end_would_leave_outside_leaves_the_work_for_the_lead():
    """All or nothing: the work isn't changed at all."""
    plan = _work(_phase(1, 0, 30, limit=30, milestones=[_milestone(15, 1, 30, actual=_day(30))]))

    result = replan(plan, LATER)

    assert result.changes is None
    assert result.refused == "'Milestone 15' can't be dated outside its phase. Move the phase's end first."


def test_stored_phase_dates_are_rewritten_from_their_start_and_end():
    """A completed phase's too."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO, recorded={11, 19}), _phase(2, 11, 30, basis=tpl.DAY_ZERO))
    plan.phases[0].end, plan.phases[1].start = _day(12), _day(9)

    assert replan(plan, LATER).changes.phases == {1: {"end": _day(10)}, 2: {"start": _day(11)}}


def test_an_open_phase_that_ends_before_it_starts_is_left_for_the_lead():
    """Its milestones aren't pulled anywhere, since the phase has no inside."""
    plan = _work(_phase(1, 0, 10, basis=tpl.DAY_ZERO, milestones=[_milestone(15, 1, 20)]),
                 _phase(2, 11, 5, basis=tpl.DAY_ZERO, milestones=[_milestone(25, 2, 20)]))

    result = replan(plan, LATER)

    assert _planned(result.changes) == {15: 10}
    assert result.notes == [f"'End 2' ({_day(5)}) is before its phase starts ({_day(11)})."]


def test_a_second_re_plan_changes_nothing():
    """The command can be run again after the switch."""
    plan = _work(_phase(1, 0, 30, limit=30, milestones=[_milestone(15, 1, 30)]), _phase(2, 35, 60, limit=10),
                 _phase(3, 50, 70, limit=20, legislated=True))
    first = replan(plan, LATER).changes

    again = replan(_applied(plan, first), LATER).changes

    assert (again.milestones, again.phases, again.calendar) == ({}, {}, {})


def _applied(plan, changes):
    plan = copy.deepcopy(plan)
    for key, change in changes.milestones.items():
        plan.milestones[key].anticipated = change.get("anticipated", plan.milestones[key].anticipated)
    for phase in plan.phases:
        phase.start = changes.phases.get(phase.id, {}).get("start", phase.start)
        phase.end = changes.phases.get(phase.id, {}).get("end", phase.end)
    return plan
