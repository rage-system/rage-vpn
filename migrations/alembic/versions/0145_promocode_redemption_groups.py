"""Allow one promo code per user across the current members of a redemption group."""

import sqlalchemy as sa
from alembic import op


revision = '0145'
down_revision = '0144'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'promocode_redemption_groups',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(64), nullable=False, unique=True),
    )
    with op.batch_alter_table('promocodes') as batch:
        batch.add_column(sa.Column('redemption_group_id', sa.Integer(), nullable=True))
        batch.create_foreign_key(
            'fk_promocodes_redemption_group',
            'promocode_redemption_groups',
            ['redemption_group_id'],
            ['id'],
            ondelete='SET NULL',
        )
        batch.create_index('ix_promocodes_redemption_group_id', ['redemption_group_id'])


def downgrade():
    with op.batch_alter_table('promocodes') as batch:
        batch.drop_index('ix_promocodes_redemption_group_id')
        batch.drop_constraint('fk_promocodes_redemption_group', type_='foreignkey')
        batch.drop_column('redemption_group_id')
    op.drop_table('promocode_redemption_groups')
