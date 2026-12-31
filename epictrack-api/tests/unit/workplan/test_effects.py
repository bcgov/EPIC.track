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
"""Tests for planning what a milestone's outcome does when the milestone is first dated."""
import pytest

from api.workplan.core import template as tpl
from api.workplan.core.change import Addition, ChangeRefusedError, ChangeRequest, plan_change
from api.workplan.core.effects import PhaseToAdd, PlanEffect
from api.workplan.rules.eao import default_day_basis
from tests.unit.workplan.test_change import LATER, _actual, _change, _day, _milestone, _planned, _work


def _plan():
    """The planner tests' work, each milestone on its own configuration (its id + 100)."""
    plan = _work()
    for milestone in plan.milestones.values():
        milestone.configuration_id = milestone.id + 100
    return plan


def _record(plan, milestone_id, day, *effects, day_basis=None):
    """Record the milestone on the day, with the outcome's effects."""
    milestone = plan.milestones[milestone_id]
    request = ChangeRequest(milestone_id, milestone.anticipated, _day(day), milestone.number_of_days, False,
                            effects=list(effects), day_basis=day_basis)
    return plan_change(plan, request, LATER)


def _phase_one_done():
    plan = _plan()
    for milestone_id in (11, 13):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    plan.phases[0].completed = True
    plan.current_phase_id = 2
    plan.milestones[21].actual = plan.milestones[21].anticipated
    return plan


@pytest.mark.parametrize("effect", [
    PlanEffect("END_PHASE_HERE"), PlanEffect("SET_WORK_STATE", params={"work_state": "TERMINATED"}),
], ids=["END_PHASE_HERE", "TERMINATED"])
def test_ending_the_phase_here_closes_it_and_brings_the_next_phase_forward(effect):
    """The milestone becomes the END, the planned milestones after it go, and the next phase starts the next day."""
    changes = _record(_plan(), 12, 5, effect)

    assert changes.positions == {112: tpl.END, 113: tpl.INTERMEDIATE}
    assert changes.skipped == {13, 14, 15}
    assert _actual(changes) == {12: 5, 21: 6}
    assert _planned(changes) == {22: 15, 24: 25, 23: 35, 31: 36, 32: 45, 33: 55}
    assert (changes.closed_phases, changes.current_phase_id) == ({1: _day(5)}, 2)


def test_ending_the_phase_at_a_planned_target_leaves_the_phase_open():
    """The target becomes the END on its planned day, and the next phase follows it."""
    changes = _record(_plan(), 22, 20, PlanEffect("END_PHASE_HERE", target_configuration_id=124))

    assert changes.positions == {124: tpl.END, 123: tpl.INTERMEDIATE}
    assert (changes.skipped, changes.closed_phases) == ({23}, {})
    assert _planned(changes) == {31: 31, 32: 40, 33: 50}


def test_skipping_a_milestone_takes_it_out():
    """Only a planned milestone is skipped, with what's dated from it."""
    assert _record(_plan(), 22, 20, PlanEffect("SKIP_EVENTS", target_configuration_id=124)).skipped == {24}
    assert _record(_plan(), 11, 0, PlanEffect("SKIP_EVENTS", target_configuration_id=112)).skipped == {12, 14, 15}


def test_skipping_the_next_phase_closes_the_gap():
    """The phase after it starts the day after this one ends, recorded once that day has come."""
    changes = _record(_plan(), 13, 10, PlanEffect("SKIP_PHASES", target_phase_id=2))

    assert (changes.skipped_phases, changes.skipped) == ({2}, {21, 22, 24, 23})
    assert _actual(changes) == {13: 10, 31: 11}
    assert _planned(changes) == {32: 20, 33: 30}
    assert (changes.current_phase_id, changes.recorded_starts) == (3, {31})


def test_a_milestone_can_skip_its_own_phase():
    """As "delete this intake phase" does: the phase ends here and leaves the sequence, and the next one is current."""
    changes = _record(_plan(), 12, 5, PlanEffect("END_PHASE_HERE"), PlanEffect("SKIP_PHASES", target_phase_id=1))

    assert changes.skipped_phases == {1}
    assert (_actual(changes), changes.current_phase_id) == ({21: 6}, 2)


def test_skipping_every_later_phase_completes_the_work():
    """With nothing left to do, the work is done."""
    changes = _record(_plan(), 13, 10, PlanEffect("SKIP_PHASES", params={"all_later": True}))

    assert changes.skipped_phases == {2, 3}
    assert (changes.current_phase_id, changes.work_completed) == (None, True)


def test_a_phase_already_started_keeps_its_place_when_one_before_it_is_skipped():
    """A recorded START isn't moved to close the gap."""
    plan = _plan()
    plan.milestones[31].actual = plan.milestones[31].anticipated

    changes = _record(plan, 12, 5, PlanEffect("SKIP_PHASES", target_phase_id=2))

    assert (changes.skipped_phases, _planned(changes)) == ({2}, {})


def test_an_added_phase_goes_after_this_one_and_moves_the_phases_after_it():
    """It starts the day after this phase ends, and the next phase, though this change recorded its start, follows."""
    changes = _record(_plan(), 13, 10, PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(7, "Revised", tpl.FREE, 20)))

    assert changes.added_phases == [{
        "key": "phase:1", "template_phase_id": 7, "name": "Revised", "time_limit_kind": tpl.FREE,
        "day_basis": tpl.DAY_ONE, "after": 1, "start": _day(11), "end": _day(30),
    }]
    assert _actual(changes) == {13: 10}
    assert _planned(changes) == {21: 31, 22: 40, 24: 50, 23: 60, 31: 61, 32: 70, 33: 80}
    assert (changes.current_phase_id, changes.added) == ("phase:1", {})


def test_phases_added_by_one_outcome_follow_each_other():
    """The second goes after the first, and an added phase's name can come from the effect."""
    add = PlanEffect("ADD_PHASES", params={"name": "Interregnum"}, phase_to_add=PhaseToAdd(7, "Revised", tpl.FREE, 5))

    changes = _record(_plan(), 13, 10, add, add)

    assert [(p["after"], p["start"], p["end"], p["name"]) for p in changes.added_phases] == [
        (1, _day(11), _day(15), "Interregnum"), ("phase:1", _day(16), _day(20), "Interregnum")]


def test_an_interregnum_makes_the_legislated_phase_after_it_count_from_day_zero():
    """With the rule set's day basis, a phase added between two legislated phases changes the next one's basis."""
    plan = _phase_one_done()
    plan.phases[2].legislated, plan.phases[2].day_basis = True, tpl.DAY_ONE
    add = PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(7, "Interregnum", tpl.FREE, 5))

    changes = _record(plan, 23, 40, add, day_basis=default_day_basis)

    assert changes.added_phases[0]["day_basis"] == tpl.DAY_ONE
    assert changes.phases[3]["day_basis"] == tpl.DAY_ZERO


def test_a_phase_that_starts_after_its_day_zero_stays_day_one_behind_an_added_phase():
    """Its Day Zero is the day before its START whichever phase that day ends, whether it was there or is added."""
    plan = _phase_one_done()
    plan.phases[2].legislated, plan.phases[2].day_basis = True, tpl.DAY_ONE
    plan.phases[2].starts_after_day_zero = True
    free = PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(7, "Revised", tpl.FREE, 5))
    legislated = PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(8, "Engagement", tpl.LEGISLATED, 20, True))

    changes = _record(plan, 23, 40, free, day_basis=default_day_basis)
    added = _record(_plan(), 13, 10, legislated, day_basis=default_day_basis).added_phases[0]

    assert "day_basis" not in changes.phases.get(3, {})
    assert (added["day_basis"], added["start"], added["end"]) == (tpl.DAY_ONE, _day(11), _day(30))


def test_setting_the_work_start_locks_it_against_the_first_start():
    """The work starts offset_days after the milestone's date, and moving the first START then leaves it alone."""
    changes = _record(_plan(), 22, 20, PlanEffect("SET_WORK_START", params={"offset_days": 1}))
    unlocked, locked = _plan(), _plan()
    locked.work_start_locked = True

    moved, held = _change(unlocked, 11, 3), _change(locked, 11, 3)

    assert (changes.work_start, changes.work_start_locked) == (_day(21), True)
    assert (moved.work_start, held.work_start, held.work_start_locked) == (_day(3), None, False)
    assert _planned(held) == _planned(moved)


def test_an_added_phase_counts_its_days_by_its_own_basis():
    """A Day Zero phase added after a Day One one has its END on its own deadline, not past it."""
    plan = _plan()
    plan.phases[0].day_basis = plan.phases[0].count_basis = tpl.DAY_ONE
    add = PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(7, "Decision", tpl.LEGISLATED, 20))

    changes = _record(plan, 13, 10, add, day_basis=lambda phase, previous: tpl.DAY_ZERO)

    assert changes.added_phases[0]["end"] == _day(31)
    assert changes.past_deadline is False


def _occurrence(key, offset, **params):
    milestone = _milestone(key, 1, tpl.INTERMEDIATE, 0, configuration_id=112)
    return PlanEffect("ADD_OCCURRENCE", params={"offset_days": offset, **params}, target_configuration_id=112,
                      occurrence=Addition(milestone))


def test_occurrences_are_dated_from_the_one_before_or_the_phase_start():
    """Each one an outcome adds is dated from the last one it added, unless it counts from the phase's start."""
    changes = _record(_plan(), 12, 5, _occurrence("occ:1", 2), _occurrence("occ:2", 1),
                      _occurrence("occ:3", 3, from_phase_start=True))

    assert {key: (m.anticipated - _day(0)).days for key, m in changes.added.items()} == {
        "occ:1": 7, "occ:2": 8, "occ:3": 3}
    assert changes.occurrences["occ:1"] == {"configuration_id": 112, "visibility": "MANDATORY", "name": None}


def test_an_occurrence_outside_its_phase_refuses_the_outcome():
    """R1 applies to what an outcome adds."""
    with pytest.raises(ChangeRefusedError, match="outside its phase"):
        _record(_plan(), 12, 5, _occurrence("occ:1", 30))


@pytest.mark.parametrize("params", [{}, {"from_phase_start": True}], ids=["from this one", "from the phase start"])
def test_an_occurrence_in_a_skipped_phase_is_left_out(params):
    """Its phase was skipped, so the occurrence is dropped."""
    effect = _occurrence("occ:1", 2, **params)
    effect.occurrence.milestone.phase_id = 9

    changes = _record(_plan(), 12, 5, effect)

    assert (changes.added, changes.occurrences) == ({}, {})


def test_an_anchored_milestone_is_dated_from_this_one():
    """The target follows this milestone from now on, with the offset."""
    plan = _plan()
    plan.milestones[16] = _milestone(16, 1, tpl.INTERMEDIATE, 9, configuration_id=116)
    plan.phases[0].milestone_ids.append(16)

    changes = _record(plan, 12, 5, PlanEffect("ANCHOR_EVENT", params={"offset_days": 2}, target_configuration_id=116))

    assert (_planned(changes)[16], changes.anchors) == (7, {116: (112, 2)})


def test_effects_only_run_with_the_change_that_asks_for_them():
    """A change with no effects leaves the plan's shape alone."""
    changes = _record(_plan(), 12, 5)

    assert (changes.positions, changes.skipped, changes.added_phases) == ({}, set(), [])


def test_a_phase_closed_and_then_skipped_still_passes_the_overage_rules():
    """Skipping the phase a recorded END closes doesn't get it past the checks on closing it."""
    changes = _record(_plan(), 13, 10, PlanEffect("SKIP_PHASES", target_phase_id=1))

    assert (changes.skipped_phases, changes.closed_phases) == ({1}, {1: _day(10)})


def test_adding_a_phase_to_a_finished_work_reopens_it():
    """With every phase done before, the added phase is current and the work is in progress again."""
    plan = _plan()
    for milestone_id in (11, 13, 21, 23, 31, 33):
        plan.milestones[milestone_id].actual = plan.milestones[milestone_id].anticipated
    for phase in plan.phases:
        phase.completed = True
    plan.current_phase_id = None

    changes = _record(plan, 32, 50, PlanEffect("ADD_PHASES", phase_to_add=PhaseToAdd(7, "Again", tpl.FREE, 5)))

    assert (changes.current_phase_id, changes.work_reopened, changes.work_completed) == ("phase:1", True, False)


def test_a_recorded_milestone_after_the_new_end_isn_t_taken_out():
    """Recorded history stays: ending the phase before it is refused, naming it, so the Lead corrects one or the other."""
    plan = _plan()
    plan.milestones[16] = _milestone(16, 1, tpl.INTERMEDIATE, 8, actual=_day(8), configuration_id=116)
    plan.phases[0].milestone_ids.append(16)

    with pytest.raises(ChangeRefusedError, match="'Milestone 16' can't be dated outside its phase"):
        _record(plan, 12, 5, PlanEffect("END_PHASE_HERE"))
