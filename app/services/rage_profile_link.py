"""Read-only Telegram display of a migrated owner's existing primary device profile."""

from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy import text

from app.config import settings
from app.services.rage_delivery import CODE
from app.services.remnawave_service import RemnaWaveService


logger = structlog.get_logger(__name__)

# Legacy imports have no short code on panel.profile. They do retain both
# the device UUID used in its immutable runtime username and the panel row ID.
_PROFILES = text("""
    SELECT f.source_key AS device, f.data::jsonb AS binding
    FROM rage_import.facts u
    JOIN rage_import.facts f ON f.data::jsonb->>'user_id' = u.source_key
    WHERE u.kind = 'user' AND u.data::jsonb->>'id' = :user_id
      AND f.kind = 'panel.profile' AND f.data::jsonb->>'revoked_at' IS NULL
    ORDER BY (f.data::jsonb->>'remna_user_id')::bigint
""")


async def held_profile_link(db, user):
    sub = user.subscription
    pin = sub.imported_panel_identity if sub else None
    if not (
        settings.RAGE_CHAT_NAVIGATION
        and user.status == 'active'
        and isinstance(pin, dict)
        and pin.get('delivery') is False
        and sub.actual_status in {'active', 'trial'}
        and user.telegram_id
        and user.remnawave_id
        and user.id == sub.user_id
        and user.remnawave_id == sub.remnawave_id == pin.get('id')
        and sub.remnawave_short_uuid == pin.get('short_uuid')
        and CODE.fullmatch(sub.remnawave_short_uuid or '')
    ):
        return None

    try:
        rows = (await db.execute(_PROFILES, {'user_id': str(user.id)})).mappings().all()
        if not rows:
            return None
        async with RemnaWaveService().get_api_client() as api:
            owner = await api.get_user_by_id(sub.remnawave_id, enrich_happ_links=False)
            if not (
                owner
                and owner.id == sub.remnawave_id
                and owner.telegram_id == user.telegram_id
                and owner.short_uuid == sub.remnawave_short_uuid
                and owner.status.value == 'ACTIVE'
                and owner.expire_at > datetime.now(UTC)
            ):
                return None
            for row in rows:
                binding = row['binding']
                pid = binding['remna_user_id']
                if (
                    pid == owner.id
                    or binding.get('role') != 'profile'
                    or binding.get('revoked_at')
                    or binding.get('id') != row['device']
                    or binding.get('target_user', user.id) != user.id
                ):
                    continue
                profile = await api.get_user_by_id(pid, enrich_happ_links=False)
                if (
                    profile
                    and profile.id == pid
                    and profile.telegram_id in (None, user.telegram_id)
                    and profile.username == 'rg_' + UUID(row['device']).hex
                    and profile.status.value == 'ACTIVE'
                    and profile.expire_at > datetime.now(UTC)
                    and profile.active_internal_squads
                    and CODE.fullmatch(profile.short_uuid or '')
                    and binding.get('short_uuid', profile.short_uuid) == profile.short_uuid
                ):
                    return f'{settings.RAGE_SUBSCRIPTION_ORIGIN}/api/sub/{profile.short_uuid}'
    except Exception as error:
        logger.warning('Rage historic profile lookup unavailable', error_type=type(error).__name__)
    return None
