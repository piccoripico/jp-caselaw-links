import hashlib
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest


class WireContract(unittest.TestCase):
    def test_reference_field_preserves_whitespace_empty_and_missing(self):
        import sqlite3
        from scripts.build_release import read_sanshou_houjou
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('''create table case_detail_field(hanrei_id,canonical_field_key,raw_text);
                insert into case_detail_field values ('1','sanshou_houjou','　架空民事法1条\n次行'),
                ('2','sanshou_houjou',''),('3','holding','別の欄');''')
            self.assertEqual(read_sanshou_houjou(db, {'1','2','3'}), {'1':'　架空民事法1条\n次行','2':''})
            db.execute("insert into case_detail_field values ('1','sanshou_houjou','競合')")
            with self.assertRaisesRegex(ValueError, '参照法条欄'):
                read_sanshou_houjou(db, {'1'})


    def test_case_output_keeps_a_without_b_and_preserves_linked_b_document(self):
        import sqlite3
        from scripts.build_release import case_output
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript("""
                create table court_case(hanrei_id, a_metadata, b_metadata, commentary_publications);
                create table court_a_reference(hanrei_id, citation_key, reference_index, layer_1_cited_law, layer_2_version_qualifier, layer_3_provision,source_text,correction_reasons,source_position);
                create table court_b_reference(hanrei_id, source_id, payload);
                insert into court_case values ('10', '{}', '{"id":"000010","case_numbers":[]}', '[]'), ('2', '{}', null, '[]');
            """)
            self.assertEqual(list(case_output(db)),[
                {'hanrei_id':'2','court_a_website':{'sanshou_houjou_citations':[]},'court_b_rdf':None,'commentary_publications':[]},
                {'hanrei_id':'10','court_a_website':{'sanshou_houjou_citations':[]},'court_b_rdf':{'id':'000010','case_numbers':[],'law_references':[]},'commentary_publications':[]},
            ])

    def test_law_link_uses_ndl_even_without_x(self):
        from scripts.build_release import wire_law
        key=('NDL_LAW_INDEX','9000000004')
        url='https://hourei.ndl.go.jp/simple/detail?lawId=9000000004'
        result=wire_law(key,('仮想手続規則',None,url),set(),set())
        self.assertEqual(result['ndl_law_index_url'],'https://hourei.ndl.go.jp/#/detail?lawId=9000000004')
        self.assertIsNone(result['egov_law_url'])
        self.assertIsNone(result['nagoya_law_database_url'])
        with self.assertRaisesRegex(ValueError,'複数'):
            wire_law(key,('仮想手続規則',None,url),{'x','y'},set())

    def test_reproducible_gzip_and_manifest_measure_real_bytes(self):
        from scripts.build_release import write_release_files
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            paths=[root/'one',root/'two']
            for item in paths:
                item.mkdir()
                write_release_files(item,1,'v1.0.0','2026-12-05T00:00:00Z',[],[],iter([{'hanrei_id':'1'}]),[])
            for name in ('manifest.json','jcl-data.json.gz'):
                self.assertEqual((paths[0]/name).read_bytes(),(paths[1]/name).read_bytes())
            manifest=json.loads((paths[0]/'manifest.json').read_bytes())
            self.assertEqual(manifest['schema_version'],2)
            self.assertEqual(manifest['release_tag'],'v1.0.0')
            self.assertEqual(manifest['data_version'],1)
            compact=(paths[0]/'jcl-data.json.gz').read_bytes()
            self.assertEqual(manifest['payload']['gzip_bytes'],len(compact))
            self.assertEqual(manifest['payload']['sha256'],hashlib.sha256(compact).hexdigest())

    def test_dependent_correction_only_applies_when_selected_and_prerequisites_active(self):
        from scripts.verify_release import active_ids, effective_b
        item={'base_law_key':['NDL_LAW_INDEX','9000000005'],'base_provision':None,'reflaw':'x','source_id':'c'}
        rules={'c':{'corrected_law_key':None,'correction_reason':'law_or_provision_not_uniquely_identified','requires_correction_source_ids':['p','q']},
               'p':{'correction_reason':'law_period_mismatch'},'q':{'correction_reason':'law_period_mismatch'}}
        self.assertTrue(effective_b(item,rules.get('c'),active_ids(rules,set()))[3])
        self.assertEqual(effective_b(item,rules.get('c'),active_ids(rules,{'law_period_mismatch'}))[0],item['base_law_key'])
        self.assertFalse(effective_b(item,rules.get('c'),active_ids(rules,{'law_or_provision_not_uniquely_identified'}))[3])

