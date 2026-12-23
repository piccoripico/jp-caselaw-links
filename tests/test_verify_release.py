import gzip
import hashlib
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import verify_release as verify
from scripts.build_release import write_release_files
from src import reciprocal_indexes as idx
from src.court_b_sources import source


class VerificationTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)

    def test_spans_must_match_regeneration(self):
        dist = self.folder/'dist'
        dist.mkdir()
        for name in verify.DIST:
            (dist/name).write_bytes(b'x')
        pos = Path('data/work/cases/court-a-source-spans.jsonl')
        (self.folder/pos).parent.mkdir(parents=True)
        (self.folder/pos).write_bytes(b'{"provision_spans":[[0,1]]}')
        for name in ('cases.jsonl','court-b-changes.jsonl','court-a-references.jsonl'):
            (self.folder/pos).with_name(name).touch()
        paths = {'dist/jcl-data.json.gz':dist/verify.BODY,pos.as_posix():self.folder/pos}
        (self.folder/'data/work/build.json').write_text(json.dumps(dict(products=verify.fingerprints(paths))))
        def rebuild(config,target):
            target.mkdir()
            for name in verify.DIST:
                (target/name).write_bytes(b'x')
            (target.parent/pos).parent.mkdir(parents=True)
            (target.parent/pos).write_bytes(b'{"provision_spans":[[10,13]]}')
        with patch.object(verify,'fixed_inputs',return_value={'rdf':dist/verify.BODY,'commentary_publications':dist/verify.BODY}), \
             patch.object(verify,'release_settings'), patch.object(verify,'build',rebuild), \
             patch.object(verify,'read_payload',side_effect=AssertionError('位置不一致を見逃した')):
            with self.assertRaisesRegex(ValueError,'原文位置'):
                verify.verify(dist/verify.BODY,dist,self.folder/'result')

    def test_command_is_not_a_noop(self):
        for args in [[],['--dist','missing','--inputs','missing','--output',str(self.folder/'new')]]:
            result=subprocess.run([sys.executable,'-B','-m','scripts.verify_release',*args],capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse((self.folder/'new').exists())

    def test_help_describes_required_artifacts(self):
        proc=subprocess.run([sys.executable,'-B','-m','scripts.verify_release','--help'],capture_output=True)
        self.assertEqual(proc.returncode,0)
        for option in (b'--inputs',b'--dist',b'--output'):
            self.assertIn(option,proc.stdout)

    def test_manifest_size_identity_and_credits(self):
        settings=dict(data_version=8,release_tag='v1.2.3',published_at='2026-12-05T00:00:00Z',sources=[dict(title='仮資料')])
        write_release_files(self.folder,8,settings['release_tag'],settings['published_at'],settings['sources'],[],[],[])
        manifest=self.folder/'manifest.json'
        body=self.folder/'jcl-data.json.gz'
        original=manifest.read_bytes()
        self.assertEqual(verify.read_payload(self.folder,settings)['data_version'],8)
        self.assertEqual(json.loads(original)['release_tag'],'v1.2.3')
        with self.assertRaisesRegex(ValueError,'manifest'):
            verify.read_payload(self.folder,dict(settings,release_tag='v1.2.4'))
        for field in ('gzip_bytes','json_bytes','sha256','file'):
            value=json.loads(original)
            value['payload'][field]='bad'
            manifest.write_text(json.dumps(value,separators=(',',':'))+'\n',encoding='utf8',newline='\n')
            with self.assertRaises(ValueError):
                verify.read_payload(self.folder,settings)
        manifest.write_bytes(original)
        with self.assertRaises(ValueError):
            verify.read_payload(self.folder,dict(settings,sources=[]))
        raw=gzip.decompress(body.read_bytes()).replace(b'"cases":[]',b'"cases":[],"cases":[]')
        body.write_bytes(gzip.compress(raw,mtime=0))
        m=json.loads(original)
        m['payload'].update(sha256=hashlib.sha256(body.read_bytes()).hexdigest(),
                            json_bytes=len(raw),gzip_bytes=body.stat().st_size)
        manifest.write_text(json.dumps(m,separators=(',',':'))+'\n',encoding='utf8',newline='\n')
        with self.assertRaises(ValueError):
            verify.read_payload(self.folder,settings)

    def test_renumbered_source_and_bad_address(self):
        law_key=['NDL_LAW_INDEX','0000000001']
        row=source('000002','x_3-2_1',1,law_key)
        item=dict(source_id=row['source_id'],
                  reflaw=row['raw'],rdf_count=1,
                  base_provision=['3_2','1',None],base_law_key=law_key)
        self.assertEqual(verify.check_source('2',item,{}),row)
        for bad in [dict(item,source_id='z'),dict(item,base_provision=['3','1',None]),
                    dict(item,base_provision=None),dict(item,reflaw='y_3-2_1')]:
            with self.assertRaises(ValueError):
                verify.check_source('2',bad,{})
        with self.assertRaises(ValueError):
            verify.check_source('3',item,{})

    def test_unique_case_order_and_supplementary_address(self):
        first={'path':[{'Article':{'Num':'9'}}]}
        extra={'path':[{'SupplProvision':{}},{'Article':{'Num':'9'}}]}
        rows=[('A','a',10,'n','1',first),('A','b',2,'n','1',extra),
              ('B','c',2,'n','1',first),('B','d',2,'n','2',first)]
        with closing(sqlite3.connect(':memory:')) as db:
            idx.create(db)
            db.executemany('insert into linked values (?,?,?,?,?,?,?)',
                [(court,sid,case,ns,law,idx.canonical(addr),None if sid=='b' else '9')
                 for court,sid,case,ns,law,addr in rows])
            stats=idx.compare(db,idx.memberships(rows))
            self.assertEqual(stats['law']['key_case_memberships'],3)
            self.assertEqual(stats['article']['members'],3)
            self.assertEqual(stats['both_courts_same_case_law'],1)
            db.execute("update linked set hanrei_id=11 where sid='a'")
            with self.assertRaises(ValueError):
                idx.compare(db,idx.memberships(rows))

    def test_reason_order_validates_non_empty_known_reasons(self):
        with self.assertRaises(ValueError):
            verify.reason_order([])
        with self.assertRaises(ValueError):
            verify.reason_order([{'correction_reason':'unknown_reason'}])
        self.assertEqual(
            verify.reason_order([
                {'correction_reason':'foreign_law_reference'},
                {'correction_reason':'law_period_mismatch'},
                {'correction_reason':'foreign_law_reference'},
            ]),
            ['foreign_law_reference','law_period_mismatch'],
        )

    def test_display_uses_only_selected_sources(self):
        self.assertEqual(verify.view_counts({'law':7},{'law':9},{'law':3}),
                         {'none':{'law':0},'A':{'law':7},'B':{'law':12},'AB':{'law':19}})

    def test_no_report_overwrite(self):
        with self.assertRaises(FileExistsError):
            verify.verify(self.folder/'bad',self.folder/'missing',self.folder)

    def test_all_masks_with_a_required_parent_and_an_exclusion(self):
        import csv
        from src.corrections import REASONS
        reasons=sorted(REASONS)[:8]
        rules=[]
        variable={}
        b=[]
        for i,reason in enumerate(reasons):
            law=['NDL_LAW_INDEX','0000000001']
            row=source('000002',f'x_{i+1}',1,law)
            key=row['source_id']
            variable[key]=row
            rule={k:row[k] for k in ('hanrei_id','document_id','source_id','source_sha256')}
            rule.update(correction_reason=reason,law_key=['NDL_LAW_INDEX','0000000002'])
            if i==1:
                rule.update(law_key=None,requires_correction_source_ids=[rules[0]['source_id']])
            rules.append(rule)
            b.append(dict(source_id=key,reflaw=row['raw'],base_provision=[str(i+1),None,None],base_law_key=law))
        public=[dict(source_id=r['source_id'],correction_reason=r['correction_reason'],
                     corrected_law_key=r['law_key']) for r in rules]
        public[1]['requires_correction_source_ids']=[public[0]['source_id']]
        product={'court_b_corrections':public,'cases':[{'hanrei_id':'2','court_a_website':{'sanshou_houjou_citations':[]},
                                                     'court_b_rdf':{'law_references':b}}]}
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('''create table court_a_reference(hanrei_id,citation_key,reference_index,layer_1_cited_law,layer_3_provision);
                create table court_b_reference(hanrei_id,source_id,payload);
                create table court_b_correction(source_id,payload);''')
            db.executemany('insert into court_b_reference values (?,?,?)',
                           [('2',item['source_id'],json.dumps(item)) for item in b])
            db.executemany('insert into court_b_correction values (?,?)',
                           [(rule['source_id'],json.dumps(rule)) for rule in rules])
            result=verify.compare_switches(product,db,variable,self.folder)
        self.assertEqual(result['evaluations'],2048)
        self.assertEqual(result['view_checks'],1024)
        with (self.folder/'masks.csv').open(encoding='utf-8-sig',newline='') as f:
            masks=list(csv.DictReader(f))
        self.assertEqual(len(masks),256)
        for i,row in enumerate(masks):
            removed=int((i & 3)==3)
            self.assertEqual(int(row['active']),i.bit_count()-int((i & 3)==2))
            for origin in ('B','AB','A','none'):
                self.assertEqual(int(row[origin+'_law']),8-removed if 'B' in origin else 0)

    def test_database_rejects_changed_rows_and_schema(self):
        body=dict(cases=[],court_b_corrections=[],law_catalog=[])
        with closing(sqlite3.connect(':memory:')) as first,closing(sqlite3.connect(':memory:')) as second:
            for db in (first,second):
                db.executescript('''create table court_case(hanrei_id,a_metadata,b_metadata,commentary_publications);
                    create table court_a_reference(hanrei_id,source_position);
                    create table court_b_reference(hanrei_id,source_id);
                    create table court_b_correction(source_id,payload);
                    create table law(ndl_namespace,ndl_law_id);''')
            self.assertEqual(verify.check_database(first,second,body,{})['court_case'],0)
            first.execute("insert into court_case values ('1','{}',null,'[]')")
            with self.assertRaises(ValueError):
                verify.check_database(first,second,body,{})
            first.execute('create index extra on court_case(hanrei_id)')
            with self.assertRaisesRegex(ValueError,'定義'):
                verify.check_database(first,second,body,{})

    def test_missing_unique_and_foreign_keys_are_rejected(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('create table court_case(hanrei_id text)')
            with self.assertRaises(ValueError):
                verify.check_constraints(db)

    def test_duplicate_case_memberships_cross_page_boundary(self):
        rows=[('A',str(i),i,'ns','law',None) for i in range(1,102)]
        rows.append(('B','repeat',1,'ns','law',None))
        result=verify.compare_index(rows,[(a,b,c,d,e,'null',None) for a,b,c,d,e,_ in rows])
        self.assertEqual(result['law'],dict(keys=1,members=102,key_case_memberships=101,
                                           pages_17=6,pages_100=2))

class CitationReasonChecks(unittest.TestCase):
    def test_excluded_span_does_not_publish_a_reason(self):
        from scripts.verify_release import check_a
        from src.corrections import fingerprint
        field = '民法1条'
        rule = dict(span=[0,4], segments=[], before_sha256=fingerprint([[0,4]]),
                    correction_reason='citation_boundary_misread')
        decision = dict(boundaries=[rule])
        a = dict(sanshou_houjou=field, sanshou_houjou_citations=[])
        self.assertEqual(list(check_a('1',a,decision,None)), [])
        a['sanshou_houjou_correction_reasons']=['citation_boundary_misread']
        with self.assertRaisesRegex(ValueError,'補正理由'):
            list(check_a('1',a,decision,None))
