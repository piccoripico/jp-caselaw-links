import copy
import json
import unittest
from src.corrections import fingerprint, text_hash
from src.court_a_generation import candidates, references, spans
from src.law_identity import Catalogue


class AmendmentOrderTest(unittest.TestCase):
    def parse(self, raw):
        cat = Catalogue([('0000000001', '試験法', '平成10年4月1日法律第1号'),
                         ('0000000002', '改正法', '平成13年3月1日法律第2号')])
        (_, _, (value,)), = candidates('1', raw, spans(raw), cat, '2003-06-01')
        return value

    def test_prefix(self):
        text = '平成13年3月1日法律2号による改正前の試験法（平成10年法律1号）3条'
        ref = self.parse(text)
        self.assertEqual(ref['layer_1_cited_law']['law_designation'], '試験法')
        self.assertEqual(ref['layer_2_version_qualifier']['qualifier_text'], text.split('試験法')[0])
        self.assertEqual(ref['layer_2_version_qualifier']['qualifier_span_in_fragment'], [0, text.index('試験法')])

    def test_reversed(self):
        for phrase, relation in [('による改正前の', 'before_amendment'), ('により改正された', 'after_amendment')]:
            text = '旧試験法（平成13年法律2号' + phrase + '平成10年法律1号）3条'
            ref = self.parse(text)
            self.assertEqual(ref['layer_1_cited_law']['law_designation'], '旧試験法（平成10年法律1号）')
            self.assertEqual(ref['layer_2_version_qualifier']['relation'], relation)
            self.assertEqual(ref['layer_2_version_qualifier']['qualifier_text'], '平成13年法律2号' + phrase.removesuffix('の'))

    def test_unsafe(self):
        for raw in ('平成13年3月2日法律2号による改正前の試験法3条',
                    '平成13年法律3号による改正前の試験法3条',
                    '平成13年法律2号による改正前の試験法32条後段34条7項'):
            self.assertIsNone(self.parse(raw)['layer_2_version_qualifier'])


class DesignatedAmendmentTest(unittest.TestCase):
    law = ('0000000001', '試験法', '平成10年4月1日法律第1号')
    amendment = ('0000000002', '試験法の一部を改正する法律', '平成13年3月1日法律第2号')
    pair = '平成10年法律1号。平成13年法律2号による改正前のもの'

    def parse(self, phrase, *, rows=None, date='2003-06-01', title='試験法'):
        text = title + '（' + phrase + '）3条'
        cat = Catalogue(rows or [self.law, self.amendment])
        (_, _, (value,)), = candidates('1', text, spans(text), cat, date)
        return value

    def test_distinct_enactment_and_amendment(self):
        value = self.parse(self.pair)
        self.assertEqual(value['layer_1_cited_law'], {'law_designation': '試験法（平成10年法律1号）',
                                             'law_key': ['NDL_LAW_INDEX', self.law[0]]})
        qualifier = self.pair.split('。')[1]
        start = 4 + self.pair.index(qualifier)
        self.assertEqual(value['layer_2_version_qualifier'], {
            'qualifying_laws': [{'law_key': ['NDL_LAW_INDEX', self.amendment[0]], 'qualifier_index': 0}],
            'qualifier_text': qualifier, 'qualifier_span_in_fragment': [start, start + len(qualifier)],
            'relation': 'before_amendment'})
        self.assertEqual(value['layer_3_provision'], {'path': [{'Article': {'Num': '3'}}]})

    def test_preserve_spelling_and_old_title(self):
        tail = 'ただし平成１３年法律第２号により改正されたもの'
        value = self.parse('平成１０年法律第１号、' + tail, title='旧試験法')
        self.assertEqual(value['layer_1_cited_law']['law_designation'], '旧試験法（平成１０年法律第１号）')
        self.assertEqual(value['layer_2_version_qualifier']['relation'], 'after_amendment')
        self.assertEqual(value['layer_2_version_qualifier']['qualifier_text'], tail)

    def test_no_guess_for_missing_or_conflicting_catalogue(self):
        for rows in ([self.law], [self.amendment],
                     [self.law, self.amendment, ('0000000003', '別法', self.law[2])],
                     [self.law, self.amendment, ('0000000003', '別法', self.amendment[2])]):
            self.assertIn('unresolved', self.parse(self.pair, rows=rows)['layer_2_version_qualifier'])
        self.assertIn('unresolved', self.parse(self.pair, title='別法')['layer_2_version_qualifier'])

    def test_publication_order(self):
        for date in (None, '2001-02-28'):
            self.assertIn('unresolved', self.parse(self.pair, date=date)['layer_2_version_qualifier'])
        years = [self.law, (*self.amendment[:2], '平成13年法律2号')]
        self.assertIn('unresolved', self.parse(self.pair, rows=years, date='2001-12-31')['layer_2_version_qualifier'])
        self.assertEqual(self.parse(self.pair, rows=years)['layer_2_version_qualifier']['relation'], 'before_amendment')
        self.assertEqual(self.parse(self.pair, date='2001-03-01')['layer_2_version_qualifier']['relation'], 'before_amendment')
        reverse = self.pair.replace('平成13年', '平成9年')
        rows = [self.law, (*self.amendment[:2], '平成9年法律2号')]
        self.assertIn('unresolved', self.parse(reverse, rows=rows)['layer_2_version_qualifier'])

    def test_single_designation_and_same_era(self):
        value = self.parse('平成10年法律1号')
        self.assertIsNone(value['layer_2_version_qualifier'])
        self.assertEqual(value['layer_1_cited_law']['law_key'][1], self.law[0])
        same = self.pair.replace('平成13', '同13')
        self.assertEqual(self.parse(same)['layer_2_version_qualifier']['qualifying_laws'][0]['law_key'][1], self.amendment[0])

    def test_same_era_requires_two_unique_numbers(self):
        same = self.pair.replace('平成13', '同13')
        for serial in (self.law[2], self.amendment[2]):
            rows = [self.law, self.amendment, ('0000000003', '別法', serial)]
            self.assertIn('unresolved', self.parse(same, rows=rows)['layer_2_version_qualifier'])
        for phrase in ('同13年法律2号による改正前のもの', same.replace('同13', '同')):
            self.assertIn('unresolved', self.parse(phrase)['layer_2_version_qualifier'])

    def test_supplement_inheritance_uses_source_scope(self):
        cat = Catalogue([self.law, self.amendment])
        for tail, paths in [('附則8項，9項，10項，11項', [['SupplProvision', 'Paragraph']]*3),
                            ('附則１５条１項，２項，１７条２項', [['SupplProvision', 'Article', 'Paragraph']]*2)]:
            text = '試験法（' + self.pair + '）' + tail
            refs = list(candidates('1', text, spans(text), cat, '2003-06-01'))
            actual = [[next(iter(p)) for p in value['layer_3_provision']['path']] for _, _, (value,) in refs[1:]]
            self.assertEqual(actual, paths)

    def test_number_connectors_preserve_phrase(self):
        for connector, phrase, relation in [
            ('にして、', '同13年法律2号による改正前のもの', 'before_amendment'),
            ('、', '但し、平成13年法律2号による改正後のもの。', 'after_amendment'),
        ]:
            with self.subTest(phrase=phrase):
                base = '平成10年法律1号' + connector
                value = self.parse(base + phrase)
                q = value['layer_2_version_qualifier']
                self.assertEqual(q['qualifier_text'], phrase)
                self.assertEqual(q['qualifier_span_in_fragment'], [4 + len(base), 4 + len(base + phrase)])
                self.assertEqual(q['relation'], relation)
                self.assertEqual(q['qualifying_laws'][0]['law_key'][1], self.amendment[0])


class QualifierFormsTest(unittest.TestCase):
    def parse(self, clause):
        text = '試験法（昭和23年法律110号' + clause + '）3条'
        cat = Catalogue([('0000000001', '試験法', '昭和23年7月7日法律第110号'),
                         ('0000000002', '改正法', '昭和24年5月31日法律第169号')])
        (_, _, (value,)), = candidates('1', text, spans(text), cat, '1950-01-01')
        return value['layer_2_version_qualifier']

    def test_same_era_keeps_original_phrase(self):
        for sep in ('で','。'):
            phrase = '同24年法律169号による改正前のもの'
            q = self.parse(sep + phrase)
            self.assertEqual(q['qualifier_text'], phrase)
            self.assertEqual(q['qualifying_laws'][0]['law_key'][1], '0000000002')

    def test_month_and_date(self):
        for date in ('5月', '5月31日'):
            phrase = 'ただし昭和24年' + date + '法律169号による改正後のもの'
            self.assertEqual(self.parse('、' + phrase)['qualifier_text'], phrase)

    def test_conflict(self):
        for date in ('昭和24年4月', '昭和24年5月30日', '同年'):
            self.assertIn('unresolved', self.parse('。' + date + '法律169号による改正前のもの'))

    def test_repeal(self):
        q = self.parse('。昭和24年法律169号による廃止前のもの')
        self.assertEqual((q['relation'], q['reference_context']), ('repeal', 'before_repeal'))


class Layer2OrderTests(unittest.TestCase):
    def setUp(self):
        self.db = Catalogue([
            ('0000000001', '例示法', '平成元年法律第1号'),
            ('0000000002', '改正法', '平成10年法律第99号'),
        ])

    def test_common_and_corrected_are_identical(self):
        phrase = '（平成10年法律第99号による改正前のもの）'
        text = '例示法' + phrase + '1条1項'
        key, _, before = next(candidates('1', text, spans(text), self.db))
        common, = references('1', text, self.db)
        value = json.loads(json.dumps(before[0], sort_keys=True))
        rule = dict(citation_key=key, reference_index=0,
                    before_sha256=fingerprint(before), reference=value)
        decision = dict(field_sha256=text_hash(text), references=[rule])
        with self.assertRaisesRegex(ValueError,'Redundant reference'):
            references('1',text,self.db,decision)
        value['layer_3_provision'] = None
        corrected, = references('1',text,self.db,decision)
        self.assertIsNone(corrected['layer_3_provision'])
        self.assertIsNotNone(common['layer_3_provision'])
        self.assertEqual(common['layer_1_cited_law']['citation_text'], text)
        self.assertEqual(common['layer_2_version_qualifier'], {
            'qualifier_text': phrase,
            'qualifier_span_in_fragment': [3, 3 + len(phrase)],
            'relation': 'before_amendment',
            'qualifying_laws': [{'law_key': ['NDL_LAW_INDEX', '0000000002'], 'qualifier_index': 0}],
        })
        expected = dict(common,layer_3_provision=None,source_text=dict(common['source_text'],provision=[]))
        self.assertEqual(json.dumps(expected), json.dumps(corrected))

    def test_nested_arrays_keep_positions_and_values(self):
        text = '例示法1条'
        key, _, before = next(candidates('2', text, spans(text), self.db))
        layer = {'qualifying_laws': [
                    {'qualifier_index': 0, 'law_key': ['NDL_LAW_INDEX', '0000000002']},
                    {'qualifier_index': 1, 'law_key': None}],
                 'qualifier_text': '改正前'}
        rule = dict(citation_key=key, reference_index=0, before_sha256=fingerprint(before),
                    reference=dict(before[0], layer_2_version_qualifier=layer))
        decision = dict(field_sha256=text_hash(text), references=[rule])
        original = copy.deepcopy(decision)
        row, = references('2', text, self.db, decision)
        self.assertEqual(json.dumps(decision), json.dumps(original))
        self.assertEqual(json.dumps(row['layer_2_version_qualifier']), json.dumps(layer, sort_keys=True))
        plain, = references('2', text, self.db)
        self.assertIsNone(plain['layer_2_version_qualifier'])

    def test_sentence_part(self):
        ref, = references('1','例示法1条但書',self.db)
        self.assertEqual(ref['layer_3_provision']['sentence_parts'],
                         [{'sentence_part_type':'proviso','raw':'但書','after_path_index':0}])


class SourceDecisionTest(unittest.TestCase):
    def setUp(self):
        self.db = Catalogue([('0000000001','例示法','平成元年法律第1号')])
        self.text = '例示法1条'
        key,_,before = next(candidates('1',self.text,spans(self.text),self.db))
        ref = copy.deepcopy(before[0])
        ref['layer_1_cited_law']['law_designation'] = '試験法'
        self.rule = dict(citation_key=key,reference_index=0,before_sha256=fingerprint(before),
                         correction_reason='reference_identified_from_court_record',reference=ref)
        self.field = dict(hanrei_id='1',field_sha256=text_hash(self.text),references=[self.rule])

    def apply(self, positions=None):
        from src.corrections import decisions
        return references('1',self.text,self.db,decisions([self.field])['1'],positions=positions)[0]

    def test_override_only_the_named_layer(self):
        self.rule['source_spans'] = {'law_designation':[[0,1],[2,3]]}
        pos = []
        row = self.apply(pos)
        self.assertEqual(row['source_text'],dict(law_designation=['例','法'],qualifier=[],provision=['1条']))
        self.assertEqual(pos[0]['law_designation_spans'],[[0,1],[2,3]])
        self.assertNotIn('source_spans',row)
        self.rule['source_spans'] = dict(law_designation=[],provision=[[3,4]])
        self.assertEqual(self.apply()['source_text'],dict(law_designation=[],qualifier=[],provision=['1']))
        self.assertEqual(self.apply()['layer_1_cited_law']['citation_text'],self.text)

    def test_invalid_override(self):
        for value in [None,{},dict(other=[]),dict(law_designation=None),
                      *(dict(law_designation=x) for x in ([[2,1]],[[0,0]],[[0,6]],[[True,2]],
                                                   [[1,3],[0,1]],[[0,2],[1,3]],[[0]]))]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.rule['source_spans'] = value
                self.apply()

    def test_corrected_designation_is_separate_from_id(self):
        law = dict(qualifier_index=0,law_key=None,law_designation='昭和21年省令第44号')
        self.rule['reference']['layer_2_version_qualifier'] = dict(qualifying_laws=[law])
        row = self.apply()
        self.assertEqual(row['layer_2_version_qualifier']['qualifying_laws'],[law])
        self.assertEqual(row['source_text']['qualifier'],[])
        for invalid in [dict(law_key=['NDL_LAW_INDEX','0000000001']),dict(law_designation=' ')]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                law.update(law_key=None,law_designation='昭和21年省令第44号')
                law.update(invalid)
                self.apply()

    def test_repeal_needs_its_own_context(self):
        for relation, context in [('repeal', None), ('after_amendment', 'before_repeal'),
                                  (None, 'after_repeal')]:
            q = dict(qualifying_laws=[])
            if relation:
                q['relation'] = relation
            if context:
                q['reference_context'] = context
            self.rule['reference']['layer_2_version_qualifier'] = q
            with self.subTest(q=q), self.assertRaisesRegex(ValueError, '1 / '+self.rule['citation_key']):
                self.apply()
        for context in ('before_repeal', 'after_repeal'):
            q = dict(qualifying_laws=[], relation='repeal', reference_context=context)
            self.rule['reference']['layer_2_version_qualifier'] = q
            self.assertEqual(self.apply()['layer_2_version_qualifier'], q)

    def test_conflicting_or_incomplete_conditions(self):
        from src.court_a_fields import qualifiers
        laws = [dict(law_key=['NDL_LAW_INDEX','0000000001'], qualifier_index=0)]
        pair = [dict(qualifier_index=0, relation=r) for r in ('before_amendment','after_amendment')]
        multiple = dict(version_conditions=pair, condition_operator='union')
        for fields in (dict(condition_operator='union'), dict(version_conditions=pair),
                       dict(condition_operator='union', version_conditions=[]),
                       dict(multiple, version_conditions=[pair[0],dict(pair[1],relation='repeal')]),
                       dict(multiple, relation='after_amendment'),
                       dict(multiple, on_or_before='2025-01-01'),
                       dict(multiple, effective_date='2025-01-01'),
                       dict(on_or_before='2025-01-01',relation='before_amendment'),
                       dict(effective_date='2025-01-01',relation='before_amendment'),
                       dict(effective_date='2025-01-01',on_or_before='2025-01-02'),
                       dict(effective_date='2026-02-31'), dict(on_or_before='2025-02-29')):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                qualifiers(dict(fields,qualifying_laws=laws),False)
        qualifiers(dict(multiple,qualifying_laws=laws),False)
        qualifiers(dict(qualifying_laws=[],effective_date='2024-02-29'),False)

    def test_generated_date_cannot_hide_another_condition(self):
        from src.court_a_source_spans import ordered_qualifier
        raw = '（平成元年2月1日施行）'
        q = dict(qualifying_laws=[], qualifier_text=raw, relation='before_amendment')
        with self.assertRaises(ValueError):
            ordered_qualifier('例示法'+raw,q,self.db)

    def test_ordering_requires_identified_laws(self):
        q = dict(qualifying_laws=[dict(qualifier_index=i,law_key=None) for i in range(2)],
                 condition_operator='intersection',
                 version_conditions=[dict(qualifier_index=i,relation='before_amendment') for i in range(2)])
        self.rule['reference']['layer_2_version_qualifier'] = q
        with self.assertRaisesRegex(ValueError, '1 / '+self.rule['citation_key']):
            self.apply()
