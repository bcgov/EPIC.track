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
"""Tests for the changes between two template versions."""
import copy
import uuid

from api.workplan.core import template as tpl
from api.workplan.core.template_diff import ADDED, CHANGED, REMOVED, Change, FieldChange, changes


def _event(name, position=tpl.INTERMEDIATE, **fields):
    return tpl.Event(key=uuid.uuid4(), name=name, event_type_id=1, event_category_id=1, visibility="MANDATORY",
                     event_position=position, **fields)


def _base():
    start, end = _event("Start", tpl.START), _event("End", tpl.END)
    notice = _event("Notice", anchor_key=start.key, offset_days=3)
    decision = _event("Decision", outcomes=[
        tpl.Outcome("Approved", effects=[tpl.Effect("END_PHASE_HERE"),
                                         tpl.Effect("SKIP_PHASES", target_phase_code_id=2)]),
        tpl.Outcome("Refused"),
    ])
    review_start, review_end = _event("Review start", tpl.START), _event("Review end", tpl.END)
    return tpl.Version(work_type_id=1, ea_act_id=3, rule_set="EAO", phases=[
        tpl.Phase(phase_code_id=1, name="Intake", number_of_days=21, events=[start, notice, decision, end]),
        tpl.Phase(phase_code_id=2, name="Review", number_of_days=56, events=[review_start, review_end]),
        tpl.Phase(phase_code_id=3, name="Decision", number_of_days=4,
                  events=[_event("Decision start", tpl.START), _event("Decision end", tpl.END)]),
    ])


def _draft(base):
    return copy.deepcopy(base)


def _milestone(version, name):
    return next(event for _, event in version.events() if event.name == name)


def test_an_unchanged_copy_has_no_changes():
    """A draft as it was copied changes nothing."""
    base = _base()
    assert not changes(base, _draft(base))


def test_a_phase_s_settings_change_old_to_new():
    """Each changed setting gives its old and new value."""
    base = _base()
    draft = _draft(base)
    draft.phases[1].number_of_days = 60
    draft.phases[1].time_limit_kind = tpl.LEGISLATED
    assert changes(base, draft) == [Change(CHANGED, "PHASE", "Review", phase_code_id=2, fields=(
        FieldChange("time_limit_kind", tpl.FREE, tpl.LEGISLATED), FieldChange("number_of_days", 56, 60)))]


def test_a_phase_added_or_removed_is_one_change():
    """A new phase's milestones aren't listed apart from it, nor a removed phase's."""
    base = _base()
    draft = _draft(base)
    draft.phases.pop(2)
    draft.phases.insert(1, tpl.Phase(phase_code_id=-1, name="Interregnum",
                                     events=[_event("I start", tpl.START), _event("I end", tpl.END)]))
    assert changes(base, draft) == [
        Change(ADDED, "PHASE", "Interregnum", phase_code_id=-1),
        Change(REMOVED, "PHASE", "Decision", phase_code_id=3),
    ]


def test_one_phase_moved_is_one_move():
    """Only the phase that left the shared order counts as moved, not the ones it passed."""
    base = _base()
    draft = _draft(base)
    draft.phases.append(draft.phases.pop(0))
    assert changes(base, draft) == [Change(CHANGED, "PHASE", "Intake", phase_code_id=1, moved=True)]


def test_milestones_are_matched_by_key():
    """A renamed milestone is a change, and a new or dropped one is added or removed."""
    base = _base()
    draft = _draft(base)
    notice = _milestone(draft, "Notice")
    notice.name = "Public notice"
    notice.offset_days = 5
    added = _event("Site visit")
    draft.phases[1].events.insert(1, added)
    draft.phases[2].events.pop(0)
    assert changes(base, draft) == [
        Change(CHANGED, "MILESTONE", "Intake / Public notice", phase_code_id=1, event_key=notice.key, fields=(
            FieldChange("name", "Notice", "Public notice"), FieldChange("offset_days", 3, 5))),
        Change(ADDED, "MILESTONE", "Review / Site visit", phase_code_id=2, event_key=added.key),
        Change(REMOVED, "MILESTONE", "Decision / Decision start", phase_code_id=3,
               event_key=base.phases[2].events[0].key),
    ]


def test_a_milestone_moved_within_its_phase():
    """Moving one milestone past another moves only it."""
    base = _base()
    draft = _draft(base)
    events = draft.phases[0].events
    events.insert(1, events.pop(2))
    assert changes(base, draft) == [
        Change(CHANGED, "MILESTONE", "Intake / Decision", phase_code_id=1, event_key=events[1].key, moved=True)]


def test_anchors_are_named_from_their_own_version():
    """An anchor reads as its milestone's name, and none as None."""
    base = _base()
    draft = _draft(base)
    notice, decision = _milestone(draft, "Notice"), _milestone(draft, "Decision")
    notice.anchor_key = None
    decision.anchor_key = notice.key
    assert changes(base, draft) == [
        Change(CHANGED, "MILESTONE", "Intake / Notice", phase_code_id=1, event_key=notice.key,
               fields=(FieldChange("anchor_key", "Start", None),)),
        Change(CHANGED, "MILESTONE", "Intake / Decision", phase_code_id=1, event_key=decision.key,
               fields=(FieldChange("anchor_key", None, "Notice"),)),
    ]


def test_outcomes_are_matched_by_name_and_their_order_counts():
    """A renamed outcome is removed and added; reordering moves one."""
    base = _base()
    draft = _draft(base)
    decision = _milestone(draft, "Decision")
    decision.outcomes.reverse()
    decision.outcomes[0].name = "Declined"
    label = "Intake / Decision"
    assert changes(base, draft) == [
        Change(ADDED, "OUTCOME", f"{label} / Declined", phase_code_id=1, event_key=decision.key, outcome_index=0),
        Change(REMOVED, "OUTCOME", f"{label} / Refused", phase_code_id=1, event_key=decision.key, outcome_index=1),
    ]
    draft = _draft(base)
    decision = _milestone(draft, "Decision")
    decision.outcomes.reverse()
    assert changes(base, draft) == [Change(CHANGED, "OUTCOME", f"{label} / Refused", phase_code_id=1,
                                           event_key=decision.key, outcome_index=0, moved=True)]


def test_effects_are_compared_by_place():
    """Each effect is compared with the one in its place; extra ones are added or removed."""
    base = _base()
    draft = _draft(base)
    decision = _milestone(draft, "Decision")
    effects = decision.outcomes[0].effects
    effects[1].target_phase_code_id = 3
    effects.append(tpl.Effect("SET_PROJECT_STATE", params={"project_state_id": 13}))
    label = "Intake / Decision / Approved"
    where = {"phase_code_id": 1, "event_key": decision.key, "outcome_index": 0}
    assert changes(base, draft) == [
        Change(CHANGED, "EFFECT", f"{label}, effect 2", **where, effect_index=1,
               fields=(FieldChange("target_phase_code_id", "Review", "Decision"),)),
        Change(ADDED, "EFFECT", f"{label}, effect 3", **where, effect_index=2),
    ]
    draft = _draft(base)
    _milestone(draft, "Decision").outcomes[0].effects[0:1] = []
    assert changes(base, draft) == [
        Change(CHANGED, "EFFECT", f"{label}, effect 1", **where, effect_index=0, fields=(
            FieldChange("kind", "END_PHASE_HERE", "SKIP_PHASES"),
            FieldChange("target_phase_code_id", None, "Review"))),
        Change(REMOVED, "EFFECT", f"{label}, effect 2", **where, effect_index=1),
    ]


def test_an_effect_s_params_change_one_by_one():
    """Each param that differs is a field of its own."""
    base = _base()
    _milestone(base, "Decision").outcomes[1].effects.append(
        tpl.Effect("ADD_OCCURRENCE", params={"offset_days": 0, "visibility": "OPTIONAL"}))
    draft = _draft(base)
    decision = _milestone(draft, "Decision")
    decision.outcomes[1].effects[0].params = {"offset_days": 7, "name": "Again"}
    assert changes(base, draft) == [Change(
        CHANGED, "EFFECT", "Intake / Decision / Refused, effect 1", phase_code_id=1, event_key=decision.key,
        outcome_index=1, effect_index=0, fields=(
            FieldChange("params.name", None, "Again"), FieldChange("params.offset_days", 0, 7),
            FieldChange("params.visibility", "OPTIONAL", None)))]


def test_a_milestone_in_another_phase_names_both():
    """A milestone found in a different phase changes its phase."""
    base = _base()
    draft = _draft(base)
    notice = draft.phases[0].events.pop(1)
    draft.phases[1].events.insert(1, notice)
    assert changes(base, draft) == [Change(CHANGED, "MILESTONE", "Review / Notice", phase_code_id=2,
                                           event_key=notice.key, fields=(FieldChange("phase", "Intake", "Review"),))]
