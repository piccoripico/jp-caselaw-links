import gzip
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import build_release as release
from src.court_b_sources import source
from src.law_identity import Catalogue
from src.source_inputs import digest


class JointBuild(unittest.TestCase):
    def test_missing_or_external_corrections_are_rejected(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            entry = root / 'inputs.json'
            inputs = {}
            for key in ('a','b','cases','raw','selection','ndl','early','egov','aliases','designations',
                        'caseinfo','dbpedia','ontology','rdf','commentary_publications','nagoya','links'):
                path = Path(release.__file__).resolve().parents[1] / 'corrections/court-a.json'
                inputs[key] = {'path': str(path), 'sha256': digest(path)}
            entry.write_text(json.dumps(inputs), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'correction source'):
                release.fixed_inputs(entry)
            del inputs['b']
            entry.write_text(json.dumps(inputs), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'inputs'):
                release.fixed_inputs(entry)

    def test_ordinary_build_joins_by_case_and_keeps_empty_documents(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            paths = {k:root/k for k in ('cases','selection','a','b','caseinfo','dbpedia','ontology','rdf','commentary_publications','aliases','ndl',
                                        'early','egov','nagoya','links','designations')}
            for key in ('aliases','early','designations','links','a'):
                paths[key].write_text('[]' if key in ('links','a') else '{}')
            for key in ('caseinfo','dbpedia'):
                with gzip.open(paths[key],'wt',encoding='utf8') as file:
                    file.write('@prefix dbp: <http://ja.dbpedia.org/resource/> .\n')
            paths['commentary_publications'].write_bytes(gzip.compress(b'{"rows":[]}', mtime=0))
            paths['ontology'].write_text('caselawp:reflawCore a owl:ObjectProperty ; rdfs:label "判断の中で参照している法令"@ja ;',encoding='utf8')
            pins = {str(case):('abc',1) for case in (31,32,4)}
            with closing(sqlite3.connect(paths['cases'])) as db:
                db.execute('create table source_snapshot(hanrei_id,source_sha256,byte_size)')
                db.executemany('insert into source_snapshot values (?, ?, ?)',
                               [(case,*pair) for case,pair in pins.items()])
                db.execute('create table result_row(ndl_law_id,detail_url_raw)')
                db.execute("insert into result_row values ('0000000001','https://hourei.ndl.go.jp/simple/detail?lawId=0000000001')")
                db.commit()
            cases = {case:dict(sanshou_houjou=None,saiban_nengappi_iso='2020-01-01',genshin_saiban_nengappi_iso=None) for case in pins}
            with gzip.open(paths['rdf'],'wt',encoding='utf8') as file:
                for case in ('000031','000032','000099'):
                    for kind in 'DJT':
                        file.write(f'caselaw:{kind}{case}\n  caselawp:id "{case}";\n')
                file.write('caselaw:D000031 caselawp:reflawCore law:X_1 .\n')
                for code in ['X_1','X_2','X_1']:
                    file.write(f'caselaw:D000031 caselawp:reflaw law:{code} .\n')
                    file.write(f'law:{code} a lawo:Clause; lawp:law law:X .\n')
                file.write('caselaw:D000099 caselawp:reflaw law:Y .\n')
            rules = []
            for code in ['X_1','X_2']:
                row = source('000031',code,1,None)
                rules.append({k:row[k] for k in ('source_id','source_sha256','document_id','hanrei_id')})
                rules[-1].update(correction_reason='reference_identified_from_court_record',
                                 law_key=['NDL_LAW_INDEX','0000000001'])
            rules.sort(key=lambda r:r['source_id'],reverse=True)
            paths['b'].write_text(json.dumps(rules))
            catalogue = Catalogue([('0000000001','甲法','平成元年法律第1号')])
            output = root / 'built'
            settings = root/'release.json'
            options = json.loads((Path(release.__file__).parents[1]/'config/release.json').read_bytes())
            options['rdf_sha256']=digest(paths['rdf'])
            options['commentary_publications_sha256']=digest(paths['commentary_publications'])
            if not any(s['dataset_id']=='COMMENTARY_PUBLICATIONS' for s in options['sources']):
                idx_i = next(i for i,s in enumerate(options['sources']) if s['dataset_id']=='NDL_LAW_INDEX')
                options['sources'].insert(idx_i, {'dataset_id':'COMMENTARY_PUBLICATIONS','title':'t','provider':'p','source_url':'u','terms_url':'u','transformations':'t'})
            settings.write_text(json.dumps(options))
            with (patch.object(release,'RELEASE',settings),patch.object(release,'fixed_inputs',return_value=paths),
                  patch.object(release,'read_manifest',return_value=pins),
                  patch.object(release,'read_a_cases',return_value=cases),
                  patch.object(release,'read_catalogue',return_value=catalogue),
                  patch.object(catalogue,'index_titles'),patch.object(release,'egov_laws',return_value=[]),
                  patch.object(release,'sources',return_value=[])):
                paths['ndl']=paths['cases']
                inputs = {'cases': {'sha256': digest(paths['cases']), 'reimport': False},
                          'a': {'sha256': digest(paths['a'])}}
                (root/'inputs.json').write_text(json.dumps(inputs))
                release.build(root/'inputs.json',output)
            receipt = json.loads((root / release.RECEIPT).read_bytes())
            self.assertEqual(list(receipt['inputs'].items()),
                             [('a', digest(paths['a'])), ('cases', digest(paths['cases']))])
            self.assertEqual({f.name for f in output.iterdir()},
                             {'manifest.json','jcl-data.json.gz','jcl.sqlite3'})
            with gzip.open(output/'jcl-data.json.gz') as stream:
                payload=json.load(stream)
            normal = 'https://hourei.ndl.go.jp/#/detail?lawId=0000000001'
            self.assertEqual(payload['law_catalog'][0]['ndl_law_index_url'],normal)
            with closing(sqlite3.connect(output/'jcl.sqlite3')) as stored:
                self.assertEqual(stored.execute('select ndl_law_index_url,ndl_law_index_normal_url from law').fetchone(),
                                 ('https://hourei.ndl.go.jp/simple/detail?lawId=0000000001',normal))
            self.assertEqual([r['hanrei_id'] for r in payload['cases']],['4','31','32'])
            self.assertEqual(payload['court_b_corrections'],[
                dict(source_id=r['source_id'],correction_reason=r['correction_reason'],corrected_law_key=r['law_key'])
                for r in reversed(rules)])
            with closing(sqlite3.connect(output/'jcl.sqlite3')) as stored:
                self.assertEqual(stored.execute('pragma integrity_check').fetchall(),[('ok',)])
                self.assertEqual(stored.execute('pragma foreign_key_check').fetchall(),[])
                self.assertEqual(stored.execute('select count(*) from court_b_correction').fetchone(),(2,))
                self.assertEqual([release.public_case(x) for x in release.case_output(stored)],payload['cases'])
                for case in payload['cases']:
                    for ref in (case['court_b_rdf'] or {}).get('law_references',[]):
                        self.assertNotIn('rdf_count',ref)
                        self.assertNotIn('occurrence_count',ref)
                self.assertEqual(stored.execute('select ndl_law_id from law').fetchall(),[('0000000001',)])
            output=root/'data/work/cases'
            def rows(name):
                return [json.loads(line) for line in (output/name).read_text('utf8').splitlines()]
            self.assertTrue((output/'cases.jsonl').is_file(), 'joint cases missing')
            absent,linked,empty = rows('cases.jsonl')
            self.assertEqual([r['hanrei_id'] for r in (absent,linked,empty)], ['4','31','32'])
            self.assertIsNone(absent['court_b_rdf'])
            self.assertEqual(empty['court_b_rdf']['id'],'000032')
            self.assertEqual(empty['court_b_rdf']['law_references'],[])
            refs = linked['court_b_rdf']['law_references']
            self.assertEqual([r['reflawCore'] for r in refs if 'reflawCore' in r],['X_1'])
            self.assertEqual([r['source_id'] for r in refs],[r['source_id'] for r in reversed(rules)])
            self.assertEqual({r['reflaw']:r['rdf_count'] for r in refs},{'X_1':2,'X_2':1})
            for ref in refs:
                fields={'source_id','rdf_count','base_law_key','base_provision','reflaw'}
                if ref['reflaw']=='X_1':
                    fields.add('reflawCore')
                self.assertEqual(set(ref),fields)
            self.assertTrue(all(r['base_law_key'] is None for r in refs))
            self.assertEqual(rows('court-b-corrections.jsonl'),rules[::-1])
            changes = rows('court-b-changes.jsonl')
            self.assertEqual(len(changes),2)
            self.assertTrue(all(r['before'][0] is None and r['after'][0]==rules[0]['law_key']
                                for r in changes))

            self.assertEqual([r['law_key'] for r in rows('laws.jsonl')],[rules[0]['law_key']])
