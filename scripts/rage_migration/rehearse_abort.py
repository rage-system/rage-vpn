"""Inject an interruption into our own importer on a prepared, empty rehearsal target."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from scripts.rage_migration.__main__ import checked_connect
from scripts.rage_migration.plan import Conflict, require


async def check(directory, at, fingerprint):
    root = directory.resolve()
    require(root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0, 'workspace is not private')
    manifest = json.loads((root / 'manifest.json').read_text())
    conn = await checked_connect(root, manifest, 'stage_bedolaga')
    command = [sys.executable, '-m', 'scripts.rage_migration', str(root), '--at', at, '--apply', fingerprint]
    try:
        require(not await conn.fetchval('SELECT EXISTS(SELECT FROM users)'), 'requires an empty target')
        require(not await conn.fetchval("SELECT to_regclass('rage_import.run') IS NOT NULL"), 'target already imported')
        require(not await conn.fetchval('SELECT is_called FROM users_id_seq'), 'target sequence already used')
        require(await conn.fetchval('SELECT pg_try_advisory_lock(7824619218)'), 'another import is running')
        try:
            parallel = await asyncio.create_subprocess_exec(
                *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
            )
            _, error = await parallel.communicate()
            require(parallel.returncode != 0 and b'another import is running' in error, 'parallel import accepted')
        finally:
            await conn.execute('SELECT pg_advisory_unlock(7824619218)')
        child = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )
        try:
            async with asyncio.timeout(180):
                while child.returncode is None:
                    if await conn.fetchval("""SELECT EXISTS(SELECT FROM pg_stat_activity
                        WHERE datname=current_database() AND application_name='rage_offline_target'
                          AND query LIKE 'INSERT INTO users %')"""):
                        break
                    await asyncio.sleep(0.01)
                require(child.returncode is None, 'import exited before fault injection')
        finally:
            if child.returncode is None:
                child.terminate()
            await child.wait()
        require(child.returncode != 0, 'import completed before interruption')
        require(not await conn.fetchval('SELECT EXISTS(SELECT FROM users)'), 'partial users remain')
        require(not await conn.fetchval("SELECT to_regclass('rage_import.run') IS NOT NULL"), 'partial journal remains')
        require(not await conn.fetchval('SELECT is_called FROM users_id_seq'), 'sequence advanced after interruption')
    finally:
        await conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--at', required=True)
    parser.add_argument('--plan', required=True)
    args = parser.parse_args()
    try:
        asyncio.run(check(args.directory, args.at, args.plan))
    except (Conflict, TimeoutError) as error:
        sys.exit(str(error) or 'timed out waiting for import writes')
    print('Parallel import refused. Interrupted transaction rolled back, sequence unchanged.')


if __name__ == '__main__':
    main()
