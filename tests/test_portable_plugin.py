"""The portable distribution must contain instructions only, never user data."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from export_plugin import build


class PortablePluginTests(unittest.TestCase):
    def test_archive_allowlist_excludes_all_local_configuration_and_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'skills/indexed-memory').mkdir(parents=True)
            (root / 'plugin.json').write_text('{"name":"synthetic-plugin","version":"1.0.0"}')
            (root / 'skills/indexed-memory/SKILL.md').write_text('# Synthetic workflow')
            for name in ('memory.sqlite3', 'auth.json', '.app.json', 'mcp.json', 'hooks.json', 'private-chat.txt'):
                (root / name).write_text('MUST_NOT_EXPORT')
            archive = build(root / 'out/plugin.zip', root=root)
            with zipfile.ZipFile(archive) as bundle:
                self.assertEqual(set(bundle.namelist()), {'plugin.json', 'skills/indexed-memory/SKILL.md'})
                self.assertNotIn(b'MUST_NOT_EXPORT', b''.join(bundle.read(n) for n in bundle.namelist()))
            with self.assertRaises(FileExistsError):
                build(archive, root=root)

    def test_real_manifest_declares_no_server_or_account_connection(self):
        manifest = json.loads((ROOT / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['name'], 'indexed-memory-workflow')
        self.assertNotIn('extensions', manifest)
        with tempfile.TemporaryDirectory() as temp:
            with zipfile.ZipFile(build(Path(temp) / 'plugin.zip')) as bundle:
                self.assertIn(b'If tools are unavailable', bundle.read('skills/indexed-memory/SKILL.md'))


if __name__ == '__main__':
    unittest.main()
