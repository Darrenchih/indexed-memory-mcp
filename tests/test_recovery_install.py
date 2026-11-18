from pathlib import Path
import json
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from install_recovery import make_config,merge,install

class RecoveryInstallerTests(unittest.TestCase):
    def test_preserves_other_hooks_and_install_is_idempotent(self):
        existing={'description':'Keep this','hooks':{'SessionStart':[{'matcher':'startup','hooks':[{'type':'command','command':'echo unrelated'}]}],'Stop':[{'hooks':[{'type':'command','command':'echo stop'}]}]}}
        new=make_config('python','/trusted/memory_recovery.py','/state','/skill',windows=False)
        result=merge(existing,new)
        self.assertEqual(result['hooks']['Stop'],existing['hooks']['Stop'])
        self.assertEqual(result['hooks']['SessionStart'][0],existing['hooks']['SessionStart'][0])
        self.assertEqual(existing['description'],'Keep this')
        self.assertEqual(merge(result,new),result)
    def test_real_file_install_backs_up_previous_and_leaves_trust_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); skill=root/'SKILL.md';skill.write_text('Synthetic guide')
            home=root/'codex';home.mkdir(); target=home/'hooks.json';target.write_text('{"description":"old","hooks":{}}')
            original=target.read_bytes()
            value=install(root/'installed',skill,home,root/'state')
            self.assertEqual(Path(value['backup']).read_bytes(),original)
            self.assertIn('not modified',value['trust'])
            again=install(root/'installed',skill,home,root/'state')
            self.assertFalse(again['changed']);self.assertIsNone(again['backup'])
    def test_malformed_existing_config_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); skill=root/'SKILL.md';skill.write_text('Guide');home=root/'codex';home.mkdir();target=home/'hooks.json';target.write_text('not JSON')
            with self.assertRaises(ValueError): install(root/'installed',skill,home,root/'state')
            self.assertEqual(target.read_text(),'not JSON')

if __name__=='__main__': unittest.main()
