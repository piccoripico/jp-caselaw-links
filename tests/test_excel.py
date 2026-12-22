from contextlib import chdir
from datetime import date
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET

from scripts import build_excel
from src.source_inputs import digest
from src.excel_rows import case_row, FIELDS, conditions, location, rdf_rows, original
from src.excel_book import write_excel


class ExcelRows(unittest.TestCase):
    def test_excel_rejects_mixed_sources_before_output(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            body = Path('dist/jcl-data.json.gz')
            spans = Path('data/work/cases/court-a-source-spans.jsonl')
            body.parent.mkdir()
            spans.parent.mkdir(parents=True)
            body.write_bytes(gzip.compress(b'{"cases":[],"court_b_corrections":[],"law_catalog":[]}'))
            spans.write_bytes(b'')
            (body.parent/'manifest.json').write_text(json.dumps(
                dict(payload=dict(file=body.name,sha256=digest(body)))))
            log=spans.with_name('court-b-changes.jsonl')
            log.write_bytes(b'')
            for changed in (spans,body,log):
                hashes = {p.as_posix():digest(p) for p in (body,spans,log)}
                hashes[changed.as_posix()] = '0'*64
                Path('data/work/build.json').write_text(json.dumps(dict(products=hashes)))
                with self.subTest(path=changed), self.assertRaisesRegex(ValueError,'生成記録'):
                    build_excel.build()
                self.assertFalse(Path('data/work/excel').exists())

    def test_condition_order(self):
        laws = {('x','01'):{'ndl_law_name':'甲','law_key':['x','01']},
                ('x','02'):{'ndl_law_name':'乙','law_key':['x','02']}}
        for key,law in laws.items():
            law['ndl_law_index_url']='https://hourei.ndl.go.jp/'+key[1]
        q = {'qualifying_laws':[{'qualifier_index':0,'law_key':['x','01']},
                               {'qualifier_index':1,'law_key':['x','02']}],
             'condition_operator':'intersection',
             'version_conditions':[{'qualifier_index':0,'relation':'after_amendment'},
                                   {'qualifier_index':1,'relation':'before_amendment'}]}
        label, ids, names, numbers, supplied, first, second = conditions(q, laws)
        self.assertEqual(first,('日本法令索引','https://hourei.ndl.go.jp/01'))
        self.assertEqual(second,('日本法令索引','https://hourei.ndl.go.jp/02'))
        self.assertEqual(conditions({'qualifying_laws':q['qualifying_laws'][:1]},laws)[5:],(first,None))
        self.assertEqual((label,names,ids), ('改正後\nかつ 改正前','甲\n乙','01\n02'))

    def test_missing_modifier_keeps_its_slot(self):
        law = dict(law_key=['x','01'],ndl_law_number='第4号',ndl_law_name='甲法',ndl_law_index_url='https://example.org/a')
        pair = [dict(law_key=None,law_designation='乙県条例'),dict(law_key=['x','01'])]
        result = conditions(dict(qualifying_laws=pair),{('x','01'):law})
        self.assertEqual(result,(None,'\n01','\n甲法','\n第4号','乙県条例\n',None,('日本法令索引','https://example.org/a')))

    def test_rdf_uses_corrected_catalogue_and_links(self):
        law = dict(law_key=['x','01'],ndl_law_name='甲',ndl_law_number='第2号',wikipedia_url='https://example.org/w',dbpedia_url='https://example.org/d')
        item = dict(source_id='s',reflaw='Z_5',base_law_key=None,base_provision=['5',None,None])
        change = dict(source_id='s',correction_reason='law_period_mismatch',after=[['x','01'],['7',None,None],False])
        row, = rdf_rows('1',dict(law_references=[item]),{('x','01'):law},{'s':change})
        self.assertEqual(row[2:10],['Z_5',None,'適用時点の相違','01','甲','第2号','第7条','7'])
        self.assertEqual(row[-2:],[('Wikipedia',law['wikipedia_url']),('DBpedia',law['dbpedia_url'])])

    def test_one_modifier_and_two_modifiers(self):
        q = dict(condition_operator='union',qualifying_laws=[dict(law_key=None)],
                 version_conditions=[dict(qualifier_index=0,relation='before_amendment'),
                                     dict(qualifier_index=0,relation='after_amendment')])
        self.assertEqual(conditions(q,{})[0],'改正前・改正後')
        q['qualifying_laws'].append(dict(law_key=None))
        q['version_conditions'][1]['qualifier_index']=1
        self.assertEqual(conditions(q,{})[0],'改正前\n又は 改正後')

    def test_common_levels_stop_at_first_difference(self):
        def part(n):
            return {'path':[{'Article':{'Num':n}},{'Paragraph':{'Num':'1'}}]}
        span = {'range':dict(start=part('2'),end=part('3'))}
        self.assertEqual(location(span),['第2条第1項～第3条第1項','本則',None,None,None])

    def test_rdf_scope_and_limits(self):
        law = ['x','01']
        src = dict(source_id='s',reflaw='Z_65',base_law_key=law,
                   base_provision=['65',None,None],base_provision_scope='supplementary')
        def row(changes):
            return next(rdf_rows('1',dict(law_references=[src]),{tuple(law):dict(law_key=law)},changes))
        self.assertEqual(row({})[8:12],['附則第65条','65',None,None])
        src.update(base_provision_scope='unconfirmed',base_law_key=None)
        for address,title in [(['5',None,None],'第5条（条まで同定）'),
                              (['5','2',None],'第5条第2項（項まで同定）')]:
            change=dict(source_id='s',correction_reason='law_period_mismatch',after=[law,address,True])
            self.assertEqual(row({'s':change})[8],title)

    def test_dates(self):
        self.assertEqual(conditions({'effective_date':'1949-05-09','qualifying_laws':[]},{})[0],
                         '1949-05-09 施行')
        self.assertEqual(conditions({'on_or_before':'1959-05-01','qualifying_laws':[]},{})[0],
                         '1959-05-01 以前')

    def test_ranges_and_groups(self):
        a = {'path':[{'Article':{'Num':'66_6'}},{'Paragraph':{'Num':'1'}}]}
        b = {'path':[{'Article':{'Num':'66_6'}},{'Paragraph':{'Num':'3'}}]}
        self.assertEqual(location({'range':{'start':a,'end':b}}),
                         ['第66条の6第1項～第66条の6第3項','本則','66の6',None,None])
        self.assertEqual(location({'grouped_locations':[a,b]})[0], '第66条の6第1項\n第66条の6第3項')
        self.assertEqual(location({'path':[{'SupplProvision':{}},{'Article':{'Num':'2'}}]})[:2],
                         ['附則第2条','附則'])

    def test_literal_fragments(self):
        self.assertEqual(original('附則（改正）2条', [[0,2],[6,8]]),'附則\n2条')
        self.assertIsNone(original('9条（9条', []))
        with self.assertRaises(ValueError):
            original('条項',[[0,3]])

    def test_exclusion_does_not_drop_rdf_or_code(self):
        doc = {'id':'000004','law_references':[dict(source_id='a',reflaw='Z_2',reflawCore='Z_2',
                base_law_key=['x','01'],base_provision=['2',None,None])]}
        row, = rdf_rows('4',doc,{}, {'a':{'source_id':'a','after':[None,['2',None,None],False],'correction_reason':'foreign_law_reference'}})
        self.assertEqual(row,['4',None,'Z_2','◯','外国法',None,None,None,'第2条','2',None,None]+[None]*6)

    def test_workbook_reproducible_across_build_dates(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp)/'first.xlsx', Path(tmp)/'second.xlsx'
            for path, year in [(first, 2025), (second, 2026)]:
                with patch('zipfile.time.localtime', return_value=(year, 1, 2, 3, 4, 6)):
                    write_excel(path, [[], [], []])
            self.assertEqual(digest(first), digest(second))
            with ZipFile(first) as book:
                for entry in book.infolist():
                    self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                    self.assertEqual(entry.compress_type, ZIP_DEFLATED)

    def test_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'out.xlsx'
            write_excel(path, [[['001','=1+1','行1\r\n行2']+[None]*25],[],[]])
            with ZipFile(path) as data:
                xml = ET.fromstring(data.read('xl/worksheets/sheet1.xml'))
                self.assertEqual(xml.find('.//{*}pane').get('topLeftCell'),'B2')
                self.assertEqual(xml.find('{*}autoFilter').get('ref'),'A1:AB2')
                self.assertIsNone(xml.find('.//{*}f'))
                self.assertEqual([v.text for v in xml.findall('.//{*}row[@r="2"]//{*}t')],
                                 ['001','=1+1','行1\r\n行2'])
                blank = xml.find('.//{*}c[@r="S2"]')
                self.assertIsNotNone(blank)
                self.assertEqual(len(blank),0)
                self.assertEqual(blank.get('s'),xml.find('.//{*}c[@r="A2"]').get('s'))

    def test_article_pairs_and_date(self):
        a = dict.fromkeys(FIELDS)
        a.update(saiban_nengappi_iso='2026-09-14',genshin_saiban_nengappi_iso='2020-02-29',detail_url='detail',zenbun_url='pdf')
        pair = [{'label':i,'uri':'d'+i,'wikipedia_url':'w'+i} for i in '甲乙']
        row = case_row('1',a,{'case_numbers':[{'sameAs':pair}]})
        self.assertEqual(row[14:], [date(2026,9,14),date(2020,2,29)]+[None]*6+[('詳細','detail'),('全文','pdf'),
                                   ('甲','w甲'),('DBpedia','d甲'),('乙','w乙'),('DBpedia','d乙')])
        a['genshin_saiban_nengappi_iso']=None
        self.assertIsNone(case_row('1',a,None)[15])
        self.assertEqual(case_row('1',a,None)[24:],[None]*4)
        with self.assertRaises(ValueError):
            case_row('1',a,{'case_numbers':[{'sameAs':pair*2}]})

    def test_non_core_is_empty(self):
        doc = {'id':'000001','law_references':[dict(source_id='x',reflaw='Z',base_law_key=None,
                                                       base_provision=None)]}
        row, = rdf_rows('1',doc,{}, {})
        self.assertIsNone(row[1])
        self.assertIsNone(row[3])
        self.assertIsNone(row[4])

    def test_rdf_sequence_follows_array_not_code_order(self):
        refs = [dict(source_id=str(i),reflaw=code,base_law_key=None,base_provision=None) for i,code in enumerate(('Z_2','Z_1','A'))]
        doc = {'law_references':refs}
        rows = list(rdf_rows('1',doc,{},{}))
        self.assertEqual([r[1:3] for r in rows],[[1,'Z_2'],[2,'Z_1'],[3,'A']])
        self.assertEqual(next(rdf_rows('2',doc,{},{}))[1],1)

    def test_flat_reference_rows(self):
        group = [['1',i,None,'原文'*900]+[None]*26 for i in (1,2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'out.xlsx'
            write_excel(path, [[],group,[]])
            with ZipFile(path) as data:
                xml = ET.fromstring(data.read('xl/worksheets/sheet2.xml'))
                self.assertIsNone(xml.find('.//{*}outlinePr'))
                self.assertIsNone(xml.find('.//*[@outlineLevel]'))
                rows = xml.find('{*}sheetData')[1:]
                self.assertEqual(rows[1][3][0][0].text,'原文'*900)

    def test_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'out.xlsx'
            write_excel(path,[[],[],[]])
            with ZipFile(path) as data:
                root = ET.fromstring(data.read('docProps/core.xml'))
                self.assertEqual(root.tag,'{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties')
                self.assertEqual(root.findtext('{*}title'),'JP Case Law Links')
                self.assertIsNone(root.find('{*}creator'))
                self.assertIsNone(root.find('{*}description'))
                sheets = ET.fromstring(data.read('xl/workbook.xml')).find('{*}sheets')
                self.assertEqual([s.get('name') for s in sheets],['最高裁判例','参照法条','裁判書において参照された法条'])
            tagged = Path(tmp)/'tagged.xlsx'
            write_excel(tagged,[[],[],[]],release_tag='v1.0.0')
            with ZipFile(tagged) as data:
                root = ET.fromstring(data.read('docProps/core.xml'))
                self.assertEqual(root.findtext('{*}title'),'JP Case Law Links (v1.0.0)')
                self.assertEqual(root.findtext('{*}creator'),'piccoripico')
                self.assertEqual(root.findtext('{*}description'),'https://github.com/piccoripico/jp-caselaw-links/releases/tag/v1.0.0')

    def test_case_link_formula(self):
        row = ['1']+[None]*25+[('事件"甲"','https://ja.wikipedia.org/wiki/甲')]+[None]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'out.xlsx'
            write_excel(path,[[row],[],[]])
            with ZipFile(path) as data:
                xml = ET.fromstring(data.read('xl/worksheets/sheet1.xml'))
                self.assertIsNone(xml.find('{*}hyperlinks'))
                cell = xml.find('.//{*}c[@r="AA2"]')
                self.assertEqual(cell.findtext('{*}f'),'HYPERLINK("https://ja.wikipedia.org/wiki/甲","事件""甲""")')
                self.assertEqual(cell.findtext('{*}v'),'事件"甲"')

    def test_omitted_columns_and_branch_numbers(self):
        import io
        import json
        from src.corrections import citation_key, text_hash
        from src.excel_rows import court_rows
        refs, positions = [], {}
        for i, char in enumerate('甲乙'):
            key = citation_key('1',text_hash('甲乙'),i,i+1,1)
            positions[key,0] = dict(hanrei_id='1',citation_span=[i,i+1],law_designation_spans=[[i,i+1]],qualifier_spans=[],provision_spans=[])
            refs.append(dict(citation_key=key,reference_index=0,
                             source_text=dict(law_designation=[char],qualifier=[],provision=[]),
                             layer_1_cited_law=dict(citation_text=char,law_key=None),
                             layer_2_version_qualifier=dict(qualifying_laws=[],on_or_before='2001-01-01'),
                             layer_3_provision={'path':[{'Article':{'Num':'1'}}]}))
        case = dict(hanrei_id='1',court_a_website=dict(sanshou_houjou='甲乙',sanshou_houjou_citations=refs))
        audit = io.StringIO()
        refs[1]['correction_reasons']=['foreign_law_reference','law_period_mismatch']
        refs[1]['layer_1_cited_law']['resolved_law_designation']='乙県条例'
        import copy
        multi = copy.deepcopy(positions)
        multi[key,1] = multi[key,0]
        expanded = refs + [dict(refs[1],reference_index=1)]
        test = dict(hanrei_id='1',court_a_website=dict(sanshou_houjou='甲乙',sanshou_houjou_citations=expanded))
        self.assertEqual([r[1:3] for r in court_rows([test],{},multi,io.StringIO())],
                         [[1,None],[2,1],[2,2]])
        rows = list(court_rows([case],{},positions,audit))
        self.assertEqual([r[1:4] for r in rows],[[1,None,'甲'],[2,None,'乙']])
        self.assertEqual([r[7] for r in rows],[None,'外国法\n適用時点の相違'])
        self.assertEqual(rows[1][11:18],['乙県条例','2001-01-01 以前',None,None,None,None,'第1条'])
        self.assertEqual([json.loads(x)['column'] for x in audit.getvalue().splitlines()],['F','G','F','G'])

    def test_law_links_and_headings(self):
        url = 'https://hourei.ndl.go.jp/#/detail?lawId=0000000001'
        row = ['1',1]+[None]*11+[('日本法令索引',url),None,None,None,None]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'out.xlsx'
            write_excel(path,[[],[],[row]])
            with ZipFile(path) as data:
                cases,refs,rdf = [ET.fromstring(data.read(f'xl/worksheets/sheet{i}.xml')) for i in range(1,4)]
                styles = ET.fromstring(data.read('xl/styles.xml'))
                fills = styles.find('{*}fills')
                formats = styles.find('{*}cellXfs')
                colors = [fills[int(formats[int(cell.get('s'))].get('fillId'))][0][0].get('rgb')
                          for cell in cases.find('{*}sheetData')[0][14:24]]
                self.assertEqual(colors,['FF315995']*10)
                headers = [v[0].text for v in cases.find('{*}sheetData')[0]]
                self.assertEqual(headers[14:16],['裁判年月日（西暦）','原審裁判年月日（西暦）'])
                self.assertEqual(headers[16:22],['裁判年月日（補正）','裁判年月日（補正・西暦）','裁判年月日の補正根拠','原審裁判年月日（補正）','原審裁判年月日（補正・西暦）','原審裁判年月日の補正根拠'])
                self.assertEqual(headers[22:],['裁判例検索','裁判書PDF','事件通称','DBpedia','事件通称（2）','DBpedia（2）'])
                for sheet in (cases,refs,rdf):
                    self.assertFalse(any(c.get('outlineLevel') for c in sheet.find('{*}cols')))
                a,b = ([c[0].text for c in sh.find('{*}sheetData')[0]] for sh in (refs,rdf))
                self.assertEqual(a[:8],['hanrei_id','参照法条枝番','参照結果枝番','参照法条（原文・単位別）','法令名・法令番号等（原文）','修飾表現（原文）','条項（原文）','参照法条の補正理由'])
                self.assertEqual(b[:5],['hanrei_id','法令枝番','参照された法令・条項コード','判断の中で参照している法令','法令・条項の補正理由'])
                self.assertEqual(a[8:11],b[5:8])
                self.assertEqual(float(refs.find('{*}cols')[12].get('width')),34)
                self.assertEqual(a[11:13],['法令名・法令番号等（補正）','修飾表現の適用時点・条件（解析・補正）'])
                self.assertEqual(a[13:16],['修飾法令の'+name for name in a[8:11]])
                self.assertEqual(a[16],'修飾法令の法令名・法令番号等（解析・補正）')
                self.assertEqual(a[17:22],['条項（解析・補正）','本則・附則等','条','項','号'])
                self.assertEqual(b[8:12],['条項（解析・補正）','条','項','号'])
                self.assertEqual(a[22:28],b[12:])
                self.assertEqual(b[-2:],['Wikipedia','DBpedia'])
                self.assertEqual(a[28:],['修飾法令の日本法令索引','修飾法令の日本法令索引（2）'])
                for sheet,sizes in [(refs,(7,15,8)),(rdf,(4,8,6))]:
                    actual = [fills[int(formats[int(cell.get('s'))].get('fillId'))][0][0].get('rgb')
                              for cell in sheet.find('{*}sheetData')[0]]
                    self.assertEqual(actual,['FF345A91']*sizes[0]+['FF226452']*sizes[1]+['FF3E5365']*sizes[2])
                seq = rdf.find('.//{*}c[@r="B2"]')
                self.assertEqual(formats[int(seq.get('s'))].find('{*}alignment').get('horizontal'),'center')
                cell = rdf.find('.//{*}c[@r="N2"]')
                self.assertEqual(cell.findtext('{*}f'),f'HYPERLINK("{url}","日本法令索引")')
                self.assertEqual(cell.findtext('{*}v'),'日本法令索引')
            row[13] = ('日本法令索引','https://hourei.ndl.go.jp/"')
            with self.assertRaises(ValueError):
                write_excel(Path(tmp)/'invalid.xlsx',[[],[],[row]])

    def test_build_accepts_explicit_dist_without_chdir(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dist = root/'dist'
            work = root/'data/work/cases'
            dist.mkdir()
            work.mkdir(parents=True)
            body = dist/'jcl-data.json.gz'
            spans = work/'court-a-source-spans.jsonl'
            log = work/'court-b-changes.jsonl'
            body.write_bytes(gzip.compress(b'{"cases":[],"court_b_corrections":[],"law_catalog":[]}'))
            spans.write_bytes(b'')
            log.write_bytes(b'')
            (dist/'manifest.json').write_text(json.dumps(
                dict(release_tag='v1.2.3', payload=dict(file=body.name, sha256=digest(body)))))
            hashes = {
                'dist/jcl-data.json.gz': digest(body),
                'data/work/cases/court-a-source-spans.jsonl': digest(spans),
                'data/work/cases/court-b-changes.jsonl': digest(log),
            }
            (root/'data/work/build.json').write_text(json.dumps(dict(products=hashes)))
            build_excel.build(dist)
            book = root/'data/work/excel/jcl-data.xlsx'
            self.assertTrue(book.is_file())
            with ZipFile(book) as zf:
                core = ET.fromstring(zf.read('docProps/core.xml'))
                self.assertEqual(core.findtext('{*}title'), 'JP Case Law Links (v1.2.3)')
                self.assertEqual(core.findtext('{*}creator'), 'piccoripico')
