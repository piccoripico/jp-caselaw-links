import sqlite3
import unittest
from src.law_identity import read_catalogue


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE settings(name,value);
            INSERT INTO settings VALUES('mode','full');
            CREATE TABLE result_page(page_no,total_hits,page_count,row_count);
            CREATE TABLE result_row(page_no,row_position,ndl_law_id,title_raw,law_number_raw);
            INSERT INTO result_page VALUES(1,1,1,1);
            INSERT INTO result_row VALUES(1,1,'0000000009','法律','（平成10年1月2日法律第5号）');
        """)

    def test_check_page_and_qualifier(self):
        db = self.db
        self.assertEqual(read_catalogue(db,{}).resolve('法律','平成10年法律5号')[1],'0000000009')
        db.execute('update result_page set page_count=2')
        with self.assertRaises(ValueError):
            read_catalogue(db,{})

    def test_requires_full_capture(self):
        for modes in (('window',), (), ('unknown',), ('full', 'window'), ('full', 'full')):
            with self.subTest(modes=modes):
                self.db.execute('DELETE FROM settings')
                self.db.executemany("INSERT INTO settings VALUES('mode', ?)", [(m,) for m in modes])
                with self.assertRaisesRegex(ValueError, 'NDL full capture required'):
                    read_catalogue(self.db, {})

    def test_missing_settings_table_stops_loading(self):
        self.db.execute('DROP TABLE settings')
        with self.assertRaisesRegex(sqlite3.OperationalError, 'settings'):
            read_catalogue(self.db, {})
