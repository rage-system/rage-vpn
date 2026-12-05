"""Inspect a frozen manifest of panel-only entitlements without changing group membership."""

import argparse
import asyncio
import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from app.services.reachability.links import parse_links
from app.services.reachability.panel_links import decode_subscription_body
from app.services.remnawave_service import RemnaWaveService
from scripts.rage_migration.plan import Conflict, digest, require


def check_user(user, row):
    require(user is not None and user.id == row['id'], 'owner no longer matches')
    require(user.telegram_id == row['telegram'], 'Telegram identity no longer matches')
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', user.short_uuid or ''), 'invalid personal code')
    require(hashlib.sha256(user.short_uuid.encode()).hexdigest() == row['code_hash'], 'personal code changed')
    require(user.status.value == 'ACTIVE' and user.expire_at == datetime.fromisoformat(row['end']), 'right changed')
    require(user.hwid_device_limit == row['hwid'] and user.traffic_limit_bytes == row['quota'], 'limits changed')
    squads = {s['uuid'] for s in user.active_internal_squads}
    require(squads in (set(), {row['squad']}), 'unexpected group membership')
    # Include protocol credentials only in the private fingerprint.
    identity = digest(
        [
            row,
            user.username,
            user.vless_uuid,
            user.trojan_password,
            user.ss_password,
            user.traffic_limit_strategy,
            user.sub_revoked_at,
            user.external_squad_uuid,
        ]
    )
    return identity, bool(squads)


async def native_hwid_enabled(api, user, global_enabled):
    if user.external_squad_uuid:
        squad = await api.get_external_squad_by_uuid(user.external_squad_uuid)
        require(squad is not None, 'external group settings unavailable')
        if squad.hwid_settings and squad.hwid_settings.get('enabled') is not None:
            # An external override alone has not been validated when the global setting is off.
            return global_enabled and squad.hwid_settings['enabled'] is True
    return global_enabled


async def public_feed_count(short_uuid, *, expected_vless=None):
    url = 'https://sub.vpnrage.ru/api/sub/' + short_uuid
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        async with session.get(url, headers={'User-Agent': 'v2rayN/7.12.0'}, allow_redirects=False) as response:
            require(response.status == 200 and response.content_type == 'application/json', 'public feed not available')
            if expected_vless:
                require('no-store' in response.headers.get('Cache-Control', ''), 'public route not confirmed')
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                require(len(body) <= 3_000_000, 'unexpected public feed size')
    parsed, rejected = parse_links('\n'.join(decode_subscription_body(body.decode())))
    require(not any(item.reason == 'malformed' for item in rejected), 'invalid public configuration')
    if expected_vless:
        identities = {urlsplit(link.raw).username for link in parsed if link.protocol == 'vless'}
        require(identities == {str(expected_vless)}, 'public VPN identity differs')
    return len(parsed)


async def inspect_candidates(rows, group_name, verify_feeds=False):
    require(rows and len({r['id'] for r in rows}) == len(rows), 'invalid candidate set')
    squads = {str(UUID(r['squad'])) for r in rows}
    require(len(squads) == 1, 'expected a single approved tariff group')
    group = squads.pop()
    result = Counter()
    fingerprints = {}
    async with RemnaWaveService().get_api_client() as api:
        squad = await api.get_internal_squad_by_uuid(group)
        require(squad and squad.name == group_name, 'tariff group no longer matches')
        require(await api.get_internal_squad_accessible_nodes(group), 'tariff group has no accessible nodes')
        settings = await api._make_request('GET', '/api/subscription-settings')
        global_hwid = settings.get('response', {}).get('hwidSettings', {}).get('enabled') is True
        for row in rows:
            if datetime.fromisoformat(row['end']) <= datetime.now(UTC):
                result['expired'] += 1
                continue
            user = await api.get_user_by_id(row['id'])
            before, member = check_user(user, row)
            if row['hwid'] and not await native_hwid_enabled(api, user, global_hwid):
                result['native_limit_unverified'] += 1
            fingerprints[str(row['id'])] = before
            result['already_member' if member else 'without_group'] += 1
            if verify_feeds and member:
                result['public_feeds_with_nodes'] += int(await public_feed_count(user.short_uuid) > 0)
    return fingerprints, dict(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--group-name', required=True)
    parser.add_argument('--verify-feeds', action='store_true')
    args = parser.parse_args()
    root = args.directory
    require(root.is_dir() and root.stat().st_mode & 0o077 == 0, 'manifest directory is not private')
    rows = [json.loads(line) for line in (root / 'panel-only.jsonl').read_text().splitlines()]
    fingerprints, result = asyncio.run(inspect_candidates(rows, args.group_name, args.verify_feeds))
    print('fingerprint', digest(fingerprints), 'eligible', len(fingerprints))
    print('result', json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except Conflict as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        # Never log an upstream URL, response body, or user record.
        raise SystemExit('reconciliation stopped: ' + type(exc).__name__) from None
