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
"""What a template version changes from the one it's based on.

Phases are matched by phase code, milestones by key, outcomes by name within their milestone, and effects by
their place in their outcome.
"""
import uuid
from collections import Counter
from dataclasses import dataclass, fields
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import template as tpl

ADDED = "ADDED"
REMOVED = "REMOVED"
CHANGED = "CHANGED"

PHASE = "PHASE"
MILESTONE = "MILESTONE"
OUTCOME = "OUTCOME"
EFFECT = "EFFECT"

_PHASE_FIELDS = [f.name for f in fields(tpl.Phase) if f.name not in ("phase_code_id", "events")]
_EVENT_FIELDS = [f.name for f in fields(tpl.Event) if f.name not in ("key", "outcomes", "legacy_event_template_id")]


@dataclass(frozen=True)
class FieldChange:
    """One setting's value before and after."""

    field: str
    old: Any
    new: Any


@dataclass(frozen=True)
class Change:  # pylint: disable=too-many-instance-attributes
    """An item added, removed, or changed (moved, or with settings changed), and where it is.

    Places are in the draft, or in the base for what was removed.
    """

    action: str
    item: str
    label: str
    phase_code_id: Optional[int] = None
    event_key: Optional[uuid.UUID] = None
    outcome_index: Optional[int] = None
    effect_index: Optional[int] = None
    moved: bool = False
    fields: Tuple[FieldChange, ...] = ()


def changes(base: tpl.Version, draft: tpl.Version) -> List[Change]:
    """Return what the draft changes from its base, in the draft's order, each removed item after its siblings."""
    return _Diff(base, draft).run()


class _Diff:  # pylint: disable=too-few-public-methods
    def __init__(self, base: tpl.Version, draft: tpl.Version):
        self.base, self.draft = base, draft
        self.found: List[Change] = []

    def run(self) -> List[Change]:
        """Walk the draft's phases in order, then list the phases it dropped."""
        base_phases = {phase.phase_code_id: phase for phase in self.base.phases}
        moved = _moved([p.phase_code_id for p in self.base.phases], [p.phase_code_id for p in self.draft.phases])
        for phase in self.draft.phases:
            old = base_phases.get(phase.phase_code_id)
            if old is None:
                self.found.append(Change(ADDED, PHASE, phase.name, phase.phase_code_id))
                continue
            self._changed(PHASE, phase.name, _settings(old, phase, _PHASE_FIELDS),
                          phase.phase_code_id in moved, phase_code_id=phase.phase_code_id)
            self._milestones(old, phase)
        draft_codes = {phase.phase_code_id for phase in self.draft.phases}
        self.found += [Change(REMOVED, PHASE, phase.name, phase.phase_code_id)
                       for phase in self.base.phases if phase.phase_code_id not in draft_codes]
        return self.found

    def _changed(self, item: str, label: str, settings: List[FieldChange], moved: bool, **where):
        if settings or moved:
            self.found.append(Change(CHANGED, item, label, **where, moved=moved, fields=tuple(settings)))

    def _milestones(self, old_phase: tpl.Phase, phase: tpl.Phase):
        shared = {event.key for event in phase.events} & {event.key for event in old_phase.events}
        moved = _moved([e.key for e in old_phase.events if e.key in shared], [e.key for e in phase.events if e.key in shared])
        for event in phase.events:
            found = self.base.event_by_key(event.key)
            label = f"{phase.name} / {event.name}"
            where = {"phase_code_id": phase.phase_code_id, "event_key": event.key}
            if found is None:
                self.found.append(Change(ADDED, MILESTONE, label, **where))
                continue
            old_phase_of_event, old = found
            settings = []
            if old_phase_of_event.phase_code_id != phase.phase_code_id:
                settings.append(FieldChange("phase", old_phase_of_event.name, phase.name))
            settings += [_named_anchor(change, self.base, self.draft) for change in _settings(old, event, _EVENT_FIELDS)]
            self._changed(MILESTONE, label, settings, event.key in moved, **where)
            self._outcomes(old, event, label, where)
        removed = [event for event in old_phase.events if self.draft.event_by_key(event.key) is None]
        self.found += [Change(REMOVED, MILESTONE, f"{phase.name} / {event.name}", phase.phase_code_id, event.key)
                       for event in removed]

    def _outcomes(self, old_event: tpl.Event, event: tpl.Event, label: str, where: dict):
        old_ids, new_ids = _occurrences(old_event.outcomes), _occurrences(event.outcomes)
        moved = _moved([i for i in old_ids if i in new_ids], [i for i in new_ids if i in old_ids])
        old_by_id = dict(zip(old_ids, old_event.outcomes))
        for index, (outcome_id, outcome) in enumerate(zip(new_ids, event.outcomes)):
            outcome_label = f"{label} / {outcome.name}"
            here = {**where, "outcome_index": index}
            old = old_by_id.get(outcome_id)
            if old is None:
                self.found.append(Change(ADDED, OUTCOME, outcome_label, **here))
                continue
            self._changed(OUTCOME, outcome_label, [], outcome_id in moved, **here)
            self._effects(old, outcome, outcome_label, here)
        self.found += [Change(REMOVED, OUTCOME, f"{label} / {outcome.name}", **where, outcome_index=index)
                       for index, (outcome_id, outcome) in enumerate(zip(old_ids, old_event.outcomes))
                       if outcome_id not in new_ids]

    def _effects(self, old_outcome: tpl.Outcome, outcome: tpl.Outcome, label: str, where: dict):
        for index in range(max(len(old_outcome.effects), len(outcome.effects))):
            effect_label = f"{label}, effect {index + 1}"
            here = {**where, "effect_index": index}
            if index >= len(old_outcome.effects):
                self.found.append(Change(ADDED, EFFECT, effect_label, **here))
            elif index >= len(outcome.effects):
                self.found.append(Change(REMOVED, EFFECT, effect_label, **here))
            else:
                self._changed(EFFECT, effect_label, self._effect_settings(old_outcome.effects[index], outcome.effects[index]),
                              False, **here)

    def _effect_settings(self, old: tpl.Effect, new: tpl.Effect) -> List[FieldChange]:
        settings = [FieldChange("kind", old.kind, new.kind)] if old.kind != new.kind else []
        if old.target_phase_code_id != new.target_phase_code_id:
            settings.append(FieldChange("target_phase_code_id", _phase_name(self.base, old.target_phase_code_id),
                                        _phase_name(self.draft, new.target_phase_code_id)))
        if old.target_event_key != new.target_event_key:
            settings.append(FieldChange("target_event_key", _event_name(self.base, old.target_event_key),
                                        _event_name(self.draft, new.target_event_key)))
        settings += [FieldChange(f"params.{name}", old.params.get(name), new.params.get(name))
                     for name in sorted(set(old.params) | set(new.params)) if old.params.get(name) != new.params.get(name)]
        return settings


def _settings(old, new, names: Sequence[str]) -> List[FieldChange]:
    return [FieldChange(name, getattr(old, name), getattr(new, name)) for name in names
            if getattr(old, name) != getattr(new, name)]


def _named_anchor(change: FieldChange, base: tpl.Version, draft: tpl.Version) -> FieldChange:
    if change.field != "anchor_key":
        return change
    return FieldChange(change.field, _event_name(base, change.old), _event_name(draft, change.new))


def _phase_name(version: tpl.Version, code: Optional[int]) -> Any:
    phase = version.phase_by_code(code) if code is not None else None
    return phase.name if phase else code


def _event_name(version: tpl.Version, key: Optional[uuid.UUID]) -> Any:
    found = version.event_by_key(key) if key is not None else None
    return found[1].name if found else key


def _occurrences(outcomes: List[tpl.Outcome]) -> List[Tuple[str, int]]:
    """Each outcome as its name and which of that name it is, so two of one name still pair up."""
    seen: Dict[str, int] = Counter()
    ids = []
    for outcome in outcomes:
        ids.append((outcome.name, seen[outcome.name]))
        seen[outcome.name] += 1
    return ids


def _moved(old: Sequence, new: Sequence) -> Set:
    """The shared items outside their longest common order: one item moved is one move."""
    # Both are the shared items, each once.
    lengths = [[0] * (len(new) + 1) for _ in range(len(old) + 1)]
    for i, old_item in enumerate(old):
        for j, new_item in enumerate(new):
            lengths[i + 1][j + 1] = (lengths[i][j] + 1 if old_item == new_item
                                     else max(lengths[i][j + 1], lengths[i + 1][j]))
    kept, i, j = set(), len(old), len(new)
    while i and j:
        if old[i - 1] == new[j - 1]:
            kept.add(new[j - 1])
            i, j = i - 1, j - 1
        elif lengths[i - 1][j] >= lengths[i][j - 1]:
            i -= 1
        else:
            j -= 1
    return set(new) - kept
