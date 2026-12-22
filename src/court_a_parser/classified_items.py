"""CP① common explicit Article/Paragraph category-Item projection; exact source tokens only."""

from __future__ import annotations

from .syntax_guards import single_mention

import re

from .reference_field import parse_reference_field

from .address_runtime import make_address

PATTERN = re.compile(
    r'(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令|規則))'
    r'(?P<article>[1-9][0-9]*)条(?:(?P<paragraph>[1-9][0-9]*)項)?'
    r'(?P<label>[甲乙]類)(?P<item>[0-9]+)号(?:の(?P<branch>[0-9]+))?\Z')

def eligible(raw: str) -> dict | None:
    match = PATTERN.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        return None
    mentions = parse_reference_field(raw)
    if single_mention(raw, mentions) is None or mentions[0].parse_status != 'parsed':
        return None
    parsed = mentions[0].parsed
    if parsed.get('law_designation_raw') != match['law']:
        return None
    ast = parsed['provision']
    if ast.get('unparsed_tail'):
        return None
    address, kind, _ = make_address(ast, 'EXACT')
    if kind != 'resolved' or set(address) != {'path'}:
        return None
    path = address['path']
    expected = [{'Article': {'Num': match['article']}}]
    if match['paragraph']:
        expected.append({'Paragraph': {'Num': match['paragraph']}})
    expected.extend([{'List': {'ListSentence': match['label']}},
                     {'Item': {'Num': match['item'] + ('_' + match['branch'] if match['branch'] else '')}}])
    if path != expected:
        return None
    return address
