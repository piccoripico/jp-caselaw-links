"""Read and validate matched Supreme Court entries from hanrei-publications-toc-list."""
from collections import defaultdict
import gzip
import json
from pathlib import Path

from .source_inputs import require

COMMENTARY_TYPES = frozenset({'判例評釈', '調査官解説'})
RESEARCH_OFFICIAL_SERIES = (
    '最高裁判所判例解説（法曹時報）',
    '最高裁時の判例（ジュリスト）',
)
REQUIRED_STR_FIELDS = (
    'series',
    'commentary_type',
    'publication_title',
    'publication_period',
    'toc_heading',
    'ndl_search_bib_url',
)


def _is_https_url(value):
    return isinstance(value, str) and value.startswith('https://') and len(value) > len('https://')


def read_commentary_publications(path, hanrei_ids):
    """Return {hanrei_id: [entry, ...]} for Supreme Court cases in hanrei_ids."""
    raw = gzip.decompress(Path(path).read_bytes())
    payload = json.loads(raw.decode('utf-8'))
    require(isinstance(payload, dict) and isinstance(payload.get('rows'), list),
            '判例解説刊行物目次リストの形式が不正です')
    by_case = defaultdict(list)
    seen_official = set()
    for row in payload['rows']:
        require(isinstance(row, dict), '判例解説刊行物目次リストの行形式が不正です')
        hid = row.get('hanrei_id')
        if hid is None:
            continue
        require(isinstance(hid, str) and hid != '', '判例解説刊行物目次リストのhanrei_idが不正です')
        if hid not in hanrei_ids:
            continue
        entry = {
            'series': row.get('series'),
            'commentary_type': row.get('commentary_type'),
            'publication_title': row.get('publication_title'),
            'publication_period': row.get('publication_period'),
            'entry_no': row.get('entry_no'),
            'toc_heading': row.get('toc_heading'),
            'ndl_search_bib_url': row.get('ndl_book_url'),
            'ndl_search_article_url': row.get('ndl_toc_url'),
        }
        for key in REQUIRED_STR_FIELDS:
            val = entry[key]
            require(isinstance(val, str) and val != '', f'判例解説の必須項目が不正 {hid}/{key}')
        require(entry['commentary_type'] in COMMENTARY_TYPES,
                f'判例解説の種別が不正 {hid}/{entry["commentary_type"]}')
        require(_is_https_url(entry['ndl_search_bib_url']),
                f'判例解説の書誌URLが不正 {hid}')
        require(entry['entry_no'] is None or (isinstance(entry['entry_no'], str) and entry['entry_no'] != ''),
                f'判例解説の掲載番号が不正 {hid}')
        require(entry['ndl_search_article_url'] is None or _is_https_url(entry['ndl_search_article_url']),
                f'判例解説の記事索引URLが不正 {hid}')
        is_official_series = entry['series'] in RESEARCH_OFFICIAL_SERIES
        is_official_type = entry['commentary_type'] == '調査官解説'
        require(is_official_series == is_official_type,
                f'判例解説のシリーズと種別が不整合 {hid}/{entry["series"]}')
        if is_official_series:
            pair = (hid, entry['series'])
            require(pair not in seen_official, f'調査官解説が重複しています {hid}/{entry["series"]}')
            seen_official.add(pair)
            require(entry['ndl_search_article_url'] is not None,
                    f'調査官解説の記事索引URLが欠落しています {hid}/{entry["series"]}')
        by_case[hid].append(entry)
    return dict(by_case)
