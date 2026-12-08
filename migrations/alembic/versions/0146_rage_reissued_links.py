"""Reconcile enrolled Rage URLs after a confirmed subscription reissue."""

from alembic import op
from sqlalchemy import text


revision = '0146'
down_revision = '0145'
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    if db.dialect.name != 'postgresql' or not db.scalar(text("SELECT to_regclass('rage_delivery.aliases')")):
        return

    db.execute(text('ALTER TABLE rage_delivery.aliases DROP CONSTRAINT IF EXISTS aliases_panel_id_key'))
    db.execute(text('''CREATE UNIQUE INDEX IF NOT EXISTS rage_delivery_enabled_panel
                       ON rage_delivery.aliases(panel_id) WHERE enabled'''))
    # Only repair completed reissues whose stored URL, owner and enrollment agree.
    candidates = db.execute(text("""
        SELECT s.id, s.remnawave_id, encode(sha256(convert_to(s.remnawave_short_uuid,'UTF8')), 'hex') AS code_hash
        FROM subscriptions s JOIN users u ON u.id=s.user_id
        JOIN rage_delivery.aliases old ON old.subscription_id=s.id AND old.panel_id=s.remnawave_id
          AND old.enabled AND old.code_hash=encode(sha256(convert_to(s.imported_panel_identity->>'short_uuid','UTF8')), 'hex')
        WHERE s.last_revoke_at IS NOT NULL AND u.remnawave_id=s.remnawave_id AND u.telegram_id IS NOT NULL
          AND s.imported_panel_identity->>'id'=s.remnawave_id::text
          AND s.imported_panel_identity::jsonb @> jsonb_build_object('delivery',true,'sync',true,'review_expiry',false)
          AND s.imported_panel_identity->>'short_uuid' <> s.remnawave_short_uuid
          AND s.remnawave_short_uuid ~ '^[A-Za-z0-9_-]{1,128}$'
          AND s.subscription_url='https://sub.vpnrage.ru/api/sub/' || s.remnawave_short_uuid
          AND EXISTS (SELECT FROM rage_delivery.aliases a WHERE a.subscription_id=s.id AND a.enabled
            AND a.code_hash=encode(sha256(convert_to(s.imported_panel_identity->>'public_code','UTF8')), 'hex'))
          AND NOT EXISTS (SELECT FROM rage_delivery.aliases a
            WHERE a.code_hash=encode(sha256(convert_to(s.remnawave_short_uuid,'UTF8')), 'hex'))
          AND NOT EXISTS (SELECT FROM rage_delivery.guards g WHERE g.subscription_id=s.id
            OR g.code_hash=encode(sha256(convert_to(s.remnawave_short_uuid,'UTF8')), 'hex'))
          AND NOT EXISTS (SELECT FROM subscriptions other WHERE other.id<>s.id
            AND other.remnawave_short_uuid=s.remnawave_short_uuid)
        FOR UPDATE OF s
    """)).mappings().all()
    for row in candidates:
        db.execute(text('UPDATE rage_delivery.aliases SET enabled=false WHERE subscription_id=:id AND enabled'), row)
        db.execute(text('INSERT INTO rage_delivery.aliases VALUES (:code_hash,:id,:remnawave_id,true)'), row)
        db.execute(text('DELETE FROM rage_delivery.pending_devices WHERE subscription_id=:id'), row)
        db.execute(text("""
            UPDATE subscriptions SET imported_panel_identity=(imported_panel_identity::jsonb ||
                jsonb_build_object('short_uuid',remnawave_short_uuid,'public_code',remnawave_short_uuid))::json
            WHERE id=:id
        """), row)


def downgrade():
    # A downgrade cannot restore revoked panel credentials or safely re-enable historical links.
    pass
