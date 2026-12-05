from datetime import UTC, datetime

import pytest

from scripts.rage_migration.plan import Conflict, profile_evidence


def binding(pid, role='profile', revoked=None):
    return {'remna_user_id': pid, 'role': role, 'revoked_at': revoked, 'id': 42, 'user_id': 3}


def panel(pid):
    return {
        'id': pid,
        'short_uuid': f'device-{pid}',
        'expiry': datetime(2030, 1, 1, tzinfo=UTC),
        'status': 'ACTIVE',
        'telegram_id': None,
        'squads': ['test-squad'],
        'hwid_device_limit': 0,
    }


def test_link_roles_and_revocation_survive_independently_of_billing_owner():
    user = {'id': 8, 'telegram_id': 101}
    revoked = datetime(2026, 12, 4, tzinfo=UTC)
    seen = set()
    rows = [
        profile_evidence(binding(22), panel(22), user, seen, {11}),
        profile_evidence(binding(23, 'recovery', revoked), panel(23), user, seen, {11}),
    ]
    assert [(r['short_uuid'], r['role'], r['revoked_at']) for r in rows] == [
        ('device-22', 'profile', None),
        ('device-23', 'recovery', revoked),
    ]
    assert all(r['target_user'] == user['id'] and r['hwid_device_limit'] == 0 for r in rows)


@pytest.mark.parametrize('bad', ['missing', 'id', 'owner', 'duplicate', 'telegram', 'code'])
def test_ambiguous_or_unverified_profile_stops_import(bad):
    p = panel(22)
    if bad == 'telegram':
        p['telegram_id'] = 202
    if bad == 'id':
        p['id'] = 23
    if bad == 'code':
        p['short_uuid'] = 'bad/code'
    with pytest.raises(Conflict):
        profile_evidence(
            binding(22),
            None if bad == 'missing' else p,
            {'id': 8, 'telegram_id': 101},
            {22} if bad == 'duplicate' else set(),
            {22} if bad == 'owner' else {11},
        )
