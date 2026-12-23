"""Tests for jp-caselaw-links v2.0.0 specification and fail-closed verification."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
import zipfile


class V2SchemaAndConfigTests(unittest.TestCase):
    def test_schema_version_is_2(self):
        from scripts import build_release
        self.assertEqual(build_release.SCHEMA_VERSION, 2)

    def test_release_settings_requires_commentary_publications_source_and_hash(self):
        from scripts.build_release import release_settings
        dataset_ids = [
            "COURT_A",
            "COURT_B",
            "caseinfo",
            "dbpedia",
            "COMMENTARY_PUBLICATIONS",
            "NDL_LAW_INDEX",
            "NDL_LAW_INDEX_EARLY_MEIJI",
            "X1",
            "X2",
        ]
        settings = {
            "release_tag": "v2.0.0",
            "data_version": 2,
            "published_at": "2026-12-23T00:00:00Z",
            "rdf_sha256": "a" * 64,
            "commentary_publications_sha256": "b" * 64,
            "sources": [{"dataset_id": d} for d in dataset_ids],
        }
        version, tag, stamp, credits = release_settings(settings, "a" * 64, "b" * 64)
        self.assertEqual((version, tag, stamp), (2, "v2.0.0", "2026-12-23T00:00:00Z"))
        self.assertEqual(len(credits), 9)
        with self.assertRaises(ValueError):
            release_settings(settings, "a" * 64, "0" * 64)

    def test_prepare_inputs_keys_include_commentary_publications(self):
        from scripts import prepare_inputs
        self.assertIn("commentary_publications", prepare_inputs.KEYS)


class V2CommentaryPublicationsTests(unittest.TestCase):
    def _write_toc_gz(self, path: Path, rows: list[dict]):
        payload = {"schema_version": 5, "data_version": 2, "rows": rows}
        path.write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"), mtime=0))

    def test_extracts_matching_supreme_court_rows_and_maps_url_keys(self):
        from src.commentary_publications import read_commentary_publications

        rows = [
            {
                "series": "判例百選",
                "commentary_type": "判例評釈",
                "publication_title": "商法判例百選",
                "publication_period": "2019-06",
                "entry_no": "2",
                "toc_heading": "商人資格の取得時期",
                "ndl_book_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000021418-i6209936",
                "ndl_toc_url": None,
                "publisher_toc_url": "https://yuhikaku.com/list/lawlibrary/B0243",
                "hanrei_id": "52877",
            },
            {
                "series": "最高裁判所判例解説（法曹時報）",
                "commentary_type": "調査官解説",
                "publication_title": "法曹時報 73巻10号",
                "publication_period": "2021-10",
                "entry_no": None,
                "toc_heading": "判示事項の例",
                "ndl_book_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000021780-i1",
                "ndl_toc_url": "https://ndlsearch.ndl.go.jp/books/R000000004-I031726142",
                "publisher_toc_url": None,
                "hanrei_id": "52877",
            },
            {
                "series": "判例百選",
                "commentary_type": "判例評釈",
                "publication_title": "行政判例百選(1)第8版",
                "publication_period": "2022-11",
                "entry_no": "55",
                "toc_heading": "対象外ID",
                "ndl_book_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000021418-i2",
                "ndl_toc_url": None,
                "publisher_toc_url": None,
                "hanrei_id": "18865",
            },
        ]
        with TemporaryDirectory() as tmp:
            gz = Path(tmp) / "toc.json.gz"
            self._write_toc_gz(gz, rows)
            result = read_commentary_publications(gz, {"52877"})
        self.assertEqual(list(result.keys()), ["52877"])
        self.assertEqual(len(result["52877"]), 2)
        first = result["52877"][0]
        self.assertEqual(
            list(first.keys()),
            [
                "series", "commentary_type", "publication_title", "publication_period",
                "entry_no", "toc_heading", "ndl_search_bib_url", "ndl_search_article_url",
            ],
        )
        self.assertIsNone(first["ndl_search_article_url"])
        self.assertEqual(
            result["52877"][1]["ndl_search_article_url"],
            "https://ndlsearch.ndl.go.jp/books/R000000004-I031726142",
        )

    def test_rejects_invalid_type_mismatch_duplicate_and_bad_url(self):
        from src.commentary_publications import read_commentary_publications

        base_row = {
            "series": "最高裁判所判例解説（法曹時報）",
            "commentary_type": "調査官解説",
            "publication_title": "法曹時報 73巻10号",
            "publication_period": "2021-10",
            "entry_no": None,
            "toc_heading": "見出し",
            "ndl_book_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I000000021780-i1",
            "ndl_toc_url": "https://ndlsearch.ndl.go.jp/books/R000000004-I031726142",
            "hanrei_id": "52877",
        }
        bad_cases = [
            [base_row, dict(base_row)],
            [dict(base_row, ndl_toc_url=None)],
            [dict(base_row, commentary_type="判例評釈")],
            [dict(base_row, series="未知シリーズ")],
            [dict(base_row, commentary_type="未知種別")],
            [dict(base_row, ndl_book_url="http://example.org/insecure")],
            [dict(base_row, hanrei_id=52877)],
        ]
        with TemporaryDirectory() as tmp:
            for idx, rows in enumerate(bad_cases):
                gz = Path(tmp) / f"bad_{idx}.json.gz"
                self._write_toc_gz(gz, rows)
                with self.assertRaises(ValueError, msg=f"case {idx} should fail"):
                    read_commentary_publications(gz, {"52877"})


class V2CourtBRdfExtrasTests(unittest.TestCase):
    def _base_ttl(self):
        return [
            'caselawp:overrules a owl:ObjectProperty ; rdfs:label "変更した判例"@ja .',
            'caselawp:不服申立ての対象判例',
            '    a owl:ObjectProperty ;',
            '    rdfs:comment "caselawp:不服申立ての判例 の逆"@ja ;',
            '    owl:inverseOf caselawp:不服申立ての判例 .',
            'caselaw:D000010',
            '  caselawp:id "000010";',
            'caselaw:J000010',
            '  caselawp:id "000010";',
            'caselaw:T000010',
            '  caselawp:id "000010";',
            'caselaw:D000020',
            '  caselawp:id "000020";',
            'caselaw:J000020',
            '  caselawp:id "000020";',
            'caselaw:T000020',
            '  caselawp:id "000020";',
            '  <http://ds.rois.ac.jp/caselaw/property/case> caselaw:C最高裁判所昭和37オ122; .',
            'caselaw:C最高裁判所昭和37オ122 rdf:type caselawo:Case; caselawp:casenumber caselaw:C昭和37オ122; .',
        ]

    def test_extracts_judges_opinions_overrules_citations_and_appeals(self):
        from src.court_b_sources import read_rdf_all

        lines = [
            s.encode("utf-8")
            for s in self._base_ttl() + [
                'caselaw:D000010 caselawp:citedcaselaw caselaw:D000020 .',
                'caselaw:D000010 caselawp:citedcaselaw caselaw:D000010 .',
                'caselaw:D000010 caselawp:citedcaselaw caselaw:D000099 .',
                'caselaw:T000010',
                '  caselawp:judge [caselawp:role caselawo:裁判長裁判官; caselawp:person caselaw:島田仁郎] .',
                'caselaw:T000010',
                '  caselawp:judge [caselawp:role caselawo:裁判長裁判官; caselawp:person caselaw:島田仁郎] .',
                'caselaw:T000010',
                '  caselawp:judge [caselawp:role caselawo:裁判官; caselawp:person caselaw:横尾和子] .',
                'caselaw:J000010 caselawp:separateOpinion caselaw:O000010_1 .',
                'caselaw:J000010 caselawp:separateOpinionKind caselawo:補足意見 .',
                'caselaw:O000010_1 rdf:type caselawo:SeparateOpinion; caselawp:opinionKind caselawo:補足意見; caselawp:id "000010"; rdfs:label "裁判官泉徳治の補足意見"@ja .',
                'caselaw:O000010_1 caselawp:author caselaw:泉徳治 .',
                'caselaw:O000010_1 rdf:type caselawo:SeparateOpinion; caselawp:opinionKind caselawo:補足意見; caselawp:id "000010"; rdfs:label "裁判官泉徳治の補足意見"@ja .',
                'caselaw:O000010_1 caselawp:concurredBy caselaw:横尾和子 .',
                'caselaw:D000010 caselawp:overrules caselaw:D000020 ;',
                '  caselawp:overrulesCase caselaw:C最高裁判所昭和37オ122, caselaw:C大審院昭和7オ3023 ;',
                '  caselawp:precedentChange [caselawp:statement "変更すべきである"@ja; caselawp:how "文の中"@ja] .',
                'caselaw:D000020 caselawp:overruledBy caselaw:D000010 .',
                'caselaw:T000010 caselawp:不服申立ての対象判例 caselaw:T000020 .',
                'caselaw:T000020 caselawp:不服申立ての判例 caselaw:T000010 .',
                'caselaw:I000010_0 caselawp:judged true ; .',
                'caselaw:OPPC株式会社 rdf:type caselawo:Person; rdfs:label "OPPC株式会社"@ja .',
            ]
        ]
        _, _, _, _, extras = read_rdf_all(lines, {10, 20})
        self.assertEqual(
            extras[10]["judges"],
            [
                {"role": "裁判長裁判官", "name": "島田仁郎"},
                {"role": "裁判官", "name": "横尾和子"},
            ],
        )
        self.assertEqual(
            extras[10]["separate_opinions"],
            [{"kind": "補足意見", "authors": ["泉徳治"], "concurred_by": ["横尾和子"]}],
        )
        self.assertEqual(extras[10]["overrules"], ["20"])
        self.assertEqual(extras[20]["overruled_by"], ["10"])
        self.assertEqual(extras[10]["overrules_other_cases"], ["大審院昭和7オ3023"])
        self.assertNotIn("precedent_change_statements", extras[10])
        self.assertNotIn("cited_by_count", extras[10])
        self.assertEqual(extras[10]["cited_cases"], ["20"])
        self.assertEqual(extras[10]["cited_by"], [])
        self.assertEqual(extras[20]["cited_by"], ["10"])
        self.assertEqual(extras[10]["same_court_appeal_targets"], ["20"])
        self.assertEqual(extras[20]["same_court_appealed_by"], ["10"])

    def test_fail_closed_on_malformed_or_inconsistent_rdf_extras(self):
        from src.court_b_sources import read_rdf_all

        bad_snippets = [
            ['caselaw:T000010 caselawp:judge [caselawp:name "島田仁郎"@ja] .'],
            ['caselaw:D000010 caselawp:overrules caselaw:D000020 .'],
            ['caselaw:T000010 caselawp:不服申立ての対象判例 caselaw:T000020 .'],
            [
                'caselaw:J000010 caselawp:separateOpinion caselaw:O000010_1 .',
                'caselaw:O000010_1 rdf:type caselawo:SeparateOpinion; caselawp:opinionKind caselawo:補足意見; caselawp:id "000010"; rdfs:label "補足意見"@ja .',
                'caselaw:O000010_1 caselawp:author caselaw:泉徳治 .',
            ],
            [
                'caselaw:J000010 caselawp:separateOpinion caselaw:O000010_1 .',
                'caselaw:J000010 caselawp:separateOpinionKind caselawo:補足意見 .',
                'caselaw:O000010_1 rdf:type caselawo:SeparateOpinion; caselawp:opinionKind caselawo:補足意見; caselawp:id "000010"; rdfs:label "補足意見"@ja .',
            ],
        ]
        for idx, extra_lines in enumerate(bad_snippets):
            lines = [s.encode("utf-8") for s in self._base_ttl() + extra_lines]
            with self.assertRaises(ValueError, msg=f"snippet {idx} should fail"):
                read_rdf_all(lines, {10, 20})


class V2VerifyReleaseExtrasTests(unittest.TestCase):
    def _valid_pair(self):
        base = {
            "case_numbers": [
                {
                    "casenumber": "C令和1行ヒ1",
                    "sameAs": [{"label": "甲事件", "uri": "http://ja.dbpedia.org/resource/甲事件", "wikipedia_url": "https://ja.wikipedia.org/wiki/甲事件"}],
                    "seeAlso": [{"label": "入会権", "uri": "http://ja.dbpedia.org/resource/入会権", "wikipedia_url": "https://ja.wikipedia.org/wiki/入会権"}],
                }
            ],
            "law_references": [],
            "judges": [{"role": "裁判官", "name": "甲"}],
            "separate_opinions": [{"kind": "補足意見", "authors": ["甲"], "concurred_by": []}],
            "overrules": [],
            "overruled_by": [],
            "overrules_other_cases": [],
            "cited_cases": [],
            "cited_by": [],
            "same_court_appeal_targets": [],
            "same_court_appealed_by": [],
        }
        r1 = dict(base, id="000010", overrules=["20"], cited_cases=["20"], same_court_appeal_targets=["20"])
        r2 = dict(base, id="000020", overruled_by=["10"], cited_by=["10"], same_court_appealed_by=["10"])
        return {"10": r1, "20": r2}

    def test_check_b_extras_accepts_valid_and_rejects_tampered(self):
        from scripts.verify_release import check_b_extras

        check_b_extras(self._valid_pair())

        tamper_cases = [
            lambda d: d["20"].update(cited_by=[]),
            lambda d: d["20"].update(overruled_by=[]),
            lambda d: d["20"].update(same_court_appealed_by=[]),
            lambda d: d["10"].update(judges=[{"role": "裁判官", "name": "甲"}, {"role": "裁判官", "name": "甲"}]),
            lambda d: d["10"].update(cited_cases=["10"]),
            lambda d: d["10"].pop("judges"),
            lambda d: d["10"].update(precedent_change_statements=[]),
            lambda d: d["10"]["case_numbers"][0]["sameAs"][0].update(comment="説明"),
        ]
        for idx, mutate in enumerate(tamper_cases):
            data = self._valid_pair()
            mutate(data)
            with self.assertRaises(ValueError, msg=f"tamper {idx} should fail"):
                check_b_extras(data)


class V2ExcelRowsTests(unittest.TestCase):
    def test_multi_link_blank_line_rules(self):
        from src.excel_rows import multi_link

        self.assertIsNone(multi_link([], "Wikipedia"))
        self.assertIsNone(multi_link([None], "Wikipedia"))
        self.assertIsNone(multi_link([None, None], "Wikipedia"))
        self.assertEqual(
            multi_link(["https://example.org/1"], "Wikipedia"),
            ("Wikipedia", "https://example.org/1"),
        )
        self.assertEqual(
            multi_link(["https://example.org/1", "https://example.org/2"], "Wikipedia"),
            "https://example.org/1\n\nhttps://example.org/2",
        )
        self.assertEqual(
            multi_link([None, "https://example.org/2"], "日本法令索引"),
            "\n\nhttps://example.org/2",
        )

    def test_case_row_v2_columns_x_to_ap_and_fail_closed_official_url(self):
        from src.excel_rows import FIELDS, case_row

        a = dict.fromkeys(FIELDS)
        a.update(
            saiban_nengappi="令和3年3月1日",
            saiban_nengappi_iso="2021-03-01",
            genshin_saiban_nengappi_iso=None,
            detail_url="https://www.courts.go.jp/hanrei/89851/detail2/index.html",
            zenbun_urls=[
                "https://www.courts.go.jp/assets/hanrei/hanrei-pdf-89851.pdf",
                "https://www.courts.go.jp/saikosai/attachment-1.pdf",
            ],
        )
        doc = {
            "id": "089851",
            "case_numbers": [
                {
                    "casenumber": "C令和1行ヒ1",
                    "sameAs": [
                        {
                            "label": "岩沼市議会事件",
                            "uri": "http://ja.dbpedia.org/resource/岩沼市議会事件",
                            "wikipedia_url": "https://ja.wikipedia.org/wiki/岩沼市議会事件",
                        }
                    ],
                    "seeAlso": [
                        {
                            "label": "入会権",
                            "uri": "http://ja.dbpedia.org/resource/入会権",
                            "wikipedia_url": "https://ja.wikipedia.org/wiki/入会権",
                        },
                        {
                            "label": "過払金",
                            "uri": "http://ja.dbpedia.org/resource/過払金",
                            "wikipedia_url": "https://ja.wikipedia.org/wiki/過払金",
                        },
                    ],
                }
            ],
            "judges": [{"role": "裁判長裁判官", "name": "甲"}, {"role": "裁判官", "name": "乙"}],
            "separate_opinions": [
                {"kind": "補足意見", "authors": ["甲", "乙"], "concurred_by": ["丙"]},
                {"kind": "反対意見", "authors": ["丁"], "concurred_by": []},
            ],
            "overrules": ["53786"],
            "overrules_other_cases": ["大審院昭和7オ3023"],
            "overruled_by": [],
            "same_court_appeal_targets": [],
            "same_court_appealed_by": ["90001"],
            "cited_cases": ["50121", "53786"],
            "cited_by": ["91000", "92000"],
        }
        commentaries = [
            {
                "series": "判例百選",
                "commentary_type": "判例評釈",
                "publication_title": "商法判例百選",
                "publication_period": "2019-06",
                "entry_no": "2",
                "toc_heading": "商人資格の取得時期",
                "ndl_search_bib_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I1",
                "ndl_search_article_url": None,
            },
            {
                "series": "新・判例解説Watch",
                "commentary_type": "判例評釈",
                "publication_title": "新・判例解説Watch 30巻",
                "publication_period": "2022-04",
                "entry_no": None,
                "toc_heading": "第二評釈見出し",
                "ndl_search_bib_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I1b",
                "ndl_search_article_url": "https://ndlsearch.ndl.go.jp/books/R000000004-I1b",
            },
            {
                "series": "最高裁判所判例解説（法曹時報）",
                "commentary_type": "調査官解説",
                "publication_title": "法曹時報 73巻10号",
                "publication_period": "2021-10",
                "entry_no": None,
                "toc_heading": "長文見出し",
                "ndl_search_bib_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I2",
                "ndl_search_article_url": "https://ndlsearch.ndl.go.jp/books/R000000004-I2",
            },
            {
                "series": "最高裁時の判例（ジュリスト）",
                "commentary_type": "調査官解説",
                "publication_title": "ジュリスト 1558号",
                "publication_period": "2021-05",
                "entry_no": None,
                "toc_heading": "長文見出し2",
                "ndl_search_bib_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I3",
                "ndl_search_article_url": "https://ndlsearch.ndl.go.jp/books/R000000004-I3",
            },
        ]
        row = case_row("89851", a, doc, commentaries)
        self.assertEqual(len(row), 42)
        self.assertEqual(
            row[23],
            "https://www.courts.go.jp/assets/hanrei/hanrei-pdf-89851.pdf\n\nhttps://www.courts.go.jp/saikosai/attachment-1.pdf",
        )
        self.assertEqual(row[24], "岩沼市議会事件")
        self.assertEqual(row[25], ("Wikipedia", "https://ja.wikipedia.org/wiki/岩沼市議会事件"))
        self.assertEqual(row[26], ("DBpedia", "http://ja.dbpedia.org/resource/岩沼市議会事件"))
        self.assertEqual(row[27], "入会権\n\n過払金")
        self.assertEqual(row[28], "https://ja.wikipedia.org/wiki/入会権\n\nhttps://ja.wikipedia.org/wiki/過払金")
        self.assertEqual(row[29], "http://ja.dbpedia.org/resource/入会権\n\nhttp://ja.dbpedia.org/resource/過払金")
        self.assertEqual(row[30], "裁判長裁判官 甲 | 裁判官 乙")
        self.assertEqual(row[31], "補足意見：甲・乙（同調：丙）\n\n反対意見：丁")
        self.assertEqual(row[32], "53786 | 大審院昭和7オ3023")
        self.assertIsNone(row[33])
        self.assertIsNone(row[34])
        self.assertEqual(row[35], "90001")
        self.assertEqual(row[36], "50121 | 53786")
        self.assertEqual(row[37], "91000 | 92000")
        self.assertEqual(
            row[38],
            "商法判例百選〔2〕：商人資格の取得時期\n\n新・判例解説Watch 30巻（2022-04）：第二評釈見出し",
        )
        self.assertEqual(
            row[39],
            "https://ndlsearch.ndl.go.jp/books/R100000002-I1\n\nhttps://ndlsearch.ndl.go.jp/books/R000000004-I1b",
        )
        self.assertEqual(
            row[40],
            ("法曹時報 73巻10号（2021-10）", "https://ndlsearch.ndl.go.jp/books/R000000004-I2"),
        )
        self.assertEqual(
            row[41],
            ("ジュリスト 1558号（2021-05）", "https://ndlsearch.ndl.go.jp/books/R000000004-I3"),
        )

        # Single PDF uses HYPERLINK labeled 全文; 0 PDFs is None
        a_one = dict(a, zenbun_urls=["https://www.courts.go.jp/assets/hanrei/hanrei-pdf-89851.pdf"])
        self.assertEqual(case_row("89851", a_one, doc, commentaries[:1])[23], ("全文", "https://www.courts.go.jp/assets/hanrei/hanrei-pdf-89851.pdf"))
        self.assertEqual(case_row("89851", a_one, doc, commentaries[:1])[39], ("NDLサーチ（雑誌記事索引なし）", "https://ndlsearch.ndl.go.jp/books/R100000002-I1"))
        a_zero = dict(a, zenbun_urls=[])
        self.assertIsNone(case_row("89851", a_zero, None, [])[23])

        # Single seeAlso uses Wikipedia/DBpedia HYPERLINK
        doc_one_rel = dict(doc, case_numbers=[{"casenumber": "C1", "sameAs": [], "seeAlso": [doc["case_numbers"][0]["seeAlso"][0]]}])
        r_one_rel = case_row("89851", a_one, doc_one_rel, [])
        self.assertEqual(r_one_rel[27], "入会権")
        self.assertEqual(r_one_rel[28], ("Wikipedia", "https://ja.wikipedia.org/wiki/入会権"))
        self.assertEqual(r_one_rel[29], ("DBpedia", "http://ja.dbpedia.org/resource/入会権"))

        no_url_hyo = [
            dict(commentaries[0], ndl_search_bib_url=None, ndl_search_article_url=None),
            dict(commentaries[0], entry_no="3", ndl_search_bib_url=None, ndl_search_article_url=None),
        ]
        self.assertIsNone(case_row("89851", a, doc, no_url_hyo)[39])

        with self.assertRaises(ValueError):
            case_row("89851", a, doc, [dict(commentaries[2], ndl_search_article_url=None)])

    def test_template_headers_and_colors(self):
        tpl = Path(__file__).resolve().parents[1] / "templates/jcl.xlsx"
        with zipfile.ZipFile(tpl) as z:
            sheet1 = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            styles = ET.fromstring(z.read("xl/styles.xml"))
        row1 = list(sheet1.find("{*}sheetData")[0])
        headers = ["".join(c.itertext()) for c in row1]
        self.assertEqual(len(headers), 42)
        self.assertEqual(
            headers[24:],
            [
                "事件通称", "事件通称（Wikipedia）", "事件通称（DBpedia）",
                "関連記事", "関連記事（Wikipedia）", "関連記事（DBpedia）",
                "裁判官", "個別意見",
                "この判例が変更した判例", "この判例を変更した判例",
                "この判例が不服申立ての対象にした判例", "この判例を不服申立ての対象にした判例",
                "この判例が参照している判例", "この判例を参照している判例",
                "判例評釈", "判例評釈（NDLサーチ）",
                "最高裁判所判例解説（NDLサーチ）", "最高裁時の判例（NDLサーチ）",
            ],
        )
        rdf_styles = {c.get("s") for c in row1[24:38]}
        comm_styles = {c.get("s") for c in row1[38:42]}
        self.assertEqual(len(rdf_styles), 1)
        self.assertEqual(len(comm_styles), 1)
        self.assertNotEqual(rdf_styles, comm_styles)
        xfs = list(styles.find("{*}cellXfs"))
        fills = list(styles.find("{*}fills"))
        comm_fill_id = int(xfs[int(next(iter(comm_styles)))].get("fillId"))
        fg = fills[comm_fill_id].find(".//{*}fgColor")
        self.assertEqual(fg.get("rgb"), "FF7D4E2D")

    def test_conditions_returns_single_blank_line_link_column(self):
        from src.excel_rows import conditions

        laws = {
            ("x", "01"): {"law_key": ["x", "01"], "ndl_law_name": "甲", "ndl_law_index_url": "https://hourei.ndl.go.jp/01"},
            ("x", "02"): {"law_key": ["x", "02"], "ndl_law_name": "乙", "ndl_law_index_url": "https://hourei.ndl.go.jp/02"},
        }
        q1 = {"qualifying_laws": [{"qualifier_index": 0, "law_key": ["x", "01"]}]}
        res1 = conditions(q1, laws)
        self.assertEqual(len(res1), 6)
        self.assertEqual(res1[5], ("日本法令索引", "https://hourei.ndl.go.jp/01"))

        q2 = {
            "qualifying_laws": [
                {"qualifier_index": 0, "law_key": None, "law_designation": "乙県条例"},
                {"qualifier_index": 1, "law_key": ["x", "02"]},
            ]
        }
        res2 = conditions(q2, laws)
        self.assertEqual(len(res2), 6)
        self.assertEqual(res2[5], "\n\nhttps://hourei.ndl.go.jp/02")


class V2PackageReleaseOutputTests(unittest.TestCase):
    def test_format_summary_lists_output_dist_and_verification(self):
        from scripts.package_release import format_summary

        text = format_summary(Path("C:/tmp/v2.0.0"))
        self.assertIn("出力先:", text)
        self.assertIn("配布ファイル:", text)
        self.assertIn("jcl-data.xlsx", text)
        self.assertIn("jcl-data.json.gz", text)
        self.assertIn("law-catalog.json.gz", text)
        self.assertIn("manifest.json", text)
        self.assertIn("検証記録:", text)
