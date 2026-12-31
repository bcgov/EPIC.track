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
"""Reads work template versions, and makes, saves and discards drafts."""
from collections import Counter
from datetime import date, timedelta
from types import NoneType
from typing import Dict, List, Optional, Tuple

from api.exceptions import BadRequestError, ResourceExistsError, ResourceNotFoundError, UnprocessableEntityError
from api.models import (
    EventCategory, EventType, FederalInvolvement, Position, ProjectState, TemplatePhase, WorkTemplate,
    WorkTemplateVersion, WorkType, db)
from api.models.event_category import EventCategoryEnum
from api.models.work import WorkStateEnum
from api.models.work_template import WorkTemplateVersionStatus
from api.services import authorisation
from api.utils.roles import Role
from api.workplan.core import template as tpl
from api.workplan.core.new_work import plan_new_work
from api.workplan.core.registry import EffectKind
from api.workplan.core.template_diff import Change, changes
from api.workplan.core.validation import Problem, find_problems
from api.workplan.rules import get_rule_set
from api.workplan.template_repository import TemplateRepository

# A param with one of these names offers its records by id, or its fixed values.
_RECORD_PARAMS = {
    "position_id": Position,
    "work_type_id": WorkType,
    "project_state_id": ProjectState,
    "federal_involvement_id": FederalInvolvement,
}
_VALUE_PARAMS = {
    "work_state": tuple(state.value for state in WorkStateEnum),
    "visibility": tpl.EVENT_VISIBILITIES,
    "time_limit_kind": tpl.TIME_LIMIT_KINDS,
}
PLANNED_NOTE = "Planned dates need every milestone dated from one in its own phase, with no loops."


class WorkTemplateService:
    """Work template versions."""

    @classmethod
    def find_all(cls) -> List[WorkTemplate]:
        """Return every work template, with its versions."""
        return WorkTemplate.query.order_by(WorkTemplate.work_type_id, WorkTemplate.ea_act_id).all()

    @classmethod
    def find_version(cls, template_id: int, version: int) -> Tuple[WorkTemplateVersion, tpl.Version]:
        """Return one version of a template, and its phases, milestones, outcomes and effects."""
        record = cls._record(template_id, version)
        return record, TemplateRepository.load(record)

    @classmethod
    def problems(cls, version: tpl.Version) -> List[Problem]:
        """Return the version's problems, each with where it is."""
        return find_problems(version, get_rule_set(version.rule_set))

    @classmethod
    def find_options(cls, template_id: int) -> dict:
        """Return its rule set's roles and effect kinds, and the milestone lookups."""
        template = db.session.get(WorkTemplate, template_id)
        if template is None:
            raise ResourceNotFoundError(f"Work template {template_id} not found")
        rule_set = get_rule_set(db.session.get(WorkType, template.work_type_id).rule_set)
        return {
            "rule_set": rule_set.name,
            "roles": sorted(rule_set.roles),
            "effect_kinds": [_effect_kind(kind) for kind in rule_set.effect_kinds.values()],
            "event_types": [_lookup(row) for row in _rows(EventType)],
            "event_categories": [_lookup(row) for row in _rows(EventCategory)],
        }

    @classmethod
    def create_draft(cls, template_id: int) -> Tuple[WorkTemplateVersion, tpl.Version]:
        """Make the template's next version, a copy of its latest published one, as its draft."""
        authorisation.check_auth(one_of_roles=(Role.MANAGE_TEMPLATES.value,))
        template = db.session.get(WorkTemplate, template_id)
        if template is None:
            raise ResourceNotFoundError(f"Work template {template_id} doesn't exist")
        draft = next((v for v in template.versions if v.status == WorkTemplateVersionStatus.DRAFT), None)
        if draft is not None:
            raise ResourceExistsError(f"Version {draft.version} is already a draft")
        published = TemplateRepository.find_latest_published(template.work_type_id, template.ea_act_id)
        if published is None:
            raise UnprocessableEntityError("The template has no published version to start a draft from")
        record = TemplateRepository.create_version(template, TemplateRepository.load(published), based_on=published)
        db.session.commit()
        return record, TemplateRepository.load(record)

    @classmethod
    def save_draft(cls, template_id: int, version: int, data: dict) -> Tuple[WorkTemplateVersion, tpl.Version]:
        """Replace a draft's tree with what the editor sent."""
        authorisation.check_auth(one_of_roles=(Role.MANAGE_TEMPLATES.value,))
        record = cls._draft(template_id, version)
        if data["updated_at"] != record.updated_at:
            raise ResourceExistsError("The draft changed since it was opened. Reload it to see the changes.")
        tree, colors = _version_from(data["phases"], TemplateRepository.load(record))
        cls._check_storable(record, tree)
        TemplateRepository.save_draft(record, tree, colors)
        db.session.commit()
        return record, TemplateRepository.load(record)

    @classmethod
    def check_draft(cls, template_id: int, version: int, data: dict) -> dict:
        """Check an unsaved tree: its problems, a new work's dates from a start date, and what it changes."""
        authorisation.check_auth(one_of_roles=(Role.MANAGE_TEMPLATES.value,))
        record = cls._draft(template_id, version, lock=False)
        tree, _ = _version_from(data["phases"], TemplateRepository.load(record))
        cls._check_storable(record, tree)
        problems = cls.problems(tree)
        # The planner looks anchors up in their own phase, and follows them.
        plannable = not any(problem.field == "anchor_key" for problem in problems)
        return {
            "problems": problems,
            "planned": _planned(tree, data["start_date"]) if plannable else None,
            "planned_note": None if plannable else PLANNED_NOTE,
            "changes": cls._changes(record, tree),
        }

    @classmethod
    def _changes(cls, record: WorkTemplateVersion, tree: tpl.Version) -> Optional[List[Change]]:
        if record.based_on_version_id is None:
            return None
        return changes(TemplateRepository.load(db.session.get(WorkTemplateVersion, record.based_on_version_id)), tree)

    @classmethod
    def delete_draft(cls, template_id: int, version: int) -> None:
        """Discard a draft."""
        authorisation.check_auth(one_of_roles=(Role.MANAGE_TEMPLATES.value,))
        TemplateRepository.delete_draft(cls._draft(template_id, version))
        db.session.commit()

    @classmethod
    def _record(cls, template_id: int, version: int, lock: bool = False) -> WorkTemplateVersion:
        record = TemplateRepository.find(template_id, version, lock)
        if record is None:
            raise ResourceNotFoundError(f"Work template {template_id} has no version {version}")
        return record

    @classmethod
    def _draft(cls, template_id: int, version: int, lock: bool = True) -> WorkTemplateVersion:
        # Locked, so a second save or discard waits and then finds the first's change.
        record = cls._record(template_id, version, lock)
        if record.status != WorkTemplateVersionStatus.DRAFT:
            raise ResourceExistsError(f"Version {version} is {record.status.value.lower()}, so it can't change")
        return record

    @classmethod
    def _check_storable(cls, record: WorkTemplateVersion, version: tpl.Version) -> None:
        """Refuse what the tables can't hold; the problems cover the rest."""
        codes = Counter(phase.phase_code_id for phase in version.phases)
        keys = Counter(event.key for _, event in version.events())
        refusals = [f"Phase code {code} appears more than once" for code, count in codes.items() if count > 1]
        refusals += [f"Milestone key {key} appears more than once" for key, count in keys.items() if count > 1]
        # Written as none, it would quietly date the milestone from the phase's start.
        refusals += [f"{event.name} is dated from a milestone that isn't in the draft"
                     for _, event in version.events() if event.anchor_key is not None and event.anchor_key not in keys]
        allowed = {row.phase_code_id for row in TemplatePhase.query.filter(
            TemplatePhase.template_version_id.in_([record.id, record.based_on_version_id]))}
        refusals += [f"Phase code {code} isn't in this template's versions"
                     for code in codes if code >= 0 and code not in allowed]
        for model, field, label in ((EventType, "event_type_id", "milestone type"),
                                    (EventCategory, "event_category_id", "milestone category")):
            used = {getattr(event, field) for _, event in version.events()}
            known = {row.id for row in model.query.filter(model.id.in_(used))}
            refusals += [f"There's no {label} {value}" for value in sorted(used - known)]
        if refusals:
            raise UnprocessableEntityError(". ".join(refusals) + ".")


def _version_from(phases: List[dict], current: tpl.Version) -> Tuple[tpl.Version, Dict[int, str]]:
    """The draft as plain data, and each new phase's colour."""
    colors = {phase["phase_code_id"]: phase["color"] for phase in phases if phase.get("color")}
    return tpl.Version(
        work_type_id=current.work_type_id, ea_act_id=current.ea_act_id, rule_set=current.rule_set,
        phases=[
            tpl.Phase(**{key: value for key, value in phase.items() if key not in ("events", "color")}, events=[
                tpl.Event(**{key: value for key, value in event.items() if key != "outcomes"}, outcomes=[
                    tpl.Outcome(outcome["name"], [tpl.Effect(**effect) for effect in outcome["effects"]])
                    for outcome in event["outcomes"]
                ])
                for event in phase["events"]
            ])
            for phase in phases
        ],
    ), colors


def _planned(version: tpl.Version, start: date) -> List[dict]:
    """A new work's regular phases and the milestones it dates, as creating one from the version writes them."""
    def on(day: int) -> str:
        try:
            return (start + timedelta(days=day)).isoformat()
        except OverflowError as error:
            raise BadRequestError("Start date: its planned dates fall outside the dates that can be stored.") from error

    rows = []
    for phase, planned in zip(version.phases, plan_new_work(version)):
        if phase.visibility != tpl.REGULAR:
            continue
        events = {event.key: event for event in phase.events}
        rows.append({
            "phase_code_id": phase.phase_code_id, "name": phase.name,
            "start_date": on(planned.start_day), "end_date": on(planned.end_day),
            # A dated child in the Calendar category is a calendar entry, not a milestone.
            "milestones": [
                {"key": str(milestone.key), "name": events[milestone.key].name, "date": on(milestone.day)}
                for milestone in planned.milestones
                if milestone.dated and not (milestone.source_key
                                            and events[milestone.key].event_category_id == EventCategoryEnum.CALENDAR.value)
            ],
            "undated": sum(1 for milestone in planned.milestones if not milestone.dated),
        })
    return rows


def _effect_kind(kind: EffectKind) -> dict:
    params = [(name, types, True) for name, types in kind.params.items()]
    params += [(name, types, False) for name, types in kind.optional_params.items()]
    return {
        "name": kind.name,
        "target": kind.target,
        "target_required": kind.target_required,
        "params": [_param(*param) for param in params],
    }


def _param(name: str, types: tuple, required: bool) -> dict:
    param = {
        "name": name,
        "types": ["null" if type_ is NoneType else type_.__name__ for type_ in types],
        "required": required,
    }
    if name in _RECORD_PARAMS:
        param["choices"] = [
            {"value": row.id, "label": row.name, "is_active": row.is_active} for row in _rows(_RECORD_PARAMS[name])
        ]
    elif name in _VALUE_PARAMS:
        param["choices"] = [
            {"value": value, "label": value.replace("_", " ").capitalize(), "is_active": True}
            for value in _VALUE_PARAMS[name]
        ]
    return param


def _lookup(row) -> dict:
    return {"id": row.id, "name": row.name, "is_active": row.is_active}


# Inactive rows too, so a version that uses one still reads.
def _rows(model) -> list:
    return model.query.filter_by(is_deleted=False).order_by(model.sort_order, model.id).all()
