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
"""Sets the work and project fields an outcome's effects name, once the plan they change is saved."""
from datetime import datetime, timedelta, timezone
from typing import List

from api.exceptions import UnprocessableEntityError
from api.models import Event, LinkedWork, OutcomeEffect, Project, Staff, Work, db
from api.models.special_field import EntityEnum, FieldTypeEnum
from api.models.work import EndingWorkStateEnum, WorkStateEnum
from api.utils.constants import CANADA_TIMEZONE

_ENDING_STATES = {state.value for state in EndingWorkStateEnum}


class OutcomeEffectService:  # pylint: disable=too-few-public-methods
    """The effects that set work and project fields, run in order after the plan's."""

    @staticmethod
    def apply_work_fields(source: Event, effects: List[OutcomeEffect]) -> None:
        """Set the fields each effect names, from the milestone whose outcome it is."""
        work = db.session.get(Work, source.work_id)
        project = db.session.get(Project, work.project_id)
        handlers = {
            "SET_WORK_STATE": _set_work_state, "SET_DECISION_MAKER": _set_decision_maker,
            "SET_FEDERAL_INVOLVEMENT": _set_federal_involvement, "SET_PROJECT_STATUS": _set_project_status,
            "SET_PROJECT_STATE": _set_project_state, "CREATE_LINKED_WORK": _create_linked_work,
        }
        for effect in effects:
            handler = handlers.get(effect.kind)
            if handler is not None:
                handler(source, work, project, effect.params or {})


def _set_work_state(source: Event, work: Work, _project: Project, params: dict):
    state = params["work_state"]
    ending = state in _ENDING_STATES
    work.work_state = WorkStateEnum(state)
    work.is_active, work.is_completed = not ending, ending
    work.work_decision_date = source.actual_date if ending else None
    _special_field(work.id, EntityEnum.WORK, work.id, ("work_state", state, FieldTypeEnum.STRING))


def _set_decision_maker(_source: Event, work: Work, _project: Project, params: dict):
    staff = Staff.find_active_staff_by_position(params["position_id"]).all()
    if not staff:
        raise UnprocessableEntityError("Could not find staff with selected designation")
    work.decision_by_id, work.decision_maker_position_id = staff[0].id, params["position_id"]


def _set_federal_involvement(_source: Event, work: Work, _project: Project, params: dict):
    work.federal_involvement_id = params.get("federal_involvement_id")


def _set_project_status(_source: Event, _work: Work, project: Project, params: dict):
    project.is_active = params["is_active"]


def _set_project_state(_source: Event, work: Work, project: Project, params: dict):
    project.project_state_id = params["project_state_id"]
    _special_field(work.id, EntityEnum.PROJECT, project.id,
                   ("project_state_id", project.project_state_id, FieldTypeEnum.INTEGER))


def _create_linked_work(source: Event, work: Work, _project: Project, params: dict):
    """A new work of the given type for the same project, starting the day after; nothing commits mid-cascade."""
    # pylint: disable=import-outside-toplevel,cyclic-import
    from api.services import authorisation
    from api.services.work import WorkService
    payload = {
        "ea_act_id": work.ea_act_id, "work_type_id": params["work_type_id"],
        "start_date": (source.actual_date + timedelta(days=1)).astimezone(CANADA_TIMEZONE),
        "simple_title": "", "report_description": "", "project_id": work.project_id,
        "ministry_id": work.ministry_id, "federal_involvement_id": work.federal_involvement_id, "is_active": True,
        "responsible_epd_id": work.responsible_epd_id, "work_lead_id": work.work_lead_id,
        "eao_team_id": work.eao_team_id, "decision_by_id": work.decision_by_id,
    }
    with authorisation.action_context():
        linked = WorkService.create_work(payload, commit=False)
    db.session.add(LinkedWork(source_work_id=work.id, linked_work_id=linked.id, source_event_id=source.id,
                              is_active=True))


def _special_field(work_id: int, entity: EntityEnum, entity_id: int, value: tuple):
    """Record the field's new value from now, as the current engine does."""
    # pylint: disable=import-outside-toplevel,cyclic-import
    from api.services.special_field import SpecialFieldService
    name, value, field_type = value
    SpecialFieldService.create_special_field_entry({
        "entity": entity.value, "entity_id": entity_id, "field_name": name, "field_value": value,
        "active_from": datetime.now(timezone.utc), "field_type": field_type.value,
    }, commit=False, work_id=work_id)
