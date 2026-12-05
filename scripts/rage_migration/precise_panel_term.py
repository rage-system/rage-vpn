"""Reconcile the single approved active millisecond discrepancy on a closed operational copy."""

import argparse
import asyncio
import json
from datetime import datetime, timedelta

from sqlalchemy import text

from app.database.database import AsyncSessionLocal
from app.services.panel_sync.expiry import approved_panel_end
from app.services.remnawave_service import RemnaWaveService
from scripts.rage_migration.plan import Conflict, require


async def reconcile(db, api, apply=False):
    async with db.begin():
        require(
            await db.scalar(text('SELECT count(*)=1 AND NOT bool_or(runtime_released) FROM rage_import.run')),
            'expected closed database',
        )
        record = (
            (
                await db.execute(
                    text("""SELECT s.*,u.telegram_id,u.remnawave_id AS owner,f.data::jsonb AS source
            FROM subscriptions s JOIN users u ON u.id=s.user_id JOIN rage_import.facts f
            ON f.kind='access' AND f.source_key=s.remnawave_id::text
            WHERE s.status IN ('active','trial') AND s.end_date>clock_timestamp() AND u.status='active'
            AND (s.imported_panel_identity::jsonb @> '{"delivery": true, "sync": true, "review_expiry": true}'
                 OR s.imported_panel_identity::jsonb ? 'precise_local_end')
            FOR UPDATE OF s FOR SHARE OF u""")
                )
            )
            .mappings()
            .one()
        )
        f = record['source']
        pin = record['imported_panel_identity']
        owner = record['owner']
        end = record['end_date']
        original = datetime.fromisoformat(f['panel_end'])
        require(
            owner == record['remnawave_id'] == pin['id']
            and f['user'] == record['user_id']
            and f['panel_status'] == 'ACTIVE'
            and f['delivery'] is not False
            and f['sync'] is not False
            and datetime.fromisoformat(f['local_end']) == end == datetime.fromisoformat(f['target_end'])
            and end - original == timedelta(microseconds=227530),
            'unexpected source entitlement',
        )
        approved = dict(
            pin, precise_local_end=end.isoformat(), previous_panel_end=original.isoformat(), review_expiry=False
        )
        rounded = approved_panel_end(end, approved)
        p = await api.get_user_by_id(owner, enrich_happ_links=False)
        require(
            p
            and p.status.value == 'ACTIVE'
            and p.id == owner
            and p.telegram_id == record['telegram_id']
            and p.short_uuid == pin['short_uuid'] == record['remnawave_short_uuid']
            and p.traffic_limit_bytes == f['quota_bytes'] == record['traffic_limit_gb'] * 2**30
            and p.hwid_device_limit == f['hwid'] == record['device_limit']
            and p.expire_at in (original, rounded),
            'panel entitlement differs',
        )
        if not apply:
            return 'verified'
        if p.expire_at != rounded:
            await api.update_user(owner, expire_at=rounded)
        check = await api.get_user_by_id(owner, enrich_happ_links=False)
        require(
            check
            and check.expire_at == rounded
            and all(
                getattr(check, k) == getattr(p, k)
                for k in (
                    'id',
                    'telegram_id',
                    'short_uuid',
                    'vless_uuid',
                    'trojan_password',
                    'ss_password',
                    'status',
                    'hwid_device_limit',
                    'traffic_limit_bytes',
                    'active_internal_squads',
                )
            ),
            'panel change not verified',
        )
        if pin != approved:
            await db.execute(
                text('UPDATE subscriptions SET imported_panel_identity=CAST(:pin AS json) WHERE id=:sid'),
                {'pin': json.dumps(approved), 'sid': record['id']},
            )
        return 'verified and reconciled'


async def main(apply):
    async with AsyncSessionLocal() as db, RemnaWaveService().get_api_client() as api:
        print(await reconcile(db, api, apply))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    try:
        asyncio.run(main(parser.parse_args().apply))
    except Conflict as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('precision reconciliation stopped: ' + type(exc).__name__) from None
