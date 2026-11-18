"""Synthetic retrieval regression and before/after character measurements."""
import argparse
from contextlib import ExitStack, closing
import importlib.util
import json
from pathlib import Path
import tempfile


def evaluate(server):
    spec = importlib.util.spec_from_file_location('memory_under_test', server)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as temp, ExitStack() as cleanup:
        db = Path(temp) / 'synthetic.sqlite3'
        memory = module.Memory(db)
        cleanup.enter_context(closing(memory.db))
        record = dict(scope='project:alpha', kind='constraint', title='Export format',
                      summary='Official exports use CSV.', body='Official exports use UTF-8 CSV. ' + ('Synthetic context. ' * 100).strip(),
                      source='Synthetic confirmation A', tags=['示範目錄', '星砂型錄', 'catalogue'])
        first = memory.save(**record)['id']
        other = memory.save(**dict(record, scope='project:beta', summary='Official exports use XML.',
                                  body='Official exports use XML.', tags=['示範目錄', '月岩型錄']))['id']
        memory.db.close()
        memory = module.Memory(db)
        cleanup.enter_context(closing(memory.db))
        replacement = {k: v for k, v in record.items() if k not in ('scope', 'tags')}
        replacement.update(summary='Official exports use JSON.', body='Official exports use JSON.', source='Synthetic permanent correction A')
        current = memory.correct(first, **replacement)['id']
        cases = [
            ('restart and correction', dict(scope='project:alpha'), {current}),
            ('Chinese alias after correction', dict(query='星砂型錄', scope='project:alpha'), {current}),
            ('English alias after correction', dict(query='catalogue', scope='project:alpha'), {current}),
            ('same name scoped alpha', dict(query='示範目錄', scope='project:alpha'), {current}),
            ('same name scoped beta', dict(query='示範目錄', scope='project:beta'), {other}),
            ('same name ambiguous', dict(query='示範目錄'), {current, other}),
            ('history', dict(scope='project:alpha', include_history=True), {first, current}),
            ('no match', dict(query='不存在的名稱'), set()),
        ]
        results = []
        for name, arguments, expected in cases:
            response = memory.search(**arguments)
            found = {m['id'] for m in response['matches']}
            assert all('body' not in m for m in response['matches'])
            results.append(dict(case=name, correct_hits=len(found & expected), wrong_hits=len(found - expected),
                                missed=len(expected - found), index_characters=len(json.dumps(response, ensure_ascii=False)),
                                body_characters=0, passed=found == expected))
        assert memory.read(first)['status'] == 'superseded'
        assert memory.read(first)['body'] == record['body']
        assert memory.read(current)['source'] == 'Synthetic permanent correction A'
        # Explicitly clearing aliases remains possible.
        cleared = memory.correct(current, **dict(replacement, tags=[], source='Synthetic alias removal'))['id']
        assert memory.read(cleared)['tags'] == []
        memory.db.close()
        return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', type=Path, default=Path(__file__).resolve().parents[1] / 'indexed_memory.py')
    parser.add_argument('--measure-only', action='store_true')
    args = parser.parse_args()
    results = evaluate(args.server)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    if not args.measure_only:
        assert all(r['passed'] for r in results), 'Retrieval regression: correction lost optional aliases'

