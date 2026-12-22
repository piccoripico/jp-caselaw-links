import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.package_release import ROOT, catalog, default_output, package
from scripts import package_release


class PackageRelease(TestCase):
    def test_distribution_manifest(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            files = {}
            for name in ('jcl-data.xlsx', 'jcl-data.json.gz', 'law-catalog.json.gz'):
                data = name.encode()
                (folder/name).write_bytes(data)
                files[name] = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            body = files['jcl-data.json.gz']
            receipt = dict(release_tag='v2.0.0', schema_version=2, data_version=3,
                           payload=dict(sha256=body['sha256'], gzip_bytes=body['bytes']))
            body.update(schema_version=2, data_version=3)
            extra = folder/'private.txt'
            extra.touch()
            with self.assertRaises(ValueError):
                package_release.write_manifest(folder, receipt)
            extra.unlink()
            (folder/'jcl-data.xlsx').unlink()
            with self.assertRaises(ValueError):
                package_release.write_manifest(folder, receipt)
            (folder/'jcl-data.xlsx').write_bytes(b'jcl-data.xlsx')
            (folder/'jcl-data.json.gz').write_bytes(b'JCL-data.json.gz')
            with self.assertRaises(ValueError):
                package_release.write_manifest(folder, receipt)
            (folder/'jcl-data.json.gz').write_bytes(b'jcl-data.json.gz')
            package_release.write_manifest(folder, receipt)
            manifest = json.loads((folder/'manifest.json').read_bytes())
            self.assertEqual(manifest, dict(release_tag='v2.0.0', files=files))

    def test_full_catalog(self):
        def law(key):
            return ('法令', None, f'https://hourei.ndl.go.jp/simple/detail?lawId={key}')

        a, b = '0000000001', '0000000002'
        early = {'00000003': ('布告', None, 'https://dajokan.ndl.go.jp/simple/detail?lawId=00000003')}
        links = [('nagoya', 'z', a), ('nagoya', 'b', a), ('egov', 'e', a)]
        documents = [(p, d) for p, d, k in links] + [('egov', 'x'), ('egov', 'x'), ('nagoya', 'y')]
        data = catalog({b: law(b), a: law(a)}, early, documents, links)
        rows = data['laws']
        self.assertEqual([r['law_key'][1] for r in rows], [a, b, '00000003'])
        self.assertEqual(rows[0]['nagoya_document_ids'], ['b', 'z'])
        self.assertEqual(rows[0]['egov_law_ids'], ['e'])
        self.assertEqual(rows[1]['egov_law_ids'], [])
        self.assertEqual(rows[2]['ndl_law_index_url'], 'https://dajokan.ndl.go.jp/#/detail?lawId=00000003')
        self.assertEqual(data['unmatched'], {'egov_law_ids': ['x'], 'nagoya_document_ids': ['y']})
        for extra in [('egov', 'x', 'unknown'), ('egov', 'e', b), ('egov', 'absent', a)]:
            with self.assertRaises(ValueError):
                catalog({a: law(a), b: law(b)}, early, documents, links + [extra])

    def test_existing_destination_is_untouched(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                package(Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_default_output_uses_release_tag(self):
        tag = json.loads((ROOT/'config/release.json').read_text(encoding='utf8'))['release_tag']
        self.assertEqual(default_output(), ROOT/'data/releases'/tag)
