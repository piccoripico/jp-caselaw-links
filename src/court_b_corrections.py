"""Single generic fixed-source correction application; no producer-specific policy."""
from graphlib import TopologicalSorter
import hashlib
import re
from .corrections import REASONS

KEYS = ('source_id', 'hanrei_id', 'document_id', 'source_sha256')
FIELDS = {'law_key', 'address', 'limited'}
REQUIRED = {*KEYS, 'correction_reason'}
DEPENDENCIES = 'requires_correction_source_ids'
ALLOWED = REQUIRED | FIELDS | {DEPENDENCIES}
SOURCE_HASH = re.compile('[0-9a-f]{64}')
NS = {'NDL_LAW_INDEX': 10, 'NDL_LAW_INDEX_EARLY_MEIJI': 8}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_address(parts):
    require(isinstance(parts, list) and len(parts) == 3, 'address shape')
    for i, v in enumerate(parts):
        require(v is None or isinstance(v, str) and re.fullmatch(r'[1-9][0-9]*' if i == 1 else r'[1-9][0-9]*(?:_[1-9][0-9]*)*', v), 'invalid XML address')
    require(parts[0] is not None or parts[1:] == [None, None], 'missing article')
    require(parts[2] is None or parts[1] is not None, 'missing paragraph')
    return parts


def normalize(parts):
    require(isinstance(parts, list) and len(parts) == 3, 'raw address shape')
    require(all(v is None or isinstance(v, str) and re.fullmatch(r'[1-9][0-9]*(?:-[1-9][0-9]*)*', v) for v in parts), 'invalid raw address')
    return check_address([v.replace('-', '_') if v is not None and i != 1 else v for i, v in enumerate(parts)])


def check_identity(v):
    require(v is None or isinstance(v, list) and len(v) == 2 and v[0] in NS and isinstance(v[1], str) and re.fullmatch('[0-9]{%d}' % NS[v[0]], v[1]), 'invalid law_key')
    return v


def validate_rule(rule):
    require(isinstance(rule, dict) and REQUIRED <= rule.keys() <= ALLOWED and bool(rule.keys() & FIELDS), 'invalid rule fields')
    reason = rule['correction_reason']
    require(isinstance(reason, str) and reason in REASONS, 'invalid correction reason')
    require(all(isinstance(rule[key], str) and rule[key] for key in KEYS), 'invalid binding')
    require(SOURCE_HASH.fullmatch(rule['source_id']) and SOURCE_HASH.fullmatch(rule['source_sha256']), 'invalid binding hash')
    if DEPENDENCIES in rule:
        refs = rule[DEPENDENCIES]
        require(isinstance(refs, list) and refs and all(isinstance(ref, str) and SOURCE_HASH.fullmatch(ref) for ref in refs),
                'invalid correction dependencies')
        require(len(refs) == len(set(refs)), 'duplicate correction dependency')


def bind_rules(rows):
    result = {}
    for rule in rows:
        validate_rule(rule)
        source_id = rule['source_id']
        require(source_id not in result, 'duplicate rule')
        result[source_id] = rule
    graph = TopologicalSorter()
    for source_id, rule in result.items():
        if DEPENDENCIES in rule:
            refs = rule[DEPENDENCIES]
            require(source_id not in refs and all(ref in result for ref in refs), 'self-reference or missing correction dependency')
            require(all(result[ref]['hanrei_id'] == rule['hanrei_id'] for ref in refs),
                    'correction dependency crosses cases')
            graph.add(source_id, *refs)
    graph.prepare()
    return result


def active_rules(rows, enabled):
    require(set(enabled) <= REASONS, 'unknown correction reason')
    rules = bind_rules(rows)
    ordered = TopologicalSorter({k:r.get(DEPENDENCIES, ()) for k,r in rules.items()})
    active = {}
    for key in ordered.static_order():
        rule = rules[key]
        if rule['correction_reason'] in enabled and all(dep in active for dep in rule.get(DEPENDENCIES, ())):
            active[key] = rule
    return active


def effective_reference(source, application):
    if application is None:
        return source['base_law_key'], source['base_provision'], False
    require(application['source_id'] == source['source_id'], 'B補正の出典不一致')
    return tuple(application['after'])


def switched(src, active):
    """Evaluate a previously validated source for a reader selection."""
    rule = active.get(src['source_id'])
    paragraph = src['paragraph']
    if rule is None and paragraph and re.fullmatch(r'[1-9][0-9]*(?:-[1-9][0-9]*)+',paragraph):
        base = [src['baseline_namespace'],src['baseline_ndl']]
        law_key = check_identity(None if base == [None,None] else base)
        return law_key,None,False
    return apply(src,rule)


def apply(src, rule):
    raw = src['raw']
    require(hashlib.sha256(raw.encode()).hexdigest() == src['source_sha256'], 'raw hash mismatch')
    parts = [src[k] for k in ('article','paragraph','item')]
    require(raw == '_'.join([src['provider_id']] + [v for v in parts if v is not None]), 'raw address mismatch')
    before = [src['baseline_namespace'],src['baseline_ndl']]
    require((before[0] is None) == (before[1] is None), 'partial baseline law_key')
    ident = check_identity(before if before[0] is not None else None)
    if rule is None:
        return ident, normalize(parts), False
    validate_rule(rule)
    require(all(src[k] == rule[k] for k in KEYS), 'source binding mismatch')
    if 'law_key' in rule:
        new = check_identity(rule['law_key'])
        # Explicit null is a meaningful domestic exclusion even if the baseline already lacks a candidate.
        require(new is None or new != ident, 'redundant law_key override')
        ident = new
    if 'address' in rule:
        addr = check_address(rule['address'])
        try:
            old = normalize(parts)
        except ValueError:
            old = None
        require(addr != old, 'redundant address override')
    else:
        addr = normalize(parts)
    limited = rule.get('limited', False)
    require('limited' not in rule or limited is True and 'address' in rule and ident is not None, 'invalid limited address')
    return ident, addr, limited
