from datetime import UTC, datetime
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts.rage_migration.panel_only_delivery import check_user, inspect_candidates, native_hwid_enabled
from scripts.rage_migration.plan import Conflict


def example():
    row = dict(
        id=19,
        telegram=101,
        hwid=3,
        quota=0,
        end='2035-02-01T10:00:00+00:00',
        code_hash=sha256(b'owned').hexdigest(),
        squad='11111111-2222-4333-8444-555555555555',
    )
    user = SimpleNamespace(
        id=19,
        telegram_id=101,
        hwid_device_limit=3,
        traffic_limit_bytes=0,
        expire_at=datetime(2035, 2, 1, 10, tzinfo=UTC),
        short_uuid='owned',
        status=SimpleNamespace(value='ACTIVE'),
        active_internal_squads=[],
        external_squad_uuid=None,
        sub_revoked_at=None,
        username='example',
        trojan_password='one',
        vless_uuid='two',
        ss_password='three',
        traffic_limit_strategy='NO_RESET',
    )
    return row, user


def test_repeated_targeted_membership_keeps_original_identity():
    row, user = example()
    before, member = check_user(user, row)
    assert not member
    user.active_internal_squads = [{'uuid': row['squad']}]
    assert check_user(user, row) == (before, True)
    user.vless_uuid = 'changed'
    assert check_user(user, row)[0] != before
    user.active_internal_squads.append({'uuid': 'another'})
    with pytest.raises(Conflict):
        check_user(user, row)


@pytest.mark.parametrize(
    'attr,value', [('id', 21), ('telegram_id', 203), ('short_uuid', 'changed'), ('hwid_device_limit', 0)]
)
def test_wrong_owner_or_limits_stops_reconciliation(attr, value):
    row, user = example()
    setattr(user, attr, value)
    with pytest.raises(Conflict):
        check_user(user, row)


async def test_numerical_cap_with_disabled_hwid_never_authorizes_assignment(monkeypatch):
    row, user = example()
    api = AsyncMock()
    api.get_internal_squad_by_uuid.return_value = SimpleNamespace(name='Rage Standard')
    api.get_internal_squad_accessible_nodes.return_value = [1]
    api.get_user_by_id.return_value = user
    api._make_request.return_value = {'response': {'hwidSettings': {'enabled': False}}}
    ctx = AsyncMock()
    ctx.__aenter__.return_value = api
    monkeypatch.setattr(
        'scripts.rage_migration.panel_only_delivery.RemnaWaveService',
        lambda: SimpleNamespace(get_api_client=lambda: ctx),
    )
    fingerprints, counts = await inspect_candidates([row], 'Rage Standard')
    assert len(fingerprints) == 1
    assert counts == {'native_limit_unverified': 1, 'without_group': 1}
    api.add_many_users_to_internal_squad.assert_not_awaited()


async def test_disabled_external_override_is_respected():
    _, user = example()
    user.external_squad_uuid = 'external'
    api = AsyncMock()
    api.get_external_squad_by_uuid.return_value = SimpleNamespace(hwid_settings={'enabled': False})
    assert not await native_hwid_enabled(api, user, True)
