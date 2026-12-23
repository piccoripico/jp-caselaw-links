from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.build_release import build


class BuildOutput(unittest.TestCase):
    def test_empty_dist_allows_the_build_to_read_inputs(self):
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            dist = root / "dist"
            dist.mkdir()
            with patch("scripts.build_release.fixed_inputs", side_effect=FileNotFoundError("inputs")):
                with self.assertRaisesRegex(FileNotFoundError, "inputs"):
                    build(root / "inputs.json", dist)
            self.assertTrue(dist.is_dir())
            self.assertEqual(list(dist.iterdir()), [])

    def test_existing_dist_is_preserved_when_it_contains_a_build(self):
        with TemporaryDirectory() as workspace:
            root = Path(workspace)
            dist = root / "dist"
            dist.mkdir()
            product = dist / "jcl-data.json.gz"
            product.write_bytes(b"existing build")
            with self.assertRaisesRegex(ValueError, "dist"):
                build(root / "inputs.json", dist)
            self.assertEqual(product.read_bytes(), b"existing build")

    def test_internal_records_cannot_be_overwritten(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            work=root/'data/work/cases'
            work.mkdir(parents=True)
            (work/'record').write_bytes(b'prior')
            with self.assertRaisesRegex(ValueError,'cases'):
                build(root/'inputs.json',root/'dist')
            self.assertEqual((work/'record').read_bytes(),b'prior')
            self.assertFalse((root/'dist').exists())

    def test_invalid_release_settings_are_rejected(self):
        from scripts.build_release import release_settings
        with self.assertRaises(ValueError):
            release_settings({'data_version':0,'published_at':'invalid','sources':[]},'wrong','wrong')

    def test_release_tag_is_separate_from_data_version(self):
        import json
        from scripts.build_release import RELEASE, release_settings
        options=json.loads(RELEASE.read_bytes())
        for invalid in (None, 'jcl-data-1', 'v01.0.0', 'v1.0'):
            with self.subTest(tag=invalid), self.assertRaisesRegex(ValueError,'tag'):
                release_settings(dict(options, release_tag=invalid),options['rdf_sha256'],'c'*64)

    def test_rdf_must_match_source_credit(self):
        import json
        from scripts.build_release import RELEASE,release_settings
        options=json.loads(RELEASE.read_bytes())
        with self.assertRaisesRegex(ValueError,'RDF'):
            release_settings(options,'0'*64,'c'*64)

    def test_reasons_belong_to_the_resulting_reference(self):
        from scripts.build_release import attach_reasons
        rows = [dict(citation_key=k, reference_index=i) for k,i in [('x',0),('x',1),('y',0),('z',0)]]
        positions = [dict(citation_span=s) for s in ([1,3],[1,3],[4,6],[8,9])]
        decision = dict(boundaries=[dict(segments=[],correction_reason='foreign_law_reference'),
                                    dict(segments=[[1,3],[4,6]],correction_reason='citation_boundary_misread')],
                        references=[dict(citation_key='x',reference_index=i,correction_reason=r)
                                    for i,r in enumerate(('citation_boundary_misread','law_period_mismatch'))])
        attach_reasons(rows,positions,decision)
        boundary=['citation_boundary_misread']
        self.assertEqual([r.get('correction_reasons') for r in rows],
                         [boundary,boundary+['law_period_mismatch'],boundary,None])
        self.assertNotIn('correction_reasons',rows[-1])

    def test_public_law_designation_is_only_a_supplement(self):
        from scripts.build_release import public_case
        for key,parts,expected in [(None,['例示法'],None),(None,[], '例示法'),
                                   (None,['同法'],'例示法'),(None,['例示法','別名'],None),
                                   (['NDL_LAW_INDEX','0000000001'],[],None)]:
            first=dict(law_key=key,law_designation='例示法')
            ref=dict(layer_1_cited_law=first,source_text=dict(law_designation=parts))
            row=dict(court_a_website=dict(sanshou_houjou_citations=[ref]),
                     court_b_rdf=dict(law_references=[dict(rdf_count=56,reflaw='ABC')]))
            result=public_case(row)
            wire=result['court_a_website']['sanshou_houjou_citations'][0]['layer_1_cited_law']
            self.assertEqual(wire,dict(law_key=key,**({'resolved_law_designation':expected} if expected else {})))
            self.assertEqual(result['court_b_rdf']['law_references'],[dict(reflaw='ABC')])

    def test_qualified_name_inheritance_is_local(self):
        from src.court_a_generation import complete_designations
        def ref(name,raw,phrase):
            q=dict(relation='before_amendment',qualifying_laws=[dict(qualifier_index=0,law_key=None)])
            if phrase:q['qualifier_text']=phrase
            return dict(layer_1_cited_law=dict(law_designation=name,citation_text=raw),
                        layer_2_version_qualifier=q,source_text=dict(qualifier=[phrase] if phrase else []))
        rows=[ref('甲市条例','甲市条例（平成２年甲市条例第５号。同第６号による改正前）','同第６号による改正前'),
              ref('乙県条例','乙県条例（令和元年乙県条例第3号による改正前）','令和元年乙県条例第3号による改正前'),
              ref('乙県条例','2項',None),ref('丙県条例','3項',None),
              ref('丙県条例','丙県条例（平成元年1月1日改正前）','平成元年1月1日改正前')]
        complete_designations(rows)
        self.assertEqual([r['layer_2_version_qualifier']['qualifying_laws'][0].get('law_designation') for r in rows],
                         ['平成2年甲市条例第6号',None,'令和元年乙県条例第3号',None,None])

    def test_application_keeps_explicit_exclusions_and_limits(self):
        from src.court_b_corrections import effective_reference
        item=dict(source_id='s',base_law_key=['a','1'],base_provision=['1',None,None])
        self.assertEqual(effective_reference(item,None),(['a','1'],['1',None,None],False))
        for result in [(None,['1',None,None],False),(['a','1'],['2',None,None],True)]:
            self.assertEqual(effective_reference(item,dict(source_id='s',after=list(result))),result)
        with self.assertRaises(ValueError):
            effective_reference(item,dict(source_id='other',after=list(result)))
