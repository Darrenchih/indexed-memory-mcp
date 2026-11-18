"""Local maintenance. Existing databases only; backup/restore never overwrite."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import sys
import tempfile


def open_existing(path):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError('Database file does not exist.')
    return sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=10)


def inspect(connection):
    quick = [row[0] for row in connection.execute('PRAGMA quick_check')]
    if quick != ['ok']:
        raise ValueError('SQLite integrity check failed.')
    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {'memory', 'memory_fts'} <= tables:
        raise ValueError('Not an indexed-memory database.')
    required = {'id','scope','kind','title','summary','body','source','tags','search_text','supersedes','created_at'}
    if not required <= {r[1] for r in connection.execute('PRAGMA table_info(memory)')}:
        raise ValueError('Unsupported memory schema.')
    if connection.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise ValueError('Version or foreign-key check failed.')
    try:
        # rank=1 also checks that the external-content index matches memory.
        # The integrity command requires write access but all work is rolled back.
        connection.execute("INSERT INTO memory_fts(memory_fts, rank) VALUES('integrity-check', 1)")
    finally:
        connection.rollback()
    return {'healthy': True, 'records': connection.execute('SELECT count(*) FROM memory').fetchone()[0],
            'scopes': connection.execute('SELECT count(DISTINCT scope) FROM memory').fetchone()[0]}


def backup(source, target):
    source = Path(source).expanduser().resolve()
    requested = Path(target).expanduser().absolute()
    if requested.is_symlink():
        raise FileExistsError('Destination is an existing symlink.')
    target = requested.resolve()
    if source == target:
        raise ValueError('Source and destination must differ.')
    def check_target():
        for item in (target, *(Path(str(target)+s) for s in ('-wal','-shm','-journal'))):
            if item.exists() or item.is_symlink():
                raise FileExistsError('Destination database or SQLite sidecar already exists.')
    check_target()
    with closing(open_existing(source)) as original:
        inspect(original)
        target.parent.mkdir(parents=True, exist_ok=True)
        # SQLite only opens a private staging DB. It never touches destination
        # sidecars, even if another process creates one during publication.
        with tempfile.TemporaryDirectory(prefix='.indexed-memory-backup-', dir=target.parent) as temp:
            stage = Path(temp) / 'snapshot.sqlite3'
            with closing(sqlite3.connect(stage)) as destination:
                original.backup(destination)
                health = inspect(destination)
            check_target()
            descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(descriptor, 'wb') as output, stage.open('rb') as snapshot:
                    shutil.copyfileobj(snapshot, output)
                    output.flush()
                    os.fsync(output.fileno())
            except BaseException:
                target.unlink()
                raise
    return {**health, 'destination': str(target), 'overwritten': False}


def diagnose(path):
    with closing(sqlite3.connect(':memory:')) as connection:
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5(text, tokenize='trigram')")
    return {'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
            'fts5_trigram': True, 'database_exists': Path(path).expanduser().is_file(),
            'server_exists': Path(__file__).with_name('indexed_memory.py').is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('check','diagnose','backup'):
        sub = commands.add_parser(name)
        sub.add_argument('--db', required=True, type=Path)
        if name == 'backup':
            sub.add_argument('--to', required=True, type=Path)
    restore = commands.add_parser('restore')
    restore.add_argument('--from', dest='source', required=True, type=Path)
    restore.add_argument('--to', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'diagnose':
            result = diagnose(args.db)
        elif args.command == 'check':
            with closing(open_existing(args.db)) as connection:
                result = inspect(connection)
        elif args.command == 'backup':
            result = backup(args.db, args.to)
        else:
            result = backup(args.source, args.to)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error) as error:
        print(json.dumps({'healthy': False, 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
