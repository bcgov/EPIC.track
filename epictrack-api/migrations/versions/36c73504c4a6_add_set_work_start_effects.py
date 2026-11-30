"""Add the SET_WORK_START outcome effect to version 1 and to every work

v1's LockWorkStartDate action sets the work's start only for the outcome it's on, so it becomes that outcome's
first effect, with the action's start_at as its offset_days.

Revision ID: 36c73504c4a6
Revises: 91a696b6de4c
Create Date: 2026-11-30 16:00:00.000000

"""
import logging
from collections import Counter

import sqlalchemy as sa
from alembic import op

from api.workplan.work_effects import backfill_effects


# revision identifiers, used by Alembic.
revision = '36c73504c4a6'
down_revision = '91a696b6de4c'
branch_labels = None
depends_on = None

logger = logging.getLogger('alembic.runtime.migration')

# Template outcomes whose legacy outcome (same milestone, same name) locks the work's start.
LOCKING_OUTCOMES = """
    SELECT DISTINCT template_outcome.id,
           COALESCE(NULLIF(action.additional_params->>'start_at', ''), '0')::int AS offset_days
    FROM template_outcomes template_outcome
    JOIN template_events template_event ON template_event.id = template_outcome.template_event_id
    JOIN outcome_templates legacy ON legacy.event_template_id = template_event.legacy_event_template_id
        AND legacy.name = template_outcome.name AND legacy.is_active
    JOIN action_templates action ON action.outcome_id = legacy.id AND action.is_active
    JOIN actions ON actions.id = action.action_id AND actions.name = 'LockWorkStartDate'
    WHERE NOT EXISTS (
        SELECT 1 FROM template_outcome_effects effect
        WHERE effect.template_outcome_id = template_outcome.id AND effect.kind = 'SET_WORK_START')
"""


def upgrade():
    connection = op.get_bind()
    added = add_template_effects(connection)
    logger.info('SET_WORK_START added to %s template outcomes', added)
    issues = backfill_effects(connection)
    logger.info('Outcome effects backfilled; issues by kind: %s', dict(Counter(issue.issue for issue in issues)))


def add_template_effects(connection) -> int:
    """Put SET_WORK_START first in each template outcome that locked the work's start, as the converter does."""
    rows = connection.execute(sa.text(LOCKING_OUTCOMES)).all()
    for row in rows:
        connection.execute(
            sa.text('UPDATE template_outcome_effects SET sort_order = sort_order + 1 WHERE template_outcome_id = :id'),
            {'id': row.id},
        )
        connection.execute(
            sa.text(
                "INSERT INTO template_outcome_effects (template_outcome_id, sort_order, kind, params, created_by)"
                " VALUES (:id, 1, 'SET_WORK_START', CAST(:params AS jsonb), 'system')"
            ),
            {'id': row.id, 'params': f'{{"offset_days": {row.offset_days}}}'},
        )
    return len(rows)


def downgrade():
    for table, outcome in (('outcome_effects', 'outcome_configuration_id'),
                           ('template_outcome_effects', 'template_outcome_id')):
        op.execute(
            f"UPDATE {table} later SET sort_order = later.sort_order - 1 FROM {table} effect"
            f" WHERE effect.kind = 'SET_WORK_START' AND effect.{outcome} = later.{outcome}"
            " AND later.sort_order > effect.sort_order"
        )
        op.execute(f"DELETE FROM {table} WHERE kind = 'SET_WORK_START'")
