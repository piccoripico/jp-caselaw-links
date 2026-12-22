import unittest

from src.court_a_generation import references
from src.law_identity import Catalogue
from src.court_a_source_spans import source_spans


class SourceSpansTest(unittest.TestCase):
    def spans(self, text, law, qualifier=None, provision=True, **kw):
        result = source_spans(text, law, qualifier, {} if provision is True else provision, **kw)
        return [[text[i:j] for i, j in ranges] for ranges in result]

    def test_amendment_splits_address(self):
        q = '（昭和30年法律121号による改正前）'
        self.assertEqual(self.spans('法附則'+q+'8項', '法', {'qualifier_text':q}),
                         [[q], ['附則','8項']])

    def test_inherited_and_inactive(self):
        self.assertEqual(self.spans('民法4条', '民法', {'qualifier_text':'前のもの'}), [[],['4条']])
        self.assertEqual(self.spans('法4条（旧法による改正前）', '法'), [[],['4条']])

    def test_repeated_amendment(self):
        q = '（法律第1号による改正前）'
        text = '規則'+q+'3条，規則'+q+'5条'
        self.assertEqual(self.spans(text, '規則', {'qualifying_laws':[{}]})[0], [q,q])

    def test_omitted_parent(self):
        for order, value in enumerate(('9条1項', '2項'),1):
            self.assertEqual(self.spans('法9条1項・2項','法',ordinal=order), [[],[value]])

    def test_nested_and_separate_refs(self):
        q='（昭和27年法律220号による改正前の同法16条）'
        self.assertEqual(self.spans('法23条'+q,'法',{'qualifier_text':q},split_index=1), [[q],['16条']])

    def test_no_link_and_ambiguous(self):
        self.assertEqual(self.spans('刑訴146條1項','刑訴',provision=None),[[],['146條1項']])
        self.assertEqual(self.spans('刑法','刑法',provision=None),[[],[]])
        self.assertEqual(self.spans('昭和20年大蔵省令78条','昭和20年大蔵省令',provision=None),[[],[]])
        unresolved={'unstructured':[{'reason':'AMBIGUOUS_LOCATOR','raw':'（法9条（右の一部改正）'}]}
        self.assertEqual(self.spans('法9条（法9条（右の一部改正）','法',provision=unresolved), [[],[]])

    def test_same_text_at_two_field_positions(self):
        db = Catalogue([('0000000001','例示法','平成元年法律第1号')])
        text = '例示法1条，例示法1条'
        positions = []
        rows = references('1',text,db,positions=positions)
        self.assertEqual([p['citation_span'] for p in positions], [[0,5],[6,11]])
        self.assertEqual([p['provision_spans'] for p in positions], [[[3,5]],[[9,11]]])
        self.assertEqual([p['citation_key'] for p in positions],[r['citation_key'] for r in rows])
        self.assertEqual(rows,references('1',text,db))

    def test_citation_excerpts_and_positions(self):
        db = Catalogue([('0000000001','例示法','平成元年法律第1号')])
        pos = []
        rows = references('1','例示法1条，例示法2条',db,positions=pos)
        self.assertEqual(rows[1]['source_text'],
                         {'law_designation':['例示法'],'qualifier':[],'provision':['2条']})
        self.assertEqual(pos[1]['law_designation_spans'], [[6,9]])

    def test_name_is_literal_and_local(self):
        from src.court_a_source_spans import law_designation_spans
        for text,name,mods,addr,want in [
                ('例示法律1条　例示法2条','例示法律',[],[(4,6),(10,12)],['例示法律','例示法']),
                ('例示法1条及び2条','例示法',[],[(3,5),(7,9)],['例示法']),
                ('16条1項','例示条例',[],[(0,5)],[]),
                ('同法3条','例示法',[],[(2,4)],['同法']),
                ('例示法（例示法の改正）2条','例示法',[(3,11)],[(11,13)],['例示法']),
                ('例示法2条・例示法3条','例示法',[],[(3,5),(9,11)],['例示法','例示法']),
                ('例示法2条・例示法3条','例示法',[],[(9,11)],['例示法']),
                ('例示規則141（昭和24年5月9日施行）3項','例示規則14―1',[(7,20)],[(20,22)],['例示規則141']),
                ('旧例示法（変更前）2条','旧例示法（平成3年法律1号）',[(4,9)],[(9,11)],['旧例示法'])]:
            with self.subTest(text=text):
                parts = law_designation_spans(text,name,mods,addr)
                self.assertEqual([text[i:j] for i,j in parts],want)
        self.assertEqual(law_designation_spans('例示法2条・例示法3条','例示法',[],[(9,11)]),[(6,9)])

    def test_date_is_structured_by_the_generator(self):
        from src.court_a_source_spans import ordered_qualifier
        for raw,iso in [('（昭和24年5月9日施行）','1949-05-09'),('（昭和22年10月1日施行）','1947-10-01'),
                        ('（平成元年2月1日施行）','1989-02-01'),('（平成15年法律1号）',None)]:
            q = dict(qualifier_text=raw, qualifying_laws=[])
            result = ordered_qualifier('法'+raw,q,None)
            self.assertEqual(result.get('effective_date'),iso)
            self.assertNotIn('effective_date',q)
        with self.assertRaises(ValueError):
            ordered_qualifier('法（昭和24年2月30日施行）',dict(qualifier_text='（昭和24年2月30日施行）',qualifying_laws=[]),None)

    def test_original_order_preserves_condition_pairs(self):
        from src.court_a_source_spans import ordered_qualifier
        db = Catalogue([('0000000001','甲','昭和23年法律第107号'),('0000000002','乙','昭和24年法律第286号')])
        mods = [dict(qualifier_index=i,law_key=['NDL_LAW_INDEX',law]) for i,law in enumerate(db.laws)]
        rules = [dict(qualifier_index=i,relation=rel) for i,rel in enumerate(('after_amendment','before_amendment'))]
        q = dict(qualifying_laws=mods,condition_operator='intersection',version_conditions=rules)
        result = ordered_qualifier('昭和24・12・27法律286号による改正前の法18条（昭和23法律107号による改正後のもの）',q,db)
        self.assertEqual([v['law_key'] for v in result['qualifying_laws']],[mods[1]['law_key'],mods[0]['law_key']])
        self.assertEqual(result['version_conditions'],[dict(qualifier_index=0,relation='before_amendment'),
                                                       dict(qualifier_index=1,relation='after_amendment')])
        self.assertEqual(q['version_conditions'][0]['relation'],'after_amendment')
        with self.assertRaises(ValueError):
            ordered_qualifier('例示法',q,db)

    def test_two_conditions_on_same_law(self):
        from src.court_a_source_spans import ordered_qualifier
        laws = [dict(law_key=['NDL_LAW_INDEX','0000000011'],qualifier_index=i) for i in range(2)]
        rules = [dict(qualifier_index=i,relation=r) for i,r in [(1,'before_amendment'),(0,'after_amendment')]]
        q = dict(qualifying_laws=laws,condition_operator='union',version_conditions=rules)
        result = ordered_qualifier('法律第11号改正前及び改正後',q,None)
        self.assertEqual(result['version_conditions'],[dict(r,qualifier_index=i) for i,r in enumerate(rules)])
        self.assertEqual(len(result['qualifying_laws']),2)
        self.assertEqual(q['version_conditions'][0]['qualifier_index'],1)
