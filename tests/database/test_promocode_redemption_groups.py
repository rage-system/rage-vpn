import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import delete, func, select

from app.database.models import PromoCode, PromoCodeRedemptionGroup, PromoCodeUse, User
from app.services.backup_service import backup_service
from app.services.promocode_service import PromoCodeService
from tests.fixtures.postgres_db import postgres_sessions


pytestmark = pytest.mark.postgres
TABLES = [User.__table__, PromoCode.__table__, PromoCodeRedemptionGroup.__table__]


def promo(code, **terms):
    return PromoCode(code=code, max_uses=10, type='discount', balance_bonus_kopeks=15, **terms)


async def test_history_follows_group_membership(postgres_database):
    async with postgres_sessions(postgres_database, TABLES) as (db, other):
        group = PromoCodeRedemptionGroup(name='Winter')
        a, b = promo('A'), promo('B')
        db.add_all([User(id=1), User(id=2), group, a, b])
        await db.flush()
        # Pre-existing use, including rows imported from the old bot.
        db.add(PromoCodeUse(promocode_id=a.id, user_id=1))
        a.current_uses = 1
        await db.commit()
        a.redemption_group_id = b.redemption_group_id = group.id
        await db.commit()

        service = PromoCodeService()
        assert (await service.activate_promocode(other, 1, 'B'))['error'] == 'promocode_group_used'
        await other.commit()
        assert (await service.activate_promocode(other, 2, 'B'))['success']
        assert await db.scalar(select(PromoCode.current_uses).where(PromoCode.id == b.id)) == 1
        a.redemption_group_id = None
        await db.commit()
        assert (await service.activate_promocode(other, 1, 'B'))['success']
        assert await db.scalar(select(func.count()).select_from(PromoCodeUse)) == 3


async def test_concurrent_different_codes_in_one_group(postgres_database):
    async with postgres_sessions(postgres_database, TABLES, count=3) as (setup, left, right):
        group = PromoCodeRedemptionGroup(name='Shared')
        setup.add_all(
            [User(id=1), group, promo('LEFT', redemption_group=group), promo('RIGHT', redemption_group=group)]
        )
        await setup.commit()
        gate = asyncio.Barrier(2)

        async def activate(db, code):
            await gate.wait()
            result = await PromoCodeService().activate_promocode(db, 1, code)
            await db.commit()  # Release read/validation locks as the real request middleware does.
            return result

        results = await asyncio.wait_for(asyncio.gather(activate(left, 'LEFT'), activate(right, 'RIGHT')), timeout=15)
        assert sorted(r.get('error', 'ok') for r in results) == ['ok', 'promocode_group_used']
        assert await setup.scalar(select(func.sum(PromoCode.current_uses))) == 1
        assert await setup.scalar(select(func.count()).select_from(PromoCodeUse)) == 1


@pytest.mark.parametrize('legacy', [False, True])
async def test_cancel_unused_discount_releases_group(postgres_database, legacy):
    async with postgres_sessions(postgres_database, TABLES) as (db, _):
        group = PromoCodeRedemptionGroup(name='Discounts')
        a = promo('First' if legacy else 'FIRST', redemption_group=group)
        if legacy:
            a.legacy_code_hash = hashlib.sha256(b'First').hexdigest()
            a.legacy_terms = {'periods': [30], 'expires': (datetime.now(UTC) + timedelta(days=1)).isoformat()}
        db.add_all([User(id=1), group, a, promo('NEXT', redemption_group=group)])
        await db.commit()
        service = PromoCodeService()
        assert (await service.activate_promocode(db, 1, 'First'))['success']
        assert (await service.activate_promocode(db, 1, 'NEXT'))['error'] == 'promocode_group_used'
        assert (await service.deactivate_discount_promocode(db, 1))['success']
        assert (await service.activate_promocode(db, 1, 'NEXT'))['success']
        assert await db.scalar(select(PromoCode.current_uses).where(PromoCode.id == a.id)) == 0
        assert await db.scalar(select(func.count()).select_from(PromoCodeUse)) == 1


async def test_failed_activation_and_separate_groups(postgres_database):
    async with postgres_sessions(postgres_database, TABLES) as (db, _):
        first, second = PromoCodeRedemptionGroup(name='First'), PromoCodeRedemptionGroup(name='Second')
        db.add_all(
            [
                User(id=1),
                first,
                second,
                promo('ONE', redemption_group=first),
                promo('ALTERNATE', redemption_group=first),
                promo('TWO', redemption_group=second),
                promo('THREE', redemption_group=second),
            ]
        )
        await db.commit()
        service = PromoCodeService()
        assert (await service.activate_promocode(db, 1, 'ONE'))['success']
        assert (await service.activate_promocode(db, 1, 'TWO'))['error'] == 'active_discount_exists'
        # Simulate the original discount being consumed, leaving its redemption history.
        from app.database.crud.user import subtract_user_balance

        user = await db.get(User, 1)
        assert await subtract_user_balance(db, user, 0, 'test', consume_promo_offer=True)
        assert not (await service.deactivate_discount_promocode(db, 1))['success']
        assert (await service.activate_promocode(db, 1, 'ALTERNATE'))['error'] == 'promocode_group_used'
        assert (await service.activate_promocode(db, 1, 'THREE'))['success']
        assert await db.scalar(select(func.sum(PromoCode.current_uses))) == 2


async def test_upgrade_and_downgrade_preserve_existing_codes(postgres_database):
    revision = import_module('migrations.alembic.versions.0145_promocode_redemption_groups')

    def check(conn):
        conn.exec_driver_sql('CREATE SCHEMA test_group_migration')
        conn.exec_driver_sql('SET LOCAL search_path TO test_group_migration')
        conn.exec_driver_sql('CREATE TABLE promocodes (id integer primary key, code varchar(50))')
        conn.exec_driver_sql("INSERT INTO promocodes VALUES (17,'OLD')")
        with Operations.context(MigrationContext.configure(conn)):
            revision.upgrade()
            assert conn.exec_driver_sql('SELECT * FROM promocodes').one() == (17, 'OLD', None)
            conn.exec_driver_sql("INSERT INTO promocode_redemption_groups (name) VALUES ('NEW')")
            conn.exec_driver_sql('UPDATE promocodes SET redemption_group_id=1')
            revision.downgrade()
            assert conn.exec_driver_sql('SELECT * FROM promocodes').one() == (17, 'OLD')

    async with postgres_sessions(postgres_database) as (db, _):
        await (await db.connection()).run_sync(check)
        await db.rollback()


async def test_backup_restores_group_membership_and_history(postgres_database, monkeypatch):
    async with postgres_sessions(postgres_database, TABLES) as (db, reader):
        group = PromoCodeRedemptionGroup(name='Winter')
        db.add_all([User(id=1), group, promo('ACTIVE', redemption_group=group), promo('NEXT', redemption_group=group)])
        await db.commit()
        service = PromoCodeService()
        assert (await service.activate_promocode(db, 1, 'ACTIVE'))['success']

        models = [
            model
            for model in backup_service._get_models_for_backup(False)
            if model in (PromoCodeRedemptionGroup, PromoCode, PromoCodeUse)
        ]
        assert models == [PromoCodeRedemptionGroup, PromoCode, PromoCodeUse]
        monkeypatch.setattr('app.services.backup_service.AsyncSessionLocal', lambda: reader)
        records, _, _, _ = await backup_service._export_database_via_orm(models)
        for model in reversed(models):
            await db.execute(delete(model))
        await db.commit()
        for model in models:
            rows = records[model.__tablename__]
            assert await backup_service._restore_table_records(db, model, model.__tablename__, rows, True) == len(rows)
        await db.commit()
        assert await db.scalar(select(PromoCodeRedemptionGroup.name)) == 'Winter'
        assert (await service.activate_promocode(db, 1, 'NEXT'))['error'] == 'promocode_group_used'
