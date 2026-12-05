"""Client-reported display metadata for seats already verified by Remnawave."""

import re
from hashlib import sha256

import structlog
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


logger = structlog.get_logger(__name__)


CLIENTS = {
    'happ': 'Happ',
    'karing': 'Karing',
    'v2rayn': 'v2rayN',
    'v2rayng': 'v2rayNG',
    'v2raytun': 'v2RayTun',
    'v2box': 'V2Box',
    'incy': 'INCY',
    'sing-box': 'sing-box',
    'streisand': 'Streisand',
    'clash': 'Clash',
    'mihomo': 'Mihomo',
    'hiddify': 'Hiddify',
}


def clean(value):
    if not isinstance(value, str):
        return ''
    value = ' '.join(''.join(c if c.isprintable() else ' ' for c in value[:256]).split())[:48]
    return '' if value.casefold() in {'unknown', 'none', 'null', 'n/a', 'устройство', 'device'} else value


def client_name(ua):
    match = re.match(r'^([a-z0-9-]+)(?:[/ ;]|$)', (ua or '').strip(), re.IGNORECASE)
    if not match:
        return ''
    token = match[1].lower()
    return CLIENTS.get(token, 'INCY' if token.startswith('incy-') else '')


def header_metadata(headers):
    return {
        'deviceModel': clean(headers.get('x-device-model')),
        'platform': clean(headers.get('x-device-os')),
        'client': client_name(headers.get('user-agent')),
    }


async def remember(db, subscription_id, seat, metadata):
    if not metadata or not any(metadata.values()):
        return
    # A missing optional table during rollout must not interrupt an authorized VPN refresh.
    try:
        async with db.begin_nested():
            await db.execute(
                text("""
                    INSERT INTO rage_delivery.device_names AS n(subscription_id, hwid, model, platform, client)
                    VALUES (:sid, :seat, :model, :platform, :client)
                    ON CONFLICT (subscription_id, hwid) DO UPDATE SET
                        model = coalesce(excluded.model, n.model),
                        platform = coalesce(excluded.platform, n.platform),
                        client = coalesce(excluded.client, n.client)
                    WHERE (excluded.model IS NOT NULL AND excluded.model IS DISTINCT FROM n.model)
                       OR (excluded.platform IS NOT NULL AND excluded.platform IS DISTINCT FROM n.platform)
                       OR (excluded.client IS NOT NULL AND excluded.client IS DISTINCT FROM n.client)
                """),
                dict(
                    sid=subscription_id,
                    seat=seat,
                    model=metadata['deviceModel'] or None,
                    platform=metadata['platform'] or None,
                    client=metadata['client'] or None,
                ),
            )
    except SQLAlchemyError:
        logger.warning('Could not store reported device name')


async def observed_names(db, subscription_id):
    # The optional delivery schema is only installed for the managed subscription origin.
    if db.get_bind().dialect.name != 'postgresql' or not await db.scalar(
        text("SELECT to_regclass('rage_delivery.device_names') IS NOT NULL")
    ):
        return {}
    result = await db.execute(
        text('SELECT hwid, model, platform, client FROM rage_delivery.device_names WHERE subscription_id=:sid'),
        {'sid': subscription_id},
    )
    return {row.hwid: row for row in result}


def short_code(item):
    return sha256(str(item.get('hwid') or '').encode()).hexdigest()[:6].upper()


def display_name(item, alias, observed):
    model = (
        clean(alias)
        or (observed and observed.model)
        or (clean(item.get('deviceModel')) or clean(item.get('model')) or clean(item.get('name')))
    )
    platform = (observed and observed.platform) or clean(item.get('platform'))
    client = (observed and observed.client) or client_name(item.get('userAgent'))
    if model:
        return ' · '.join(dict.fromkeys(filter(None, (model, platform))))
    return f'{" · ".join(filter(None, (platform, client))) or "Модель неизвестна"} · {short_code(item)}'
