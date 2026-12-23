from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import json
import sqlite3
import unittest

from scripts import build_release
from src.source_inputs import digest, json_file


class InputContract(unittest.TestCase):
    def test_self_declared_fingerprints_do_not_authorize_a_different_database(self):
        root=Path(build_release.__file__).parents[1]
        with TemporaryDirectory() as folder:
            entry=Path(folder)/'inputs.json'
            records={}
            for key in ('a','b','cases','raw','selection','ndl','early','egov','aliases','designations','rdf','commentary_publications','nagoya','links'):
                p=root/'corrections'/('court-b.json' if key=='b' else 'court-a.json')
                records[key]=dict(path=str(p),sha256=digest(p))
            entry.write_text(json.dumps(records))
            with self.assertRaises(ValueError):
                build_release.fixed_inputs(entry)

    def test_snapshot_does_not_accept_different_rows_or_indexes(self):
        from src.source_inputs import database_profile
        from scripts.import_court_a import SCHEMA
        with TemporaryDirectory() as folder:
            p=Path(folder)/'test.sqlite3'
            with closing(sqlite3.connect(p)) as db:
                db.executescript(SCHEMA)
                original=database_profile(p)
                db.execute("insert into source_snapshot values ('k',1,'u','h',1,'p','e',0,'v')")
                db.commit()
                one=database_profile(p)
                self.assertNotEqual(original,one)
                db.execute('drop index idx_case_detail_field_key')
                db.commit()
                self.assertNotEqual(one,database_profile(p))
                db.execute("insert into parse_receipt values ('unknown',2,'{}')")
                db.commit()
                with self.assertRaises(ValueError):
                    database_profile(p)

    def test_incomplete_baseline_is_rejected(self):
        from scripts.freeze_baseline import check
        with TemporaryDirectory() as folder:
            p=Path(folder)
            (p/'baseline.json').write_text('{}')
            with self.assertRaises(ValueError):
                check(p)

    def test_existing_comparison_folder_is_not_reused(self):
        from scripts.freeze_baseline import freeze
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(FileExistsError):
                freeze(root/'missing.json', root)

    def test_new_database_must_use_a_separate_path(self):
        from scripts.prepare_inputs import prepare
        with TemporaryDirectory() as folder:
            root = Path(build_release.__file__).parents[1]
            cases = json_file(root/'config/release-inputs.json')['inputs']['cases']
            with self.assertRaisesRegex(ValueError, '別ファイル'):
                prepare(Path(folder)/'local.json', root/cases['path'])

    def test_reimport_requires_full_match_and_remains_pinned(self):
        from contextlib import chdir
        from shutil import copyfile
        from unittest.mock import patch
        from scripts import prepare_inputs as inputs, freeze_baseline as snapshots
        from scripts.import_court_a import SCHEMA
        from src.court_a_raw import open_raw, store_html, write_manifest
        from src.source_inputs import database_profile, save_json

        with TemporaryDirectory() as folder, chdir(folder):
            root=Path.cwd().resolve()
            raw=root/'data/raw/v1'
            raw.mkdir(parents=True)
            paths={k:raw/k for k in inputs.KEYS}
            (root/'config').mkdir()
            for key in ('aliases','links','designations'):
                paths[key]=root/'config'/key
            (root/'corrections').mkdir()
            for key in ('a','b'):
                paths[key]=root/f'corrections/court-{key}.json'
            for key,path in paths.items():
                if key not in {'raw','cases','selection'}:
                    path.write_text(key)
            with closing(open_raw(paths['raw'])) as db, db:
                h,size=store_html(db,'detail','1',b'source')
            write_manifest(paths['selection'],{1:(h,size)})
            with closing(sqlite3.connect(paths['cases'])) as db, db:
                db.executescript(SCHEMA)
                db.execute("insert into source_snapshot values ('k',1,'u',?,?,'p','e',0,'v')",(h,size))
            other=raw/'rebuilt.sqlite3'
            copyfile(paths['cases'],other)
            settings=root/'config/release.json'
            definition=root/'config/release-inputs.json'
            save_json(settings,dict(data_version=1))
            save_json(definition,dict(data_version=1,release_sha256=digest(settings),scope=dict(selected=1),
                court_a_profile=database_profile(other),
                inputs={k:dict(path=p.relative_to(root).as_posix(),sha256=digest(p)) for k,p in paths.items()}))
            local=root/'data/inputs.json'
            with patch.multiple(inputs,ROOT=root,DEFINITION=definition,RELEASE=settings), \
                 patch.multiple(snapshots,DEFINITION=definition,RELEASE=settings):
                inputs.prepare(local,other)
                with self.assertRaises(FileExistsError):
                    inputs.prepare(local,other)
                alias=root/'linked.sqlite3'
                alias.hardlink_to(paths['cases'])
                with self.assertRaisesRegex(ValueError,'別ファイル'):
                    inputs.prepare(root/'linked.json',alias)
                with self.assertRaisesRegex(ValueError,'別ファイル'):
                    inputs.prepare(root/'alias.json',paths['cases'])
                products=build_release.products(root/'dist',root/'data/work/cases')
                for name,path in products.items():
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_text(name)
                save_json(root/build_release.RECEIPT,dict(definition_sha256=digest(definition),reimport=True,
                    inputs=build_release.fingerprints(inputs.fixed_inputs(local)),
                    products=build_release.fingerprints(products)))
                target=root/'data/snapshots/saved'
                index_hash=snapshots.freeze(local,target,root/'dist')
                self.assertEqual(snapshots.check(target),index_hash)
                self.assertEqual(len(json_file(target/'baseline.json')['files']),31)
                self.assertEqual(sum(p.is_file() for p in target.rglob('*')),15)
                self.assertFalse((target/'data/raw').exists())
                self.assertFalse((target/'dist').exists())
                for name in ('court-a-references.jsonl','court-b-corrections.jsonl'):
                    artifact=root/'data/work/cases'/name
                    artifact.write_text('changed')
                    with self.assertRaisesRegex(ValueError,'成果物'):
                        snapshots.freeze(local,target.parent/'mixed',root/'dist')
                    artifact.write_text('data/work/cases/'+name)
                    self.assertFalse((target/'data/work/cases'/name).exists())
                (root/'dist/manifest.json').write_text('changed')
                with self.assertRaises(ValueError):
                    snapshots.freeze(local,target.parent/'mixed')
                self.assertFalse((target.parent/'mixed').exists())
                saved_db=other.read_bytes()
                with closing(sqlite3.connect(other)) as db, db:
                    db.execute('pragma user_version=7')
                with self.assertRaises(ValueError):
                    snapshots.check(target)
                with self.assertRaisesRegex(ValueError,'Input changed'):
                    inputs.fixed_inputs(local)
                with closing(sqlite3.connect(other)) as db, db:
                    db.execute("update source_snapshot set source_url='other'")
                with self.assertRaisesRegex(ValueError,'論理内容'):
                    inputs.prepare(root/'bad.json',other)
                self.assertFalse((root/'bad.json').exists())
                other.write_bytes(saved_db)
                settings.write_text('{}')
                with self.assertRaisesRegex(ValueError,'版'):
                    inputs.fixed_inputs(local)
            self.assertEqual(snapshots.check(target),index_hash)
            positions=target/'data/work/cases/court-a-source-spans.jsonl'
            self.assertTrue(positions.is_file())
            saved=positions.read_bytes()
            positions.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                snapshots.check(target)
            positions.write_bytes(saved)
            self.assertEqual(json_file(target/'baseline.json')['data_version'],1)
            source=paths['rdf']
            original=source.read_bytes()
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                snapshots.check(target)
            source.unlink()
            with self.assertRaises(ValueError):
                snapshots.check(target)
            source.write_bytes(original)
            self.assertEqual(snapshots.check(target),index_hash)
            duplicate=target/'data/raw/v1/rdf'
            duplicate.parent.mkdir(parents=True)
            duplicate.write_bytes(original)
            with self.assertRaisesRegex(ValueError,'重複'):
                snapshots.check(target)
            duplicate.unlink()
            extra=target/'dist/manifest.json'
            extra.parent.mkdir()
            extra.write_bytes(b'extra')
            with self.assertRaises(ValueError):
                snapshots.check(target)
            extra.unlink()
            receipt=target/build_release.RECEIPT
            data=json_file(receipt)
            data['products']['dist/manifest.json']='0'*64
            receipt.write_text(json.dumps(data))
            index=json_file(target/'baseline.json')
            index['files'][build_release.RECEIPT]=digest(receipt)
            (target/'baseline.json').write_text(json.dumps(index))
            with self.assertRaises(ValueError):
                snapshots.check(target)


    def test_raw_paths_cannot_escape_or_select_a_different_tree(self):
        from scripts.freeze_baseline import input_paths
        with TemporaryDirectory() as folder:
            root=Path(folder)/'data/snapshots/old'
            for value in ('data/raw/../file','../secret','/tmp/secret','D:/raw/file',
                          'data/raw/sub:stream','data/raw/./alias','data/raw//file',r'data\raw\file','config/other'):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    input_paths(root,{'raw':{'path':value}},False)
            files=input_paths(root,{'raw':{'path':'data/raw/set/raw.sqlite3'},
                                    'a':{'path':'corrections/a.json'}},False)
            self.assertEqual(files['raw'],Path(folder)/'data/raw/set/raw.sqlite3')
            self.assertEqual(files['a'],root/'corrections/a.json')
