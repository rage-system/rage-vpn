"""Inspect, prepare or enroll one verified subscription. Without an approval hash the operation is read-only."""

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from app.database.database import AsyncSessionLocal
from app.services.panel_sync.expiry import approved_panel_end
from app.services.rage_delivery import CODE, code_hash, native_devices
from app.services.remnawave_service import RemnaWaveService
from scripts.rage_migration.plan import Conflict, digest, require


SOURCE = text("""
    SELECT f.kind,f.data::jsonb AS binding
    FROM rage_import.facts u JOIN rage_import.facts f ON f.data::jsonb->>'user_id'=u.source_key
    WHERE u.kind='user' AND (u.data::jsonb->>'id')::bigint=:uid AND f.kind IN ('panel.profile','panel.recovery')
""")

PANEL_ONLY = Path(__file__).with_name('panel_only_candidates.sql').read_text()
ELIGIBLE = text(
    'SELECT EXISTS(SELECT FROM (' + PANEL_ONLY + ") candidates WHERE (candidate->>'subscription')::integer=:sid)"
)

SUBSCRIPTION = """
    SELECT s.*,u.telegram_id,u.remnawave_id AS user_owner,t.allowed_squads
    FROM subscriptions s JOIN users u ON u.id=s.user_id JOIN tariffs t ON t.id=s.tariff_id
    WHERE s.id=:sid AND s.status IN ('active','trial') AND s.end_date>clock_timestamp() AND u.status='active'
"""


async def inventory(api, pid):
    payload = (await api._make_request('GET', f'/api/hwid/devices/{pid}'))['response']
    return native_devices(payload, pid)


async def enrol(db, api, sid, approval=None, scope=None, prepare=None, terms=None, guard=None):
    async with db.begin():
        if not (approval or prepare or guard):
            await db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        query = text(SUBSCRIPTION + (' FOR UPDATE OF s FOR SHARE OF u,t' if approval or prepare or guard else ''))
        row = (await db.execute(query, {'sid': sid})).mappings().one_or_none()
        require(row, 'missing active entitlement')
        pin = row['imported_panel_identity'] or {}
        owner = row['remnawave_id']
        require(owner and owner == row['user_owner'] == pin.get('id'), 'owner mismatch')
        require(
            pin.get('delivery') is True and pin.get('sync') is True and pin.get('review_expiry') is False,
            'delivery held or entitlement under review',
        )
        p = await api.get_user_by_id(owner, enrich_happ_links=False)
        require(
            p
            and p.id == owner
            and p.telegram_id == row['telegram_id']
            and p.short_uuid == row['remnawave_short_uuid'] == pin['short_uuid']
            and CODE.fullmatch(p.short_uuid),
            'panel identity changed',
        )
        term = (terms or {}).get(owner)
        target_end = row['end_date']
        native_end = approved_panel_end(target_end, pin)
        expected_ends = {native_end}
        if term:
            earlier = datetime.fromisoformat(term['old'])
            target_end = datetime.fromisoformat(term['end'])
            native_end = target_end
            expected_ends = {earlier, target_end}
            require(
                term['code_hash'] == code_hash(p.short_uuid)
                and earlier < target_end
                and row['end_date'] in expected_ends,
                'frozen longer-term decision changed',
            )
        require(
            p.status.value == 'ACTIVE'
            and p.expire_at in expected_ends
            and p.hwid_device_limit == row['device_limit']
            and p.traffic_limit_bytes == row['traffic_limit_gb'] * 2**30,
            'panel entitlement differs',
        )
        # A misconfigured external policy can block legacy clients or register a raw HWID upstream.
        settings = (await api._make_request('GET', '/api/subscription-settings'))['response']
        require(
            settings.get('hwidSettings', {}).get('enabled') is False and not p.external_squad_uuid,
            'native HWID policy needs verification',
        )
        bindings = (await db.execute(SOURCE, {'uid': row['user_id']})).mappings().all()
        source_count = await db.scalar(
            text("""SELECT count(*) FROM rage_import.facts
            WHERE kind='user' AND (data::jsonb->>'id')::bigint=:uid"""),
            {'uid': row['user_id']},
        )
        require(source_count == 1, 'source owner not uniquely proven')
        require(len(row['allowed_squads'] or ()) == 1, 'tariff group not uniquely determined')
        groups = set(row['allowed_squads'])
        aliases = {p.short_uuid: (owner, True)}
        approved = set()
        old_keys = set()
        for binding in bindings:
            b = binding['binding']
            pid = b['remna_user_id']
            profile = await api.get_user_by_id(pid, enrich_happ_links=False)
            require(
                profile
                and profile.id == pid
                and pid != owner
                and profile.telegram_id in (None, p.telegram_id)
                and CODE.fullmatch(profile.short_uuid),
                'unverified historic binding',
            )
            if 'short_uuid' in b:
                require(
                    b['short_uuid'] == profile.short_uuid and b['target_user'] == row['user_id'],
                    'historic code changed',
                )
            require(profile.short_uuid not in aliases, 'duplicate personal URL')
            if binding['kind'] == 'panel.recovery':
                # The restricted recovery origin is never routed to the paid account.
                continue
            active = not b['revoked_at'] and profile.status.value == 'ACTIVE' and profile.expire_at > datetime.now(UTC)
            aliases[profile.short_uuid] = (pid, active)
            if active:
                require(
                    (
                        profile.expire_at == native_end
                        or (
                            pin.get('precise_local_end') == target_end.isoformat()
                            and pin.get('previous_panel_end') == profile.expire_at.isoformat()
                        )
                    )
                    and {s['uuid'] for s in profile.active_internal_squads} == groups,
                    'individual profile term or groups differ',
                )
                require(
                    profile.traffic_limit_bytes == 0 and p.traffic_limit_bytes == 0,
                    'live cached credentials need separate quota reconciliation',
                )
                approved.add(profile.short_uuid)
                old_keys.update(await inventory(api, pid))
        if term:
            require(
                len(approved) == 1 and aliases[next(iter(approved))][0] == term['profile'],
                'longer term not proven by a sole serving profile',
            )
        if not approved:
            require(not bindings, 'source contains profiles but none eligible')
            # Only the panel-only cohort explicitly approved by the owner.

            if pin.get('public_code') != p.short_uuid:
                eligible = await db.scalar(ELIGIBLE, {'sid': sid})
                require(eligible, 'not in approved panel-only cohort')
        public_code = next(iter(approved)) if len(approved) == 1 else p.short_uuid
        require(pin.get('public_code', public_code) == public_code, 'published primary code would change')
        native_groups = {s['uuid'] for s in p.active_internal_squads}
        require(not native_groups or native_groups == groups, 'unexpected owner groups')
        known = await inventory(api, owner)
        missing = old_keys - known
        require(not (set(row['connected_squads'] or ()) - groups), 'unexpected local groups')
        proof = digest(
            [
                sid,
                owner,
                str(p.expire_at),
                str(target_end),
                p.hwid_device_limit,
                p.traffic_limit_bytes,
                sorted(groups),
                sorted(native_groups),
                sorted(aliases.items()),
                public_code,
                sorted(old_keys),
                sorted(known),
            ]
        )
        report = dict(
            aliases=len(aliases),
            active_profiles=len(approved),
            missing_devices=len(missing),
            known_above_limit=bool(p.hwid_device_limit and len(known | old_keys) > p.hwid_device_limit),
            owner_groups_ready=native_groups == groups,
            expiry_ready=p.expire_at == native_end and target_end == row['end_date'],
            fingerprint=proof,
        )
        if scope is not None:
            require(scope.parent.stat().st_mode & 0o077 == 0, 'scope directory must be private')
            with open(scope, 'x', opener=lambda path, flags: os.open(path, flags, 0o600)) as out:
                paths = [path for code in sorted(aliases) for path in (f'/api/sub/{code}', f'/api/sub/{code}/*')]
                out.write('@personal_scope path ' + ' '.join(paths) + '\n')
        guard_row = {'sid': sid, 'h': code_hash(p.short_uuid), 'pid': owner}
        guard_exists = text(
            'SELECT EXISTS(SELECT FROM rage_delivery.guards WHERE subscription_id=:sid AND code_hash=:h AND panel_id=:pid)'
        )
        if guard:
            require(
                guard == proof and not native_groups and not pin.get('public_code'), 'manager is not a blank candidate'
            )
            await db.execute(
                text('INSERT INTO rage_delivery.guards VALUES (:sid,:h,:pid) ON CONFLICT DO NOTHING'), guard_row
            )
            require(await db.scalar(guard_exists, guard_row), 'manager guard conflict')
            return {'guarded': True}
        if prepare:
            require(prepare == proof and not approval, 'preparation fingerprint changed')
            if not native_groups:
                require(await db.scalar(guard_exists, guard_row), 'guard the manager URL before granting access')
            # Copy only device identities already registered to this owner's original profiles.
            # When a response is lost, a new dry-run observes completed writes before retry.
            for key in sorted(missing):
                data = (
                    await api._make_request(
                        'POST', '/api/hwid/devices', data={'userId': owner, 'hwid': key}, retry_transient=False
                    )
                )['response']
                require(key in native_devices(data, owner), 'previous registration not acknowledged')
            require(old_keys <= await inventory(api, owner), 'device transfer not confirmed')
            if not native_groups:
                require(
                    await api.add_many_users_to_internal_squad(next(iter(groups)), [owner]), 'group assignment rejected'
                )
            if p.expire_at != native_end:
                await api.update_user(owner, expire_at=native_end)
            updated = await api.get_user_by_id(owner, enrich_happ_links=False)
            require(
                updated
                and updated.id == owner
                and updated.short_uuid == p.short_uuid
                and updated.telegram_id == p.telegram_id
                and updated.expire_at == native_end
                and updated.hwid_device_limit == p.hwid_device_limit
                and updated.traffic_limit_bytes == p.traffic_limit_bytes
                and {g['uuid'] for g in updated.active_internal_squads} == groups,
                'panel preparation not yet confirmed, repeat inspection',
            )
            if row['end_date'] != target_end:
                await db.execute(
                    text('UPDATE subscriptions SET end_date=:end WHERE id=:sid'), {'end': target_end, 'sid': sid}
                )
            return {'prepared': True, 'devices_copied': len(missing)}
        if not approval:
            return report
        require(
            approval == proof
            and not missing
            and native_groups == groups
            and p.expire_at == native_end
            and target_end == row['end_date'],
            'preparation or approved fingerprint missing',
        )
        for code, (pid, enabled) in aliases.items():
            item = {'h': code_hash(code), 'sid': sid, 'pid': pid, 'enabled': enabled}
            await db.execute(
                text("""INSERT INTO rage_delivery.aliases VALUES (:h,:sid,:pid,:enabled)
                ON CONFLICT (code_hash) DO NOTHING"""),
                item,
            )
            require(
                await db.scalar(
                    text("""SELECT EXISTS(SELECT FROM rage_delivery.aliases WHERE code_hash=:h
                AND subscription_id=:sid AND panel_id=:pid AND enabled=:enabled)"""),
                    item,
                ),
                'conflicting alias',
            )
        require(
            await db.scalar(text('SELECT count(*) FROM rage_delivery.aliases WHERE subscription_id=:sid'), {'sid': sid})
            == len(aliases),
            'existing alias set changed',
        )
        squad_id = (
            await db.execute(
                text('SELECT id FROM server_squads WHERE squad_uuid=:group AND is_available'),
                {'group': next(iter(groups))},
            )
        ).scalar_one()
        await db.execute(
            text("""INSERT INTO subscription_servers(subscription_id,server_squad_id,connected_at,paid_price_kopeks)
            SELECT :sid,:squad,now(),0 WHERE NOT EXISTS (SELECT FROM subscription_servers
            WHERE subscription_id=:sid AND server_squad_id=:squad)"""),
            {'sid': sid, 'squad': squad_id},
        )
        await db.execute(
            text("""UPDATE subscriptions SET imported_panel_identity=CAST(:pin AS json),
            connected_squads=CAST(:groups AS json) WHERE id=:sid"""),
            {
                'sid': sid,
                'pin': json.dumps(pin | {'public_code': public_code, 'legacy_credentials_live': bool(approved)}),
                'groups': json.dumps(sorted(groups)),
            },
        )
        await db.execute(
            text('DELETE FROM rage_delivery.guards WHERE subscription_id=:sid AND code_hash=:h AND panel_id=:pid'),
            guard_row,
        )
        return report


async def run(args, terms):
    async with AsyncSessionLocal() as db, RemnaWaveService().get_api_client() as api:
        print(
            json.dumps(
                await enrol(db, api, args.subscription_id, args.apply, args.scope, args.prepare, terms, args.guard),
                sort_keys=True,
            )
        )


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('subscription_id', type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--guard', metavar='FINGERPRINT')
    mode.add_argument('--apply', metavar='FINGERPRINT')
    mode.add_argument('--prepare', metavar='FINGERPRINT')
    parser.add_argument('--scope', type=Path, help='write the exact Caddy paths to a new private file')
    parser.add_argument(
        '--approved-terms', type=Path, help='private frozen owner decisions for longer individual terms'
    )
    try:
        args = parser.parse_args()
        terms = {}
        if args.approved_terms:
            require(args.approved_terms.stat().st_mode & 0o077 == 0, 'term decisions must be private')
            rows = json.loads(args.approved_terms.read_text())
            terms = {r['owner']: r for r in rows}
            require(len(terms) == len(rows) == 32, 'unexpected term decision set')
        asyncio.run(run(args, terms))
    except Conflict as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('enrolment stopped: ' + type(exc).__name__) from None
