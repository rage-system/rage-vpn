"""Run Bedolaga's first full sync on a disposable restore named stage_verify, without network access."""

import argparse
import asyncio
import json
import logging
import os
import socket
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import structlog
from sqlalchemy import URL, text

from scripts.rage_migration.__main__ import checked_connect
from scripts.rage_migration.plan import Conflict, require


def local_connections_only(event, args):
    if event == 'socket.connect' and args[0].family != socket.AF_UNIX:
        raise PermissionError('Network connections are disabled during rehearsal')


class SnapshotPanel:
    def __init__(self, users, squads):
        self.users = users
        self.squads = squads

    async def get_all_users_page_stream(self, cursor, size, **kwargs):
        start = int(cursor or 0)
        end = start + size
        more = end < len(self.users)
        return {'users': self.users[start:end], 'nextCursor': str(end) if more else None, 'hasMore': more}

    async def get_internal_squads(self):
        return self.squads


async def load_panel(root, manifest):
    source = await checked_connect(root, manifest, 'stage_remnawave')
    try:
        async with source.transaction(isolation='repeatable_read', readonly=True):
            rows = await source.fetch("""
                SELECT u.id, short_uuid, telegram_id, email, expire_at AT TIME ZONE 'UTC' AS expire_at,
                       status, hwid_device_limit, traffic_limit_bytes, t.used_traffic_bytes,
                       ARRAY(SELECT internal_squad_uuid::text FROM internal_squad_members m
                             WHERE m.user_id=u.id ORDER BY internal_squad_uuid) AS active_internal_squads
                FROM users u LEFT JOIN user_traffic t USING (id) ORDER BY u.id
            """)
            squad_rows = await source.fetch('SELECT uuid, name FROM internal_squads ORDER BY uuid')
    finally:
        await source.close()
    users = []
    for row in rows:
        user = SimpleNamespace(**dict(row))
        user.status = SimpleNamespace(value=user.status)
        user.username = 'snapshot'
        user.subscription_url = 'https://sub.vpnrage.ru/api/sub/' + user.short_uuid
        user.happ_crypto_link = None
        users.append(user)
    squads = [
        SimpleNamespace(uuid=str(s['uuid']), name=s['name'], members_count=0, inbounds_count=0, inbounds=[])
        for s in squad_rows
    ]
    return SnapshotPanel(users, squads)


async def replay(root, at):
    require(root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0, 'workspace is not private')
    manifest = json.loads((root / 'manifest.json').read_text())
    target = await checked_connect(root, manifest, 'stage_verify')
    try:
        closed = await target.fetchval('SELECT count(*)=1 AND bool_and(NOT runtime_released) FROM rage_import.run')
        require(closed, 'expected a closed disposable restore')
    finally:
        await target.close()

    os.environ.update(
        BOT_TOKEN='123456789:isolated_test_token',
        DATABASE_URL=URL.create(
            'postgresql+asyncpg', database='stage_verify', query={'host': str(root / 'socket'), 'port': '5432'}
        ).render_as_string(),
        MULTI_TARIFF_ENABLED='false',
        SALES_MODE='tariffs',
        REMNAWAVE_READ_ONLY='true',
        REMNAWAVE_AUTO_SYNC_ENABLED='false',
    )
    from app.database.crud.tariff import ensure_tariffs_synced  # noqa: PLC0415
    from app.database.database import AsyncSessionLocal, engine  # noqa: PLC0415
    from app.services.remnawave_service import RemnaWaveService  # noqa: PLC0415
    from app.services.remnawave_sync_service import perform_full_sync  # noqa: PLC0415

    panel = await load_panel(root, manifest)

    @asynccontextmanager
    async def client():
        yield panel

    class CutoffClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.replace(tzinfo=None)

    service = RemnaWaveService()
    service.get_api_client = client
    service._now_utc = lambda: at
    try:
        async with AsyncSessionLocal() as db:
            actual = await db.execute(
                text('SELECT current_database(), system_identifier::text, inet_server_addr() FROM pg_control_system()')
            )
            require(tuple(actual.one()) == ('stage_verify', manifest['cluster'], None), 'wrong SQLAlchemy target')
            with patch('app.database.crud.subscription.datetime', CutoffClock):
                await ensure_tariffs_synced(db)
                users, squads = await perform_full_sync(db, service)
    finally:
        await engine.dispose()
    print(json.dumps({'users': users, 'squads': squads}, sort_keys=True))
    require(not any(users[k] for k in ('created', 'deleted', 'errors')), 'unexpected user sync result')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--at', type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if Path('.env').exists() or args.at.tzinfo is None:
        sys.exit('Run offline without .env and supply a timezone-aware cutoff')
    logging.disable(logging.CRITICAL)

    def discard_event(*args):
        raise structlog.DropEvent

    structlog.configure(processors=[discard_event])
    sys.addaudithook(local_connections_only)
    try:
        asyncio.run(replay(args.directory.resolve(), args.at.astimezone(UTC)))
    except Conflict as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit('Full-sync rehearsal stopped: ' + type(exc).__name__)


if __name__ == '__main__':
    main()
