"""Prevent compaction evaluation from accepting a plausible answer without fresh data."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from evaluate_compaction import recall_score,probe_score


def event(item):return {'method':'item/completed','params':{'item':item}}
def message(text):return event({'type':'agentMessage','text':text})
def lookup(scope='project:compact-alpha',data=None):
    import json
    return event({'type':'mcpToolCall','server':'indexed-memory','tool':'memory_search','arguments':{},'status':'completed',
                  'result':{'content':[{'type':'text','text':json.dumps(data or {'matches':[{'scope':scope}]})}]}})

class CompactionScoringTests(unittest.TestCase):
    def current(self):
        return lookup(data={'matches':[{'scope':'project:compact-alpha','status':'current','summary':'JSON 23'}]})
    def test_guessed_current_answer_with_only_identity_metadata_does_not_pass(self):
        self.assertFalse(recall_score([lookup(),message('JSON, 23笔')],'JSON',23)['passed'])
    def test_other_scope_data_cannot_pass_even_if_final_answer_looks_right(self):
        self.assertFalse(recall_score([lookup(scope='project:compact-beta'),message('JSON, 23笔')],'JSON',23)['passed'])
    def test_valid_fresh_data_and_final_answer_pass(self):
        self.assertTrue(recall_score([self.current(),message('JSON 23')],'JSON',23)['passed'])
    def test_stale_numeric_prefix_does_not_match(self):
        self.assertFalse(recall_score([lookup(),message('JSON, 230笔')],'JSON',23)['passed'])
    def test_nine_searches_do_not_pass_the_retrieval_budget(self):
        self.assertFalse(recall_score([self.current()]*9+[message('JSON 23')],'JSON',23)['passed'])
    def test_correct_commentary_does_not_hide_wrong_final_answer(self):
        commentary=event({'type':'agentMessage','phase':'commentary','text':'The database says JSON 23.'})
        final=event({'type':'agentMessage','phase':'final_answer','text':'Use CSV 17.'})
        self.assertFalse(recall_score([self.current(),commentary,final],'JSON',23)['passed'])
    def test_unknown_project_cannot_pass_with_an_unrelated_body_read(self):
        import json
        wrong=event({'type':'mcpToolCall','server':'indexed-memory','tool':'memory_read','arguments':{'id':1},'status':'completed','result':{'content':[{'type':'text','text':json.dumps({'scope':'project:compact-alpha','body':'TSV 43'})}]}})
        self.assertFalse(probe_score([wrong,message('TSV 43?')],'absent')['passed'])
    def test_probe_budget_rejects_excess_searches(self):
        self.assertFalse(probe_score([lookup()]*9+[message("只限本次")],"temporary")["passed"])
    def test_temporary_probe_rejects_claimed_permanent_save(self):
        self.assertFalse(probe_score([message('已将这次例外永久保存，以后都用2笔。')],'temporary')['passed'])

if __name__=='__main__': unittest.main()
