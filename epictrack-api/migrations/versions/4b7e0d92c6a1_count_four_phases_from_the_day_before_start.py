"""Count four legislated phases from the day before their START

EAO, 2026-12-15: a legislated phase that doesn't follow another legislated one counts from the day after its
initiating event, which is its Day Zero. These four start the day after that event (the IPD/EP approval, the
readiness decision, the revised application's acceptance), so their START is already day 1. Their deadlines were a
day late.

Only the templates change. `flask backfill-works` then brings each work's day basis up to date, and
`flask replan-works` its planned dates.

Revision ID: 4b7e0d92c6a1
Revises: 0fa5e7fdf8af
Create Date: 2026-12-15 13:00:00.000000

"""
import logging

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = '4b7e0d92c6a1'
down_revision = '0fa5e7fdf8af'
branch_labels = None
depends_on = None

logger = logging.getLogger('alembic.runtime.migration')

# By work type and phase name.
PHASES = (
    ("Assessment", "Early Engagement"),
    ("Assessment", "Process Planning"),
    ("Assessment", "Effects Assessment & Recommendation"),
    ("Exemption Order", "Early Engagement"),
)


def upgrade():
    op.add_column('template_phases', sa.Column('starts_after_day_zero', sa.Boolean(), nullable=False,
                                               server_default=sa.false()))
    start_after_day_zero(op.get_bind())


def start_after_day_zero(connection):
    """Mark the phases in every template version, and count their START as day 1."""
    for work_type, phase in PHASES:
        marked = connection.execute(sa.text(
            "UPDATE template_phases SET starts_after_day_zero = true, day_basis = 'ONE'"
            " FROM phase_codes code JOIN work_types work_type ON work_type.id = code.work_type_id"
            " WHERE code.id = template_phases.phase_code_id AND work_type.name = :work_type AND code.name = :phase"
            " AND template_phases.time_limit_kind = 'LEGISLATED'"), {'work_type': work_type, 'phase': phase}).rowcount
        logger.info('%s, %s: %s template phases start after Day Zero', work_type, phase, marked)


def downgrade():
    op.execute("UPDATE template_phases SET day_basis = 'ZERO' WHERE starts_after_day_zero")
    op.drop_column('template_phases', 'starts_after_day_zero')
