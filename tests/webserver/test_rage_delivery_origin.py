from contextlib import asynccontextmanager

import httpx
import pytest

from app.webserver import rage_delivery as origin


@pytest.mark.parametrize(
    'code,expected,managed',
    [('own', 204, '1'), ('full', 403, None), ('held', 404, None), ('other', 204, '0'), ('broken', 503, None)],
)
async def test_origin_enforces_proxy_auth_and_preserves_provider_outcomes(monkeypatch, code, expected, managed):
    secret = 't' * 40

    @asynccontextmanager
    async def session():
        yield None

    async def resolve(db, api, key, hwid, metadata):
        assert metadata == {'deviceModel': 'Pixel 9', 'platform': 'Android', 'client': 'Happ'}
        assert hwid == 'phone'
        if key == 'other':
            raise origin.Unmanaged
        if key == 'full':
            raise origin.LimitReached
        if key == 'held':
            raise origin.Unavailable
        if key == 'broken':
            raise TimeoutError
        return 'owner'

    monkeypatch.setattr(origin.settings, 'RAGE_DELIVERY_PROXY_TOKEN', secret)
    monkeypatch.setattr(origin, 'AsyncSessionLocal', session)
    monkeypatch.setattr(
        origin, 'RemnaWaveService', lambda: type('API', (), {'get_api_client': staticmethod(session)})()
    )
    monkeypatch.setattr(origin, 'resolve_delivery', resolve)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=origin.create_origin_app()), base_url='http://test'
    ) as client:
        path = '/internal/rage/delivery'
        assert (await client.get(path)).status_code == 403
        headers = {'X-Rage-Auth': secret, 'X-Rage-Code': code, 'X-Hwid': 'phone', 'X-Rage-Passthrough': '1'}
        headers.update({'X-Device-Model': 'Pixel 9', 'X-Device-OS': 'Android', 'User-Agent': 'Happ/3'})
        res = await client.get(path, headers=headers)
        assert res.status_code == expected and res.headers.get('X-Rage-Managed') == managed
        assert 'no-store' in res.headers['Cache-Control']
        if code == 'other':
            assert res.headers['X-Rage-Target'] == '/api/sub/other'
            headers['X-Rage-Passthrough'] = '0'
            assert (await client.get(path, headers=headers)).status_code == 404
        if code == 'own':
            assert res.headers['X-Rage-Target'] == '/api/sub/owner'
