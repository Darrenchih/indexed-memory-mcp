"""Actual legacy PowerShell installer, with only external Codex registration stubbed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
POWERSHELL=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'

@unittest.skipUnless(sys.platform=='win32' and POWERSHELL.exists(),'Windows PowerShell 5.1 only')
class InstallerTests(unittest.TestCase):
    def test_installs_under_powershell_51_without_modifying_user_registration(self):
        with tempfile.TemporaryDirectory(prefix='memory installer ') as temp:
            root=Path(temp); binary=root/'bin'; binary.mkdir()
            (binary/'codex.cmd').write_text('@echo off\n@echo %*>>"%INSTALL_TEST_CALLS%"\n@exit /b 0\n',encoding='ascii')
            env=os.environ.copy(); env['PATH']=str(binary)+os.pathsep+env['PATH']; env['INSTALL_TEST_CALLS']=str(root/'calls.txt')
            result=subprocess.run([str(POWERSHELL),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'install.ps1'),
                                   '-InstallDirectory',str(root/'program'),'-SkillsDirectory',str(root/'skills'),
                                   '-DatabasePath',str(root/'data/memory.sqlite3')],env=env,capture_output=True,encoding='utf-8',errors='replace',timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            for name in ('indexed_memory.py','memory_admin.py'):
                self.assertEqual((root/'program'/name).read_bytes(),(ROOT/name).read_bytes())
            self.assertTrue((root/'skills/indexed-memory/SKILL.md').is_file())
            calls=(root/'calls.txt').read_text()
            self.assertIn('mcp add indexed-memory',calls)
            self.assertIn('memory.sqlite3',calls)
            self.assertFalse((root/'data/memory.sqlite3').exists())

if __name__=='__main__': unittest.main()
