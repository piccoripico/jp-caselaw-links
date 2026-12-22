from pathlib import Path
from unittest import TestCase

from src.source_inputs import digest, json_file


ROOT = Path(__file__).resolve().parents[1]


class RepositoryFiles(TestCase):
    def test_byte_preservation(self):
        attrs = ROOT / '.gitattributes'
        self.assertTrue(attrs.is_file(), 'Fixed JSON and JSONL must retain line endings')
        directives = attrs.read_text(encoding='utf8').splitlines()
        for pattern in ('/config/*.json', '/corrections/*.json', '/snapshots/*.jsonl'):
            self.assertIn(pattern + ' -text', directives)

    def test_published_inputs(self):
        spec = json_file(ROOT / 'config/release-inputs.json')
        self.assertEqual(digest(ROOT / 'config/release.json'), spec['release_sha256'])
        for item in spec['inputs'].values():
            if not item['path'].startswith('data/'):
                self.assertEqual(digest(ROOT / item['path']), item['sha256'], item['path'])

    def test_private_files_are_excluded(self):
        rules = (ROOT / '.gitignore').read_text(encoding='utf8').splitlines()
        for pattern in ('/data/', '/dist/', '*.sqlite3', '*.sqlite3-*', '*.ttl', '*.ttl.gz', '*.zip'):
            self.assertIn(pattern, rules)

    def test_public_guides_do_not_run_private_tools(self):
        for guide in (ROOT / 'README.md', ROOT / 'README.en.md', *(ROOT / 'docs').glob('*.md')):
            text = guide.read_text(encoding='utf8')
            for command in ('data.tools.', 'data/tools/'):
                self.assertNotIn(command, text, guide.name)

    def test_release_files_are_excluded_except_template(self):
        rules = (ROOT / '.gitignore').read_text(encoding='utf8').splitlines()
        for pattern in ('*.xlsx', 'jcl-data*.json.gz', 'jcl-data*.json', 'law-catalog*.json.gz'):
            self.assertIn(pattern, rules)
        self.assertGreater(rules.index('!/templates/jcl.xlsx'), rules.index('*.xlsx'))

    def test_ci_runs_on_both_systems(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf8')
        for value in ('ubuntu-24.04', 'windows-latest', '3.13.5', '--require-hashes', 'unittest discover'):
            self.assertIn(value, workflow)
