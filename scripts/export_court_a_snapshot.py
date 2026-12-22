"""Export publicly shareable Court A reference fields from the internal case stream."""

from src.court_a_fields import CONDITION, validate
import argparse
import json
from pathlib import Path


def select(value, keys):
    return {key: value[key] for key in keys if key in value}


def address_fields(address, name):
    if address is None:
        return None
    if 'grouped_locations' in address:
        return {'grouped_locations': [address_fields(part, name) for part in address['grouped_locations']]}

    result = select(address, ("path", "law"))
    if CONDITION.search(result.get("law", "")):
        if CONDITION.search(name) or result["law"].split("（",1)[0] != name.split("（",1)[0]:
            raise ValueError("Check the law name before publication")
        result["law"] = name
    if "parts" in address:
        result["parts"] = [address_fields(part, name) for part in address["parts"]]
    if "range" in address:
        extent = address["range"]
        result["range"] = {key: address_fields(extent[key], name) for key in ("start", "end")}
    if "sentence_parts" in address:
        result["sentence_parts"] = [
            select(part, ("sentence_part_type", "after_path_index")) for part in address["sentence_parts"]
        ]
    if "unstructured" in address:
        result["unstructured"] = [
            select(part, ("reason",)) for part in address["unstructured"]
        ]
    return result


def snapshot_rows(payload):
    for case in payload["cases"]:
        for reference in case["court_a_website"]["sanshou_houjou_citations"]:
            validate(reference)
            layer_2_version_qualifier = reference["layer_2_version_qualifier"]
            yield {
                "hanrei_id": case["hanrei_id"],
                "citation_key": reference["citation_key"],
                "reference_index": reference["reference_index"],
                "layer_1_cited_law": select(reference["layer_1_cited_law"], ("law_designation", "law_key")),
                "layer_2_version_qualifier": None if layer_2_version_qualifier is None else select(layer_2_version_qualifier, (
                    "relation", "reference_context", "on_or_before", "effective_date", "condition_operator",
                    "version_conditions", "qualifying_laws",
                )),
                "layer_3_provision": address_fields(reference["layer_3_provision"],reference["layer_1_cited_law"]["law_designation"]),
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, help="data/work/cases/cases.jsonl")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.cases.open(encoding="utf-8") as source, args.output.open("x", encoding="utf-8", newline="\n") as output:
        for row in snapshot_rows({"cases": map(json.loads,source)}):
            output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
