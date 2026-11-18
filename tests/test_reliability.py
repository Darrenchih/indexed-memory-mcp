"""Synthetic behavioral tests for identities, bounded reads and version semantics."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indexed_memory import Memory, dispatch

RECORD = dict(scope='project:alpha', kind='constraint', title='Export rule',
              summary='Official export is CSV; preview at most 17 rows.',
              body='Export CSV. Preview at most 17 rows.', source='Synthetic user confirmation',
              tags=['星砂型錄'])


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'memory.sqlite3'
        self.memory = Memory(self.path)

    def tearDown(self):
        self.memory.db.close()
        self.temp.cleanup()

    def test_scope_rename_relocation_and_same_name_do_not_merge(self):
        m = self.memory
        m.scope_upsert('project:alpha', '示範目錄', 'Synthetic A', aliases=['星砂型錄'], paths=['C:/demo/old'])
        m.scope_upsert('project:beta', '示範目錄', 'Synthetic B', aliases=['月岩型錄'])
        result = m.scope_search('示範目錄')
        self.assertEqual({r['scope'] for r in result['matches']}, {'project:alpha', 'project:beta'})
        self.assertTrue(result['ambiguous'])
        m.scope_upsert('project:alpha', '星砂新版', 'Synthetic rename', paths=['D:/demo/new'])
        for alias in ['星砂型錄', 'C:/demo/old', 'D:/demo/new', '星砂新版']:
            self.assertEqual([r['scope'] for r in m.scope_search(alias)['matches']], ['project:alpha'])
        m.save(**dict(RECORD, tags=[]))
        self.assertEqual(len(m.search('星砂新版')['matches']), 1)
        self.assertEqual(m.scope_search('月岩型錄')['matches'][0]['scope'], 'project:beta')

    def test_truncated_scope_results_cannot_claim_unique_identity(self):
        for suffix in ['a', 'b', 'c']:
            self.memory.scope_upsert('project:'+suffix, '共同名稱', 'Synthetic')
        result = self.memory.scope_search('共同名稱', limit=1)
        self.assertTrue(result['truncated'])
        self.assertTrue(result['ambiguous'])

    def test_search_serialized_budget_and_no_full_bodies(self):
        for i in range(10):
            self.memory.save(**dict(RECORD, title='Rule '+str(i), summary='X'*300))
        result = self.memory.search(scope='project:alpha', limit=10, max_chars=1000)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), 1000)
        self.assertTrue(result['truncated'])
        self.assertTrue(result['matches'])
        self.assertTrue(all('body' not in r for r in result['matches']))

    def test_body_chunks_reconstruct_exact_original_within_budget(self):
        body = ('虛構內容 "\\\n' * 600).strip()
        identifier = self.memory.save(**dict(RECORD, body=body))['id']
        parts, offset = [], 0
        for _ in range(100):
            result = self.memory.read(identifier, max_chars=1000, offset=offset)
            self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), 1000)
            parts.append(result['body'])
            if not result['body_truncated']:
                break
            self.assertGreater(result['next_offset'], offset)
            offset = result['next_offset']
        self.assertEqual(''.join(parts), body)

    def test_session_lifetime_rejected_without_any_write(self):
        with self.assertRaisesRegex(ValueError, 'session'):
            self.memory.save(**RECORD, lifetime='session')
        self.assertEqual(self.memory.search(scope='project:alpha')['matches'], [])
        identifier = self.memory.save(**RECORD)['id']
        with self.assertRaisesRegex(ValueError, 'session'):
            self.memory.correct(identifier, **{k:v for k,v in RECORD.items() if k!='scope'}, lifetime='session')
        self.assertEqual(self.memory.read(identifier)['status'], 'current')

    def test_supplement_preserves_body_and_separate_source(self):
        identifier = self.memory.save(**RECORD)['id']
        new = self.memory.amend(identifier, 'Use LF line endings.', 'CSV; 17 rows; LF endings.', 'Synthetic supplement')['id']
        value = self.memory.read(new)
        self.assertIn(RECORD['body'], value['body'])
        self.assertIn('Use LF line endings.', value['body'])
        self.assertEqual(value['change_type'], 'supplement')
        self.assertEqual(value['source'], 'Synthetic supplement')
        self.assertEqual(self.memory.read(identifier)['source'], RECORD['source'])
        self.assertEqual(self.memory.read(identifier)['superseded_by'], new)
        retry = self.memory.amend(identifier, 'Use LF line endings.', 'CSV; 17 rows; LF endings.', 'Synthetic supplement')
        self.assertFalse(retry['created'])

    def test_two_clients_correcting_same_version_have_one_winner(self):
        identifier = self.memory.save(**RECORD)['id']
        def change(format_name):
            m = Memory(self.path)
            try:
                return m.correct(identifier, kind='constraint', title='Export rule', summary=format_name,
                                 body=format_name, source='Synthetic concurrent '+format_name)
            except ValueError:
                return None
            finally:
                m.db.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            values = list(pool.map(change, ['JSON', 'XML']))
        self.assertEqual(sum(v is not None for v in values), 1)
        self.assertEqual(len(self.memory.search(scope='project:alpha')['matches']), 1)
        self.assertEqual(len(self.memory.search(scope='project:alpha', include_history=True)['matches']), 2)

    def test_old_retry_after_second_correction_cannot_revive_version(self):
        first = self.memory.save(**RECORD)['id']
        replacement = {k:v for k,v in RECORD.items() if k!='scope'}
        second = self.memory.correct(first, **dict(replacement, body='JSON'))['id']
        third = self.memory.correct(second, **dict(replacement, body='XML'))['id']
        retry = self.memory.correct(first, **dict(replacement, body='JSON'))
        self.assertFalse(retry['created'])
        self.assertEqual(retry['status'], 'superseded')
        self.assertEqual(self.memory.search(scope='project:alpha')['matches'][0]['id'], third)

    def test_legacy_schema_migrates_without_rewriting_records(self):
        first = self.memory.save(**RECORD)['id']
        self.memory.db.close()
        with closing(sqlite3.connect(self.path)) as db:
            # A pre-upgrade database has no change_type column.
            columns = {r[1] for r in db.execute('pragma table_info(memory)')}
            if 'change_type' in columns:
                db.execute('alter table memory drop column change_type')
        self.memory = Memory(self.path)
        self.assertEqual(self.memory.read(first)['body'], RECORD['body'])
        self.assertEqual(self.memory.read(first)['change_type'], 'original')

    def test_mcp_validates_budget_and_exposes_new_tools(self):
        tools = dispatch(self.memory, {'id':1,'method':'tools/list'})['result']['tools']
        names = {t['name'] for t in tools}
        self.assertTrue({'memory_scope_upsert','memory_scope_search','memory_amend'} <= names)
        response = dispatch(self.memory, {'id':1,'method':'tools/call','params':{
            'name':'memory_search','arguments':{'scope':'project:alpha','max_chars':0}}})
        self.assertTrue(response['result']['isError'])


if __name__ == '__main__':
    unittest.main()

