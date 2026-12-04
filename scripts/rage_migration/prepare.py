"""Restore a pair of PostgreSQL 18 custom archives into a new private Unix-socket cluster."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    for name in ('rage', 'remnawave'):
        parser.add_argument('--' + name, type=Path, required=True)
        parser.add_argument('--' + name + '-sha256', required=True)
    args = parser.parse_args()
    root = args.directory.resolve()
    if Path('.env').exists():
        raise SystemExit('Run bootstrap from a checkout without .env')
    if not re.fullmatch(r'[/a-zA-Z0-9._-]+', str(root)):
        raise SystemExit('Use a simple absolute path for the workspace')
    os.umask(0o077)
    root.mkdir(mode=0o700, exist_ok=False)
    socket = root / 'socket'
    socket.mkdir()
    env = {
        'PATH': os.environ['PATH'],
        'LC_ALL': 'C.UTF-8',
        'TZ': 'UTC',
        'PGHOST': str(socket),
        'PGPORT': '5432',
        'PGDATABASE': 'postgres',
    }
    if 'LD_LIBRARY_PATH' in os.environ:
        env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    with (root / 'prepare.log').open('wb') as log:

        def run(*cmd, capture=False, extra=None):
            return subprocess.run(  # noqa: S603 -- fixed PostgreSQL executables with separate arguments
                cmd,
                env=env | (extra or {}),
                check=True,
                stderr=subprocess.DEVNULL if cmd[0] == 'pg_restore' else log,
                stdout=subprocess.PIPE if capture else log,
            ).stdout

        if not re.search(rb'PostgreSQL\) 18\.', run('postgres', '--version', capture=True)):
            raise SystemExit('PostgreSQL 18 is required')
        hashes = {}
        for name in ('rage', 'remnawave'):
            archive = getattr(args, name)
            with archive.open('rb') as f:
                hashes[name] = hashlib.file_digest(f, 'sha256').hexdigest()
            if hashes[name] != getattr(args, name + '_sha256').lower():
                raise SystemExit('Archive checksum mismatch: ' + name)
            toc = run('pg_restore', '--list', archive, capture=True)
            if not all(
                re.search(pattern, toc, re.MULTILINE)
                for pattern in (
                    rb'^;\s+dbname: ' + name.encode() + rb'$',
                    rb'^;\s+Format: CUSTOM$',
                    rb'Dumped from database version: 18\.',
                )
            ):
                raise SystemExit('Archive header mismatch: ' + name)
        run('initdb', '-D', root / 'data', '--auth-local=peer', '--auth-host=reject', '--encoding=UTF8')
        # Socket path is supplied as a configuration string, never shell input.
        with (root / 'data/postgresql.conf').open('a') as f:
            f.write(f"\nlisten_addresses = ''\nunix_socket_directories = '{socket}'\n")
            f.write('log_min_messages = panic\nlog_min_error_statement = panic\n')
        run('pg_ctl', '-D', root / 'data', '-l', root / 'postgres.log', '-w', 'start')
        try:
            for name in hashes:
                db = 'stage_' + name
                run('createdb', '-T', 'template0', db)
                run(
                    'pg_restore',
                    '--exit-on-error',
                    '--no-owner',
                    '--no-acl',
                    '--no-tablespaces',
                    '-j',
                    '3',
                    '-d',
                    db,
                    getattr(args, name),
                )
                run(
                    'psql',
                    '-X',
                    '-v',
                    'ON_ERROR_STOP=1',
                    '-c',
                    f'ALTER DATABASE {db} SET default_transaction_read_only=on',
                )
            run('createdb', '-T', 'template0', 'stage_bedolaga')
            run(
                sys.executable,
                '-c',
                'import asyncio; from app.database.migrations import run_alembic_upgrade; '
                'asyncio.run(run_alembic_upgrade())',
                extra={
                    'BOT_TOKEN': '123456789:isolated_test_token',
                    'DEBUG': 'false',
                    'DATABASE_URL': f'postgresql+asyncpg:///stage_bedolaga?host={socket}',
                },
            )
            cluster = run('psql', '-XAtc', 'SELECT system_identifier FROM pg_control_system()', capture=True)
            (root / 'manifest.json').write_text(json.dumps({'cluster': cluster.decode().strip(), 'sha256': hashes}))
        except BaseException:
            run('pg_ctl', '-D', root / 'data', '-m', 'fast', '-w', 'stop')
            raise
    print('Isolated copies and Bedolaga schema ready.')


if __name__ == '__main__':
    main()
