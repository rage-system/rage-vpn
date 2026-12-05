"""Проверки HTTP-клиента на локальной панели с отдельным ключом шлюза."""

from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from app.config import settings
from app.external.remnawave_api import RemnaWaveAPI, RemnaWaveAPIError
from app.services.remnawave_service import RemnaWaveService
from app.services.subscription_service import SubscriptionService


@pytest.mark.asyncio
@pytest.mark.parametrize('stage_key', [None, '', 'gate +&=%?#/'])
async def test_panel_requests_preserve_credentials_query_and_body(monkeypatch, stage_key):
    requests = []

    async def record(request):
        body = await request.json() if request.can_read_body else None
        requests.append((request.method, request.path, request.query, request.headers, body))
        if request.path.startswith('/api/sub/'):
            return web.Response(text='links', headers={'X-Hwid-Active': 'yes'})
        return web.json_response({'response': {}})

    app = web.Application()
    app.router.add_route('*', '/{path:.*}', record)
    async with TestServer(app) as panel:
        monkeypatch.setattr(settings, 'REMNAWAVE_API_URL', str(panel.make_url('/')))
        monkeypatch.setattr(settings, 'REMNAWAVE_API_KEY', 'api-token')
        monkeypatch.setattr(settings, 'REMNAWAVE_AUTH_TYPE', 'api_key')
        monkeypatch.setattr(settings, 'REMNAWAVE_API_STAGE_KEY', stage_key)
        monkeypatch.setattr(settings, 'REMNAWAVE_READ_ONLY', False)
        async with RemnaWaveService().get_api_client() as api:
            await api.get_hwid_top_users(size=5, start=10)
        async with SubscriptionService().get_api_client() as api:
            await api.restart_all_nodes(force_restart=True)
            body, headers = await api.get_public_subscription('example', user_agent='test-app')
            assert (body, headers['x-hwid-active']) == ('links', 'yes')

    assert [(method, path) for method, path, *_ in requests] == [
        ('GET', '/api/hwid/devices/top-users'),
        ('POST', '/api/nodes/actions/restart-all'),
        ('GET', '/api/sub/example'),
    ]
    for _, _, query, headers, _ in requests:
        assert query.getall('stage_key', []) == ([stage_key] if stage_key else [])
        assert headers['Authorization'] == 'Bearer api-token'
        assert headers['X-Api-Key'] == 'api-token'
    assert requests[0][2]['size'] == '5'
    assert requests[0][2]['start'] == '10'
    assert requests[1][4] == {'forceRestart': True}
    assert requests[2][3]['User-Agent'] == 'test-app'


@pytest.mark.asyncio
async def test_gate_retry_redacts_reflected_url_and_preserves_panel_error():
    queries = []
    secret = 'example+& gate'

    async def fail(request):
        queries.append(request.query.get('stage_key'))
        if len(queries) == 1:
            return web.Response(status=503)
        return web.json_response({'message': 'Invalid user', 'path': request.raw_path, 'errorCode': 'A025'}, status=400)

    app = web.Application()
    app.router.add_get('/api/system/metadata', fail)
    async with TestServer(app) as panel, RemnaWaveAPI(str(panel.make_url('/')), 'api', stage_key=secret) as api:
        with patch('app.external.remnawave_api.asyncio.sleep', new_callable=AsyncMock):
            with pytest.raises(RemnaWaveAPIError, match='Invalid user') as caught:
                await api.get_system_metadata()
    assert queries == [secret, secret]
    assert caught.value.response_data == {'message': 'Invalid user', 'errorCode': 'A025'}


@pytest.mark.asyncio
async def test_panel_redirect_does_not_send_credentials_to_another_server():
    forwarded = []

    async def capture(request):
        forwarded.append(request.raw_path)
        return web.Response(text='unexpected')

    other = web.Application()
    other.router.add_route('*', '/{path:.*}', capture)
    async with TestServer(other) as destination:

        async def redirect(request):
            raise web.HTTPTemporaryRedirect(location=str(destination.make_url(request.rel_url.path_qs)))

        app = web.Application()
        app.router.add_route('*', '/{path:.*}', redirect)
        async with TestServer(app) as panel, RemnaWaveAPI(str(panel.make_url('/')), 'api', stage_key='gate') as api:
            with pytest.raises(RemnaWaveAPIError, match='redirect'):
                await api.get_system_metadata()
            with pytest.raises(RemnaWaveAPIError, match='redirect'):
                await api.get_public_subscription('example')

    assert forwarded == []


@pytest.mark.asyncio
async def test_external_happ_receives_only_the_user_subscription_url(monkeypatch):
    received = []
    public_url = 'https://subscriber.example/sub/example'

    async def encrypt(request):
        received.append((dict(request.query), dict(request.headers), await request.json()))
        return web.json_response({'encrypted_link': 'happ://crypt5/example'})

    app = web.Application()
    app.router.add_post('/encrypt', encrypt)
    async with TestServer(app) as happ:
        monkeypatch.setattr('app.external.remnawave_api.HAPP_CRYPTO_API_URL', str(happ.make_url('/encrypt')))
        async with RemnaWaveAPI('https://panel.example', 'api', stage_key='gate') as api:
            assert await api._call_happ_crypto_api(public_url) == 'happ://crypt5/example'
    [(query, headers, payload)] = received
    assert query == {}
    assert 'Authorization' not in headers and 'X-Api-Key' not in headers
    assert payload == {'url': public_url}
