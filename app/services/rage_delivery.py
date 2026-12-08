"""Resolve a privately enrolled personal URL to its owner's native Remnawave subscription."""

import hashlib
import re
import secrets
from datetime import UTC, datetime

from sqlalchemy import text

from app.services.panel_sync.expiry import approved_panel_end
from app.services.rage_device_names import remember


CODE = re.compile(r'[A-Za-z0-9_-]{1,128}')
NATIVE_HWID = re.compile(r'RG1=[a-f0-9]{60}')
ENTITLEMENT = """
    SELECT s.id,s.remnawave_id,s.remnawave_short_uuid,s.imported_panel_identity,s.device_limit,
           u.telegram_id,s.traffic_limit_gb,s.connected_squads,s.end_date,{panel_id} AS panel_id
    FROM subscriptions s JOIN users u ON u.id=s.user_id {alias_join}
    WHERE {binding} AND u.status='active' AND u.remnawave_id=s.remnawave_id AND u.telegram_id IS NOT NULL
      AND s.status IN ('active','trial') AND s.end_date>clock_timestamp()
    FOR UPDATE OF s FOR SHARE OF u {share_alias}
"""
LOOKUP = text(
    ENTITLEMENT.format(
        panel_id='a.panel_id',
        alias_join='JOIN rage_delivery.aliases a ON a.subscription_id=s.id',
        binding='a.code_hash=:code AND a.enabled',
        share_alias=',a',
    )
)
NATIVE = text(
    ENTITLEMENT.format(
        panel_id='s.remnawave_id',
        alias_join='',
        binding="s.remnawave_short_uuid=:code AND (s.imported_panel_identity IS NULL OR s.imported_panel_identity::jsonb='null'::jsonb)",
        share_alias='',
    )
)


class Unavailable(Exception):
    """The source or entitlement is ineligible or inconsistent."""


class Unmanaged(Unavailable):
    """No migration alias and no native subscription on this bot's database."""


class LimitReached(Exception):
    """All seats belonging to this subscription are occupied."""


def code_hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


async def reserve_reissue_code(db, subscription):
    """Stage a replacement for an enrolled owner before asking the panel to rotate credentials."""
    code = secrets.token_urlsafe(12)
    params = {
        'sid': subscription.id,
        'owner': subscription.remnawave_id,
        'old': code_hash(subscription.remnawave_short_uuid),
        'new': code_hash(code),
        'public': code_hash(subscription.imported_panel_identity['public_code']),
    }
    eligible = await db.scalar(
        text("""SELECT EXISTS(SELECT FROM rage_delivery.aliases WHERE subscription_id=:sid AND enabled
                    AND panel_id=:owner AND code_hash=:old)
                AND EXISTS(SELECT FROM rage_delivery.aliases WHERE subscription_id=:sid AND enabled AND code_hash=:public)
                AND NOT EXISTS(SELECT FROM rage_delivery.guards WHERE subscription_id=:sid OR code_hash=:new)"""),
        params,
    )
    if not eligible:
        raise Unavailable
    await db.execute(
        text('UPDATE rage_delivery.aliases SET enabled=false WHERE subscription_id=:sid AND enabled'), params
    )
    await db.execute(text('INSERT INTO rage_delivery.aliases VALUES (:new,:sid,:owner,true)'), params)
    # Requests using the retired links cannot finish their pending registrations.
    await db.execute(text('DELETE FROM rage_delivery.pending_devices WHERE subscription_id=:sid'), params)
    return code


def device_key(value):
    if not value:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed.encode('utf-16-le')) > 256 or re.search(r'[\x00-\x1f\x7f]', trimmed):
        raise Unavailable
    return 'RG1=' + hashlib.sha256(trimmed.encode()).hexdigest()[:60]


def native_devices(payload, owner):
    devices = payload.get('devices')
    if not isinstance(devices, list) or type(payload.get('total')) is not int or len(devices) != payload['total']:
        raise Unavailable
    keys = set()
    for entry in devices:
        if entry.get('userId') != owner or not isinstance(entry.get('hwid'), str):
            raise Unavailable
        raw = entry['hwid']
        key = raw if NATIVE_HWID.fullmatch(raw) else device_key(raw)
        if not key:
            raise Unavailable
        keys.add(key)
    return keys


async def lookup(db, code):
    fingerprint = code_hash(code)
    row = (await db.execute(LOOKUP, {'code': fingerprint})).mappings().one_or_none()
    if row is not None:
        return row
    if await db.scalar(
        text(
            'SELECT EXISTS(SELECT FROM rage_delivery.aliases WHERE code_hash=:h UNION ALL SELECT FROM rage_delivery.guards WHERE code_hash=:h)'
        ),
        {'h': fingerprint},
    ):
        raise Unavailable
    native = (await db.execute(NATIVE, {'code': code})).mappings().one_or_none()
    if native is None:
        tracked = await db.scalar(
            text("""SELECT EXISTS(SELECT FROM subscriptions WHERE remnawave_short_uuid=:code
            AND (imported_panel_identity IS NULL OR imported_panel_identity::jsonb='null'::jsonb
            OR imported_panel_identity::jsonb ? 'public_code'))"""),
            {'code': code},
        )
        if tracked:
            raise Unavailable
        raise Unmanaged
    return native


async def resolve_delivery(db, api, code, hwid, metadata=None):
    if not CODE.fullmatch(code):
        raise Unavailable
    seat = device_key(hwid)
    async with db.begin():
        row = await lookup(db, code)
        if row is None:
            raise Unavailable
        pin = row['imported_panel_identity'] or {}
        owner = row['remnawave_id']
        canonical = row['remnawave_short_uuid']
        if row['imported_panel_identity'] is not None and not (
            pin.get('delivery') is True
            and pin.get('sync') is True
            and pin.get('review_expiry') is False
            and pin.get('id') == owner
            and pin.get('short_uuid') == canonical
            and CODE.fullmatch(canonical or '')
            and pin.get('public_code')
        ):
            raise Unavailable
        if row['panel_id'] != owner:
            alias = await api.get_user_by_id(row['panel_id'], enrich_happ_links=False)
            if not (
                alias
                and alias.id == row['panel_id']
                and alias.short_uuid == code
                and alias.telegram_id in (None, row['telegram_id'])
                and alias.status.value in ('ACTIVE', 'EXPIRED')
            ):
                raise Unavailable
        elif code != canonical:
            raise Unavailable
        panel = await api.get_user_by_id(owner, enrich_happ_links=False)
        squads = set(row['connected_squads'] or ())
        if not (
            panel
            and panel.id == owner
            and panel.short_uuid == canonical
            and panel.telegram_id == row['telegram_id']
            and panel.status.value == 'ACTIVE'
            and panel.expire_at > datetime.now(UTC)
            and panel.expire_at
            in (
                approved_panel_end(row['end_date'], pin),
                row['end_date'].replace(microsecond=(row['end_date'].microsecond // 1000) * 1000),
            )
            and squads
            and {s['uuid'] for s in panel.active_internal_squads} == squads
            and panel.traffic_limit_bytes == row['traffic_limit_gb'] * 2**30
            and panel.hwid_device_limit == row['device_limit']
            and type(row['device_limit']) is int
            and row['device_limit'] >= 0
        ):
            raise Unavailable
        if pin.get('precise_local_end') == row['end_date'].isoformat() and panel.expire_at != approved_panel_end(
            row['end_date'], pin
        ):
            raise Unavailable
        if panel.traffic_limit_bytes and (
            not panel.user_traffic
            or not panel.user_traffic.counters_known
            or panel.used_traffic_bytes >= panel.traffic_limit_bytes
            or (pin and pin.get('legacy_credentials_live') is not False)
        ):
            raise Unavailable
        if not seat:
            return canonical
        # The panel is the device registry. Pending entries only cover the interval
        # between reserving a place and observing the successful native registration.
        data = (await api._make_request('GET', f'/api/hwid/devices/{owner}'))['response']
        known = native_devices(data, owner)
        sid = row['id']
        if known:
            await db.execute(
                text('DELETE FROM rage_delivery.pending_devices WHERE subscription_id=:s AND hwid=ANY(:keys)'),
                {'s': sid, 'keys': list(known)},
            )
        if seat in known:
            await remember(db, sid, seat, metadata)
            return canonical
        pending = set(
            (
                await db.scalars(
                    text('SELECT hwid FROM rage_delivery.pending_devices WHERE subscription_id=:s'), {'s': sid}
                )
            ).all()
        )
        if seat not in pending and row['device_limit'] and len(known | pending) >= row['device_limit']:
            raise LimitReached
        await db.execute(
            text('INSERT INTO rage_delivery.pending_devices VALUES (:s,:key) ON CONFLICT DO NOTHING'),
            {'s': sid, 'key': seat},
        )
    # Hold a second owner lock while reconciling. If POST was delivered and its
    # response was lost, retry sees the device before attempting a second write.
    async with db.begin():
        current = await lookup(db, code)
        if current != row:
            raise Unavailable
        data = (await api._make_request('GET', f'/api/hwid/devices/{owner}'))['response']
        verified = native_devices(data, owner)
        if seat not in verified:
            if current['device_limit'] and len(verified) >= current['device_limit']:
                raise LimitReached
            fields = {k: v for k, v in (metadata or {}).items() if k in ('deviceModel', 'platform') and v}
            data = (
                await api._make_request(
                    'POST', '/api/hwid/devices', data={'userId': owner, 'hwid': seat, **fields}, retry_transient=False
                )
            )['response']
            if seat not in native_devices(data, owner):
                raise Unavailable
        await remember(db, sid, seat, metadata)
        await db.execute(
            text('DELETE FROM rage_delivery.pending_devices WHERE subscription_id=:s AND hwid=:key'),
            {'s': sid, 'key': seat},
        )
    return canonical
