"""S8 common parser: source syntax first, List/Sublist1 by default.

All rules are source-grammar predicates. Court IDs, correction JSON contents and
Human decisions are never used to choose a parse. Grouped mentions use the
existing S5 common segmenter and independent provision parser.
"""

from __future__ import annotations

from .syntax_guards import CLASS_LABEL

from .syntax_guards import provision_suffix_matches, source_raw_ast_valid, title_has_one_article, single_mention

import re

from .reference_field import parse_reference_field
from .layer2_qualifiers import popular_name_qualifier

from .address_runtime import make_address

from .classified_items import eligible as family

from .special_addresses import eligible as special

from .legacy_tax_literal_class_common import eligible as literal

from .common_parts import citation_part

from .strict_consumer import validate

from .layer3_partial import partial_layer3

from .law_name_resolver import cited_document_designator

_EMBEDDED_ORDINANCE = re.compile(
    r'(?P<title>[^（）]+(?:省令|府令|規則))'
    r'（(?:明治|大正|昭和|平成|令和)[0-9０-９]+年'
    r'[^（）0-9０-９]{1,20}(?:省令|府令|規則)第?[0-9０-９]+号）'
    r'第?(?P<article>[0-9０-９]+)条'
    r'(?:第?(?P<paragraph>[0-9０-９]+)項)?'
    r'(?:第?(?P<item>[0-9０-９]+)号)?\Z'
)

def parse_embedded_ordinance(raw):
    """Keep an article mentioned *inside* an ordinance title within that title."""
    match = _EMBEDDED_ORDINANCE.fullmatch(raw) if isinstance(raw, str) else None
    if match is None or not title_has_one_article(match['title']):
        return None
    path = [{'Article': {'Num': str(int(match['article']))}}]
    for element, name in (('Paragraph', 'paragraph'), ('Item', 'item')):
        if match[name] is not None:
            path.append({element: {'Num': str(int(match[name]))}})
    return {'layer1': {'law_designation': match['title']}, 'layer3': {'path': path}}

RULES=(family,special,literal)

def _single(raw, law_aliases):
    ordinance = parse_embedded_ordinance(raw)
    if ordinance is not None:
        return ordinance
    for rule in RULES:
        addr=rule(raw)
        if addr is not None:
            validate(addr)
            return {'layer3':addr}
    mentions=parse_reference_field(raw)
    mention=single_mention(raw, mentions)
    if mention is not None and mention.parse_status=='parsed':
        parsed=mention.parsed
        if parsed and parsed.get('provision'):
            address,kind,_=make_address(parsed['provision'],'EXACT')
            if kind=='resolved' and set(address)=={'path'}:
                # The general serializer historically emits a logical Class;
                # never return that as an XML element. The specialized grammar
                # above is responsible for physical List labels.
                if not any('Class' in node for node in address['path']):
                    validate(address)
                    result = {'layer3':address,'layer1':{'law_designation':parsed['law_designation_raw']}}
                    layer2 = popular_name_qualifier(raw, parsed, law_aliases)
                    if layer2:
                        result['layer2'] = layer2
                    return result
    return None

def parse(raw, *, law_aliases):
    if not isinstance(raw,str) or not raw.strip():return None
    # First try one complete citation. This avoids splitting a nested citation
    # or a parenthetical into inaccurate individual addresses.
    single=_single(raw, law_aliases)
    if single is not None:return single
    mentions=parse_reference_field(raw)
    if len(mentions)<2:return None
    parts=[]
    for mention in mentions:
        seg=mention.segment
        parsed=_single(seg.raw, law_aliases)
        if parsed is None or 'layer3' not in parsed or 'path' not in parsed['layer3']:
            return None
        if not (0<=seg.start<seg.end<=len(raw)) or raw[seg.start:seg.end]!=seg.raw:
            return None
        law=parsed.get('layer1',{}).get('law_designation') or (mention.parsed or {}).get('law_designation_raw')
        if not law:return None
        parts.append(citation_part(raw, law, seg.start, seg.end, parsed['layer3']['path']))
    if not parts:return None
    return {'parts':parts}


_ARTICLE_APPDX_COMMON = re.compile(
    r'(?P<law>[^0-9０-９（）]+?(?:法律|法|令|規則))'
    rf'(?P<article>[1-9][0-9]*)条(?P<appendix>別表{CLASS_LABEL}号)(?P<number>[1-9][0-9]*)?\Z'
)

def parse_article_appendix_parts(raw, frozen_ast):
    """Two sibling citation addresses of one law, never a nested XML path."""
    match = _ARTICLE_APPDX_COMMON.fullmatch(raw) if isinstance(raw, str) else None
    if match is None or not isinstance(frozen_ast, dict):
        return None
    provision = frozen_ast.get('provision')
    if (frozen_ast.get('law_designation_raw') != match['law']
            or frozen_ast.get('law_expression') != match['law']
            or frozen_ast.get('version_qualifier_raw') is not None
            or frozen_ast.get('scope_marker') is not None
            or not isinstance(provision, dict)
            or provision.get('kind') != 'article'
            or provision.get('article') != match['article']
            or not provision_suffix_matches(provision, raw, match['law'])
            or provision.get('unparsed_tail') != match['appendix'] + (match['number'] or '')):
        return None
    split = match.start('appendix')
    parts = [
        citation_part(raw, match['law'], 0, split, [{'Article': {'Num': match['article']}}]),
        citation_part(raw, match['law'], split, len(raw), [{'AppdxTable': {}}]),
    ]
    if match['number']:
        parts[1]['unstructured'] = [{'raw': match['appendix'][2:] + match['number'], 'reason': 'UNSTRUCTURED_LOCATOR'}]
    for part in parts:
        address = {'path': part['path']}
        if 'unstructured' in part:
            address['unstructured'] = part['unstructured']
        validate(address)
    return {'layer1': {'law_designation': match['law']}, 'layer2': None, 'parts': parts}


def parse_partial_provision(raw, parsed):
    """Preserve independently validated address prefix and unresolved suffix.

    Source order is law name, optional qualifier, then provision. A title or
    qualifier embedded in the suffix is never guessed as a provision.
    """
    if not source_raw_ast_valid(raw, parsed):
        return None
    name = parsed.get('law_designation_raw')
    qualifier = parsed.get('version_qualifier_raw') or ''
    provision = parsed.get('provision')
    if not isinstance(name, str) or not name or qualifier or not isinstance(provision, dict):
        return None
    if (provision.get('kind') == 'preamble' and name == '憲法'
            and re.fullmatch(r'憲法前文第[1１]段', raw.lstrip())):
        return partial_layer3(raw, [{'Preamble': {}}, {'Paragraph': {'Num': '1'}}])
    tail = provision.get('unparsed_tail')
    suffix = provision.get('raw')
    if (not isinstance(tail, str) or not tail or not isinstance(suffix, str)
            or not suffix.endswith(tail) or raw != name + suffix):
        return None
    prefix = suffix[:-len(tail)]
    # Only a verified intra-paragraph segment numeral is safely residual here.
    # Other tails may name another enactment or an independent citation.
    if (not re.fullmatch(r'第?[0-9０-９]+(?:条|條)第?[0-9０-９]+項', prefix)
            or not re.fullmatch(r'[0-9０-９]+段', tail)):
        return None
    clean = {k: v for k, v in provision.items() if k != 'unparsed_tail'}
    address, state, _ = make_address(clean, 'EXACT')
    if state != 'resolved' or set(address) != {'path'}:
        return None
    address['unstructured'] = [{'raw': tail, 'reason': 'UNSTRUCTURED_LOCATOR'}]
    validate(address)
    return address

def parse_logical_partial_provision(raw, parsed):
    """Parse explicit address prefix, preserving only a verified literal suffix.

    Logical references may preserve raw text after a resolved prefix even when
    the physical source target remains UNPARSED. No inferred hierarchy.
    """
    if not source_raw_ast_valid(raw, parsed):
        return None
    provision = parsed.get('provision')
    if (not isinstance(provision, dict) or parsed.get('scope_marker') is not None
            or parsed.get('law_number_expressions') != []
            or parsed.get('law_prefix_notes') != []
            or any(provision.get('inherited_context', {}).values())):
        return None
    tail = provision.get('unparsed_tail')
    suffix = provision.get('raw')
    name = parsed.get('law_designation_raw')
    expression = parsed.get('law_expression')
    qualifier = parsed.get('version_qualifier_raw')
    if (not isinstance(name, str) or not name or not isinstance(expression, str)
            or not isinstance(tail, str) or not tail or not isinstance(suffix, str)
            or not suffix.endswith(tail) or raw != expression + suffix):
        return None
    prefix = suffix[:-len(tail)]
    # A bare number following a fully explicit hierarchy stays raw; a
    # genuine version qualifier is not silently absorbed into the law name.
    if qualifier is not None:
        designator = cited_document_designator(raw, name)
        if designator is None or designator[:2] != (expression, qualifier):
            return None
    elif expression != name:
        return None
    article = (provision.get('kind') == 'article'
               and re.fullmatch(r'第?[0-9０-９]+[条條](?:第?[0-9０-９]+項(?:第?[0-9０-９]+[号號])?)?', prefix)
               and (tail == '以下' or re.fullmatch(r'か[っつ]こ書き?', tail)
                    or (tail == '改正部分' and prefix.endswith(('条','條')))))
    hierarchy = (provision.get('kind') == 'hierarchy'
                 and re.fullmatch(r'(?:第?[0-9０-９]+[編篇章節款目])+', prefix)
                 and re.fullmatch(r'[0-9０-９]+', tail))
    if not (article or hierarchy):
        return None
    # Reparse the exact prefix independently; S5 partial AST alone is not
    # sufficient proof that the unparsed text is a contiguous suffix.
    clean = {k: v for k, v in provision.items() if k != 'unparsed_tail'}
    clean['raw'] = prefix
    head = expression + prefix
    mention = single_mention(head, parse_reference_field(head))
    if (mention is None or mention.parse_status != 'parsed'
            or mention.parsed != {**parsed, 'provision': clean}):
        return None
    address, state, _ = make_address(clean, 'EXACT')
    if state != 'resolved' or set(address) != {'path'}:
        return None
    return {'law_designation': expression,
            'layer3': partial_layer3(raw, address['path'], tail)}
