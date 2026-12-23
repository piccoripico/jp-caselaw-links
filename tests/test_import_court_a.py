"""Exercise the saved-HTML entry point through its SQLite output."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from scripts.import_court_a import import_snapshot
from src.court_a_raw import open_raw, read_manifest, store_html, write_manifest


DETAIL = """<!doctype html><html><body>
<div class="module-sub-page-parts-table">
<dl><dt>事件番号</dt><dd>令和6(受)10</dd></dl>
<dl><dt>裁判要旨</dt><dd>原文<br>続き</dd></dl>
<dl><dt>参照法条</dt><dd></dd></dl>
<dl><dt>参照法条</dt><dd>架空法第3条</dd></dl>
<dl><dt>全文</dt><dd><a href="/assets/123.pdf">全文</a></dd></dl>
</div></body></html>"""


def inputs(root, pages):
    raw = root / "raw.sqlite3"
    manifest = root / "snapshot.csv"
    with closing(open_raw(raw)) as db, db:
        entries = {case:store_html(db, "detail", str(case), body) for case,body in pages.items()}
    write_manifest(manifest, entries)
    return raw, manifest


class TestCourtAImport(unittest.TestCase):
    def test_lower_court_date(self):
        from scripts.build_release import read_a_cases
        html = DETAIL.replace('<dl><dt>参照法条</dt><dd>架空法第3条</dd></dl>', '').replace(
            '<dl><dt>裁判要旨</dt>', '<dl><dt>裁判年月日</dt><dd>令和元年5月1日</dd></dl>'
            '<dl><dt>原審裁判年月日</dt><dd>平成12年2月29日</dd></dl><dl><dt>裁判要旨</dt>')
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, manifest = inputs(root, {123:html.encode("utf-8")})
            output = root / "source.sqlite3"
            import_snapshot(raw, manifest, output)
            data = read_a_cases(output, {"123"})["123"]
            self.assertEqual(data["genshin_saiban_nengappi"], "平成12年2月29日")
            self.assertEqual(data["genshin_saiban_nengappi_iso"], "2000-02-29")
            self.assertEqual(list(data).index("genshin_saiban_nengappi_iso"), list(data).index("saiban_nengappi_iso")+1)

    def test_era_boundaries(self):
        from scripts.build_release import iso_court_date
        self.assertEqual(iso_court_date("昭和64年1月7日","1"),"1989-01-07")
        self.assertEqual(iso_court_date("平成元年1月8日","1"),"1989-01-08")
        for invalid in ("平成31年5月1日","昭和64年1月8日","令和元年4月30日","平成11年2月29日"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                iso_court_date(invalid,"1")

    def test_build_reads_court_a_metadata_from_the_imported_html(self):
        from scripts.build_release import read_a_cases
        html = DETAIL.replace('<dl><dt>参照法条</dt><dd>架空法第3条</dd></dl>', '').replace(
            '<dl><dt>裁判要旨</dt>', '<dl><dt>裁判年月日</dt><dd>令和元年5月1日</dd></dl><dl><dt>裁判要旨</dt>'
        )
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, manifest = inputs(root, {123:html.encode("utf-8")})
            output = root / "source.sqlite3"
            import_snapshot(raw, manifest, output)
            metadata = read_a_cases(output, {"123"})["123"]
            self.assertEqual(metadata["jiken_bangou"], "令和6(受)10")
            self.assertEqual(metadata["saiban_nengappi_iso"], "2019-05-01")
            self.assertIsNone(metadata["genshin_saiban_nengappi_iso"])
            self.assertEqual(metadata["saiban_youshi"], "原文\n続き")
            self.assertEqual(metadata["sanshou_houjou"], "")
            self.assertNotIn("court_normalized",metadata)
            self.assertEqual(metadata["zenbun_urls"], ["https://www.courts.go.jp/assets/123.pdf"])
            with self.assertRaisesRegex(ValueError, "hanrei_id"):
                read_a_cases(output, {"124"})

    def test_builds_evidence_database(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            html = DETAIL.encode("utf-8")
            raw, manifest = inputs(root, {123:html})
            output = root / "source.sqlite3"
            import_snapshot(raw, manifest, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute(
                    "select hanrei_id,source_sha256,byte_size from source_snapshot"
                ).fetchone(), (123, sha256(html).hexdigest(), len(html)))
                self.assertEqual(db.execute("""
                    select canonical_field_key,occurrence_ordinal,presence_state,raw_text
                    from case_detail_field order by source_order
                """).fetchall(), [
                    ("jiken_bangou", 0, "present_nonempty", "令和6(受)10"),
                    ("saiban_youshi", 0, "present_nonempty", "原文\n続き"),
                    ("sanshou_houjou", 0, "present_empty", ""),
                    ("sanshou_houjou", 1, "present_nonempty", "架空法第3条"),
                    ("zenbun", 0, "present_nonempty", "全文"),
                ])
                self.assertEqual(db.execute(
                    "select href_canonical,link_kind from case_detail_field_link"
                ).fetchone(), ("https://www.courts.go.jp/assets/123.pdf", "pdf"))
                receipt = json.loads(db.execute("select receipt_json from parse_receipt").fetchone()[0])
                self.assertEqual(receipt["field_count"], 5)

    def test_invalid_page_does_not_publish_partial_database(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, manifest = inputs(root, {123:DETAIL.encode("utf-8"),124:b"<html>Not a court detail page</html>"})
            output = root / "source.sqlite3"
            with self.assertRaisesRegex(ValueError, "124"):
                import_snapshot(raw, manifest, output)
            self.assertFalse(output.exists())

    def test_import_uses_the_requested_version_and_keeps_both_raw_versions(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, manifest = inputs(root, {123:DETAIL.encode("utf-8")})
            old = read_manifest(manifest)[123]
            newer = DETAIL.replace("原文", "新しい要旨").encode("utf-8")
            with closing(open_raw(raw)) as db, db:
                store_html(db, "detail", "123", newer)
                store_html(db, "search", "sample-query", newer)
                self.assertEqual(db.execute("select count(*) from raw_html").fetchone()[0], 2)
                self.assertEqual(db.execute("select count(*) from capture").fetchone()[0], 3)
            output = root / "source.sqlite3"
            import_snapshot(raw, manifest, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute("select source_sha256 from source_snapshot").fetchone()[0], old[0])

    def test_manifest_for_unavailable_original_fails_without_output(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, _ = inputs(root, {123:DETAIL.encode("utf-8")})
            missing = root / "missing.csv"
            write_manifest(missing, {123:("0"*64, 5)})
            output = root / "source.sqlite3"
            with self.assertRaisesRegex(ValueError, "123"):
                import_snapshot(raw, missing, output)
            self.assertFalse(output.exists())

    def test_non_field_text_beside_regular_metadata_is_ignored(self):
        html = ('<div class="module-sub-page-parts-table">'
                '<dl><dt>事件番号</dt><dd>例第1号</dd></dl>'
                '<div><span>参照法条</span><span>案内文</span></div></div>')
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw, manifest = inputs(root, {123: html.encode()})
            output = root / 'cases.sqlite3'
            import_snapshot(raw, manifest, output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute(
                    'select canonical_field_key, raw_text from case_detail_field'
                ).fetchall(), [('jiken_bangou', '例第1号')])

    def test_missing_structured_case_number_blocks_import(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            html = '<div><span>事件番号</span><span>例第1号</span></div>'
            raw, manifest = inputs(root, {123: html.encode()})
            output = root / 'cases.sqlite3'
            with self.assertRaisesRegex(ValueError, '123'):
                import_snapshot(raw, manifest, output)
            self.assertFalse(output.exists())

    def test_table_fields_remain_supported(self):
        from src.court_a_detail_parser import parse_detail_fields
        html = '<table><tr><th>事件番号</th><td>甲</td><th>参照法条</th><td></td></tr></table>'
        result = parse_detail_fields(html, 'https://example.org/')
        self.assertEqual([(f.canonical_field_key, f.raw_text) for f in result.fields],
                         [('jiken_bangou', '甲'), ('sanshou_houjou', '')])
