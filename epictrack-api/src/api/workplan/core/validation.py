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
"""Checks a template version before it's saved or published.

These rules are checked here, not by database constraints, so they hold wherever the version is stored.
"""
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional

from . import template as tpl
from .registry import EVENT, PHASE, RuleSet, run_check


@dataclass(frozen=True)
class Problem:
    """A problem with a version, and where it is."""

    message: str
    phase_code_id: Optional[int] = None
    event_key: Optional[uuid.UUID] = None
    outcome_index: Optional[int] = None
    effect_index: Optional[int] = None
    field: Optional[str] = None


def validate_version(version: tpl.Version, rule_set: RuleSet) -> List[str]:
    """Return every problem with the version, or an empty list when it's valid."""
    return [problem.message for problem in find_problems(version, rule_set)]


def find_problems(version: tpl.Version, rule_set: RuleSet) -> List[Problem]:
    """Return every problem with the version, each with where it is."""
    problems = _phase_problems(version) + _event_problems(version, rule_set) + _anchor_problems(version)
    problems += _effect_problems(version, rule_set)
    for check in rule_set.checks:
        problems += [Problem(message) for message in check(version)]
    return problems


def _phase_problems(version):
    problems = []
    if not any(phase.in_default_sequence for phase in version.phases):
        problems.append(Problem("The version has no phases in its default sequence"))
    for code, count in Counter(phase.phase_code_id for phase in version.phases).items():
        if count > 1:
            problems.append(Problem(f"Phase code {code} appears {count} times", phase_code_id=code))
    for phase in version.phases:
        for name, allowed in (
            ("time_limit_kind", tpl.TIME_LIMIT_KINDS),
            ("day_basis", tpl.DAY_BASES),
            ("start_usually_set_by", tpl.BOUNDARY_SIDES),
            ("visibility", tpl.PHASE_VISIBILITIES),
        ):
            value = getattr(phase, name)
            if value not in allowed:
                problems.append(Problem(f"{phase.name}: unknown value {value!r}", phase.phase_code_id, field=name))
        if phase.number_of_days < 0:
            problems.append(Problem(
                f"{phase.name}: number_of_days is negative", phase.phase_code_id, field="number_of_days"))
    return problems + _shared_limit_problems(version)


def _shared_limit_problems(version):
    problems, legislated_before = [], False
    for phase in version.phases:
        if phase.shares_previous_time_limit:
            message = None
            if phase.time_limit_kind != tpl.LEGISLATED:
                message = f"{phase.name}: only a legislated phase can share an earlier phase's time limit"
            elif not legislated_before:
                message = f"{phase.name}: no earlier legislated phase to share a time limit with"
            if message:
                problems.append(Problem(message, phase.phase_code_id, field="shares_previous_time_limit"))
        legislated_before |= phase.in_default_sequence and phase.time_limit_kind == tpl.LEGISLATED
    return problems


def _event_problems(version, rule_set):
    problems = []
    for key, count in Counter(event.key for _, event in version.events()).items():
        if count > 1:
            problems.append(Problem(f"Milestone key {key} appears {count} times", event_key=key))
    for flag in ("sets_work_start", "sets_official_start"):
        flagged = [event.name for _, event in version.events() if getattr(event, flag)]
        if len(flagged) > 1:
            problems.append(Problem(f"More than one milestone has {flag}: {', '.join(flagged)}", field=flag))
    for phase in version.phases:
        # Hidden milestones are only added by an outcome, so they don't count.
        positions = Counter(event.event_position for event in phase.events if event.visibility != tpl.HIDDEN)
        for position in (tpl.START, tpl.END):
            if positions[position] != 1:
                problems.append(Problem(
                    f"{phase.name}: has {positions[position]} {position} milestones, not 1", phase.phase_code_id))
        for event in phase.events:
            problems += _milestone_problems(phase, event, rule_set)
    return problems


def _milestone_problems(phase, event, rule_set):
    problems = []
    label = f"{phase.name} / {event.name}"

    def problem(message, field):
        problems.append(Problem(f"{label}: {message}", phase.phase_code_id, event.key, field=field))

    for name, allowed in (
        ("event_position", tpl.EVENT_POSITIONS),
        ("visibility", tpl.EVENT_VISIBILITIES),
        ("anchor_point", tpl.ANCHOR_POINTS),
    ):
        value = getattr(event, name)
        if value not in allowed:
            problem(f"unknown value {value!r}", name)
    if event.role is not None and event.role not in rule_set.roles:
        problem(f"role {event.role!r} isn't in the {rule_set.name} rule set", "role")
    if event.event_position in (tpl.START, tpl.END) and event.anchor_key is not None:
        problem(f"a {event.event_position} milestone can't be anchored to another", "anchor_key")
    return problems


def _anchor_problems(version):
    problems = []
    anchors = {event.key: event.anchor_key for _, event in version.events()}
    for phase, event in version.events():
        if event.anchor_key is None:
            continue

        def problem(message, phase=phase, event=event):
            problems.append(Problem(
                f"{phase.name} / {event.name}: {message}", phase.phase_code_id, event.key, field="anchor_key"))

        found = version.event_by_key(event.anchor_key)
        if found is None:
            problem("its anchor isn't in the version")
        elif found[0] is not phase:
            problem(f"its anchor '{found[1].name}' is in another phase")
        seen = {event.key}
        key = event.anchor_key
        while key is not None and key in anchors:
            if key in seen:
                problem("its anchors form a cycle")
                break
            seen.add(key)
            key = anchors[key]
    return problems


def _effect_problems(version, rule_set):
    problems = []
    for phase, event in version.events():
        for outcome_index, outcome in enumerate(event.outcomes):
            for effect_index, effect in enumerate(outcome.effects):
                label = f"{phase.name} / {event.name} / {outcome.name}: {effect.kind}"
                kind = rule_set.effect_kinds.get(effect.kind)
                if kind is None:
                    found = [("kind", f"isn't an effect kind in the {rule_set.name} rule set")]
                else:
                    found = [("target", text) for text in _target_problems(effect, kind, version)]
                    found += _param_problems(effect, kind)
                    if not found:
                        found = run_check(kind, effect, phase, event, version)
                problems += [
                    Problem(f"{label} {text}", phase.phase_code_id, event.key, outcome_index, effect_index, field)
                    for field, text in found
                ]
    return problems


def _target_problems(effect, kind, version):
    phase_key, event_key = effect.target_phase_code_id, effect.target_event_key
    if kind.target != PHASE and phase_key is not None or kind.target != EVENT and event_key is not None:
        return ["has a target it doesn't take"]
    key = phase_key if kind.target == PHASE else event_key
    if kind.target is None or key is None:
        return ["needs a target"] if kind.target and kind.target_required else []
    found = version.phase_by_code(key) if kind.target == PHASE else version.event_by_key(key)
    return [] if found else ["has a target that isn't in the version"]


def param_problems(effect, kind) -> List[str]:
    """Return the problems with an effect's params for its kind."""
    return [text for _, text in _param_problems(effect, kind)]


def _param_problems(effect, kind):
    problems = []
    allowed = {**kind.params, **kind.optional_params}
    for name in effect.params:
        if name not in allowed:
            problems.append((f"params.{name}", f"has an unknown param {name!r}"))
    for name, types in allowed.items():
        if name not in effect.params:
            if name in kind.params:
                problems.append((f"params.{name}", f"needs param {name!r}"))
            continue
        value = effect.params[name]
        # bool is an int, so it only passes where bool is allowed.
        if isinstance(value, bool) and bool not in types or not isinstance(value, types):
            problems.append((f"params.{name}", f"param {name!r} has the wrong type"))
    return problems
