import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database.models import ServerSquad, Subscription, Tariff, User
from app.services.rage_delivery import LimitReached, Unavailable, code_hash, device_key, resolve_delivery
from app.services.rage_device_names import header_metadata, observed_names
from app.utils.subscription_utils import get_display_subscription_link
from scripts.rage_migration.enrol_delivery import enrol
from scripts.rage_migration.plan import Conflict
from tests.fixtures.postgres_db import postgres_engine


SCHEMA = Path('scripts/rage_migration/delivery_schema.sql').read_text()


class Panel:
    def __init__(self):
        self.people = {}
        self.devices = {}
        self.posts = 0
        self.last_post = {}
        self.fail_after_write = False

    async def get_user_by_id(self, pid, *, enrich_happ_links):
        assert not enrich_happ_links
        return self.people.get(pid)

    async def update_user(self, pid, *, expire_at):
        self.people[pid].expire_at = expire_at
        return self.people[pid]

    async def add_many_users_to_internal_squad(self, group, owners):
        for owner in owners:
            self.people[owner].active_internal_squads = [{'uuid': group}]
        return True

    async def _make_request(self, method, path, *, data=None, retry_transient=True):
        if path == '/api/subscription-settings':
            return {'response': {'hwidSettings': {'enabled': False}}}
        if method == 'POST':
            assert path == '/api/hwid/devices' and not retry_transient
            self.last_post = data
            pid = data['userId']
            self.devices[pid].add(data['hwid'])
            self.posts += 1
            if self.fail_after_write:
                self.fail_after_write = False
                raise TimeoutError
        else:
            assert path.startswith('/api/hwid/devices/')
            pid = int(path.rsplit('/', 1)[1])
        return {
            'response': {
                'devices': [{'userId': pid, 'hwid': k} for k in self.devices[pid]],
                'total': len(self.devices[pid]),
            }
        }


async def test_personal_delivery(postgres_database):
    panel = Panel()
    group = '00000000-0000-4000-8000-000000000001'
    end = datetime.now(UTC) + timedelta(days=10)
    related = [User.__table__, Tariff.__table__, ServerSquad.__table__]
    async with postgres_engine(postgres_database, related) as engine:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as conn:
            driver = (await conn.get_raw_connection()).driver_connection
            await driver.execute(SCHEMA.replace('BEGIN;', '').replace('COMMIT;', ''))
            await conn.execute(text('CREATE SCHEMA IF NOT EXISTS rage_import'))
            await conn.execute(
                text('CREATE TABLE IF NOT EXISTS rage_import.facts(kind text,source_key text,data text)')
            )
        async with maker() as db, db.begin():
            t = Tariff(name='example', allowed_squads=[group])
            db.add_all(
                [t, ServerSquad(squad_uuid=group, display_name='example', original_name='example', is_available=True)]
            )
            await db.flush()
            ids = []
            for pid, children in [(10, [11, 12]), (20, [21])]:
                u = User(telegram_id=1000 + pid, remnawave_id=pid)
                db.add(u)
                await db.flush()
                sub = Subscription(
                    user_id=u.id,
                    tariff_id=t.id,
                    status='active',
                    end_date=end,
                    device_limit=2,
                    traffic_limit_gb=0,
                    connected_squads=[],
                    remnawave_id=pid,
                    remnawave_short_uuid=f'key{pid}',
                    remnawave_short_id=f'r{pid}',
                    imported_panel_identity={
                        'id': pid,
                        'short_uuid': f'key{pid}',
                        'delivery': True,
                        'sync': True,
                        'review_expiry': False,
                    },
                )
                db.add(sub)
                await db.flush()
                ids.append(sub.id)

                async def fact(kind, source, data):
                    await db.execute(
                        text('INSERT INTO rage_import.facts VALUES (:kind,:src,:data)'),
                        {'kind': kind, 'src': source, 'data': json.dumps(data)},
                    )

                await fact('user', f'example{pid}', {'id': u.id})
                for n in [pid, *children]:
                    panel.people[n] = SimpleNamespace(
                        id=n,
                        telegram_id=(u.telegram_id if n == pid else None),
                        short_uuid=f'key{n}',
                        active_internal_squads=[{'uuid': group}],
                        expire_at=end,
                        status=SimpleNamespace(value='ACTIVE'),
                        traffic_limit_bytes=0,
                        hwid_device_limit=2,
                        external_squad_uuid=None,
                        user_traffic=SimpleNamespace(counters_known=True),
                        used_traffic_bytes=0,
                    )
                    panel.devices[n] = set()
                    if n != pid:
                        await fact(
                            'panel.profile',
                            f'example-dev{n}',
                            {'remna_user_id': n, 'user_id': f'example{pid}', 'revoked_at': None},
                        )

        async def plan(sid, sha=None):
            async with maker() as db:
                return await enrol(db, panel, sid, sha)

        async def ask(code, hwid=None, headers=None):
            async with maker() as db:
                return await resolve_delivery(db, panel, code, hwid, header_metadata(headers or {}))

        try:
            panel.devices[11].add(device_key('old'))
            first = await plan(ids[0])
            assert first['missing_devices'] == 1
            with pytest.raises(Conflict):
                await plan(ids[0], first['fingerprint'])
            panel.people[10].active_internal_squads = []
            first = await plan(ids[0])
            async with maker() as db:
                assert await enrol(db, panel, ids[0], guard=first['fingerprint']) == {'guarded': True}
                with pytest.raises(Unavailable):
                    await ask('key10')
                prepared = await enrol(db, panel, ids[0], prepare=first['fingerprint'])
            assert prepared['devices_copied'] == 1 and panel.posts == 1
            panel.posts = 0
            next_end = end + timedelta(days=2)
            panel.people[21].expire_at = next_end
            terms = {
                20: dict(
                    owner=20, profile=21, old=end.isoformat(), end=next_end.isoformat(), code_hash=code_hash('key20')
                )
            }
            with pytest.raises(Conflict):
                await plan(ids[1])
            async with maker() as db:
                term_plan = await enrol(db, panel, ids[1], terms=terms)
                await enrol(db, panel, ids[1], prepare=term_plan['fingerprint'], terms=terms)
            assert panel.people[20].expire_at == next_end
            for sid in ids:
                proof = (await plan(sid))['fingerprint']
                await plan(sid, proof)
                await plan(sid, proof)
            async with maker() as db:
                assert [
                    get_display_subscription_link(await db.get(Subscription, sid)).split('/')[-1] for sid in ids
                ] == ['key10', 'key21']
            assert await ask('key11') == await ask('key12') == 'key10'
            assert await ask('key21') == 'key20'
            assert await ask('key12', 'old') == 'key10'
            assert await ask('key11', 'old', {'x-device-model': 'Pixel 9', 'x-device-os': 'Android'}) == 'key10'
            assert await ask('key12', 'old', {'user-agent': 'Happ/3'}) == 'key10'
            async with maker() as db:
                names = await observed_names(db, ids[0])
                old = names[device_key('old')]
                assert (old.model, old.platform, old.client) == ('Pixel 9', 'Android', 'Happ')
                assert await observed_names(db, ids[1]) == {}
            assert panel.posts == 0
            race = await asyncio.gather(ask('key11', 'second'), ask('key12', 'third'), return_exceptions=True)
            assert race.count('key10') == 1 and sum(isinstance(x, LimitReached) for x in race) == 1
            assert await ask('key11') == 'key10'
            assert panel.posts == 1
            # A different owner has a separate pool; a lost POST acknowledgement is retryable.
            panel.fail_after_write = True
            with pytest.raises(TimeoutError):
                await ask('key21', 'second', {'x-device-model': 'Test mobile'})
            assert panel.last_post['deviceModel'] == 'Test mobile'
            assert await ask('key20', 'second') == 'key20' and panel.posts == 2
            with pytest.raises(Unavailable):
                await ask('unknown')
            panel.people[11].telegram_id = 1020
            with pytest.raises(Unavailable):
                await ask('key11')
            panel.people[11].telegram_id = None
            panel.people[11].status.value = 'DISABLED'
            with pytest.raises(Unavailable):
                await ask('key11')
            # Native renewal changes one expiry for all URLs. Natural child expiry is historical.
            panel.people[11].status.value = 'EXPIRED'
            later = end + timedelta(days=30)
            panel.people[10].expire_at = later
            async with maker() as db, db.begin():
                sub = await db.get(Subscription, ids[0])
                sub.end_date = later
            assert await ask('key11') == await ask('key12') == 'key10'
            # Preserve established devices over the cap and refuse new devices.
            panel.devices[10].add(device_key('grandfathered'))
            assert await ask('key11', 'grandfathered') == 'key10'
            with pytest.raises(LimitReached):
                await ask('key12', 'another')
            panel.people[10].traffic_limit_bytes = 2**30
            async with maker() as db, db.begin():
                sub = await db.get(Subscription, ids[0])
                sub.traffic_limit_gb = 1
            with pytest.raises(Unavailable):
                await ask('key12')
            async with maker() as db, db.begin():
                sub = await db.get(Subscription, ids[0])
                sub.imported_panel_identity = dict(sub.imported_panel_identity, legacy_credentials_live=False)
            assert await ask('key11') == await ask('key12') == 'key10'
            panel.people[10].used_traffic_bytes = 2**30
            for key in ('key10', 'key11', 'key12'):
                with pytest.raises(Unavailable):
                    await ask(key)
            # Optional name storage can be installed after the authorization service.
            async with maker() as db, db.begin():
                await db.execute(text('DROP TABLE rage_delivery.device_names'))
            assert await ask('key20', 'second', {'x-device-model': 'Test mobile'}) == 'key20'
        finally:
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM rage_import.facts WHERE source_key LIKE 'example%'"))
