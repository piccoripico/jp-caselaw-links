import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.court_b_sources import read_rdf, law_metadata
from src.source_inputs import json_file


class ExternalLawReview(unittest.TestCase):
    def compare(self, before, after):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from scripts.review_update import compare_sources

        def snapshot(numbers, version):
            hashes = dict.fromkeys(('early','aliases','designations','ndl','rdf','b','nagoya','links'))
            hashes['egov'] = version
            return SimpleNamespace(files={}, settings={}, spec={'scope':{}}, hashes=hashes,
                                   paths={'egov':version}, links={}, laws={}, x_numbers=lambda: numbers)

        report = Mock()
        with patch('scripts.review_update.egov_laws', return_value=[]):
            impacts = compare_sources(report, snapshot(before, 1), snapshot(after, 2))
        return [call.args[:4] for call in report.add.call_args_list], impacts

    def test_edition_count_alone_has_no_case_impact(self):
        key = ('egov','law')
        changes, impacts = self.compare({key:['A','A']}, {key:['A','A','A']})
        self.assertEqual(changes, [('X1収録行数', key, 2, 3)])
        self.assertFalse(impacts)

    def test_changed_number_and_count_are_both_reported(self):
        key = ('egov','law')
        changes, impacts = self.compare({key:['A','A']}, {key:['B']})
        self.assertCountEqual(changes, [('X制定番号', key, ['A'], ['B']),
                                        ('X1収録行数', key, 2, 1)])
        self.assertIn(('provider','law'), impacts)

    def test_addition_and_removal_are_not_count_changes(self):
        a, b = ('egov','a'), ('egov','b')
        changes, _ = self.compare({a:['A','A']}, {b:['B']})
        self.assertCountEqual(changes, [('X制定番号', a, ['A'], None),
                                        ('X制定番号', b, None, ['B'])])

    def test_order_does_not_change_number_set(self):
        key = ('egov','law')
        self.assertEqual(self.compare({key:['A','B']}, {key:['B','A']})[0], [])


class SourcePositionReview(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def snapshot(self, positions):
        import json
        from scripts.review_update import Snapshot
        snap = Snapshot.__new__(Snapshot)
        snap.work = self.root
        snap.selection = {31: ()}
        empty = self.root/'empty.json'
        empty.write_text('[]')
        snap.paths = dict(a=empty, b=empty)
        for name in ('court-a-changes', 'court-b-changes'):
            (self.root/(name+'.jsonl')).touch()
        refs = [dict(citation_key='q', reference_index=i, layer_1_cited_law=dict(law_key=None,law_designation="旧法（甲）"),source_text=dict(law_designation=["旧法"]))
                for i in range(2)]
        book = dict(sanshou_houjou='旧法1条及び1条', sanshou_houjou_citations=refs)
        case = dict(hanrei_id='31', court_a_website=book, court_b_rdf=None)
        (self.root/'cases.jsonl').write_text(json.dumps(case))
        with (self.root/'court-a-source-spans.jsonl').open('w') as out:
            for i, q, p in positions:
                print(json.dumps(dict(hanrei_id='31', citation_key='q', reference_index=i,
                                      citation_span=[0,8], law_designation_spans=[[0,2]], qualifier_spans=q, provision_spans=p)), file=out)
        return dict(snap.cases())[31]

    def compare(self, old, new):
        from scripts.review_update import compare_case, rows
        from src.update_review import Review
        second = (1, [], [[6,8]])
        left = self.snapshot([(0,*old),second])
        right = self.snapshot([second,(0,*new)])
        with Review(self.root,['old','new']) as report:
            compare_case(report,'31',left,right,{})
        return list(rows(self.root/'changes.jsonl'))

    def test_review_exposes_resolved_name_and_parser_value(self):
        sample=self.snapshot([(0,[],[]),(1,[],[])])
        law=sample['refs'][0]['layer_1_cited_law']
        self.assertEqual((law['law_designation'],law['resolved_law_designation']),('旧法（甲）','旧法（甲）'))

    def test_same_letters_at_different_positions(self):
        change, = self.compare(([],[[2,4]]),([],[[6,8]]))
        self.assertEqual((change['domain'],change['hanrei_id'],change['key']),('A参照','31',['q',0]))
        before,after = [change[side]['source_position'] for side in ('before','after')]
        self.assertEqual(before['provision_spans'],[[2,4]])
        self.assertEqual(after['provision_spans'],[[6,8]])
        self.assertEqual(before['provision_text'],after['provision_text'])

    def test_added_qualifier_and_removed_provision(self):
        change, = self.compare(([],[[2,4],[6,8]]),([[0,1]],[]))
        before,after = [change[side]['source_position'] for side in ('before','after')]
        self.assertEqual((before['qualifier_text'],before['provision_text']),(None,'1条\n\n1条'))
        self.assertEqual((after['qualifier_text'],after['provision_text']),('旧',None))
        self.assertEqual(json_file(self.root/'summary.json')['cases'],1)

    def test_same_positions(self):
        self.assertEqual(self.compare(([],[]),([],[])),[])

    def test_incomplete_or_extra_positions(self):
        for indices in ([0],[0,0],[0,1,2]):
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                self.snapshot([(i,[],[]) for i in indices])


class Review(unittest.TestCase):
    def test_addition_removal_and_counts(self):
        from src.update_review import differences
        self.assertEqual(list(differences({'X':1,'Y':1},{'X':2,'Z':1})),
                         [('X',1,2),('Y',1,None),('Z',None,1)])

    def test_decisions_are_specific_and_never_inferred(self):
        from src.update_review import Review
        with TemporaryDirectory() as folder:
            root=Path(folder)
            def report(name,after,decisions=None):
                path=root/name
                path.mkdir()
                with Review(path,['old','new'],decisions) as review:
                    review.add('法令','X',1,after,'変更根拠')
                return json_file(path/'summary.json')['status']
            self.assertEqual(report('a',2),'REVIEW_REQUIRED')
            with (root/'a/review.csv').open(encoding='utf-8-sig',newline='') as f:
                head,row=csv.reader(f)
            decisions=root/'answer.csv'
            def answer(value,reason):
                with decisions.open('w',encoding='utf-8-sig',newline='') as f:
                    csv.writer(f).writerows([head,row[:-2]+[value,reason]])
            answer('承認','')
            with self.assertRaises(ValueError):
                report('blank',2,decisions)
            answer('保留','未確定')
            self.assertEqual(report('pending',2,decisions),'REVIEW_REQUIRED')
            answer('承認','根拠を確認')
            self.assertEqual(report('ok',2,decisions),'REVIEWED')
            with self.assertRaises(ValueError):
                report('other',3,decisions)

    def test_same_text_and_count_still_show_identity_and_both_sides(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        def sample(key):
            law=['NDL_LAW_INDEX',key]
            return dict(a={'sanshou_houjou':'法1条'},
                        refs=[dict(citation_key='q',reference_index=0,layer_1_cited_law=dict(law_key=law),layer_2_version_qualifier=None)],
                        b=[dict(source_id='s',reflaw='P',rdf_count=1,base_law_key=law)])
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',sample('1'),sample('2'),{})
            self.assertEqual(json_file(root/'summary.json')['domains'],{'A参照':1,'B出典':1})
            row=json_file(root/'joined.jsonl')
            self.assertEqual(row['before']['b'][0]['base_law_key'][1],'1')
            self.assertEqual(row['after']['b'][0]['base_law_key'][1],'2')

    def test_qualifier_dependency_and_exclusion(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        law=['NDL_LAW_INDEX','1']
        sample=dict(refs=[dict(citation_key='q',reference_index=0,layer_1_cited_law=dict(law_key=None),
                    layer_2_version_qualifier=dict(qualifying_laws=[dict(law_key=law)]))],
                    b=[dict(source_id='s',reflaw='P',base_law_key=None,
                            rule=dict(law_key=None,requires_correction_source_ids=['other']))])
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',sample,sample,{tuple(law):{'mod'},('source','other'):{'parent'}})
            self.assertEqual(json_file(root/'summary.json')['cases'],1)
            items=(root/'changes.jsonl').read_text(encoding='utf8')
            self.assertIn('parent',items)
            self.assertIn('mod',items)

    def test_order_removal_and_partial_history(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        with TemporaryDirectory() as folder:
            root=Path(folder)
            old=dict(b=[dict(source_id=s,reflaw='X') for s in 'ab'])
            with Review(root,['old','new']) as report:
                compare_case(report,'31',old,dict(b=old['b'][::-1]),{})
                compare_case(report,'32',old,None,{})
            result=json_file(root/'summary.json')
            self.assertEqual(result['cases'],2)
            self.assertEqual(result['decisions']['要復旧'],1)

    def test_ndl_rank_is_separate(self):
        from scripts.review_update import ndl_value
        a=dict(page_no=1,row_position=1,display_ordinal=1,visible_row_text_raw='1件目： 法',
               detail_url_raw='a?lawId=1&current=1',all_row_links_json='[]',title_raw='法')
        b=dict(a,row_position=2,display_ordinal=2,visible_row_text_raw='2件目： 法',
               detail_url_raw='a?lawId=1&current=2')
        self.assertEqual(ndl_value(a)[0],ndl_value(b)[0])
        self.assertNotEqual(ndl_value(a)[1],ndl_value(b)[1])

    def test_changed_reference_must_show_old_and_new_positions(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        old=dict(b=[dict(source_id=s,reflaw='P') for s in 'ab'])
        other=dict(b=[dict(source_id=s,reflaw='P') for s in 'cab'])
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',old,other,{})
            self.assertEqual(json_file(root/'summary.json')['domains']['B出典順'],1)

    def test_previous_reference_value_remains_traceable(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        old=dict(applications=[dict(citation_key='q',before=[dict(layer_1_cited_law=dict(law_key=['NDL_LAW_INDEX','5']))])])
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',old,old,{('NDL_LAW_INDEX','5'):{'law'}})
            self.assertEqual(json_file(root/'summary.json')['cases'],1)
            self.assertIn('law',(root/'changes.jsonl').read_text(encoding='utf8'))

    def test_malformed_rdf_subject_and_unclosed_law(self):
        rows=[f'caselaw:{k}000031\n  caselawp:id "000031";' for k in 'DJT']
        with self.assertRaises(ValueError):
            read_rdf('\n'.join(rows+['bad:D000031 caselawp:reflaw law:X .']).encode().splitlines(),{31})
        with self.assertRaises(ValueError):
            list(law_metadata([b'law:X lawp:lawNum "a";'],{}))

    def test_field_evidence_and_typed_values(self):
        from src.update_review import changed_fields
        a={'layer_2_version_qualifier':{'qualifying_laws':[{'law_key':['ndl','1']}]},'limited':False}
        b={'layer_2_version_qualifier':{'qualifying_laws':[{'law_key':['ndl','2']}]},'limited':0}
        self.assertEqual(changed_fields(a,b),['layer_2_version_qualifier.qualifying_laws[0].law_key[1]','limited'])

    def test_real_parser_keeps_alias_and_qualifier_distinct(self):
        from src.court_a_parser.reference_field import parse_reference_field
        from src.court_a_parser.reference_parser import parse
        text='架空手続法（架手法）２条、架空旧手続法（架手法）（令和４年法律第３号による改正前のもの）３条'
        aliases={('架空手続法','架手法'),('架空旧手続法','架手法')}
        first,second=parse_reference_field(text)
        self.assertEqual(parse(first.segment.raw,law_aliases=aliases)['layer2'],{'qualifier_text':'（架手法）'})
        self.assertEqual(parse(second.segment.raw,law_aliases=aliases)['layer2']['relation'],'before_amendment')
        self.assertEqual(second.segment.raw,text.split('、')[1])
        self.assertIn('law_qualifier',second.warnings)

    def test_reference_reason_and_internal_multiplicity_are_auditable(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        def sample(reasons,count):
            return dict(refs=[dict(citation_key='q',reference_index=0,layer_1_cited_law=dict(law_key=None),
                                   layer_2_version_qualifier=None,correction_reasons=reasons)],
                        b=[dict(source_id='s',reflaw='P',rdf_count=count,base_law_key=None)])
        with TemporaryDirectory() as folder:
            root=Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',sample(['foreign_law_reference'],1),sample(['law_period_mismatch'],2),{})
            self.assertEqual(json_file(root/'summary.json')['domains'],{'A参照':1,'B出典':1})
