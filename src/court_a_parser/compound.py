"""Source-preserving rules for composite and abbreviated provision addresses."""
import re

from .common_numbers import FULLWIDTH_DIGITS
from .syntax_guards import provision_suffix_matches, source_raw_ast_valid, single_mention
from .common_parts import citation_part
from .reference_field import parse_reference_field
from .layer3_partial import partial_layer3
from .reference_parser import parse_article_appendix_parts, parse_partial_provision, parse_logical_partial_provision, parse
from .strict_consumer import validate

_SHARED_LAW_DOT = re.compile(
    r'(?P<law>[^0-9０-９（）・、\s]+?(?:法|令))[ 　]*'
    r'(?P<articles>[1-9][0-9]*条(?:[1-9][0-9]*項)?'
    r'(?:・[1-9][0-9]*条(?:[1-9][0-9]*項)?){1,4})\Z'
)

_DOT_ARTICLE = re.compile(r'(?P<article>[1-9][0-9]*)条(?:(?P<paragraph>[1-9][0-9]*)項)?')

def shared_law_dot_parts(raw):
    """Share one explicit unqualified law across middle-dot article addresses."""
    match = _SHARED_LAW_DOT.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        return None
    parts = []
    for index, article in enumerate(_DOT_ARTICLE.finditer(match['articles'])):
        start = 0 if index == 0 else match.start('articles') + article.start()
        end = match.start('articles') + article.end()
        path = [{'Article': {'Num': article['article']}}]
        if article['paragraph'] is not None:
            path.append({'Paragraph': {'Num': article['paragraph']}})
        parts.append(citation_part(raw, match['law'], start, end, path))
    return {'parts': parts}

_ADJACENT_ARTICLES = re.compile(
    r'(?P<law>(?:[^0-9０-９（）・，,、\s]+?(?:法|令)|'
    r'(?:明治|大正|昭和|平成|令和)[1-9１-９][0-9０-９]*年'
    r'(?:法律|政令|勅令)第?[1-9１-９][0-9０-９]*号))(?P<ordinal>第)?'
    r'(?P<a>[1-9１-９][0-9０-９]*)(?P<glyph>条|條)(?P<first_par>[1-9１-９][0-9０-９]*項)?'
    r'(?P<b>[1-9１-９][0-9０-９]*)(?P=glyph)(?:(?P<second_item>[1-9１-９][0-9０-９]*)号)?\Z'
)

def adjacent_article_parts(raw):
    """Two juxtaposed articles, with the second inheriting only the explicit law."""
    if not isinstance(raw, str):
        return None
    match = _ADJACENT_ARTICLES.fullmatch(raw)
    if match is None or (match['first_par'] is not None and match['second_item'] is not None):
        return None
    numbers = [int(match['a'].translate(FULLWIDTH_DIGITS)),
               int(match['b'].translate(FULLWIDTH_DIGITS))]
    first_par = match['first_par']
    paragraph = (int(first_par[:-1].translate(FULLWIDTH_DIGITS))
                 if first_par is not None else None)
    if not all(n > 0 for n in numbers) or (paragraph is not None and paragraph <= 0):
        return None
    split = match.end('first_par') if first_par is not None else match.end('glyph')
    first_path = [{'Article': {'Num': str(numbers[0])}}]
    if paragraph is not None:
        first_path.append({'Paragraph': {'Num': str(paragraph)}})
    second_path = [{'Article': {'Num': str(numbers[1])}}]
    if match['second_item'] is not None:
        second_path.append({'Item': {'Num': str(int(match['second_item'].translate(
            FULLWIDTH_DIGITS)))}})
    return {'parts': [
        citation_part(raw, match['law'], 0, split, first_path),
        citation_part(raw, match['law'], split, len(raw), second_path),
    ]}

_PROMULGATION_NOTE = re.compile(
    r'（(?:明治|大正|昭和|平成|令和)[0-9０-９]+年'
    r'(?:[0-9０-９]+月[0-9０-９]+日)?'
    r'(?:法律|勅令|政令)第?[0-9０-９]+[号號]）\Z'
)

_NUMBERED_ADJACENT = re.compile(
    r'(?P<first>[1-9１-９][0-9０-９]*)(?P<glyph>条|條)'
    r'(?P<second>[1-9１-９][0-9０-９]*)(?P=glyph)\Z'
)

def numbered_adjacent_article_parts(raw, parsed):
    """Two articles of one enacted law; a parenthesized promulgation ID isn't an amendment."""
    if not source_raw_ast_valid(raw, parsed):
        return None
    law, note, provision = (parsed.get('law_designation_raw'),
                            parsed.get('version_qualifier_raw'), parsed.get('provision'))
    if (not isinstance(law, str) or not law
            or not isinstance(note, str) or _PROMULGATION_NOTE.fullmatch(note) is None
            or not isinstance(provision, dict) or provision.get('kind') != 'article'
            or not isinstance(provision.get('raw'), str)
            or raw != law + note + provision['raw']):
        return None
    match = _NUMBERED_ADJACENT.fullmatch(provision['raw'])
    if match is None:
        return None
    first, second = (str(int(match[name].translate(FULLWIDTH_DIGITS))) for name in ('first', 'second'))
    if (provision.get('article') != first
            or provision.get('unparsed_tail') != match['second'] + match['glyph']):
        return None
    split = len(law) + len(note) + match.end('glyph')
    return {'parts': [
        citation_part(raw, law, 0, split, [{'Article': {'Num': first}}]),
        citation_part(raw, law, split, len(raw), [{'Article': {'Num': second}}]),
    ]}

_REPEATED_NAMED_PAIR = re.compile(
    r'(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令))'
    r'(?P<first>[1-9１-９][0-9０-９]*)(?P<glyph>条|條)'
    r'(?:(?P<note>（[一-龯ぁ-んァ-ヶ]{2,16}）)・)?'
    r'(?P=law)(?P<second>[1-9１-９][0-9０-９]*)(?P=glyph)'
    r'(?:(?P<paragraph>[1-9１-９][0-9０-９]*)項|'
    r'(?P<item>[1-9１-９][0-9０-９]*)[号號])?\Z'
)

def repeated_named_article_pair(raw):
    """Exactly two citations naming the same law, with optional explicit second suffix."""
    match = _REPEATED_NAMED_PAIR.fullmatch(raw) if isinstance(raw, str) else None
    if match is None or (match['note'] is not None and any(
            term in match['note'] for term in ('改正', '附則', '付則', '施行'))):
        return None
    first, second = (str(int(match[n].translate(FULLWIDTH_DIGITS))) for n in ('first', 'second'))
    first_end = match.end('note') if match['note'] is not None else match.end('glyph')
    path2 = [{'Article': {'Num': second}}]
    for suffix, element in (('paragraph', 'Paragraph'), ('item', 'Item')):
        if match[suffix] is not None:
            path2.append({element: {'Num': str(int(match[suffix].translate(FULLWIDTH_DIGITS)))}})
    return {'parts': [
        citation_part(raw, match['law'], 0, first_end, [{'Article': {'Num': first}}]),
        citation_part(raw, match['law'], first_end, len(raw), path2),
    ]}

_REDUNDANT_BRANCH_GLYPH = re.compile(
    r'(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令))'
    r'(?P<article>[1-9１-９][0-9０-９]*)条の'
    r'(?P<branch>[1-9１-９][0-9０-９]*)条'
    r'(?P<paragraph>[1-9１-９][0-9０-９]*)項'
    r'(?P<item>[1-9１-９][0-9０-９]*)号\Z'
)

def redundant_branch_article(raw):
    """Read an additional '条' after a branch number without altering the original citation."""
    match = _REDUNDANT_BRANCH_GLYPH.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        return None
    num = lambda key: str(int(match[key].translate(FULLWIDTH_DIGITS)))
    return {'path': [
        {'Article': {'Num': num('article') + '_' + num('branch')}},
        {'Paragraph': {'Num': num('paragraph')}},
        {'Item': {'Num': num('item')}},
    ]}

_BARE_BRANCH = re.compile(
    r'(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令|規則))'
    r'(?P<article>[1-9１-９][0-9０-９]*)(?:の|ノ)'
    r'(?P<branch>[1-9１-９][0-9０-９]*)\Z'
)

def bare_branch_article(raw):
    """Article + の/ノ + branch number, with its 条 glyph omitted in the original."""
    match = _BARE_BRANCH.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        return None
    article = str(int(match['article'].translate(FULLWIDTH_DIGITS)))
    branch = str(int(match['branch'].translate(FULLWIDTH_DIGITS)))
    return {'path': [{'Article': {'Num': article + '_' + branch}}]}

_OMITTED_PARAGRAPH = re.compile(
    r'(?P<law>(?:[^0-9０-９（）・，,、\s]+?(?:法律|法|令|規則)'
    r'|(?:明治|大正|昭和|平成|令和)[1-9１-９][0-9０-９]*年勅令))'
    r'(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)'
    r'(?P<paragraph>[1-9１-９][0-9０-９]*)\Z'
)

_BARE_ITEM_AFTER_PARAGRAPH = re.compile(
    r'第?(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)'
    r'第?(?P<paragraph>[1-9１-９][0-9０-９]*)項'
    r'(?P<item>[1-9１-９][0-9０-９]*)(?:の(?P<branch>[1-9１-９][0-9０-９]*))?\Z'
)

def bare_item_after_paragraph(raw, parsed):
    """Only the item number is omitted after an explicit Article+Paragraph."""
    if not source_raw_ast_valid(raw, parsed):
        return None
    source_law = parsed.get('law_expression')
    provision = parsed.get('provision')
    if (not isinstance(source_law, str) or not source_law
            or not isinstance(provision, dict) or provision.get('kind') != 'article'
            or provision.get('item') or provision.get('article_branch')
            or not isinstance(provision.get('raw'), str)
            or raw != source_law + provision['raw']):
        return None
    m = _BARE_ITEM_AFTER_PARAGRAPH.fullmatch(provision['raw'])
    if m is None:
        return None
    num = lambda name: str(int(m[name].translate(FULLWIDTH_DIGITS)))
    branch = num('branch') if m['branch'] is not None else None
    if (provision.get('article') != num('article')
            or provision.get('paragraph') != num('paragraph')
            or provision.get('unparsed_tail') != num('item') + (branch or '')):
        return None
    path = [{'Article': {'Num': num('article')}},
            {'Paragraph': {'Num': num('paragraph')}},
            {'Item': {'Num': num('item') + ('_' + branch if branch else '')}}]
    return {'path': path}

_COMMA_ARTICLE = re.compile(
    r'(?P<article>[1-9１-９][0-9０-９]*)'
    r'(?:(?:条|條)(?:(?P<paragraph>[1-9１-９][0-9０-９]*)項)?'
    r'(?:(?P<item>[1-9１-９][0-9０-９]*)[号號])?(?P<proviso>但書)?)?\Z'
)

def comma_named_article_parts(raw):
    """Parse repeatedly named Articles, including source-supported abbreviated law names."""
    if not isinstance(raw, str) or '，' not in raw:
        return None
    segments = raw.split('，')
    if not 2 <= len(segments) <= 5 or any(not s or s.strip() != s for s in segments):
        return None
    tail = single_mention(segments[-1], parse_reference_field(segments[-1]))
    if tail is None or tail.parse_status != 'parsed':
        return None
    parsed = tail.parsed
    law = parsed.get('law_designation_raw') if isinstance(parsed, dict) else None
    if (not isinstance(law, str) or len(law) < 2
            or any(c in law for c in '0123456789０１２３４５６７８９，,、（）()')
            or parsed.get('law_expression') != law
            or parsed.get('version_qualifier_raw') is not None
            or parsed.get('scope_marker') is not None
            or parsed.get('provision', {}).get('kind') != 'article'):
        return None
    parts, offset = [], 0
    for seg in segments:
        if not seg.startswith(law):
            return None
        match = _COMMA_ARTICLE.fullmatch(seg[len(law):])
        if match is None or (match['proviso'] and not match['paragraph']):
            return None
        path = [{'Article': {'Num': str(int(match['article'].translate(FULLWIDTH_DIGITS)))}}]
        for group, key in (('paragraph','Paragraph'), ('item','Item')):
            if match[group] is not None:
                path.append({key: {'Num': str(int(match[group].translate(FULLWIDTH_DIGITS)))}})
        meta = ({'sentence_parts': [{'sentence_part_type': 'proviso', 'raw': '但書',
                 'after_path_index': len(path)-1}]} if match['proviso'] else {})
        parts.append(citation_part(raw, law, offset, offset+len(seg), path, **meta))
        offset += len(seg)+1
    return {'parts': parts}

def omitted_label_paragraph(raw):
    """Bare FULLWIDTH_DIGITS after an explicit article denote Paragraph unless a scoped correction overrides."""
    match = _OMITTED_PARAGRAPH.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        return None
    return {'path': [
        {'Article': {'Num': str(int(match['article'].translate(FULLWIDTH_DIGITS)))}},
        {'Paragraph': {'Num': str(int(match['paragraph'].translate(FULLWIDTH_DIGITS)))}},
    ]}

_QUALIFIED_OMITTED_PARAGRAPH = re.compile(
    r'(?P<law>[^0-9０-９（）・，,、\s]+?法)'
    r'（(?:明治|大正|昭和|平成|令和)[1-9][0-9]*年'
    r'(?:[1-9][0-9]*月[1-9][0-9]*日)?法律第?[1-9][0-9]*号'
    r'による改正(?:前|後)のもの）'
    r'(?P<article>[1-9][0-9]*)条(?P<paragraph>[1-9][0-9]*)'
    r'(?:第(?P<item>[1-9][0-9]*)号)?\Z'
)

def qualified_omitted_paragraph(raw):
    """Historical source qualifier + explicit article + omitted paragraph glyph."""
    match = (_QUALIFIED_OMITTED_PARAGRAPH.fullmatch(raw)
             if isinstance(raw, str) else None)
    if match is None:
        return None
    path = [{'Article': {'Num': match['article']}},
            {'Paragraph': {'Num': match['paragraph']}}]
    if match['item'] is not None:
        path.append({'Item': {'Num': match['item']}})
    return {'path': path}

_INLINE_PARAGRAPHS = re.compile(
    r'(?P<ordinal>第)?(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)'
    r'(?P<first>[1-9１-９][0-9０-９]*)項'
    r'(?P<item>[1-9１-９][0-9０-９]*)(?:号|號)'
    r'(?P<separator>・)?(?P<second>[1-9１-９][0-9０-９]*)項'
    r'(?P<extra>（(?P<article2>[1-9１-９][0-9０-９]*)(?:条|條)）)?\Z'
)

_BRANCHED_PARAGRAPHS = re.compile(
    r'(?P<law>.+?)(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)(?:の|ノ)'
    r'(?P<branch>[1-9１-９][0-9０-９]*)第(?P<first>[1-9１-９][0-9０-９]*)項'
    r'(?P<second>[1-9１-９][0-9０-９]*)項(?P<item>[1-9１-９][0-9０-９]*)(?:号|號)\Z'
)

_TWO_PARAGRAPHS_LAST_ITEM = re.compile(
    r'(?P<ordinal>第)?(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)'
    r'(?P<first>[1-9１-９][0-9０-９]*)項'
    r'(?P<second>[1-9１-９][0-9０-９]*)項'
    r'(?P<item>[1-9１-９][0-9０-９]*)(?:号|號)\Z'
)

_TWO_PARAGRAPHS_TWO_ITEMS = re.compile(
    r'(?P<law>.+?)(?P<article>[1-9１-９][0-9０-９]*)(?:条|條)'
    r'(?P<first>[1-9１-９][0-9０-９]*)項'
    r'(?P<second>[1-9１-９][0-9０-９]*)項'
    r'(?P<item1>[1-9１-９][0-9０-９]*)(?:号|號)'
    r'(?P<item2>[1-9１-９][0-9０-９]*)(?:号|號)\Z'
)

_BEFORE_AMENDMENT = re.compile(
    r'（(?:明治|大正|昭和|平成|令和)(?:元|[1-9１-９][0-9０-９]*)年'
    r'法律第?[1-9１-９][0-9０-９]*号による改正前のもの）\Z'
)

def inline_paragraph_parts(raw, parsed):
    """One explicit Article/Paragraph/Item followed by a sibling Paragraph and optional Article."""
    if not source_raw_ast_valid(raw, parsed):
        return None
    # A trailing Item attaches to the immediately preceding sibling Paragraph.
    # Reuse the same grammar for any law whose frozen AST confirms both Paragraphs.
    law = parsed.get('law_expression')
    if isinstance(law, str) and law and raw.startswith(law):
        suffix = raw[len(law):]
        pair = _TWO_PARAGRAPHS_LAST_ITEM.fullmatch(suffix)
        if pair is not None:
            provision = parsed.get('provision')
            num = lambda key: str(int(pair[key].translate(FULLWIDTH_DIGITS)))
            if (isinstance(provision, dict) and provision.get('kind') == 'article'
                    and parsed.get('law_designation_raw') and parsed.get('version_qualifier_raw') is None
                    and '（' not in law and '）' not in law
                    and provision.get('raw') == suffix
                    and provision.get('article_branch') in ('', None)
                    and provision.get('article_branches') in ([], None)
                    and str(provision.get('article')) == num('article')
                    and str(provision.get('paragraph')) == num('first')
                    and provision.get('paragraphs') == [num('first'), num('second')]
                    and str(provision.get('item')) == num('item')
                    and not provision.get('annotations_raw', [])
                    and num('first') != num('second')):
                split = len(law) + pair.start('second')
                article = {'Article': {'Num': num('article')}}
                paths = [
                    [article, {'Paragraph': {'Num': num('first')}}],
                    [article, {'Paragraph': {'Num': num('second')}},
                     {'Item': {'Num': num('item')}}],
                ]
                for path in paths:
                    validate({'path': path})
                return {'parts': [
                    citation_part(raw, law, start, end, path)
                    for (start, end), path in zip(((0, split), (split, len(raw))), paths)
                ]}
    multi = _TWO_PARAGRAPHS_TWO_ITEMS.fullmatch(raw)
    if multi is not None:
        provision = parsed.get('provision')
        number = lambda key: str(int(multi[key].translate(FULLWIDTH_DIGITS)))
        if (not isinstance(provision, dict) or provision.get('kind') != 'article'
                or parsed.get('law_expression') != multi['law']
                or not parsed.get('law_designation_raw')
                or parsed.get('version_qualifier_raw') is not None
                or '（' in multi['law']
                or not provision_suffix_matches(provision, raw, multi['law'])
                or provision.get('article_branch') not in ('', None)
                or provision.get('article_branches') not in ([], None)
                or str(provision.get('article')) != number('article')
                or str(provision.get('paragraph')) != number('first')
                or provision.get('paragraphs') != [number('first'), number('second')]
                or str(provision.get('item')) != number('item1')
                or provision.get('items') != [number('item1'), number('item2')]
                or number('first') == number('second')
                or number('item1') == number('item2')
                or provision.get('annotations_raw', [])):
            return None
        a = number('article')
        specs = [
            (0, multi.start('second'),
             [{'Article': {'Num': a}}, {'Paragraph': {'Num': number('first')}}]),
            (multi.start('second'), multi.start('item2'),
             [{'Article': {'Num': a}}, {'Paragraph': {'Num': number('second')}},
              {'Item': {'Num': number('item1')}}]),
            (multi.start('item2'), len(raw),
             [{'Article': {'Num': a}}, {'Paragraph': {'Num': number('second')}},
              {'Item': {'Num': number('item2')}}]),
        ]
        parts = []
        for start, end, path in specs:
            validate({'path': path})
            parts.append(citation_part(raw, multi['law'], start, end, path))
        return {'parts': parts}
    branch = _BRANCHED_PARAGRAPHS.fullmatch(raw)
    if branch is not None:
        provision = parsed.get('provision')
        num = lambda key: str(int(branch[key].translate(FULLWIDTH_DIGITS)))
        if (not isinstance(provision, dict) or provision.get('kind') != 'article'
                or parsed.get('law_expression') != branch['law']
                or not provision_suffix_matches(provision, raw, branch['law'])
                or parsed.get('version_qualifier_raw') is not None
                or '（' in branch['law'] or not parsed.get('law_designation_raw')
                or str(provision.get('article')) != num('article')
                or str(provision.get('article_branch')) != num('branch')
                or provision.get('article_branches') != [num('branch')]
                or str(provision.get('paragraph')) != num('first')
                or provision.get('paragraphs') != [num('first'), num('second')]
                or str(provision.get('item')) != num('item')
                or num('first') == num('second')
                or provision.get('annotations_raw', [])):
            return None
        article = num('article') + '_' + num('branch')
        split = branch.start('second')
        paths = [
            [{'Article': {'Num': article}}, {'Paragraph': {'Num': num('first')}}],
            [{'Article': {'Num': article}}, {'Paragraph': {'Num': num('second')}},
             {'Item': {'Num': num('item')}}],
        ]
        for path in paths:
            validate({'path': path})
        return {'parts': [
            citation_part(raw, branch['law'], start, end, path)
            for (start, end), path in zip(((0, split), (split, len(raw))), paths)
        ]}
    law = parsed.get('law_expression')
    if not isinstance(law, str) or not raw.startswith(law):
        return None
    suffix = raw[len(law):]
    match = _INLINE_PARAGRAPHS.fullmatch(suffix)
    if match is None:
        return None
    provision = parsed.get('provision')
    if (not isinstance(provision, dict) or provision.get('kind') != 'article'
            or provision.get('raw') != suffix
            or provision.get('article_branch') not in ('', None)
            or provision.get('article_branches') not in ([], None)):
        return None
    number = lambda key: str(int(match[key].translate(
        FULLWIDTH_DIGITS)))
    if (str(provision.get('article')) != number('article')
            or str(provision.get('paragraph')) != number('first')
            or str(provision.get('item')) != number('item')
            or provision.get('paragraphs') != [number('first'), number('second')]
            or number('first') == number('second')):
        return None
    annotation = [match['extra']] if match['extra'] else []
    if provision.get('annotations_raw', []) != annotation:
        return None
    qualifier = parsed.get('version_qualifier_raw')
    if qualifier is not None and (not _BEFORE_AMENDMENT.fullmatch(qualifier)
                                  or not law.endswith(qualifier)):
        return None
    if qualifier is None and '（' in law:
        return None
    if not isinstance(parsed.get('law_designation_raw'), str) or not parsed['law_designation_raw']:
        return None
    n1 = len(law) + (match.start('separator') if match['separator'] else match.start('second'))
    n2 = len(law) + match.end('second') + len('項')
    specs = [
        (0, n1, [{'Article': {'Num': number('article')}},
                 {'Paragraph': {'Num': number('first')}}, {'Item': {'Num': number('item')}}]),
        (n1, n2, [{'Article': {'Num': number('article')}},
                  {'Paragraph': {'Num': number('second')}}]),
    ]
    if match['extra']:
        specs.append((n2, len(raw), [{'Article': {'Num': number('article2')}}]))
    parts = []
    for start, end, path in specs:
        validate({'path': path})
        parts.append(citation_part(raw, law, start, end, path))
    return {'parts': parts}

_COMPOSITE_ADDRESS = re.compile(
    r'(?P<article>[1-9][0-9]*)[条條](?:(?P<item>[1-9][0-9]*)[号號])?'
    r'(?:(?:別表第(?P<table>[1-9][0-9]*)(?:の(?P<table_item>[1-9][0-9]*))?)|(?:附則(?P<supp>[1-9][0-9]*)項))\Z'
)

def composite_article_parts(raw, parsed):
    """Split explicit article+numbered-table or article+item+supplement syntax.

    Bare `別表24` is intentionally excluded: without 第 its number may
    identify a table or an internal row; Human-approved cases use JSON.
    """
    if not source_raw_ast_valid(raw, parsed):
        return None
    law = parsed.get('law_designation_raw')
    expression = parsed.get('law_expression')
    qualifier = parsed.get('version_qualifier_raw')
    provision = parsed.get('provision')
    if (not isinstance(law, str) or not law or not isinstance(expression, str)
            or expression != law + (qualifier or '')
            or (qualifier is not None and _PROMULGATION_NOTE.fullmatch(qualifier) is None)
            or parsed.get('scope_marker') is not None
            or not isinstance(provision, dict) or provision.get('kind') != 'article'
            or raw != expression + str(provision.get('raw', ''))
            or not isinstance(provision.get('inherited_context'), dict)
            or any(provision['inherited_context'].values())):
        return None
    matched = _COMPOSITE_ADDRESS.fullmatch(provision['raw'])
    if matched is None or provision.get('article') != matched['article']:
        return None
    item = matched['item']
    if (provision.get('item') != item
            or provision.get('article_branch') not in (None, '')
            or provision.get('article_branches', []) != []):
        return None
    if matched['table'] is not None:
        table_item = matched['table_item']
        if (item is not None or provision.get('unparsed_tail') !=
                '別表' + matched['table'] + (table_item or '')
                or provision.get('paragraph') is not None):
            return None
        extra = [{'AppdxTable': {'Num': matched['table']}}]
        if table_item is not None:
            extra.append({'Item': {'Num': table_item}})
        suffix = '別表第'+matched['table'] + ('の'+table_item if table_item else '')
    else:
        if (item is None or provision.get('unparsed_tail') != '附則'
                or provision.get('paragraph') != matched['supp']):
            return None
        extra = [{'SupplProvision': {}}, {'Paragraph': {'Num': matched['supp']}}]
        suffix = '附則'+matched['supp']+'項'
    split = len(raw) - len(suffix)
    first = [{'Article': {'Num': matched['article']}}]
    if item is not None:
        first.append({'Item': {'Num': item}})
    validate({'path': first}); validate({'path': extra})
    return {'parts': [
        citation_part(raw, law, 0, split, first),
        citation_part(raw, law, split, len(raw), extra),
    ]}


def special_address(raw, parsed):
    name = parsed.get('law_designation_raw')
    provision = parsed.get('provision') or {}
    if not name or any(provision.get('inherited_context',{}).values()):
        return None
    if provision.get('kind') == 'table':
        suffix = provision.get('raw', '')
        if (re.fullmatch(r'別表乙号[1-9][0-9]*号?', suffix)
                and raw == parsed.get('law_expression', '') + suffix):
            return partial_layer3(raw, [{'AppdxTable': {}}], suffix[2:])
    if (provision.get('unparsed_tail') or '').startswith('別表乙号'):
        result = parse_article_appendix_parts(raw, parsed)
        if result:
            return {'parts': result['parts']}
    for rule in (bare_item_after_paragraph,composite_article_parts,
                 numbered_adjacent_article_parts,inline_paragraph_parts,
                 parse_partial_provision):
        value = rule(raw,parsed)
        if value:
            return value
    for rule in (comma_named_article_parts,adjacent_article_parts,shared_law_dot_parts,
                 repeated_named_article_pair,redundant_branch_article,
                 bare_branch_article,omitted_label_paragraph,qualified_omitted_paragraph):
        value = rule(raw)
        if value:
            return value
    value = parse_logical_partial_provision(raw,parsed)
    if value:
        return value['layer3']
    if provision.get('unparsed_tail') or '別表' in raw or '種' in raw:
        result = parse(raw,law_aliases=set())
        if result:
            return result.get('layer3')
    return None
