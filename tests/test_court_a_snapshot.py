import unittest

from scripts.export_court_a_snapshot import snapshot_rows


class CourtASnapshot(unittest.TestCase):
    def test_only_structured_reference_values_are_exported(self):
        law_key = ["NDL_LAW_INDEX", "0000000001"]
        coordinate = {"path": [{"Article": {"Num": "3"}}]}
        fixture = {"data_version": 4, "cases": [{
            "hanrei_id": "123",
            "court_a_website": {"summary": "private", "sanshou_houjou": "private",
                        "sanshou_houjou_citations": [{
                "citation_key": "key",
                "reference_index": 1,
                "layer_1_cited_law": {"law_designation": "架空法", "law_key": law_key,
                            "citation_text": "private"},
                "layer_2_version_qualifier": {"relation": "before_amendment", "qualifier_text": "private",
                            "qualifier_span_in_fragment": [1, 2],
                            "qualifying_laws": [{"qualifier_index": 0, "law_key": law_key}]},
                "layer_3_provision": {"grouped_locations": [
                    {"range": {"start": coordinate, "end": coordinate, "raw": "private"}},
                    {"parts": [{"law": "shared", **coordinate,
                                "raw": "private", "start": 1, "end": 2}]},
                    {"heading": "private", **coordinate,
                     "sentence_parts": [{"sentence_part_type": "proviso", "after_path_index": 0, "raw": "private"}],
                     "unstructured": [{"raw": "private", "reason": "UNSTRUCTURED_LOCATOR"}]},
                ]},
            }]},
        }]}
        self.assertEqual(list(snapshot_rows(fixture)), [{
            "hanrei_id": "123",
            "citation_key": "key",
            "reference_index": 1,
            "layer_1_cited_law": {"law_designation": "架空法", "law_key": law_key},
            "layer_2_version_qualifier": {"relation": "before_amendment",
                        "qualifying_laws": [{"qualifier_index": 0, "law_key": law_key}]},
            "layer_3_provision": {"grouped_locations": [
                {"range": {"start": coordinate, "end": coordinate}},
                {"parts": [{"law": "shared", **coordinate}]},
                {**coordinate, "sentence_parts": [{"sentence_part_type": "proviso", "after_path_index": 0}],
                 "unstructured": [{"reason": "UNSTRUCTURED_LOCATOR"}]},
            ]},
        }])

    def test_empty_and_null_shapes_are_preserved(self):
        fixture = {"data_version": 4, "cases": [
            {"hanrei_id": "1", "court_a_website": {"sanshou_houjou_citations": []}},
            {"hanrei_id": "2", "court_a_website": {"sanshou_houjou_citations": [{
                "citation_key": "key", "reference_index": 0,
                "layer_1_cited_law": {"law_designation": "架空法", "law_key": None},
                "layer_2_version_qualifier": None, "layer_3_provision": None,
            }]}},
        ]}
        rows = list(snapshot_rows(fixture))
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["layer_1_cited_law"]["law_key"])
        self.assertIsNone(rows[0]["layer_2_version_qualifier"])
        self.assertIsNone(rows[0]["layer_3_provision"])
