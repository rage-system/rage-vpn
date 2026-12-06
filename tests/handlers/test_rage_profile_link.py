from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from app.config import settings
from app.handlers.rage import screens
from app.services.rage_profile_link import held_profile_link
from app.services.remnawave_service import RemnaWaveService
from tests.handlers.test_rage_navigation import account


@pytest.mark.parametrize(
    'case',
    [
        'valid',
        'revoked',
        'expired',
        'other_user',
        'owner_code',
        'profile_name',
        'profile_owner',
        'no_group',
        'profile_expired',
        'rotated',
        'recovery',
        'unavailable',
        'old_code_absent',
    ],
)
async def test_display_verified_primary_profile(monkeypatch, case):
    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
    user, _ = account('expired' if case == 'expired' else 'active')
    sub = user.subscription
    user.remnawave_id = sub.remnawave_id
    sub.imported_panel_identity.update(id=sub.remnawave_id, delivery=False, sync=False)
    device = 'aaaa0000-0000-4000-8000-000000000033'
    binding = {'id': device, 'role': 'profile', 'remna_user_id': 133, 'revoked_at': None}
    now = datetime.now(UTC)
    owner = SimpleNamespace(
        id=sub.remnawave_id,
        telegram_id=user.telegram_id,
        status=SimpleNamespace(value='ACTIVE'),
        short_uuid=sub.remnawave_short_uuid,
        expire_at=now + timedelta(days=5),
    )
    profile = SimpleNamespace(
        id=133,
        telegram_id=None,
        status=owner.status,
        short_uuid='old-profile',
        expire_at=owner.expire_at,
        active_internal_squads=[{'uuid': 'group'}],
        username='rg_' + UUID(device).hex,
    )
    if case == 'revoked':
        binding['revoked_at'] = now.isoformat()
    elif case == 'other_user':
        owner.telegram_id = 998
    elif case == 'owner_code':
        owner.short_uuid = 'different'
    elif case == 'profile_name':
        profile.username = 'different'
    elif case == 'profile_owner':
        profile.telegram_id = 998
    elif case == 'no_group':
        profile.active_internal_squads = []
    elif case == 'profile_expired':
        profile.expire_at = now - timedelta(seconds=1)
    elif case == 'rotated':
        binding['short_uuid'] = 'different'
    elif case == 'recovery':
        binding['role'] = 'recovery'
    if case == 'valid':
        binding['short_uuid'] = profile.short_uuid
    api = SimpleNamespace(
        get_user_by_id=AsyncMock(side_effect=[owner, profile] if case != 'unavailable' else TimeoutError())
    )

    @asynccontextmanager
    async def client(self):
        yield api

    monkeypatch.setattr(RemnaWaveService, 'get_api_client', client)
    result = Mock()
    result.mappings.return_value.all.return_value = [{'device': device, 'binding': binding}]
    db = SimpleNamespace(execute=AsyncMock(return_value=result))
    url = await held_profile_link(db, user)
    if case not in ('valid', 'old_code_absent'):
        assert url is None
        return
    assert url == f'{settings.RAGE_SUBSCRIPTION_ORIGIN}/api/sub/old-profile'
    cabinet = screens.cabinet(user, 0, 0, 0, profile_link=url)
    assert url in cabinet.text and cabinet.rows[0][0].copy_text.text == url
    guide = screens.connection('ob:guide:ios:incy', sub, profile_link=url)
    assert url in guide.text and any(b.copy_text and b.copy_text.text == url for row in guide.rows for b in row)
    assert not screens.renewable(user) and screens.active_link(sub) is None
    assert not sub.imported_panel_identity['delivery'] and not sub.imported_panel_identity['sync']
