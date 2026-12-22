"""Import saved Supreme Court detail pages into a new source SQLite database."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from src.court_a_detail_parser import PARSER_VERSION, decode_html_bytes, parse_detail_fields
from src.court_a_raw import detail_url, read_detail, read_manifest
from src.source_inputs import read_db


SCHEMA = """
CREATE TABLE source_snapshot (
    source_snapshot_id TEXT PRIMARY KEY, hanrei_id INTEGER NOT NULL UNIQUE, source_url TEXT NOT NULL,
    source_sha256 TEXT NOT NULL, byte_size INTEGER NOT NULL, archive_relpath TEXT NOT NULL,
    decoded_encoding TEXT NOT NULL, replacement_characters INTEGER NOT NULL, parser_version TEXT NOT NULL
);
CREATE TABLE case_detail_field (
    field_id TEXT PRIMARY KEY, source_snapshot_id TEXT NOT NULL REFERENCES source_snapshot,
    hanrei_id INTEGER NOT NULL, source_order INTEGER NOT NULL, source_label_raw TEXT NOT NULL,
    source_label_normalized TEXT NOT NULL, canonical_field_key TEXT, occurrence_ordinal INTEGER NOT NULL,
    presence_state TEXT NOT NULL, raw_text TEXT NOT NULL, canonical_text TEXT NOT NULL,
    search_text TEXT NOT NULL, raw_text_sha256 TEXT NOT NULL, canonical_text_sha256 TEXT NOT NULL,
    extraction_structure TEXT NOT NULL, UNIQUE (source_snapshot_id, source_order)
);
CREATE INDEX idx_case_detail_field_case ON case_detail_field(hanrei_id, source_order);
CREATE INDEX idx_case_detail_field_key ON case_detail_field(canonical_field_key, hanrei_id);
CREATE TABLE case_detail_field_link (
    field_id TEXT NOT NULL REFERENCES case_detail_field ON DELETE CASCADE, link_ordinal INTEGER NOT NULL,
    href_raw TEXT NOT NULL, href_canonical TEXT NOT NULL, anchor_raw_text TEXT NOT NULL,
    anchor_canonical_text TEXT NOT NULL, link_kind TEXT NOT NULL, PRIMARY KEY (field_id, link_ordinal)
);
CREATE TABLE parse_receipt (
    source_snapshot_id TEXT PRIMARY KEY REFERENCES source_snapshot, hanrei_id INTEGER NOT NULL,
    receipt_json TEXT NOT NULL
);
"""


def source_key(*parts):
    return sha256("\x1f".join(map(str, parts)).encode("utf-8")).hexdigest()


def insert_detail(connection, hanrei_id, raw_hash, body):
    url = detail_url(hanrei_id)
    html, decoding = decode_html_bytes(body)
    parsed = parse_detail_fields(html, url)
    if decoding["replacement_characters"] or not any(
        field.canonical_field_key == "jiken_bangou" for field in parsed.fields
    ):
        raise ValueError(f"hanrei_id {hanrei_id}: 裁判例の詳細ページを正しく読み取れません")
    snapshot_id = source_key("case-detail-snapshot", hanrei_id, raw_hash)
    connection.execute("INSERT INTO source_snapshot VALUES (?,?,?,?,?,?,?,?,?)", (
        snapshot_id, hanrei_id, url, raw_hash, len(body), f'detail/{hanrei_id}/{raw_hash}',
        decoding["encoding"], decoding["replacement_characters"], PARSER_VERSION,
    ))
    receipt = json.dumps({**parsed.receipt, **decoding}, ensure_ascii=False, sort_keys=True)
    connection.execute("INSERT INTO parse_receipt VALUES (?,?,?)", (snapshot_id, hanrei_id, receipt))

    for field in parsed.fields:
        field_id = source_key("case-detail-field-v1", snapshot_id, field.source_order,
                              field.source_label_normalized, field.occurrence_ordinal)
        connection.execute("INSERT INTO case_detail_field VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            field_id, snapshot_id, hanrei_id, field.source_order, field.source_label_raw,
            field.source_label_normalized, field.canonical_field_key, field.occurrence_ordinal,
            field.presence_state, field.raw_text, field.canonical_text, field.search_text,
            field.raw_text_sha256, field.canonical_text_sha256, field.extraction_structure,
        ))
        connection.executemany("INSERT INTO case_detail_field_link VALUES (?,?,?,?,?,?,?)", (
            (field_id, link.ordinal, link.href_raw, link.href_canonical,
             link.anchor_raw_text, link.anchor_canonical_text, link.kind)
            for link in field.links
        ))


def import_snapshot(raw, manifest, output):
    entries = read_manifest(manifest)
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary) / output.name
        with closing(read_db(raw)) as archive, closing(sqlite3.connect(stage)) as connection, connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript(SCHEMA)
            for hanrei_id, expected in sorted(entries.items()):
                insert_detail(connection, hanrei_id, expected[0], read_detail(archive,hanrei_id,expected))
            if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("原始DBの整合性を確認できません")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    import_snapshot(args.raw, args.manifest, args.output)
