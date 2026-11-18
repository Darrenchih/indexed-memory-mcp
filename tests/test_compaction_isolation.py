"""Compaction tests isolate Codex configuration and never copy authentication files."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from evaluate_compaction import isolated_profile, external_auth

class CompactionIsolationTests(unittest.TestCase):
    def test_profile_contains_only_selected_guide_and_no_auth_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);guide=root/'guide.md';guide.write_text('Synthetic guide')
            home,skill,env=isolated_profile(root/'run',guide)
            self.assertEqual(Path(env['CODEX_HOME']),home)
            self.assertEqual(skill.read_text(),'Synthetic guide')
            self.assertFalse((home/'auth.json').exists())
            self.assertFalse((home/'hooks.json').exists())
            marker=root/'selected.txt'
            subprocess.run([sys.executable,'-c','import os,sys;from pathlib import Path;Path(sys.argv[1]).write_text(os.environ["CODEX_HOME"])',str(marker)],env=env,check=True)
            self.assertEqual(Path(marker.read_text()),home)
    def test_external_auth_uses_only_access_token_and_account_id_in_memory(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'auth.json'
            path.write_text(json.dumps({'tokens':{'access_token':'synthetic-access','refresh_token':'MUST_NOT_COPY_REFRESH','id_token':'MUST_NOT_COPY_ID','account_id':'synthetic-account'}}))
            before=path.read_bytes();value=external_auth(path)
            self.assertEqual(value,{'type':'chatgptAuthTokens','accessToken':'synthetic-access','chatgptAccountId':'synthetic-account'})
            self.assertEqual(path.read_bytes(),before)
            self.assertNotIn('REFRESH',json.dumps(value))

if __name__=='__main__':unittest.main()
