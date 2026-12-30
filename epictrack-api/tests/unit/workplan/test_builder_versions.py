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
"""Tests for works created from a template version made after version 1, which has no legacy rows."""
from datetime import timedelta
from http import HTTPStatus

import pytest
import sqlalchemy as sa

from api.models import (
    ActionConfiguration, EventConfiguration, OutcomeConfiguration, OutcomeEffect, TemplateEvent, TemplatePhase,
    Work, WorkPhase, WorkTemplate, db)
from api.models.event_template import EventPositionEnum
from api.models.work_template import WorkTemplateVersionStatus
from api.services.event import COMPLETING_STATES, EventService
from api.workplan.core import template as tpl
from api.workplan.template_repository import TemplateRepository
from api.workplan.work_backfill import backfill_settings, backfill_work
from api.workplan.work_effects import backfill_effects
from tests.unit.workplan.work_plan_api import (
    boundary, close_first_of_pair, create_work, end_request, events, first_of_a_pair, phases, save, under_way)
from tests.utilities.factory_utils import factory_staff_model
from tests.utilities.helpers import prepare_work_payload


PROJECT_NOTIFICATION, MINISTERS_DESIGNATION = 1, 2
INCOMPLETE = "Draft Minister's Designation Application is \"incomplete\""
SCREENING = "Screening Decision for Minister's Designation Application"


def _ea_act_id():
    return prepare_work_payload()["ea_act_id"]


def _without_legacy(version: tpl.Version) -> tpl.Version:
    for _, event in version.events():
        event.legacy_event_template_id = None
    return version


def _publish_version_two(session, work_type_id, edit=None):
    """Publish a copy of the work type's version 1, edited if asked, as its version 2."""
    record = TemplateRepository.find_latest_published(work_type_id, _ea_act_id())
    version = TemplateRepository.load(record)
    if edit:
        edit(version)
    created = TemplateRepository.create_version(record.work_template, version, based_on=record)
    created.status = WorkTemplateVersionStatus.PUBLISHED
    session.commit()
    return created


def _configurations(work):
    return EventConfiguration.query.join(WorkPhase).filter(WorkPhase.work_id == work.id).order_by(
        WorkPhase.sort_order, EventConfiguration.sort_order, EventConfiguration.id).all()


def _outcomes(work):
    return OutcomeConfiguration.query.filter(
        OutcomeConfiguration.event_configuration_id.in_([c.id for c in _configurations(work)])).all()


def _effects(work):
    """Each effect by where it sits and what it targets, in terms that don't change from one version to the next."""
    configurations = {c.id: c for c in _configurations(work)}
    work_phases = {p.id: p for p in WorkPhase.query.filter_by(work_id=work.id)}

    def place(configuration):
        return (work_phases[configuration.work_phase_id].sort_order, configuration.sort_order)

    signature = []
    for outcome in _outcomes(work):
        for effect in OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id):
            template_phase = TemplatePhase.query.get(effect.target_template_phase_id)
            template_event = TemplateEvent.query.get(effect.target_template_event_id)
            target = configurations.get(effect.target_event_configuration_id)
            signature.append((
                place(configurations[outcome.event_configuration_id]), outcome.sort_order, effect.sort_order,
                effect.kind, effect.params,
                work_phases[effect.target_work_phase_id].sort_order if effect.target_work_phase_id else None,
                place(target) if target else None,
                template_phase.phase_code_id if template_phase else None,
                template_event.key if template_event else None,
            ))
    return sorted(signature, key=repr)


def _flags(work):
    return [(c.name, c.repeatable, c.sets_work_start) for c in _configurations(work)]


def _rows(work):
    """Every column the backfills could change on the work's rows."""
    return (
        [(p.id, p.template_phase_id, p.day_basis, p.time_limit_kind, p.shares_previous_time_limit,
          p.requires_overage_responsibility) for p in WorkPhase.query.filter_by(work_id=work.id)],
        [(c.id, c.template_event_id, c.role, c.anchor_configuration_id, c.anchor_point, c.offset_days, c.repeatable,
          c.sets_work_start) for c in _configurations(work)],
        [(o.id, o.template_outcome_id) for o in _outcomes(work)],
        _effects(work),
    )


def test_a_saved_version_loads_back_as_it_was(session):
    """Every phase, milestone, anchor, outcome and effect is written, as the next version, based on the first."""
    record = TemplateRepository.find_latest_published(MINISTERS_DESIGNATION, _ea_act_id())

    created = TemplateRepository.create_version(record.work_template, TemplateRepository.load(record), based_on=record)

    assert (created.version, created.status, created.based_on_version_id) == (
        2, WorkTemplateVersionStatus.DRAFT, record.id)
    assert TemplateRepository.load(created) == _without_legacy(TemplateRepository.load(record))


@pytest.mark.usefixtures("v2")
def test_a_work_from_a_later_version_has_no_legacy_rows(client, auth_header, session):
    """Its milestones and outcomes trace to the later version alone, with no legacy template or actions."""
    version_two = _publish_version_two(session, PROJECT_NOTIFICATION)
    version_two_id = version_two.id
    template_events = {e.id for e in TemplateEvent.query.filter_by(template_version_id=version_two_id)}

    work = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Version two")

    assert work.template_version_id == version_two_id
    configurations = _configurations(work)
    assert {c.template_id for c in configurations} == {None}
    assert {c.template_event_id for c in configurations} <= template_events
    outcome_ids = [o.id for o in _outcomes(work)]
    assert outcome_ids and ActionConfiguration.query.filter(
        ActionConfiguration.outcome_configuration_id.in_(outcome_ids)).count() == 0


@pytest.mark.usefixtures("v2")
def test_an_unedited_copy_gives_new_works_the_same_effects(client, auth_header, session):
    """Effects from the later version's template match those version 1's works convert from their actions."""
    for template in WorkTemplate.query.filter_by(ea_act_id=_ea_act_id()).order_by(WorkTemplate.work_type_id):
        work_type_id = template.work_type_id
        from_version_one = create_work(client, auth_header, session, work_type_id, f"One {work_type_id}")
        _publish_version_two(session, work_type_id)

        from_version_two = create_work(client, auth_header, session, work_type_id, f"Two {work_type_id}")

        assert _effects(from_version_two) == _effects(from_version_one), template.name
        assert _flags(from_version_two) == _flags(from_version_one), template.name


@pytest.mark.usefixtures("v2")
def test_an_edited_effect_reaches_new_works(client, auth_header, session):
    """The work gets the effects the later version has, not version 1's."""
    def edit(version):
        _, event = next(pe for pe in version.events() if pe[1].name == "Project Notification Withdrawn")
        outcome = next(o for o in event.outcomes if o.name == "PN Submission Withdrawn")
        outcome.effects = [tpl.Effect(kind="SET_WORK_STATE", params={"work_state": "TERMINATED"})]

    _publish_version_two(session, PROJECT_NOTIFICATION, edit)

    work = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Edited")

    configuration = next(c for c in _configurations(work) if c.name == "Project Notification Withdrawn")
    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=configuration.id, name="PN Submission Withdrawn").one()
    assert [(e.kind, e.params) for e in OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id)] == [
        ("SET_WORK_STATE", {"work_state": "TERMINATED"})]


def _screening(work):
    second = phases(work)[1]
    return next(e for e in events(second) if e.name == SCREENING)


def _record_incomplete(client, auth_header, session, work):
    """Record the application review's screening decision as incomplete; return the review's sort order."""
    first, second = phases(work)[:2]
    for milestone in (boundary(first, EventPositionEnum.START), boundary(first, EventPositionEnum.END),
                      boundary(second, EventPositionEnum.START)):
        milestone.actual_date = milestone.anticipated_date
    first.is_completed = True
    session.commit()
    screening = _screening(work)
    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=screening.event_configuration_id, name=INCOMPLETE).one()
    day = boundary(second, EventPositionEnum.START).actual_date + timedelta(days=1)
    sort_order = second.sort_order
    request = {"name": screening.name, "event_configuration_id": screening.event_configuration_id,
               "anticipated_date": screening.anticipated_date.isoformat(), "actual_date": day.isoformat(),
               "outcome_id": outcome.id}

    session.expunge_all()
    saved = client.put(f"/api/v1/milestones/events/{screening.id}?push_events=false", json=request,
                       headers=auth_header)

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    return sort_order


@pytest.mark.usefixtures("v2")
def test_an_outcome_adds_the_later_version_s_phases(client, auth_header, session):
    """An incomplete application adds the later version's phases, with the effects version 1's works get."""
    one = create_work(client, auth_header, session, MINISTERS_DESIGNATION, "Incomplete one")
    one_id = one.id
    _record_incomplete(client, auth_header, session, one)
    version_two_id = _publish_version_two(session, MINISTERS_DESIGNATION).id
    two = create_work(client, auth_header, session, MINISTERS_DESIGNATION, "Incomplete two")
    two_id = two.id

    sort_order = _record_incomplete(client, auth_header, session, two)

    added = WorkPhase.query.filter(WorkPhase.work_id == two_id, WorkPhase.sort_order > sort_order).order_by(
        WorkPhase.sort_order).limit(2).all()
    version_two_phases = {p.id for p in TemplatePhase.query.filter_by(template_version_id=version_two_id)}
    assert len(added) == 2 and {p.template_phase_id for p in added} <= version_two_phases
    added_outcomes = OutcomeConfiguration.query.join(EventConfiguration).filter(
        EventConfiguration.work_phase_id.in_([p.id for p in added])).all()
    assert OutcomeEffect.query.filter(
        OutcomeEffect.outcome_configuration_id.in_([o.id for o in added_outcomes])).count() > 0
    assert ActionConfiguration.query.filter(
        ActionConfiguration.outcome_configuration_id.in_([o.id for o in added_outcomes])).count() == 0
    assert _effects(session.get(Work, two_id)) == _effects(session.get(Work, one_id))


def _revise(client, auth_header, session, title):
    """Close a Project Notification's review, then ask for a revised submission at its decision."""
    review_id, _ = under_way(client, auth_header, session, first_of_a_pair, title)
    decision_id = close_first_of_pair(session, review_id, 50)
    decision = session.get(WorkPhase, decision_id)
    end, start = boundary(decision, EventPositionEnum.END), boundary(decision, EventPositionEnum.START)
    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=end.event_configuration_id, name="Revised PN Submission Required").one()
    work_id, request = decision.work_id, end_request(end, start.actual_date + timedelta(days=2))

    saved = save(client, auth_header, session, end.id, {**request, "outcome_id": outcome.id})

    assert saved.status_code == HTTPStatus.OK, saved.json
    session.expire_all()
    return work_id


@pytest.mark.usefixtures("v2")
def test_once_an_outcome_adds_phases_again_targets_are_on_the_latest_copies(client, auth_header, session):
    """A revised submission adds the intake, review and decision again; every target moves to the latest copy."""
    _publish_version_two(session, PROJECT_NOTIFICATION)

    work_id = _revise(client, auth_header, session, "Revised")

    regular = [p for p in phases(session.get(Work, work_id)) if p.is_active]
    latest = {}
    for phase in regular:
        latest[phase.template_phase_id] = phase.id
    effects = OutcomeEffect.query.join(OutcomeConfiguration).join(EventConfiguration).join(WorkPhase).filter(
        WorkPhase.work_id == work_id).all()
    phase_targets = [session.get(WorkPhase, e.target_work_phase_id) for e in effects if e.target_work_phase_id]
    event_targets = [session.get(EventConfiguration, e.target_event_configuration_id).work_phase
                     for e in effects if e.target_event_configuration_id]
    assert len(regular) == 6
    assert {p.id for p in phase_targets + event_targets} & {p.id for p in regular[3:]}
    assert all(p.id == latest[p.template_phase_id] for p in phase_targets + event_targets)


@pytest.mark.usefixtures("v2")
def test_a_target_in_a_hidden_phase_the_outcome_adds_waits_for_that_phase(client, auth_header, session):
    """Not the hidden copy every work has: the copy the outcome adds, once it's written."""
    def edit(version):
        _, screening = next(pe for pe in version.events() if pe[1].name == SCREENING)
        development = next(p for p in version.phases if p.name == "Minister's Designation Application Development")
        target = next(e for e in development.events if e.name == "Additional Information Submission")
        next(o for o in screening.outcomes if o.name == INCOMPLETE).effects.append(
            tpl.Effect(kind="SKIP_EVENTS", target_event_key=target.key))

    version_two_id = _publish_version_two(session, MINISTERS_DESIGNATION, edit).id
    work = create_work(client, auth_header, session, MINISTERS_DESIGNATION, "Hidden target")

    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=_screening(work).event_configuration_id, name=INCOMPLETE).one()
    skip = OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id).order_by(
        OutcomeEffect.sort_order.desc()).first()
    target = TemplateEvent.query.join(TemplatePhase).filter(
        TemplateEvent.template_version_id == version_two_id, TemplateEvent.name == "Additional Information Submission",
        TemplatePhase.name == "Minister's Designation Application Development").one()
    assert (skip.kind, skip.target_event_configuration_id, skip.target_template_event_id) == (
        "SKIP_EVENTS", None, target.id)


def _delegate(client, auth_header, session, work_id, phase_index, outcome_name):
    """Record the phase's Delegation of PN Decision the day after the phase starts, with this outcome."""
    phase = phases(session.get(Work, work_id))[phase_index]
    configuration = EventConfiguration.query.filter_by(work_phase_id=phase.id, name="Delegation of PN Decision").one()
    outcome = OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id, name=outcome_name).one()
    day = boundary(phase, EventPositionEnum.START).anticipated_date + timedelta(days=1)
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": day.isoformat(), "actual_date": day.isoformat(), "number_of_days": 0,
               "outcome_id": outcome.id}
    phase_id = phase.id
    session.expunge_all()
    added = client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=false", json=request,
                        headers=auth_header)
    session.expire_all()
    return added


@pytest.mark.usefixtures("v2")
def test_an_effect_aimed_at_a_skipped_phase_is_dropped_as_on_version_1(client, auth_header, session):
    """Once the CEAO's decision skips the Notification Decision, no effect still aims at that phase."""
    factory_staff_model()
    one_id = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Skipped one").id
    assert _delegate(client, auth_header, session, one_id, 0, "CEAO's Decision").status_code == HTTPStatus.CREATED
    _publish_version_two(session, PROJECT_NOTIFICATION)
    two_id = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Skipped two").id

    added = _delegate(client, auth_header, session, two_id, 0, "CEAO's Decision")

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert _effects(session.get(Work, two_id)) == _effects(session.get(Work, one_id))


@pytest.mark.usefixtures("v2")
def test_an_effect_aimed_at_a_skipped_phase_does_not_run(client, auth_header, session):
    """A milestone in a skipped phase gets no occurrence from a later outcome."""
    def edit(version):
        review, decision = (next(p for p in version.phases if p.name == name)
                            for name in ("Notification Review", "Notification Decision"))
        target = next(e for e in decision.events if e.name == "Additional Information Submission")
        delegation = next(e for e in review.events if e.name == "Delegation of PN Decision")
        next(o for o in delegation.outcomes if o.name == "Minister's Decision").effects = [
            tpl.Effect(kind="ADD_OCCURRENCE", target_event_key=target.key, params={"offset_days": 1})]

    factory_staff_model()
    _publish_version_two(session, PROJECT_NOTIFICATION, edit)
    work_id = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Skipped target").id
    decision_id = phases(session.get(Work, work_id))[2].id
    assert _delegate(client, auth_header, session, work_id, 0, "CEAO's Decision").status_code == HTTPStatus.CREATED
    before = EventConfiguration.query.filter_by(work_phase_id=decision_id).count()

    added = _delegate(client, auth_header, session, work_id, 1, "Minister's Decision")

    assert added.status_code == HTTPStatus.CREATED, added.json
    assert EventConfiguration.query.filter_by(work_phase_id=decision_id).count() == before


@pytest.mark.usefixtures("v2")
def test_whether_an_outcome_completes_the_work_comes_from_its_effects(client, auth_header, session):
    """With no legacy actions, the effects say which outcomes complete the work and which add a phase."""
    _publish_version_two(session, MINISTERS_DESIGNATION)
    work = create_work(client, auth_header, session, MINISTERS_DESIGNATION, "Completes")
    screening = _screening(work)
    incomplete = OutcomeConfiguration.query.filter_by(
        event_configuration_id=screening.event_configuration_id, name=INCOMPLETE).one()
    completing = next(
        (configuration, effect.outcome_configuration_id)
        for configuration in _configurations(work)
        if configuration.event_position != EventPositionEnum.END
        for outcome in OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id)
        for effect in OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id, kind="SET_WORK_STATE")
        if effect.params.get("work_state") in COMPLETING_STATES
    )

    assert EventService._outcome_adds_a_phase(screening.event_configuration_id, incomplete.id)
    configuration, outcome_id = completing
    assert EventService._completes_work(configuration, session.get(WorkPhase, configuration.work_phase_id), outcome_id)


def _outcome_effects(configuration):
    return {
        (outcome.sort_order, outcome.name): [
            (e.sort_order, e.kind, e.params, e.target_work_phase_id, e.target_event_configuration_id,
             e.target_template_phase_id, e.target_template_event_id)
            for e in OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id).order_by(
                OutcomeEffect.sort_order)]
        for outcome in OutcomeConfiguration.query.filter_by(event_configuration_id=configuration.id)
    }


@pytest.mark.usefixtures("v2")
def test_an_occurrence_s_outcomes_keep_their_effects(client, auth_header, session):
    """A milestone an outcome adds again gets the effects its outcomes have."""
    factory_staff_model()
    _publish_version_two(session, PROJECT_NOTIFICATION)
    work = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Occurrences")
    configuration = next(c for c in _configurations(work) if c.name == "Delegation of PN Decision")
    outcome = OutcomeConfiguration.query.filter_by(
        event_configuration_id=configuration.id, name="CEAO's Decision").one()
    targets = {
        e.target_event_configuration_id: _outcome_effects(
            session.get(EventConfiguration, e.target_event_configuration_id))
        for e in OutcomeEffect.query.filter_by(outcome_configuration_id=outcome.id, kind="ADD_OCCURRENCE")
    }
    names = {target: session.get(EventConfiguration, target).name for target in targets}
    day = boundary(phases(work)[0], EventPositionEnum.START).anticipated_date + timedelta(days=1)
    request = {"name": configuration.name, "event_configuration_id": configuration.id,
               "anticipated_date": day.isoformat(), "actual_date": day.isoformat(), "number_of_days": 0,
               "outcome_id": outcome.id}
    phase_id, last_id = configuration.work_phase_id, db.session.query(sa.func.max(EventConfiguration.id)).scalar()

    session.expunge_all()
    added = client.post(f"/api/v1/milestones/workphases/{phase_id}/events?push_events=false", json=request,
                        headers=auth_header)

    assert added.status_code == HTTPStatus.CREATED, added.json
    session.expire_all()
    assert any(effects for effects in targets.values() for effects in effects.values())
    for target, effects in targets.items():
        original = session.get(EventConfiguration, target)
        [copy] = EventConfiguration.query.filter(
            EventConfiguration.name == names[target], EventConfiguration.id > last_id,
            EventConfiguration.work_phase_id == original.work_phase_id).all()
        assert _outcome_effects(copy) == effects, names[target]


@pytest.mark.usefixtures("v2")
def test_the_backfills_leave_a_later_version_s_work_alone(client, auth_header, session):
    """Its settings and effects come from its version, so neither backfill changes them."""
    _publish_version_two(session, PROJECT_NOTIFICATION)
    work = create_work(client, auth_header, session, PROJECT_NOTIFICATION, "Backfilled")
    before = _rows(work)

    backfill_work(work.id)
    backfill_settings(session.connection())
    backfill_effects(session.connection())
    session.expire_all()

    assert _rows(work) == before
