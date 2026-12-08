"""Plan, apply and verify one offline Rage migration."""

import argparse
import asyncio
import json
import os
import pwd
import sys
import tempfile
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg
from sqlalchemy import URL, insert, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from scripts.rage_migration.catalog import PANEL_RELATIONS, RAGE_RELATIONS, signature, target_columns_signature
from scripts.rage_migration.plan import Conflict, build, digest, require
from scripts.rage_migration.validate import validate


async def checked_connect(directory, manifest, name):
    socket = directory / 'socket'
    require(socket.is_dir() and socket.resolve() == socket, 'invalid socket directory')
    conn = await asyncpg.connect(
        host=str(socket),
        port=5432,
        database=name,
        user=pwd.getpwuid(os.getuid()).pw_name,
        server_settings={'timezone': 'UTC', 'application_name': 'rage_offline_import'},
    )
    try:
        row = await conn.fetchrow("""SELECT system_identifier::text id,current_database() db,
            current_setting('listen_addresses') listeners,current_setting('data_directory') data,
            inet_server_addr() addr,current_setting('server_version_num')::int version FROM pg_control_system()""")
        require(
            row['id'] == manifest['cluster']
            and row['db'] == name
            and row['listeners'] == ''
            and row['addr'] is None
            and Path(row['data']) == directory / 'data'
            and row['version'] // 10000 == 18,
            'wrong isolated cluster',
        )
        return conn
    except BaseException:
        await conn.close()
        raise


async def verify_table(conn, table, rows):
    if not rows:
        result = await conn.scalar(select(table.c[next(iter(table.c.keys()))]).limit(1))
        require(result is None, 'unexpected rows in ' + table.name)
        return
    columns = list(rows[0])
    key = list(table.primary_key.columns.keys())
    result = await conn.execute(select(*(table.c[c] for c in columns)))
    expected = {tuple(r[c] for c in key): r for r in rows}
    require(len(expected) == len(rows), 'duplicate planned key in ' + table.name)
    for row in result.mappings():
        require(expected.pop(tuple(row[c] for c in key), None) == dict(row), 'row mismatch in ' + table.name)
    require(not expected, 'missing rows in ' + table.name)


async def write_and_verify(conn, plan, plan_id, already, apply, tables):
    if not already:
        await conn.execute(text('CREATE SCHEMA rage_import'))
        await conn.execute(text('REVOKE ALL ON SCHEMA rage_import FROM PUBLIC'))
        await conn.execute(
            text(
                'CREATE TABLE rage_import.run (plan_hash text PRIMARY KEY, runtime_released boolean NOT NULL DEFAULT false)'
            )
        )
        if plan.stats.get('review.undelivered_order'):
            await conn.execute(text('ALTER TABLE rage_import.run ADD CHECK (NOT runtime_released)'))
        await conn.execute(
            text('CREATE TABLE rage_import.table_checks (name text PRIMARY KEY, checksum text NOT NULL)')
        )
        await conn.execute(
            text(
                'CREATE TABLE rage_import.facts (kind text, source_key text, data text NOT NULL, PRIMARY KEY(kind,source_key))'
            )
        )
        for name, rows in plan.tables.items():
            table = tables[name]
            for i in range(0, len(rows), 500):
                batch = rows[i : i + 500]
                if name == 'users':
                    batch = [r | {'referred_by_id': None} for r in batch]
                await conn.execute(insert(table), batch)
            if name == 'users':
                refs = [{'uid': r['id'], 'inviter': r['referred_by_id']} for r in rows if r['referred_by_id']]
                if refs:
                    await conn.execute(text('UPDATE users SET referred_by_id=:inviter WHERE id=:uid'), refs)
            if rows and 'id' in table.c and apply:
                next_id = max(r['id'] for r in rows) + 1
                # Unlike setval(), ALTER SEQUENCE ... RESTART rolls back on abort.
                await conn.execute(text(f'ALTER SEQUENCE public.{name}_id_seq RESTART WITH {next_id}'))
        driver = (await conn.get_raw_connection()).driver_connection
        await driver.copy_records_to_table('facts', schema_name='rage_import', records=plan.facts)
        await conn.execute(text('INSERT INTO rage_import.run(plan_hash) VALUES (:id)'), {'id': plan_id})
    for name, rows in plan.tables.items():
        await verify_table(conn, tables[name], rows)
        columns = ','.join(tables[name].primary_key.columns.keys())
        checksum = await conn.scalar(
            text(f"""
            SELECT encode(sha256(convert_to(coalesce(string_agg(
                encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex'), '' ORDER BY {columns}),''),'UTF8')),'hex')
            FROM public.{name} t""")
        )
        if already:
            require(
                await conn.scalar(
                    text('SELECT checksum FROM rage_import.table_checks WHERE name=:name'), {'name': name}
                )
                == checksum,
                'target row changed in ' + name,
            )
        else:
            await conn.execute(
                text('INSERT INTO rage_import.table_checks VALUES (:name,:checksum)'),
                {'name': name, 'checksum': checksum},
            )
    found = await conn.execute(text('SELECT kind,source_key,data FROM rage_import.facts'))
    require(set(found) == set(plan.facts), 'source mapping mismatch')


def write_exceptions(root, facts):
    with tempfile.NamedTemporaryFile('w', dir=root, delete=False) as report:
        for kind, key, value in facts:
            if kind.startswith('review.'):
                print(
                    json.dumps({'reason': kind, 'key': key, 'detail': json.loads(value)}, ensure_ascii=False),
                    file=report,
                )
    Path(report.name).replace(root / 'exceptions.jsonl')


async def migrate(args):
    from app.database.models import Base  # noqa: PLC0415 -- initialize models only with the offline configuration

    tables = Base.metadata.tables
    root = args.directory.resolve()
    require(root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0, 'workspace is not private')
    manifest = json.loads((root / 'manifest.json').read_text())
    require(args.at.tzinfo is not None, 'supply a timezone-aware cutoff')
    async with AsyncExitStack() as stack:
        connections = {}
        for name in ('stage_rage', 'stage_remnawave', 'stage_bedolaga'):
            c = await checked_connect(root, manifest, name)
            stack.push_async_callback(c.close)
            connections[name] = c
        guard = connections['stage_bedolaga']
        require(await guard.fetchval('SELECT pg_try_advisory_lock(7824619218)'), 'another import is running')
        require(
            await target_columns_signature(guard) == '9cf4eff4f3859072dac4eadf24a83bbddae9f60b11402fc9ae1795f099477939',
            'target columns differ from the audited Bedolaga revision',
        )
        for name in ('stage_rage', 'stage_remnawave'):
            c = connections[name]
            require(await c.fetchval('SHOW default_transaction_read_only') == 'on', 'source is writable')
            await stack.enter_async_context(c.transaction(isolation='repeatable_read', readonly=True))
        rage = connections['stage_rage']
        panel = connections['stage_remnawave']
        require(
            await signature(rage, RAGE_RELATIONS) == '36b2d4479c552cfe6e9efe9a42bbca6acf570da3f0b9f1a23890266ea677e8c4',
            'Rage source schema differs from audited schema',
        )
        require(
            await signature(panel, PANEL_RELATIONS)
            == 'b0fb671fed933815cb7cb3af6b67483ba15b19f80a5e72b988606cea71446ec5',
            'panel source schema differs from audited schema',
        )
        plan = await build(
            rage, panel, args.at.astimezone(UTC), args.payment_zone, args.panel_precision, args.closed_review_order
        )
        plan_id = digest(
            [
                manifest['sha256'],
                plan.at,
                str(args.payment_zone),
                args.panel_precision,
                plan.tables,
                plan.facts,
                plan.changes,
                plan.stats,
            ]
        )
        write_exceptions(root, plan.facts)
        if args.apply:
            require(args.apply == plan_id, 'dry-run fingerprint mismatch')
        url = URL.create(
            'postgresql+asyncpg',
            username=pwd.getpwuid(os.getuid()).pw_name,
            database='stage_bedolaga',
            query={'host': str(root / 'socket'), 'port': '5432'},
        )
        engine = create_async_engine(
            url, hide_parameters=True, connect_args={'server_settings': {'application_name': 'rage_offline_target'}}
        )
        stack.push_async_callback(engine.dispose)
        async with engine.connect() as conn:
            require(
                await conn.scalar(text('SELECT system_identifier::text FROM pg_control_system()'))
                == manifest['cluster'],
                'target connection changed',
            )
            require(
                await conn.scalar(text('SELECT version_num FROM alembic_version')) in ('0145', '0146'),
                'incorrect Bedolaga revision',
            )
            actual = set(
                (await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))).scalars()
            )
            require(actual == set(tables) | {'alembic_version'}, 'unexpected target schema')
            require(
                not await conn.scalar(
                    text(
                        'SELECT EXISTS(SELECT FROM pg_index WHERE NOT indisvalid) OR '
                        'EXISTS(SELECT FROM pg_constraint WHERE NOT convalidated)'
                    )
                ),
                'invalid target schema',
            )
            await conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
            await conn.execute(text("SET LOCAL lock_timeout='60s'"))
            await conn.execute(
                text(
                    'LOCK TABLE '
                    + ','.join('public."' + n + '"' for n in sorted(actual))
                    + ' IN SHARE ROW EXCLUSIVE MODE'
                )
            )
            already = await conn.scalar(text("SELECT to_regclass('rage_import.run') IS NOT NULL"))
            if already:
                result = (await conn.execute(text('SELECT plan_hash,runtime_released FROM rage_import.run'))).all()
                require(result == [(plan_id, False)], 'target belongs to another snapshot or has been released')
            for name in sorted(set(tables) - (set(plan.tables) if already else set())):
                require(
                    not await conn.scalar(text(f'SELECT EXISTS(SELECT FROM "{name}")')), 'target is in use: ' + name
                )
            await write_and_verify(conn, plan, plan_id, already, bool(args.apply), tables)
            driver = (await conn.get_raw_connection()).driver_connection
            verified = await validate(rage, panel, driver, plan.at, args.payment_zone)
            if args.apply:
                await conn.commit()
            else:
                await conn.rollback()
        return {
            'plan': plan_id,
            'mode': 'apply' if args.apply else 'dry-run',
            'new_rows': 0 if already or not args.apply else sum(map(len, plan.tables.values())),
            'panel_writes': 0,
            'panel_expiry_reviews': len(plan.changes),
            'tables': {k: len(v) for k, v in plan.tables.items()},
            'verified': verified,
            'balances_kopeks': sum(r['balance_kopeks'] for r in plan.tables['users']),
            **plan.stats,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--at', type=datetime.fromisoformat, required=True)
    parser.add_argument(
        '--payment-zone',
        type=ZoneInfo,
        default=ZoneInfo('Europe/Moscow'),
        help='confirmed provider timezone for unqualified dates',
    )
    parser.add_argument('--panel-precision', choices=('review', 'ceil-ms'), default='ceil-ms')
    parser.add_argument(
        '--closed-review-order',
        type=UUID,
        metavar='ORDER_UUID',
        help='preserve one approved undelivered paid order for manual review and permanently fence this test copy',
    )
    parser.add_argument('--apply', metavar='PLAN_SHA256')
    args = parser.parse_args()
    if Path('.env').exists():
        sys.exit('Run the offline import from a checkout without .env')
    os.environ.update(
        BOT_TOKEN='123456789:isolated_test_token', DATABASE_URL='sqlite+aiosqlite:///:memory:', DEBUG='false'
    )
    try:
        print(json.dumps(asyncio.run(migrate(args)), indent=2))
    except Conflict as exc:
        sys.exit(str(exc))
    except Exception as exc:
        # Database exception details can contain rejected rows, URLs and payment identifiers.
        sys.exit(
            'Import stopped: ' + type(exc).__name__ + ' (' + str(getattr(exc, 'sqlstate', None) or 'validation') + ')'
        )


if __name__ == '__main__':
    main()
