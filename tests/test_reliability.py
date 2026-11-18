"""Synthetic behavioral tests for identities, bounded reads and version semantics."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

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

    def test_quoted_alias_is_literal_and_scope_index_stays_compact(self):
        self.memory.scope_upsert('project:quoted', 'Current name', 'Synthetic', aliases=['旧"别名'])
        self.assertEqual(self.memory.scope_search('旧"别名')['matches'][0]['scope'], 'project:quoted')
        for i in range(2):
            aliases = [('alias-'+str(i)+'-'+str(j)+'-').ljust(290,'x') for j in range(18)]
            self.memory.scope_upsert('project:many', 'Many aliases', 'Synthetic', aliases=aliases)
        value = self.memory.scope_search('Many aliases')
        self.assertEqual(value['matches'][0]['scope'], 'project:many')
        self.assertLessEqual(len(json.dumps(value,ensure_ascii=False)), 4000)

    def test_partial_registration_still_disambiguates_legacy_same_name(self):
        for suffix in ('alpha','beta'):
            self.memory.save(**dict(RECORD,scope='project:'+suffix,tags=['Atlas']))
        self.memory.scope_upsert('project:alpha','Atlas','Synthetic')
        result=self.memory.scope_search('Atlas')
        self.assertEqual({m['scope'] for m in result['matches']},{'project:alpha','project:beta'})
        self.assertTrue(result['ambiguous'])

    def test_exact_stable_scope_does_not_match_another_scope_prefix(self):
        self.memory.scope_upsert('project:alpha','Atlas','Synthetic')
        self.memory.scope_upsert('project:alpha-tools','Atlas tools','Synthetic')
        result=self.memory.scope_search('project:alpha')
        self.assertEqual([m['scope'] for m in result['matches']],['project:alpha'])
        self.assertFalse(result['ambiguous'])

    def test_legacy_backslash_path_and_multiword_alias_remain_searchable(self):
        self.memory.save(**dict(RECORD,tags=['C:\\Repo\\Legacy']))
        self.assertEqual(len(self.memory.search('C:\\Repo\\Legacy')['matches']),1)
        self.memory.scope_upsert('project:alpha','Dahlia','Synthetic')
        self.assertEqual(len(self.memory.search('Dahlia secondary')['matches']),1)

    def test_interrupted_migration_rolls_back_schema_and_backfill(self):
        first=self.memory.save(**RECORD)['id']
        replacement={k:v for k,v in RECORD.items() if k!='scope'}
        second=self.memory.correct(first,**dict(replacement,body='JSON'))['id']
        self.memory.db.close()
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('alter table memory drop column change_type'); c.commit()
        real_connect=sqlite3.connect
        opened=[]
        def denied_connect(*args,**kwargs):
            c=real_connect(*args,**kwargs); opened.append(c)
            def authorize(action,table,column,*_):
                return sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_UPDATE and table=='memory' and column=='change_type' else sqlite3.SQLITE_OK
            c.set_authorizer(authorize)
            return c
        try:
            with patch('indexed_memory.sqlite3.connect',side_effect=denied_connect):
                with self.assertRaises(sqlite3.DatabaseError): Memory(self.path)
        finally:
            for c in opened: c.close()
        self.memory=Memory(self.path)
        self.assertEqual(self.memory.read(second)['change_type'],'replacement')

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
        replacement = {k:v for k,v in RECORD.items() if k!='scope'}
        second = self.memory.correct(first, **dict(replacement, body='JSON'))['id']
        self.memory.db.close()
        with closing(sqlite3.connect(self.path)) as db:
            # A pre-upgrade database has no change_type column.
            columns = {r[1] for r in db.execute('pragma table_info(memory)')}
            if 'change_type' in columns:
                db.execute('alter table memory drop column change_type')
        self.memory = Memory(self.path)
        self.assertEqual(self.memory.read(first)['body'], RECORD['body'])
        self.assertEqual(self.memory.read(first)['change_type'], 'original')
        self.assertEqual(self.memory.read(second)['change_type'], 'replacement')

    def test_mcp_validates_budget_and_exposes_new_tools(self):
        tools = dispatch(self.memory, {'id':1,'method':'tools/list'})['result']['tools']
        names = {t['name'] for t in tools}
        self.assertTrue({'memory_scope_upsert','memory_scope_search','memory_amend'} <= names)
        response = dispatch(self.memory, {'id':1,'method':'tools/call','params':{
            'name':'memory_search','arguments':{'scope':'project:alpha','max_chars':0}}})
        self.assertTrue(response['result']['isError'])
        identifier=self.memory.save(**dict(RECORD,body='"'*1500))['id']
        chunk=dispatch(self.memory, {'id':2,'method':'tools/call','params':{
            'name':'memory_read','arguments':{'id':identifier,'max_chars':1000}}})['result']
        self.assertFalse(chunk.get('isError',False))
        self.assertLessEqual(len(chunk['content'][0]['text']),1000)
        self.assertTrue(json.loads(chunk['content'][0]['text'])['body_truncated'])

    def test_empty_optional_query_is_scoped_listing_not_global_dump(self):
        self.memory.save(**RECORD)
        result=dispatch(self.memory,{'id':3,'method':'tools/call','params':{
            'name':'memory_search','arguments':{'scope':'project:alpha','query':''}}})['result']
        self.assertFalse(result.get('isError',False))
        self.assertEqual(len(json.loads(result['content'][0]['text'])['matches']),1)
        invalid=dispatch(self.memory,{'id':4,'method':'tools/call','params':{
            'name':'memory_search','arguments':{'query':'   '}}})['result']
        self.assertTrue(invalid['isError'])


if __name__ == '__main__':
    unittest.main()

