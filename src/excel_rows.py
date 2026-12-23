"""Project the verified release and court-field positions into the three Excel tables."""
from collections import Counter
from datetime import date
import json

from .court_b_corrections import effective_reference
from .corrections import DATE_BASES, REASON_LABELS, citation_key, text_hash
from .court_a_fields import LABELS
from .source_inputs import require

FIELDS = (
    'jiken_bangou', 'jiken_mei', 'saiban_nengappi', 'houtei_mei', 'saiban_shubetsu',
    'kekka', 'hanreishuu_tou_kan_gou_pe-ji', 'genshin_saibansho_mei', 'genshin_jiken_bangou',
    'genshin_saiban_nengappi', 'hanji_jikou', 'saiban_youshi', 'sanshou_houjou',
)
RELATIONS = {'before_amendment':'改正前', 'after_amendment':'改正後',
             'before_commencement':'施行前', 'amendment_provision':'改正規定',
             'before_repeal':'廃止前', 'after_repeal':'廃止後'}
UNITS = dict(Part='編', Chapter='章', Section='節', Subsection='款', Division='目',
             Article='条', Paragraph='項', Item='号')
HEADINGS = dict(AppdxTable='別表', AppdxStyle='別記様式', AppdxFormat='別記書式',
                SupplProvision='附則', Preamble='前文')
LEVELS = ('Article','Paragraph','Item')


def lines(items):
    values = list(items)
    return '\n\n'.join(v or '' for v in values) if any(values) else None


def excerpts_at(field, spans):
    previous = 0
    for start,end in spans:
        require(previous <= start < end <= len(field), '原文位置の範囲・順序が不正')
        previous = end
    return [field[a:b] for a,b in spans]


def original(field, spans):
    return lines(excerpts_at(field,spans))


def link(label, url):
    return (label,url) if url else None


def multi_link(urls, label):
    values = list(urls)
    if not any(values):
        return None
    if len(values) == 1:
        return link(label, values[0])
    return '\n\n'.join(v or '' for v in values)


def catalogue(laws, key):
    return laws[tuple(key)] if key else {}


def law_fields(law):
    return [law['law_key'][1] if law else None, law.get('ndl_law_name'), law.get('ndl_law_number')]


def law_links(law):
    return [law.get('egov_law_id'),
            link('日本法令索引',law.get('ndl_law_index_url')),
            link('e-Gov法令検索',law.get('egov_law_url')),
            link('法令データベース',law.get('nagoya_law_database_url')),
            link('Wikipedia',law.get('wikipedia_url')),
            link('DBpedia',law.get('dbpedia_url'))]


def conditions(q, laws):
    q = q or {}
    modifiers = q.get('qualifying_laws', [])
    entries = [catalogue(laws,v['law_key']) for v in modifiers]
    label = None
    if 'version_conditions' in q:
        rules = q['version_conditions']
        separator = '・'
        if len(modifiers)>1:
            separator = '\n\n又は ' if q['condition_operator']=='union' else '\n\nかつ '
        label = separator.join(RELATIONS[r['relation']] for r in rules)
    elif 'on_or_before' in q:
        label = q['on_or_before'] + ' 以前'
    elif 'relation' in q:
        label = RELATIONS[q.get('reference_context',q['relation'])]
    elif 'effective_date' in q:
        label = q['effective_date'] + ' 施行'
    url_cell = multi_link((v.get('ndl_law_index_url') for v in entries), '日本法令索引')
    return (label, lines(v['law_key'][1] if v else None for v in entries),
            lines(v.get('ndl_law_name') for v in entries),
            lines(v.get('ndl_law_number') for v in entries),
            lines(v.get('law_designation') for v in modifiers), url_cell)


def numbered(tag, number):
    first,*rest = number.split('_')
    return '第'+first+UNITS[tag]+''.join('の'+n for n in rest)


def segment(part):
    path = part.get('path',[])
    values = {}
    pieces = []
    category = '本則' if path else None
    for i,step in enumerate(path):
        (tag,element), = step.items()
        num = element.get('Num','')
        if tag in UNITS:
            pieces.append(numbered(tag,num))
            values[tag] = num.replace('_','の')
        elif tag in HEADINGS:
            title = HEADINGS[tag]
            if category=='本則':
                category = title
            pieces.append(title+('第'+num.replace('_','の') if num else ''))
        else:
            pieces.append(element[LABELS[tag]])
        for sentence in part.get('sentence_parts',[]):
            if sentence['after_path_index']==i:
                pieces.append(sentence['raw'])
    if part.get('heading'):
        pieces.append('（'+part['heading']+'）')
    return [''.join(pieces),category,*(values.get(tag) for tag in LEVELS)]


def location(value):
    if not value:
        return [None]*5
    extent = value.get('range')
    parts = ([extent['start'],extent['end']] if extent else
             value.get('grouped_locations') or value.get('parts') or [value])
    labels,*columns = zip(*(segment(p) for p in parts))
    text = '～'.join(labels) if extent else lines(labels)
    common = []
    for col in columns:
        if len(set(col))!=1:
            break
        common.append(col[0])
    return [text,*common,*([None]*(4-len(common)))]


def corrected_date(item):
    if not item:
        return [None]*3
    return [item.get('date_wareki'),date.fromisoformat(item['date_iso']) if 'date_iso' in item else None,
            DATE_BASES[item['correction_basis']]]


def _format_opinion(op):
    text = f"{op['kind']}：{'・'.join(op['authors'])}"
    if op.get('concurred_by'):
        text += f"（同調：{'・'.join(op['concurred_by'])}）"
    return text


def _format_commentary(item):
    cite = (
        f"{item['publication_title']}〔{item['entry_no']}〕"
        if item.get('entry_no')
        else f"{item['publication_title']}（{item['publication_period']}）"
    )
    return f"{cite}：{item['toc_heading']}"


def case_row(h, a, doc, commentaries=None):
    b = doc or {}
    same_as = [item for number in b.get('case_numbers', []) for item in number.get('sameAs', [])]
    alias_text = lines(item['label'] for item in same_as)
    alias_wiki = multi_link((item['wikipedia_url'] for item in same_as), 'Wikipedia')
    alias_dbp = multi_link((item['uri'] for item in same_as), 'DBpedia')

    see_also = [item for number in b.get('case_numbers', []) for item in number.get('seeAlso', [])]
    related_text = lines(item['label'] for item in see_also)
    related_wiki = multi_link((item['wikipedia_url'] for item in see_also), 'Wikipedia')
    related_dbp = multi_link((item['uri'] for item in see_also), 'DBpedia')

    judges_text = ' | '.join(f"{j['role']} {j['name']}" for j in b.get('judges', [])) or None
    opinions_text = lines(_format_opinion(op) for op in b.get('separate_opinions', []))
    overrules_text = ' | '.join([*b.get('overrules', []), *b.get('overrules_other_cases', [])]) or None
    overruled_by_text = ' | '.join(b.get('overruled_by', [])) or None
    appeal_targets_text = ' | '.join(b.get('same_court_appeal_targets', [])) or None
    appealed_by_text = ' | '.join(b.get('same_court_appealed_by', [])) or None
    cited_text = ' | '.join(b.get('cited_cases', [])) or None
    cited_by_text = ' | '.join(b.get('cited_by', [])) or None

    comms = commentaries or []
    hyo = [c for c in comms if c['commentary_type'] == '判例評釈']
    hyo_text = lines(_format_commentary(c) for c in hyo)
    if not hyo:
        hyo_link = None
    elif len(hyo) == 1:
        art = hyo[0].get('ndl_search_article_url')
        url = art or hyo[0].get('ndl_search_bib_url')
        lbl = 'NDLサーチ' if art else 'NDLサーチ（雑誌記事索引なし）'
        hyo_link = link(lbl, url)
    else:
        hyo_link = multi_link(
            (c.get('ndl_search_article_url') or c.get('ndl_search_bib_url') for c in hyo),
            'NDLサーチ',
        )

    hoso = [c for c in comms if c['series'] == '最高裁判所判例解説（法曹時報）']
    jurist = [c for c in comms if c['series'] == '最高裁時の判例（ジュリスト）']
    require(len(hoso) <= 1 and len(jurist) <= 1, f'調査官解説が重複 {h}')
    if hoso:
        require(hoso[0].get('ndl_search_article_url'), f'調査官解説の記事索引URLが欠落 {h}/法曹時報')
        hoso_link = link(f"{hoso[0]['publication_title']}（{hoso[0]['publication_period']}）", hoso[0]['ndl_search_article_url'])
    else:
        hoso_link = None
    if jurist:
        require(jurist[0].get('ndl_search_article_url'), f'調査官解説の記事索引URLが欠落 {h}/ジュリスト')
        jurist_link = link(f"{jurist[0]['publication_title']}（{jurist[0]['publication_period']}）", jurist[0]['ndl_search_article_url'])
    else:
        jurist_link = None

    lower = a['genshin_saiban_nengappi_iso']
    dates = a.get('date_corrections', {})
    return [
        h, *(a[k] for k in FIELDS),
        date.fromisoformat(a['saiban_nengappi_iso']),
        date.fromisoformat(lower) if lower else None,
        *corrected_date(dates.get('saiban_nengappi')),
        *corrected_date(dates.get('genshin_saiban_nengappi')),
        link('詳細', a['detail_url']), multi_link(a['zenbun_urls'], '全文'),
        alias_text, alias_wiki, alias_dbp,
        related_text, related_wiki, related_dbp,
        judges_text, opinions_text, overrules_text, overruled_by_text,
        appeal_targets_text, appealed_by_text, cited_text, cited_by_text,
        hyo_text, hyo_link, hoso_link, jurist_link,
    ]


def court_rows(cases, laws, spans, audit):
    for case in cases:
        h,a = case['hanrei_id'],case['court_a_website']
        field = a['sanshou_houjou'] or ''
        digest = text_hash(field)
        last = None
        citations = a['sanshou_houjou_citations']
        counts = Counter(ref['citation_key'] for ref in citations)
        seq = 0
        for ref in citations:
            key,index = ref['citation_key'],ref['reference_index']
            if index==0:
                seq += 1
            pos = spans.pop((key,index))
            start,end = pos['citation_span']
            if (start,end)!=last:
                ordinal = 1
            elif not index:
                ordinal += 1
            last = start,end
            first = ref['layer_1_cited_law']
            require(h==pos['hanrei_id'] and citation_key(h,digest,start,end,ordinal)==key and
                    field[start:end]==first['citation_text'], f'引用の原文位置が不一致 {h}/{key}')
            q,p = ref['layer_2_version_qualifier'],ref['layer_3_provision']
            excerpts = ref['source_text']
            for name in ('law_designation','qualifier','provision'):
                ranges = pos[name+'_spans']
                require(all(start<=i<j<=end for i,j in ranges)
                        and excerpts_at(field,ranges)==excerpts[name],f'引用範囲または原文片が不一致 {h}/{key}')
            for column,points,expected,why in (
                ('F',pos['qualifier_spans'],q,'引用内に独立表現なし'),
                ('G',pos['provision_spans'],p,'条項全体の位置未確定')):
                if expected and not points:
                    audit.write(json.dumps(dict(hanrei_id=h,citation_key=key,reference_index=index,
                                                column=column,reason=why),ensure_ascii=False)+'\n')
            law = catalogue(laws,first['law_key'])
            condition,ids,names,numbers,supplied,mod_url = conditions(q,laws)
            yield [h, seq if len(counts)>1 else None, index+1 if counts[key]>1 else None,
                   first['citation_text'],
                   lines(excerpts['law_designation']), lines(excerpts['qualifier']), lines(excerpts['provision']),
                   ' | '.join(REASON_LABELS[k] for k in ref.get('correction_reasons', [])) or None,
                   *law_fields(law), first.get('resolved_law_designation'),
                   condition, ids, names, numbers, supplied, *location(p),
                   *law_links(law), mod_url]
    require(not spans, '対応する参照がない原文位置')


def rdf_rows(h, doc, laws, applications):
    if not doc:
        return
    refs = doc['law_references']
    for seq,row in enumerate(refs,1):
        change = applications.pop(row['source_id'],None)
        key, address, limited = effective_reference(row,change)
        law = catalogue(laws,key)
        parts = address or [None]*3
        label = ''.join(numbered(t,n) for t,n in zip(LEVELS,parts,strict=True) if n)
        if key==row['base_law_key'] and row.get('base_provision_scope')=='supplementary':
            label = '附則'+label
        if limited:
            label += '（項まで同定）' if parts[1] else '（条まで同定）'
        code = row['reflaw']
        yield [h, seq if len(refs)>1 else None, code, '◯' if row.get('reflawCore')==code else None,
               REASON_LABELS[change['correction_reason']] if change else None, *law_fields(law),
               label or None, *(n.replace('_','の') if n else None for n in parts), *law_links(law)]


def tables(data, positions, audit, changes):
    cases = sorted(data['cases'],key=lambda x:(x['court_a_website']['saiban_nengappi_iso'],-int(x['hanrei_id'])),
                   reverse=True)
    laws = {tuple(x['law_key']):x for x in data['law_catalog']}
    spans = {}
    for x in positions:
        pair = x['citation_key'],x['reference_index']
        require(pair not in spans,'原文位置が重複')
        spans[pair] = x
    applications = {}
    for change in changes:
        key = change['source_id']
        require(key not in applications, '補正記録が重複')
        applications[key] = change
    require(applications.keys()=={r['source_id'] for r in data['court_b_corrections']},'補正記録の対応漏れ')
    def body():
        for c in cases:
            yield from rdf_rows(c['hanrei_id'],c['court_b_rdf'],laws,applications)
        require(not applications,'未使用の補正')
    return ((case_row(c['hanrei_id'],c['court_a_website'],c['court_b_rdf'],c.get('commentary_publications',[])) for c in cases),
            court_rows(cases,laws,spans,audit),body())
