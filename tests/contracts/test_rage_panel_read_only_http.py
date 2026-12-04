"""Exercise the native HTTP client against a loopback-only panel double."""

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from app.config import settings
from app.external.remnawave_api import RemnaWaveAPI, RemnaWaveAPIError


async def test_lookup_and_stream_preserve_existing_identity(monkeypatch):
    monkeypatch.setattr(settings, 'REMNAWAVE_READ_ONLY', True)
    source = {
        'id': 42,
        'shortUuid': 'synthetic-code',
        'username': 'fixture',
        'expireAt': '2030-07-01T10:20:30.123Z',
        'createdAt': '2025-01-01T00:00:00Z',
        'updatedAt': '2025-06-01T00:00:00Z',
        'hwidDeviceLimit': 2,
        'status': 'ACTIVE',
        'subscriptionUrl': 'https://example.invalid/api/sub/synthetic-code',
    }
    received = []
    paths = {
        '/api/system/metadata': {'version': '3.4.4'},
        '/api/users/42': source,
        '/api/users/by-short-uuid/synthetic-code': source,
        '/api/users/stream': {'users': [source], 'nextCursor': None, 'hasMore': False},
    }

    async def handler(request):
        received.append((request.method, request.path))
        if request.method != 'GET' or request.path not in paths:
            raise web.HTTPNotFound
        return web.json_response({'response': paths[request.path]})

    app = web.Application()
    app.router.add_route('*', '/{path:.*}', handler)
    async with TestServer(app, host='127.0.0.1') as server:
        async with RemnaWaveAPI(str(server.make_url('/')), 'synthetic') as client:
            assert (await client.get_system_metadata())['version'] == '3.4.4'
            by_id = await client.get_user_by_id(42)
            by_code = await client.get_user_by_short_uuid('synthetic-code')
            page = await client.get_all_users_page_stream()
            for user in (by_id, by_code, *page['users']):
                assert (user.id, user.short_uuid, user.subscription_url) == (
                    42,
                    'synthetic-code',
                    source['subscriptionUrl'],
                )
                assert user.expire_at.microsecond == 123000
            assert await client.get_user_by_id(43) is None
            with pytest.raises(RemnaWaveAPIError, match='read-only'):
                await client.disable_user(42)
    assert received == [('GET', path) for path in [*paths, '/api/users/43']]
