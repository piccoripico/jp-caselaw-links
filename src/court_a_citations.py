"""Resolve Court A references against their original field before distribution."""

import re
from unicodedata import normalize


SUPPLEMENT = {'SupplProvision': {}}
NUMBER = r'[0-9]+'
ARTICLE = rf'第?{NUMBER}条(?:の{NUMBER})*'
PARAGRAPH = rf'第?{NUMBER}項'
LOCATOR = rf'(?:{ARTICLE}(?:{PARAGRAPH})?|{PARAGRAPH})'
SEPARATOR = re.compile(r'[ \t　]*[,、，､][ \t　]*')


def law_scope(reference):
    layer2 = {k: v for k, v in (reference['layer_2_version_qualifier'] or {}).items()
              if k not in {'qualifier_text', 'qualifier_span_in_fragment'}}
    return reference['layer_1_cited_law']['law_key'], layer2


def single_path(address):
    return address.get('path') if isinstance(address, dict) else None


def supplementary_address(source, raw, span, baseline, previous):
    locator = normalize('NFKC', raw)
    layer3 = baseline['layer_3_provision']
    current = single_path(layer3)
    if not current or current[0] == SUPPLEMENT:
        return baseline
    if re.search(rf'付則{LOCATOR}$', locator):
        return {**baseline, 'layer_3_provision': {**layer3, 'path': [SUPPLEMENT, *current]}}
    if previous is None or not re.fullmatch(LOCATOR, locator) or source is None:
        return baseline
    prev_raw, prev_span, prev_baseline, prev_effective = previous
    if span is None or prev_span is None or not baseline['layer_1_cited_law']['law_key']:
        return baseline
    start, end = span
    left, right = prev_span
    prior = single_path(prev_effective['layer_3_provision'])
    if (not prior or prior[0] != SUPPLEMENT or not left < right < start < end or
            raw != source[start:end] or prev_raw != source[left:right] or
            not SEPARATOR.fullmatch(source[right:start]) or law_scope(baseline) != law_scope(prev_baseline)):
        return baseline
    if (re.fullmatch(PARAGRAPH, locator) and 'Paragraph' in current[0] and
            len(prior) > 1 and 'Article' in prior[1]):
        current = [prior[1], *current]
    layer1 = {**baseline['layer_1_cited_law'], 'law_key': prev_effective['layer_1_cited_law']['law_key']}
    return {**baseline, 'layer_1_cited_law': layer1, 'layer_3_provision': {**layer3, 'path': [SUPPLEMENT, *current]}}
