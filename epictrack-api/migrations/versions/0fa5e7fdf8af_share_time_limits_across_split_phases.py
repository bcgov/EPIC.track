"""Share one legislated time limit across the two phases it was split into

Minister's Designation (Application Review 25 + Decision 5) and Project Notification (Notification Review 56 +
Decision 4) each split one legal time limit over two phases, and only the pair's total days count. Notification
Review had 60 days in the templates, so it gets 56 and the pair allows 60. The downgrade leaves the 56 days.

Revision ID: 0fa5e7fdf8af
Revises: 36c73504c4a6
Create Date: 2026-12-08 12:00:00.000000

"""
import logging

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = '0fa5e7fdf8af'
down_revision = '36c73504c4a6'
branch_labels = None
depends_on = None

logger = logging.getLogger('alembic.runtime.migration')

TABLES = ('template_phases', 'work_phases', 'work_phases_history')
# Phases that share the time limit of the nearest earlier legislated phase, by work type and phase name.
SHARING_PHASES = (
    ("Minister's Designation", "Minister's Designation Decision"),
    ("Project Notification", "Notification Decision"),
)
NOTIFICATION_REVIEW = ("Project Notification", "Notification Review")
TEMPLATE_DAYS, NOTIFICATION_REVIEW_DAYS = 60, 56

PHASE_CODES = """
    SELECT phase_code.id FROM phase_codes phase_code JOIN work_types work_type ON work_type.id = phase_code.work_type_id
    WHERE work_type.name = :work_type AND phase_code.name = :phase
"""


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column('shares_previous_time_limit', sa.Boolean(), nullable=False,
                                       server_default=sa.false()))
    share_time_limits(op.get_bind())


def share_time_limits(connection):
    """Mark the sharing phases in every template version and work, and give Notification Review 56 days.

    Its END template moves too, since v1 plans a new work's END from it. The CEAO's decision stays on day 60: it ends
    the review when the Decision phase is skipped, whose time limit still counts. Completed reviews get 56 as well, so
    the pair keeps the 60 they were counted against.
    """
    def codes(work_type, phase):
        return [row.id for row in connection.execute(sa.text(PHASE_CODES), {'work_type': work_type, 'phase': phase})]

    sharing = [code for work_type, phase in SHARING_PHASES for code in codes(work_type, phase)]
    for table, column, legislated in (('template_phases', 'phase_code_id', "time_limit_kind = 'LEGISLATED'"),
                                      ('work_phases', 'phase_id', 'legislated')):
        marked = connection.execute(sa.text(
            f'UPDATE {table} SET shares_previous_time_limit = true'
            f' WHERE {column} = ANY(:codes) AND {legislated} AND NOT shares_previous_time_limit'),
            {'codes': sharing}).rowcount
        logger.info('%s %s share the previous time limit', marked, table)
    reviews = {'codes': codes(*NOTIFICATION_REVIEW), 'old': TEMPLATE_DAYS, 'days': NOTIFICATION_REVIEW_DAYS}
    for table, column in (('phase_codes', 'id'), ('template_phases', 'phase_code_id')):
        connection.execute(sa.text(
            f'UPDATE {table} SET number_of_days = :days WHERE {column} = ANY(:codes) AND number_of_days = :old'), reviews)
    connection.execute(sa.text(
        "UPDATE event_templates SET start_at = CAST(:days AS varchar) WHERE phase_id = ANY(:codes)"
        " AND event_position = 'END' AND visibility <> 'HIDDEN' AND start_at = CAST(:old AS varchar)"), reviews)
    connection.execute(sa.text(
        'UPDATE template_events event SET offset_days = :days FROM template_phases phase'
        " WHERE phase.id = event.template_phase_id AND phase.phase_code_id = ANY(:codes) AND event.event_position = 'END'"
        " AND event.visibility <> 'HIDDEN' AND event.anchor_template_event_id IS NULL AND event.offset_days = :old"),
        reviews)
    works = connection.execute(sa.text(
        'UPDATE work_phases phase SET number_of_days = :days FROM works work'
        ' WHERE work.id = phase.work_id AND NOT work.is_deleted AND NOT phase.is_deleted'
        ' AND phase.phase_id = ANY(:codes) AND phase.number_of_days = :old RETURNING phase.work_id'), reviews).all()
    logger.info('Notification Review set to %s days in works %s', NOTIFICATION_REVIEW_DAYS, [row.work_id for row in works])


def downgrade():
    for table in reversed(TABLES):
        op.drop_column(table, 'shares_previous_time_limit')
