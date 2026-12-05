import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, text

from app.database.models import ServerSquad, Subscription, Tariff, Transaction, User
from app.external.remnawave_api import UserStatus
from app.services.panel_sync.expiry import approved_panel_end
from scripts.rage_migration.fulfil_reviewed_payment import fulfil
from scripts.rage_migration.plan import Conflict
from tests.fixtures.postgres_db import postgres_session


DDL = Path('scripts/rage_migration/delivery_schema.sql').read_text().replace('BEGIN;', '').replace('COMMIT;', '')


def test_one_confirmed_submillisecond_date():
    dt = datetime(2027, 1, 1, 23, 59, 59, 999530, tzinfo=UTC)
    pin = {'precise_local_end': dt.isoformat()}
    assert approved_panel_end(dt, pin) == datetime(2027, 1, 2, tzinfo=UTC)
    assert approved_panel_end(dt, {}) == dt
    assert approved_panel_end(dt + timedelta(days=30), pin) == dt + timedelta(days=30)


async def test_settle_historical_order_only_once(postgres_database):
    api = AsyncMock()
    api.find_users_by_telegram_id.return_value = []
    api.get_user_by_username.return_value = None
    group = '00000000-0000-4000-8000-000000000001'

    async def create(**kw):
        p = SimpleNamespace(
            id=80,
            vless_uuid='test-vless-id',
            short_uuid='verified',
            active_internal_squads=[{'uuid': group}],
            **{k: v for k, v in kw.items() if k != 'active_internal_squads'},
        )
        api.get_user_by_id.return_value = p
        return p

    async def update(pid, **kw):
        assert pid == 80
        p = api.get_user_by_id.return_value
        for k, v in kw.items():
            setattr(p, k, v)
        return p

    api.create_user.side_effect = create
    api.update_user.side_effect = update
    feed = AsyncMock(return_value=1)
    async with postgres_session(postgres_database, [User.__table__, Tariff.__table__, ServerSquad.__table__]) as db:
        async with db.begin():
            driver = (await (await db.connection()).get_raw_connection()).driver_connection
            await driver.execute(DDL)
            await db.execute(text('CREATE SCHEMA IF NOT EXISTS rage_import'))
            await db.execute(text('CREATE TABLE IF NOT EXISTS rage_import.run(runtime_released boolean)'))
            await db.execute(text('TRUNCATE rage_import.run'))
            await db.execute(text('INSERT INTO rage_import.run VALUES(false)'))
            await db.execute(text('CREATE TABLE IF NOT EXISTS rage_import.facts(kind text,source_key text,data text)'))
            u = User(telegram_id=101, balance_kopeks=777)
            t = Tariff(name='Rage VPN', allowed_squads=[group], traffic_limit_gb=0)
            db.add_all([u, t, ServerSquad(squad_uuid=group, display_name='example', original_name='example')])
            await db.flush()
            for kind, key, values in [
                (
                    'review.undelivered_order',
                    'example-order',
                    dict(
                        order_id='example-order',
                        event_id='739',
                        amount_minor=24900,
                        currency='RUB',
                        provider='freekassa',
                        duration_days=30,
                        devices=2,
                        target_user=u.id,
                        plan_id='example-plan',
                        paid_at=datetime.now(UTC).isoformat(),
                    ),
                ),
                ('plan', 'example-plan', {'tariff_id': t.id}),
            ]:
                await db.execute(
                    text('INSERT INTO rage_import.facts VALUES(:k,:s,:d)'),
                    {'k': kind, 's': key, 'd': json.dumps(values)},
                )
        try:
            assert await fulfil(db, api, 'stage', feed) == 'staged'
            assert await fulfil(db, api, 'stage', feed) == 'staged'
            assert await fulfil(db, api, 'activate', feed) == 'awaiting public delivery'
            feed.return_value = 0
            with pytest.raises(Conflict):
                await fulfil(db, api, 'confirm', feed)
            feed.return_value = 1
            assert await fulfil(db, api, 'confirm', feed) == 'delivery timestamp recorded'
            assert await fulfil(db, api, 'confirm', feed) == 'final term recorded'
            assert await fulfil(db, api, 'confirm', feed) == 'fulfilled'
            assert await fulfil(db, api, 'confirm', feed) == 'already fulfilled'
            async with db.begin():
                sub = await db.scalar(select(Subscription).where(Subscription.user_id == u.id))
                tx = (await db.scalars(select(Transaction).where(Transaction.user_id == u.id))).one()
                assert (
                    tx.amount_kopeks == -24900
                    and u.balance_kopeks == 777
                    and sub.end_date - sub.start_date == timedelta(days=30)
                )
                assert api.get_user_by_id.return_value.status == UserStatus.ACTIVE
            api.create_user.assert_awaited_once()
        finally:
            async with db.begin():
                await db.execute(
                    text("DELETE FROM rage_import.facts WHERE source_key IN ('example-order','example-plan')")
                )
