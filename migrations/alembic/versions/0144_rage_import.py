"""Preserve historical trial use, invitation codes, promo hashes and withdrawal rights."""

import sqlalchemy as sa
from alembic import op


revision = '0144'
down_revision = '0143'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('subscriptions', sa.Column('imported_panel_identity', sa.JSON()))
    op.create_table(
        'imported_device_seats',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column(
            'subscription_id', sa.Integer(), sa.ForeignKey('subscriptions.id', ondelete='CASCADE'), nullable=False
        ),
        sa.Column('slot', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('original_limit', sa.Integer(), nullable=False),
        sa.Column('original_end', sa.DateTime(timezone=True), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.UniqueConstraint('subscription_id', 'slot'),
    )
    op.add_column('users', sa.Column('imported_trial_used', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('imported_withdrawal_credit', sa.Integer(), nullable=False, server_default='0'))
    op.add_column(
        'withdrawal_requests', sa.Column('imported_reserve', sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column('users', sa.Column('imported_offer_periods', sa.JSON()))
    op.create_table(
        'imported_promo_grants',
        sa.Column('promocode_id', sa.Integer(), sa.ForeignKey('promocodes.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('saved', sa.Boolean(), nullable=False),
        sa.Column('saved_until', sa.DateTime(timezone=True)),
        sa.Column('grant_until', sa.DateTime(timezone=True)),
        sa.Column('eligible_after', sa.DateTime(timezone=True)),
    )
    with op.batch_alter_table('promocodes') as batch:
        batch.add_column(sa.Column('legacy_terms', sa.JSON()))
        batch.add_column(sa.Column('legacy_code_hash', sa.String(64)))
        batch.create_unique_constraint('uq_promocodes_legacy_hash', ['legacy_code_hash'])
    op.create_table(
        'referral_invite_aliases',
        sa.Column('code', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
    )


def downgrade():
    op.drop_column('subscriptions', 'imported_panel_identity')
    op.drop_table('imported_device_seats')
    op.drop_table('imported_promo_grants')
    op.drop_column('users', 'imported_offer_periods')
    op.drop_table('referral_invite_aliases')
    with op.batch_alter_table('promocodes') as batch:
        batch.drop_constraint('uq_promocodes_legacy_hash', type_='unique')
        batch.drop_column('legacy_code_hash')
        batch.drop_column('legacy_terms')
    op.drop_column('withdrawal_requests', 'imported_reserve')
    op.drop_column('users', 'imported_withdrawal_credit')
    op.drop_column('users', 'imported_trial_used')
