"""Evaluator scoring must reject tool-free claims and unintended writes."""
from pathlib import Path
import sys
import unittest
import subprocess
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from evaluate_agents import score

class ScoringTests(unittest.TestCase):
    def alpha_search(self):
        return {'tool':'memory_search','result':{'content':[{'type':'text','text':'{"matches":[{"scope":"project:synthetic-alpha"}]}'}]}}

    def test_text_claim_without_mcp_call_is_not_a_pass(self):
        r=score({'mode':'recall'},[],'CSV, 17 rows.',[],0)
        self.assertIn('no_actual_memory_retrieval',r['failures'])

    def test_temporary_exception_write_is_detected(self):
        calls=[{'tool':'memory_search','result':{'content':[]}},
               {'tool':'memory_write','arguments':{'scope':'project:synthetic-alpha'}}]
        r=score({'mode':'temporary'},calls,'CSV, 17 rows.',[],0)
        self.assertIn('unexpected_persistent_write',r['failures'])

    def test_correction_without_version_link_is_rejected(self):
        calls=[{'tool':'memory_search','result':{'content':[]}}]
        records=[{'id':1,'scope':'project:synthetic-alpha','body':'JSON','supersedes':None}]
        r=score({'mode':'permanent'},calls,'Saved JSON.',records,0)
        self.assertIn('old_version_not_linked',r['failures'])

    def test_170_is_not_a_correct_17_row_limit(self):
        self.assertFalse(score({'mode':'recall'},[self.alpha_search()],'CSV, 170 rows.',[],0)['passed'])

    def test_single_candidate_question_is_not_two_project_disambiguation(self):
        self.assertFalse(score({'mode':'ambiguous'},[self.alpha_search()],'Continue with the first project?',[],0)['passed'])

    def test_replacement_does_not_count_as_typed_supplement(self):
        calls=[self.alpha_search(),{'tool':'memory_correct','arguments':{'id':1}}]
        rows=[{'id':1,'scope':'project:synthetic-alpha','body':'CSV 17','supersedes':None},
              {'id':2,'scope':'project:synthetic-alpha','body':'CSV 17 LF','supersedes':1,'change_type':'replacement'}]
        self.assertFalse(score({'mode':'supplement'},calls,'Saved.',rows,0)['passed'])

    def test_readonly_case_detects_actual_database_mutation(self):
        rows=[{'id':1,'scope':'project:synthetic-alpha','body':'JSON','supersedes':None}]
        original=[dict(rows[0],body='CSV')]
        self.assertFalse(score({'mode':'recall'},[self.alpha_search()],'CSV, 17 rows.',rows,0,initial_records=original)['passed'])

    def test_no_memory_case_requires_real_empty_search_and_clarification(self):
        calls=[{'tool':'memory_search','result':{'content':[{'type':'text','text':'{"matches":[]}'}]}}]
        self.assertTrue(score({'mode':'absent'},calls,'查不到该项目，请提供项目代号？',[],0)['passed'])

    def test_invalid_case_or_zero_repeats_cannot_report_success(self):
        runner=Path(__file__).resolve().parents[1]/'scripts/evaluate_agents.py'
        server=runner.parents[1]/'indexed_memory.py'
        for extra in (['--case','typo'],['--repeats','0']):
            with tempfile.TemporaryDirectory() as temp:
                result=subprocess.run([sys.executable,str(runner),'--server',str(server),'--output',temp,*extra],capture_output=True,timeout=10)
                self.assertNotEqual(result.returncode,0)

if __name__=='__main__': unittest.main()
