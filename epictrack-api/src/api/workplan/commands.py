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
"""Commands run at an environment's switch to v2, from the API pod: `FLASK_APP=manage.py flask <command>`."""
from collections import Counter
from datetime import datetime
from typing import List, Optional

import click
from flask import Flask, current_app
from flask.cli import with_appcontext

from api.models import Work, WorkPhase, db
from api.models.work import WorkStateEnum
from api.services.demi_push import send_marks
from api.utils.constants import CANADA_TIMEZONE
from api.utils.demi_marks import committed_marks
from api.workplan.core.replan import DAY_ONE_END, FOLLOWS_PREVIOUS_PHASE, PULLED_INSIDE, Replan, replan
from api.workplan.core.template import START
from api.workplan.core.work_plan import WorkPlan
from api.workplan.work_backfill import backfill_settings
from api.workplan.work_effects import backfill_effects
from api.workplan.work_plan_repository import WorkPlanRepository


def register_commands(app: Flask):
    """Add the commands to the app's `flask` CLI."""
    app.cli.add_command(replan_works)
    app.cli.add_command(backfill_works)


@click.command("replan-works")
@click.option("--apply", "apply_changes", is_flag=True, help="Save the changes. Without it, they're only shown.")
@click.option("--work-ids", default="", help="Only these works, comma-separated.")
@with_appcontext
def replan_works(apply_changes: bool, work_ids: str):
    """Re-plan running works' planned dates to v2's rules, by Lead; save the output of a run with --apply."""
    today = datetime.now(CANADA_TIMEZONE).date()
    totals = Counter()
    lead = None
    for work in _works(_ids(work_ids)):
        if work.work_lead.full_name != lead:
            lead = work.work_lead.full_name
            click.echo(f"\nLead: {lead}")
        plan = WorkPlanRepository.load(work.id)
        result = replan(plan, today)
        totals["works"] += 1
        if result.refused:
            totals["left"] += 1
            click.echo(f"  Work {work.id} {work.title}: left for the Lead. {result.refused}")
            continue
        if not _changed(result):
            _echo_notes(work, result, header=True)
            continue
        totals["replanned"] += 1
        click.echo(f"  Work {work.id} {work.title}")
        _echo_changes(work, plan, result, totals)
        _echo_notes(work, result, header=False)
        if apply_changes:
            _save(current_app, work.id, result)
    click.echo(
        f"\n{'Saved' if apply_changes else 'Preview, nothing saved'}: {totals['works']} works, "
        f"{totals['replanned']} re-planned, {totals['left']} left for the Leads. "
        f"{totals[DAY_ONE_END]} Day One ENDs, {totals['boundaries']} phase starts sequenced, "
        f"{totals[PULLED_INSIDE]} milestones pulled inside, {totals['milestones']} milestones and "
        f"{totals['calendar']} calendar entries in all, {totals['phases']} phase dates rewritten.")


@click.command("backfill-works")
@with_appcontext
def backfill_works():
    """Bring each work's v2 settings, then its outcome effects, up to date. Both can be run again safely.

    A work from a later template version is skipped: it takes both from its version.
    """
    connection = db.session.connection()
    settings = backfill_settings(connection)
    effects = backfill_effects(connection)
    db.session.commit()
    click.echo(f"Backfilled: {len(settings)} settings issues, {len(effects)} outcome effect issues.")


def _ids(work_ids: str) -> Optional[List[int]]:
    return [int(work_id) for work_id in work_ids.split(",") if work_id.strip()] or None


def _works(work_ids: Optional[List[int]]) -> List[Work]:
    query = Work.query.filter(Work.work_state == WorkStateEnum.IN_PROGRESS, Work.is_deleted.is_(False))
    if work_ids:
        query = query.filter(Work.id.in_(work_ids))
    return sorted(query, key=lambda work: (work.work_lead.full_name, work.id))


def _changed(result: Replan) -> bool:
    changes = result.changes
    return bool(changes.milestones or changes.phases or changes.calendar)


def _echo_changes(work: Work, plan: WorkPlan, result: Replan, totals: Counter):
    names = {phase.id: phase.name for phase in WorkPhase.query.filter_by(work_id=work.id)}
    changes = result.changes
    for phase in plan.phases:
        moved = sorted((key for key in phase.milestone_ids if "anticipated" in changes.milestones.get(key, {})),
                       key=lambda key: plan.milestones[key].anticipated)
        if not moved:
            continue
        click.echo(f"    {names[phase.id]}")
        for key in moved:
            milestone, reasons = plan.milestones[key], result.reasons.get(key, [])
            click.echo(f"      {milestone.name}: {milestone.anticipated} -> {changes.milestones[key]['anticipated']}"
                       f" ({'; '.join(reasons)})")
            totals["milestones"] += 1
            for reason in reasons:
                totals[reason] += 1
            if milestone.position == START and FOLLOWS_PREVIOUS_PHASE in reasons:
                totals["boundaries"] += 1
    totals["calendar"] += len(changes.calendar)
    totals["phases"] += len(changes.phases)
    if changes.calendar or changes.phases:
        click.echo(f"    and {len(changes.calendar)} calendar entries re-dated, "
                   f"{len(changes.phases)} phases' stored dates rewritten from their START and END")


def _echo_notes(work: Work, result: Replan, header: bool):
    if result.notes and header:
        click.echo(f"  Work {work.id} {work.title}")
    for note in result.notes:
        click.echo(f"    Left for the Lead: {note}")


def _save(app: Flask, work_id: int, result: Replan):
    """Save one work, and send DEMI what changed, as a request would."""
    with app.test_request_context():
        WorkPlanRepository.save(work_id, result.changes)
        db.session.commit()
        marks = committed_marks()
    if marks:
        send_marks(app, marks)
