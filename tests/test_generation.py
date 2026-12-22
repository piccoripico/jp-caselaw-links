import hashlib
import unittest
from src.court_a_parser.reference_field import parse_reference_field
from src.court_b_corrections import bind_rules


def b_rule(sid, case, needs=None):
    r = dict(source_id=hashlib.sha256(sid.encode()).hexdigest(), hanrei_id=case, document_id=case.zfill(6),
             source_sha256='0'*64, correction_reason='law_period_mismatch', law_key=None)
    if needs:
        r['requires_correction_source_ids'] = [hashlib.sha256(x.encode()).hexdigest() for x in needs]
    return r


class GenerationTests(unittest.TestCase):
    def test_confirmed_absence_is_a_valid_reason(self):
        rule = dict(b_rule('x', '1'), correction_reason='no_ndl_id_confirmed')
        self.assertEqual(bind_rules([rule]), {rule['source_id']: rule})

    def test_branch_does_not_consume_paragraph_digits(self):
        p = parse_reference_field('試験法97条ノ21項3項')[0].parsed['provision']
        self.assertEqual((p['article_branch'],p['paragraphs']), ('2',['1','3']))
        for text in ('試験法280条の21項5号','試験法２８０条ノ２１項５号'):
            p = parse_reference_field(text)[0].parsed['provision']
            self.assertEqual((p['article_branches'],p['paragraph'],p['item']), (['2'],'1','5'))
        p = parse_reference_field('試験法21条の12第12項')[0].parsed['provision']
        self.assertEqual((p['article_branch'],p['paragraph']), ('12','12'))

    def test_common_reasons_and_same_case(self):
        from src.corrections import REASONS
        self.assertEqual(REASONS, {
            'law_period_mismatch',
            'enactment_number_or_law_id_match',
            'reference_identified_from_court_record',
            'provision_code_misread',
            'non_statutory_reference',
            'foreign_law_reference',
            'law_or_provision_not_uniquely_identified',
            'citation_boundary_misread',
            'qualifier_scope_misread',
            'provision_address_misread',
            'no_ndl_id_confirmed',
        })
        for reason in REASONS:
            bind_rules([{**b_rule('x','1'),'correction_reason':reason}])
        with self.assertRaises(ValueError):
            bind_rules([{**b_rule('x','1'),'correction_reason':'unknown'}])

    def test_cross_case_dependency(self):
        with self.assertRaises(ValueError):
            bind_rules([b_rule('x','1'),b_rule('y','2',['x'])])

    def test_reasons_and_dependencies_both_required(self):
        from src.court_b_corrections import active_rules
        with self.assertRaisesRegex(ValueError,'missing correction dependency'):
            active_rules([b_rule('b','1',['a'])], {'law_period_mismatch'})
        rows = [b_rule('a','1'),b_rule('b','1'),b_rule('c','1',['a','b'])]
        rows[1]['correction_reason'] = 'foreign_law_reference'
        self.assertEqual(set(active_rules(rows,{'law_period_mismatch'})), {rows[0]['source_id']})
        self.assertEqual(set(active_rules(rows,{'law_period_mismatch','foreign_law_reference'})), {r['source_id'] for r in rows})
        with self.assertRaises(ValueError):
            active_rules([b_rule('a','1',['b']),b_rule('b','1',['a'])], set())

    def test_key_format_and_target_order(self):
        from src.corrections import citation_key
        h = hashlib.sha256(b'sample').hexdigest()
        expected = hashlib.sha256(f'["12345","{h}",0,6,1]'.encode()).hexdigest()
        self.assertEqual(citation_key('12345',h,0,6,1),expected)
        self.assertNotEqual(citation_key('12345',h,0,6,2),expected)
        for args in [(0,6,0),(1,1,1),(-1,6,1),(0,6,True)]:
            with self.assertRaises(ValueError):
                citation_key('12345',h,*args)

    def test_boundary_placement_and_hash(self):
        from src.corrections import boundaries, fingerprint
        r = dict(span=[0,4],segments=[[0,2],[2,4]],before_sha256=fingerprint([[0,4]]),
                 correction_reason='citation_boundary_misread')
        self.assertEqual(boundaries('abcd,e',[[0,4],[5,6]],[r]),[[0,2],[2,4],[5,6]])
        self.assertEqual(boundaries('abcd',[[0,4]],[dict(r,segments=[])]),[])
        for changes in ([r,r],[dict(r,segments=[[0,5]])],[dict(r,before_sha256='0'*64)]):
            with self.assertRaises(ValueError):
                boundaries('abcd',[[0,4]],changes)

    def test_complete_group_and_missing_decision(self):
        from src.corrections import decisions, replace_group, fingerprint
        before = [{'unresolved':True}]
        ref = {'layer_1_cited_law':{'law_designation':'テスト法','law_key':None},'layer_2_version_qualifier':None,'layer_3_provision':None}
        row = dict(citation_key='1'*64,reference_index=0,reference=ref,
                   before_sha256=fingerprint(before),correction_reason='law_or_provision_not_uniquely_identified')
        entry = dict(hanrei_id='1',field_sha256=hashlib.sha256(b'x').hexdigest(),references=[row])
        with self.assertRaises(ValueError):
            decisions([entry,entry])
        with self.assertRaises(ValueError):
            decisions([dict(entry,references=[dict(row,kind='old')])])
        self.assertEqual(replace_group(before,[row],'x'),[ref])
        for rows in ([row,row],[dict(row,reference_index=1)],[dict(row,reference={})]):
            with self.assertRaises(ValueError):
                replace_group(before,rows,'x')
        with self.assertRaises(ValueError):
            replace_group([], [row], 'x')

    def test_identity_evidence_is_not_an_unconditional_default(self):
        from src.law_identity import Catalogue
        laws = Catalogue([('0000000001','試験法','昭和2年法律第3号'),
                          ('0000000002','試験法','平成3年法律第2号')])
        self.assertIsNone(laws.resolve('試験法'))
        self.assertEqual(laws.resolve('試験法','昭和2年法律第3号'),['NDL_LAW_INDEX','0000000001'])
        self.assertIsNone(laws.resolve('違う法','昭和2年法律第3号'))
        with self.assertRaises(ValueError):
            Catalogue([('0000000001','名',''),('0000000001','名','')])
