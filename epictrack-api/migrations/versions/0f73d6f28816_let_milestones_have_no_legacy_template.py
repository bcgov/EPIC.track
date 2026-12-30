"""Let a work's milestones have no legacy event template

Works created from a template version after version 1 have no legacy event template, since the builder makes
those versions. Version 1's works keep theirs, so they can still go back to v1.

Revision ID: 0f73d6f28816
Revises: 4b7e0d92c6a1
Create Date: 2026-12-29 16:00:00.000000

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '0f73d6f28816'
down_revision = '4b7e0d92c6a1'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('event_configurations', 'event_configurations_history'):
        op.alter_column(table, 'template_id', nullable=True)


def downgrade():
    # Fails while any work from a later version exists.
    for table in ('event_configurations', 'event_configurations_history'):
        op.alter_column(table, 'template_id', nullable=False)
