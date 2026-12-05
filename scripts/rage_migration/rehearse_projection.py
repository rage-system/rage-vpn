"""Replay a panel snapshot in memory against a closed rehearsal target. Output counts only."""

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from scripts.rage_migration.__main__ import checked_connect
from scripts.rage_migration.plan import Conflict, require


async def replay(directory, at):
    # Load application settings only after the offline configuration is in place.
    from app.services.panel_sync.projection import (  # noqa: PLC0415
        BULK_SNAPSHOT,
        project_onto_subscription,
        read_panel_user,
    )

    root = directory.resolve()
    require(root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0, 'workspace is not private')
    manifest = json.loads((root / 'manifest.json').read_text())
    async with AsyncExitStack() as stack:
        target = await checked_connect(root, manifest, 'stage_bedolaga')
        stack.push_async_callback(target.close)
        panel = await checked_connect(root, manifest, 'stage_remnawave')
        stack.push_async_callback(panel.close)
        for connection in (target, panel):
            await stack.enter_async_context(connection.transaction(isolation='repeatable_read', readonly=True))
        require(await target.fetchval('SELECT bool_or(runtime_released) FROM rage_import.run') is False, 'open target')
        rows = await target.fetch("""
            SELECT remnawave_id, status, end_date, is_trial, imported_panel_identity,
                   remnawave_short_uuid, subscription_url, subscription_crypto_link, traffic_used_gb,
                   traffic_limit_gb, device_limit, connected_squads
            FROM subscriptions
        """)
        source = await panel.fetch("""
            SELECT u.id, u.status, u.short_uuid, u.expire_at AT TIME ZONE 'UTC' AS expire_at,
                   u.traffic_limit_bytes, u.hwid_device_limit, t.used_traffic_bytes,
                   ARRAY(SELECT internal_squad_uuid::text FROM internal_squad_members m
                         WHERE m.user_id=u.id ORDER BY internal_squad_uuid) AS active_internal_squads
            FROM users u LEFT JOIN user_traffic t USING (id)
        """)
        snapshots = {r['id']: read_panel_user(dict(r)) for r in source}
        changes = Counter()
        for row in rows:
            sub = SimpleNamespace(**dict(row))
            sub.imported_panel_identity = json.loads(sub.imported_panel_identity)
            sub.connected_squads = json.loads(sub.connected_squads)
            snapshot = snapshots[sub.remnawave_id]
            require(sub.remnawave_short_uuid == snapshot.short_uuid, 'panel short code mismatch')
            changes.update(project_onto_subscription(sub, snapshot, policy=BULK_SNAPSHOT, now=at))
    print(json.dumps({'subscriptions': len(rows), 'changed_fields': dict(changes)}, sort_keys=True))
    require(not changes, 'panel projection differs from import at cutoff')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--at', type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if Path('.env').exists() or args.at.tzinfo is None:
        sys.exit('Run offline without .env and supply a timezone-aware cutoff')
    os.environ.update(BOT_TOKEN='123456789:isolated_test_token', DATABASE_URL='sqlite+aiosqlite:///:memory:')
    try:
        asyncio.run(replay(args.directory, args.at))
    except Conflict as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit('Projection stopped: ' + type(exc).__name__)
