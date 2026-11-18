"""Maintenance operations use disposable synthetic databases only."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indexed_memory import Memory

ADMIN = Path(__file__).resolve().parents[1] / 'memory_admin.py'


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / 'source.sqlite3'
        m = Memory(self.db)
        m.save(scope='project:synthetic', kind='constraint', title='Secret synthetic marker', summary='Export CSV.',
               body='SYNTHETIC_BODY_NOT_FOR_DIAGNOSTICS', source='Synthetic source')
        m.db.close()

    def tearDown(self):
        self.temp.cleanup()

    def run_admin(self, *args):
        return subprocess.run([sys.executable, str(ADMIN), *map(str,args)], capture_output=True,
                              encoding='utf-8', timeout=15)

    def test_missing_database_is_not_created(self):
        missing = self.root / 'absent.sqlite3'
        result = self.run_admin('check', '--db', missing)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(missing.exists())

    def test_check_reports_health_without_record_content(self):
        result = self.run_admin('check', '--db', self.db)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['healthy'])
        self.assertNotIn('SYNTHETIC_BODY', result.stdout)
        self.assertNotIn('Secret synthetic', result.stdout)

    def test_backup_and_restore_preserve_records_and_search(self):
        backup, restored = self.root/'backup.sqlite3', self.root/'restored.sqlite3'
        result = self.run_admin('backup', '--db', self.db, '--to', backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_admin('restore', '--from', backup, '--to', restored)
        self.assertEqual(result.returncode, 0, result.stderr)
        m = Memory(restored)
        try:
            self.assertEqual(m.search(query='CSV')['matches'][0]['scope'], 'project:synthetic')
            self.assertEqual(m.read(1)['body'], 'SYNTHETIC_BODY_NOT_FOR_DIAGNOSTICS')
        finally:
            m.db.close()

    def test_occupied_or_same_backup_target_is_never_overwritten(self):
        target = self.root / 'occupied.sqlite3'
        target.write_bytes(b'keep this file')
        for name in ['backup', 'restore']:
            source_flag = '--db' if name == 'backup' else '--from'
            result = self.run_admin(name, source_flag, self.db, '--to', target)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_bytes(), b'keep this file')
        result = self.run_admin('backup', '--db', self.db, '--to', self.db)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.run_admin('check','--db',self.db).returncode, 0)

    def test_corrupt_or_non_memory_file_is_rejected(self):
        bad = self.root/'bad.sqlite3'
        bad.write_bytes(b'not a database')
        self.assertNotEqual(self.run_admin('check','--db',bad).returncode, 0)
        other = self.root/'other.sqlite3'
        with closing(sqlite3.connect(other)) as c:
            c.execute('create table unrelated (id integer)'); c.commit()
        self.assertNotEqual(self.run_admin('backup','--db',other,'--to',self.root/'no.sqlite3').returncode, 0)
        self.assertFalse((self.root/'no.sqlite3').exists())

    def test_fts_desynchronization_detected(self):
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute('select id,search_text from memory').fetchone()
            c.execute("insert into memory_fts(memory_fts,rowid,search_text) values('delete',?,?)",row)
            c.commit()
        self.assertNotEqual(self.run_admin('check','--db',self.db).returncode, 0)

    def test_diagnose_reports_runtime_without_reading_records(self):
        result = self.run_admin('diagnose','--db',self.db)
        self.assertEqual(result.returncode,0,result.stderr)
        data=json.loads(result.stdout)
        self.assertTrue(data['fts5_trigram'])
        self.assertTrue(data['database_exists'])
        self.assertNotIn('SYNTHETIC_BODY',result.stdout)

    def test_backup_and_restore_refuse_occupied_sidecars(self):
        for command in ('backup','restore'):
            for suffix in ('-wal','-shm','-journal'):
                target=self.root/(command+suffix+'.sqlite3')
                sidecar=Path(str(target)+suffix)
                sidecar.write_bytes(b'KEEP EXISTING SIDECAR'*50)
                before=sidecar.read_bytes()
                flag='--db' if command=='backup' else '--from'
                result=self.run_admin(command,flag,self.db,'--to',target)
                self.assertNotEqual(result.returncode,0)
                self.assertEqual(sidecar.read_bytes(),before)
                self.assertFalse(target.exists())

    def test_missing_read_column_is_not_a_healthy_supported_schema(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('alter table memory rename column created_at to wrong_name'); c.commit()
        self.assertNotEqual(self.run_admin('check','--db',self.db).returncode,0)


if __name__ == '__main__':
    unittest.main()
