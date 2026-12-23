from copy import deepcopy
import unittest
from scripts.export_court_a_snapshot import snapshot_rows
from src.court_a_generation import spans, candidates, references
from src.law_identity import Catalogue
from src.corrections import decisions, text_hash, fingerprint, boundaries


class Publication(unittest.TestCase):
    def setUp(self):
        self.db = Catalogue([('0000000001','架空法','平成2年法律1号')])
        self.text = '架空法1条'
        key, _, baseline = next(candidates('1',self.text,spans(self.text),self.db))
        self.ref = deepcopy(baseline[0])
        self.rule = dict(citation_key=key,reference_index=0,reference=self.ref,
                         before_sha256=fingerprint(baseline),correction_reason='provision_address_misread')
        self.record = dict(hanrei_id='1',field_sha256=text_hash(self.text),references=[self.rule])

    def apply(self):
        return references('1', self.text, self.db, decisions([self.record])['1'])

    def public(self):
        r = dict(self.ref, citation_key=self.rule['citation_key'],reference_index=0)
        return next(snapshot_rows({'cases':[{'hanrei_id':'1','court_a_website':{'sanshou_houjou_citations':[r]}}]}))

    def test_date_and_reference_can_share_a_case(self):
        change=dict(before_sha256=text_hash('昭和30年1月1日'),date_wareki='昭和29年1月1日',correction_basis='case_history')
        self.record['date_corrections']={'saiban_nengappi':change}
        self.ref['layer_3_provision']={'path':[{'Article':{'Num':'2'}}]}
        self.assertEqual(self.apply()[0]['layer_3_provision'],self.ref['layer_3_provision'])

    def test_group_is_one_reference_with_each_main_article(self):
        from src.reciprocal_indexes import memberships
        first={'path':[{'Article':{'Num':'2'}}]}
        second={'path':[{'Article':{'Num':'1'}}]}
        for locations in ([first],[first,second]):
            group={'grouped_locations':locations}
            self.ref['layer_3_provision']=group
            ref,=self.apply()
            self.assertEqual(ref['layer_3_provision'],group)
            self.assertEqual(self.public()['layer_3_provision'],group)
            index=memberships([('A','sample',1,'NDL_LAW_INDEX','0000000001',group)])
            self.assertEqual({k[2] for k in index['article']},
                             {r['path'][0]['Article']['Num'] for r in locations})
            self.assertEqual(len(index['address']),1)

    def test_invalid_group_never_accepted(self):
        one={'path':[{'Article':{'Num':'2'}}]}
        for bad in ([one],{'grouped_locations':[]},{'grouped_locations':[None]},
                    {'grouped_locations':[one],**one},{'grouped_locations':[[one]]},
                    {'grouped_locations':[{'grouped_locations':[one]}]}):
            self.ref['layer_3_provision']=bad
            for fn in (self.apply,self.public):
                with self.subTest(location=bad),self.assertRaises(ValueError):
                    fn()

    def test_qualifier_text_and_exact_source_are_distinct(self):
        from src.corrections import restore_text
        from src.court_a_fields import qualifiers
        text='（前）（後）'
        for stored,wanted in [({'field_span':[0,3]},'（前）'),
                              ({'field_spans':[[0,3],[3,6]]},'（前） （後）')]:
            value={'qualifier_text':stored,'qualifying_laws':[]}
            qualifiers(value,True)
            self.assertEqual(restore_text(value,'法1条',text),
                             {'qualifier_text':wanted,'qualifying_laws':[]})
        self.assertEqual(text,'（前）（後）')
        qualifiers({'on_or_before':'2001-04-01','qualifying_laws':[]},False)
        for value in ({'on_or_before':'2001-04-01'},
                      {'qualifier_text':{'field_spans':[[0,3]]},'qualifying_laws':[]},
                      {'qualifier_text':{'field_spans':[[0,3],[2,5]]},'qualifying_laws':[]}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                qualifiers(value,True)

    def test_reject_equal(self):
        with self.assertRaises(ValueError):
            self.apply()

    def test_reject_equal_span(self):
        with self.assertRaises(ValueError):
            boundaries('xyz',[[0,3]],[dict(span=[0,3],segments=[[0,3]],before_sha256=fingerprint([[0,3]]))])

    def test_unresolved(self):
        self.ref['layer_3_provision']={'unresolved':'target'}
        with self.assertRaises(ValueError):
            self.apply()

    def test_nested_notes(self):
        for layer,obj in [('layer_2_version_qualifier',{'version_conditions':[{'qualifier_index':0,'relation':'before_amendment','note':'private'}]}),
                          ('layer_3_provision',{'path':[{'Item':{'Num':'1','note':'private'}}]}),
                          ('layer_2_version_qualifier',{'qualifying_laws':[{'law_key':None,'qualifier_index':0,'note':'private'}]})]:
            old=self.ref[layer]
            self.ref[layer]=obj
            for fn in [self.apply,self.public]:
                with self.subTest(layer=layer,fn=fn.__name__),self.assertRaises(ValueError):
                    fn()
            self.ref[layer]=old

    def test_condition_in_part(self):
        self.ref['layer_3_provision']={'parts':[{'path':[{'Item':{'Num':'1'}}],'law':'架空法（改正前のもの）'}]}
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.public()['layer_3_provision']['parts'][0]['law'],'架空法')

    def test_raw_in_rule(self):
        self.ref['layer_2_version_qualifier']={'qualifier_text':'private','qualifying_laws':[]}
        with self.assertRaises(ValueError):
            self.apply()

    def test_history_and_order(self):
        history=[]
        self.ref['layer_3_provision']=None
        result=references('1',self.text,self.db,self.record,history=history)
        self.assertIsNone(result[0]['layer_3_provision'])
        self.assertEqual(history[0]['after'],[self.ref])
        self.assertEqual(fingerprint(history[0]['before']),self.rule['before_sha256'])
        refs=references('1','架空法9条，架空法2条',self.db)
        self.assertEqual([x['layer_1_cited_law']['citation_text'] for x in refs],['架空法9条','架空法2条'])

    def test_wire_preserves_source_position(self):
        from scripts.build_release import case_output, store_a_reference
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('''
                create table court_case(hanrei_id, a_metadata, b_metadata, commentary_publications);
                insert into court_case values ('1', '{}', null, '[]');
                create table court_a_reference(hanrei_id,citation_key,reference_index,layer_1_cited_law,layer_2_version_qualifier,layer_3_provision,source_text,correction_reasons,source_position);
            ''')
            for key,position,qualifier in [('a',1,{'qualifier_text':'施行前','qualifier_span_in_fragment':[0,3]}),
                                            ('z',0,None)]:
                store_a_reference(db,'1',position,dict(citation_key=key,reference_index=0,
                                  source_text=dict(law_designation=[],qualifier=[],provision=[]),layer_1_cited_law={},layer_2_version_qualifier=qualifier,layer_3_provision=None))
            row, = case_output(db)
            self.assertEqual(row['court_a_website']['sanshou_houjou_citations'][1]['layer_2_version_qualifier'],
                             {'qualifier_text':'施行前'})
            self.assertEqual([r['citation_key'] for r in row['court_a_website']['sanshou_houjou_citations']],['z','a'])

    def test_other_law_is_not_silently_renamed(self):
        self.ref['layer_3_provision']={'parts':[{'path':[{'Item':{'Num':'1'}}],'law':'別法（改正前のもの）'}]}
        with self.assertRaises(ValueError):
            self.public()
