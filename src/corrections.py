"""Identifiers and approved decisions. Positions count Unicode code points."""
import hashlib
import json
import re

from .court_a_fields import field_spans, position, sequence, validate
from .source_inputs import require

REASON_LABELS = {
    'law_period_mismatch': '適用時点の相違',
    'enactment_number_or_law_id_match': '制定番号・法令IDによる照合',
    'reference_identified_from_court_record': '裁判資料による特定',
    'provision_code_misread': '条項コードの読み違い',
    'non_statutory_reference': '法令以外の記述',
    'foreign_law_reference': '外国法',
    'law_or_provision_not_uniquely_identified': '法令・条項を一意に特定できず',
    'citation_boundary_misread': '引用の区切り',
    'qualifier_scope_misread': '修飾範囲',
    'provision_address_misread': '条項の位置',
    'no_ndl_id_confirmed': '日本法令索引に単独IDなし',
}
REASONS = frozenset(REASON_LABELS)
DIGEST = re.compile('[0-9a-f]{64}')


def text_hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def fingerprint(value):
    return text_hash(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                allow_nan=False, separators=(',', ':')))


def citation_key(case, field_hash, start, end, ordinal):
    require(isinstance(case, str) and re.fullmatch('[1-9][0-9]*', case)
            and DIGEST.fullmatch(field_hash), 'Invalid case or field hash')
    require(all(type(v) is int for v in (start, end, ordinal))
            and 0 <= start < end and ordinal > 0, 'Invalid citation coordinates')
    return fingerprint([case, field_hash, start, end, ordinal])


DATE_BASES = {
    'decision_text':'当該裁判書の記載',
    'case_history':'審級履歴の記載',
    'related_decision_inference':'関連裁判書から推定',
    'chronology_inference':'時系列から推定',
    'unresolved_date_conflict':'日付の矛盾・補正不能',
}


def decisions(entries):
    result = {}
    fields = {'boundaries': {'span', 'segments'},
              'references': {'citation_key', 'reference_index', 'reference'}}
    for field in entries:
        case = field['hanrei_id']
        require(case not in result and re.fullmatch('[1-9][0-9]*', case), 'Duplicate or invalid case')
        citations = fields.keys() & field.keys()
        require(set(field) <= {'hanrei_id','field_sha256','date_corrections',*fields}
                and (citations or 'date_corrections' in field)
                and all(field[k] for k in citations)
                and (DIGEST.fullmatch(field.get('field_sha256','')) if citations else 'field_sha256' not in field),
                'Invalid field decision')
        if 'date_corrections' in field:
            dates = field['date_corrections']
            require(isinstance(dates,dict) and dates and dates.keys() <= {'saiban_nengappi','genshin_saiban_nengappi'},
                    'Invalid date field')
            for item in dates.values():
                review = item.get('correction_basis')
                keys = {'before_sha256','correction_basis'}
                if review != 'unresolved_date_conflict':
                    keys.add('date_wareki')
                require(review in DATE_BASES and item.keys()==keys and DIGEST.fullmatch(item['before_sha256']),
                        'Invalid date review')
        for stage, keys in fields.items():
            for rule in field.get(stage, []):
                expected = keys | {'correction_reason','before_sha256'}
                if stage=='references' and 'source_spans' in rule:
                    expected.add('source_spans')
                    overrides = rule['source_spans']
                    require(isinstance(overrides,dict) and overrides
                            and overrides.keys() <= {'law_designation','provision'}, 'Invalid source override')
                    for ranges in overrides.values():
                        for span in sequence(ranges):
                            position(span)
                require(set(rule) == expected
                        and rule['correction_reason'] in REASONS
                        and DIGEST.fullmatch(rule['before_sha256']), 'Invalid decision')
                if stage=='references':
                    require(isinstance(rule['citation_key'],str) and DIGEST.fullmatch(rule['citation_key'])
                            and type(rule['reference_index']) is int and rule['reference_index']>=0,
                            'Invalid reference index or key')
                    ref=rule['reference']
                    require(isinstance(ref,dict) and set(ref)=={'layer_1_cited_law','layer_2_version_qualifier','layer_3_provision'},'Incomplete reference')
                    try:
                        validate(ref,stored=True)
                    except ValueError as error:
                        raise ValueError(f"{case} / {rule['citation_key']} / {rule['reference_index']}: {error}") from error
        result[case] = field
    return result


def checked_span(span, size):
    require(isinstance(span, list) and len(span) == 2 and all(type(v) is int for v in span)
            and 0 <= span[0] < span[1] <= size, 'Invalid source range')
    return span


def boundaries(text, original, rules, history=None):
    result = []
    cursor = previous = 0
    for rule in sorted(rules, key=lambda r:r['span']):
        a, b = checked_span(rule['span'], len(text))
        require(a >= previous, 'Conflicting boundary decisions')
        while cursor < len(original) and original[cursor][1] <= a:
            result.append(original[cursor])
            cursor += 1
        start = cursor
        while cursor < len(original) and original[cursor][0] < b:
            cursor += 1
        prior = original[start:cursor]
        require(prior and prior[0][0] == a and prior[-1][1] == b
                and fingerprint(prior) == rule['before_sha256'], 'Boundary source changed')
        require(prior!=rule['segments'],'Redundant boundary correction')
        if history is not None:
            history.append(dict(span=rule['span'],before=prior,after=rule['segments'],
                                correction_reason=rule['correction_reason']))
        last = None
        for span in rule['segments']:
            left, right = checked_span(span, b)
            require(left >= a and (not last or left >= last[1] or span == last),
                    'Overlapping boundary segments')
            last = span
            result.append(span)
        previous = b
    return result + original[cursor:]


def restore_text(value, raw, field=''):
    if isinstance(value, list):
        return [restore_text(v, raw, field) for v in value]
    if isinstance(value, dict):
        if set(value) == {'text_span'}:
            start, end = checked_span(value['text_span'], len(raw))
            return raw[start:end]
        if set(value) == {'field_span'}:
            a,b = checked_span(value['field_span'],len(field))
            return field[a:b]
        if set(value) == {'field_spans'}:
            spans=field_spans(value['field_spans'])
            require(spans[-1][1]<=len(field),'Source ranges exceed reference field')
            return ' '.join(field[a:b] for a,b in spans)
        return {k:restore_text(v, raw, field) for k,v in value.items()}
    return value


def replace_group(before, rules, raw, field=''):
    if not rules:
        return before
    baseline = fingerprint(before)
    refs = []
    for i, rule in enumerate(rules):
        require(type(rule['reference_index']) is int and i == rule['reference_index']
                and rule['before_sha256'] == baseline, 'Reference number or baseline changed')
        ref = restore_text(rule['reference'], raw, field)
        require(set(ref) == {'layer_1_cited_law','layer_2_version_qualifier','layer_3_provision'} and
                set(ref['layer_1_cited_law']) == {'law_designation','law_key'}, 'Incomplete reference')
        refs.append(ref)
    require(before!=refs, "Redundant reference correction")
    return refs
