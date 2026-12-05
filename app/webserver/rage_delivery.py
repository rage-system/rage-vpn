"""Private forward-auth endpoint for the subscription-page reverse proxy."""

import secrets

from fastapi import APIRouter, FastAPI, Request, Response

from app.config import settings
from app.database.database import AsyncSessionLocal
from app.services.rage_delivery import CODE, LimitReached, Unavailable, Unmanaged, resolve_delivery
from app.services.rage_device_names import header_metadata
from app.services.remnawave_service import RemnaWaveService


router = APIRouter()


@router.get('/internal/rage/delivery', include_in_schema=False)
async def delivery(request: Request):
    token = settings.RAGE_DELIVERY_PROXY_TOKEN
    denied = {'Cache-Control': 'private, no-store'}
    provided = request.headers.get('x-rage-auth', '').encode()
    if len(token) < 32 or not secrets.compare_digest(provided, token.encode()):
        return Response(status_code=403, headers=denied)
    code = request.headers.get('x-rage-code', '')
    if not CODE.fullmatch(code):
        return Response(status_code=404, headers=denied)
    try:
        async with AsyncSessionLocal() as db, RemnaWaveService().get_api_client() as api:
            key = await resolve_delivery(db, api, code, request.headers.get('x-hwid'), header_metadata(request.headers))
    except LimitReached:
        return Response(status_code=403, headers={**denied, 'x-hwid-limit-reached': 'true'})
    except Unmanaged:
        if request.headers.get('x-rage-passthrough') == '1':
            return Response(
                status_code=204, headers={**denied, 'X-Rage-Target': '/api/sub/' + code, 'X-Rage-Managed': '0'}
            )
        return Response(status_code=404, headers=denied)
    except Unavailable:
        return Response(status_code=404, headers=denied)
    except Exception:
        # Never log the personal URL, a client header, a panel response or a SQL bind value.
        return Response(status_code=503, headers=denied)
    return Response(status_code=204, headers={**denied, 'X-Rage-Target': '/api/sub/' + key, 'X-Rage-Managed': '1'})


def create_origin_app():
    """Run only the existing subscription authorization route while Telegram is offline."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    return app
