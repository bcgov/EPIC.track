"""Flag the Exemption Order's Pre-EA phase as intake

The intake names still had this phase's old name, "Pre-Application (Exemption Request)", so reports showed these
works with Show Intake Phase off. The flag is copied to template phases and to each work's phases, so all three change.

Revision ID: c3f19a7d5e28
Revises: 4b7e0d92c6a1
Create Date: 2026-12-31 15:00:00.000000

"""
import logging

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = 'c3f19a7d5e28'
down_revision = '4b7e0d92c6a1'
branch_labels = None
depends_on = None

logger = logging.getLogger('alembic.runtime.migration')

PHASE_NAME = "Pre-EA (Exemption Request)"


def upgrade():
    set_intake(op.get_bind(), True)


def downgrade():
    set_intake(op.get_bind(), False)


def set_intake(connection, is_intake):
    """Set the flag on the phase code and on every phase made from it."""
    params = {'is_intake': is_intake, 'name': PHASE_NAME}
    connection.execute(sa.text("UPDATE phase_codes SET is_intake = :is_intake WHERE name = :name"), params)
    for table, phase_code_id in (('template_phases', 'phase_code_id'), ('work_phases', 'phase_id')):
        changed = connection.execute(sa.text(
            f"UPDATE {table} SET is_intake = :is_intake"
            f" WHERE {phase_code_id} IN (SELECT id FROM phase_codes WHERE name = :name)"), params).rowcount
        logger.info('%s: %s rows set to is_intake = %s', table, changed, is_intake)
