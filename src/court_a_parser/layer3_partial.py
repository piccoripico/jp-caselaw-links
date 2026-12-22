"""Shared partial Layer3 address: exact residual text, never inferred nodes."""

from __future__ import annotations

import re

from .strict_consumer import validate

from .syntax_guards import CLASS_LABEL

def partial_layer3(raw, path, remainder='', *, heading=None):
    """One global guarantee: verbatim residual follows a securely parsed path."""
    if remainder and not raw.endswith(remainder):
        raise ValueError('RAW_REMAINDER_NOT_SUFFIX')
    address = {'path': path}
    if heading is not None:
        address['heading'] = heading
    if remainder:
        address['unstructured'] = [{'raw': remainder, 'reason': 'UNSTRUCTURED_LOCATOR'}]
    validate(address)
    return address

_DIGITS = r"[0-9０-９]+"

_SCOPE_LOCATOR = re.compile(rf'(?:[（(](?:[0-9０-９]+[条條](?:の前|以下)|[0-9０-９]+[条條]ないし[0-9０-９]+[条條]|表[0-9０-９]+を除く。|第[0-9０-９]+項を除く。|別記[0-9０-９]+号様式を含む|別表{CLASS_LABEL}号を省く)[）)])\Z')

_CIVIL_TOPIC = re.compile(
    r'民法(?:[3３][6６][9９]条（(?:譲渡担保|所有権留保)）|'
    r'第?3編第?1章第?4節（債務引受）)')

_OMISSION = re.compile(r'（各号省略）\Z')

_ADDRESS_NUMBER = rf"{_DIGITS}(?:[のノ]{_DIGITS})*"

_ALTERNATIVE_LOCATOR = re.compile(
    rf"（(?P<version>旧|現行(?:[一-龯々ぁ-ゖァ-ヺー]+法)?)?"
    rf"(?:{_DIGITS}[条條](?:[のノ]{_DIGITS})*(?:{_ADDRESS_NUMBER}項)?(?:{_ADDRESS_NUMBER}号)?"
    rf"|{_ADDRESS_NUMBER}項(?:{_ADDRESS_NUMBER}号)?|{_ADDRESS_NUMBER}号)）\Z")

_MIXED_VERSION_LOCATOR = re.compile(
    rf"（[^（）]+(?:改正(?:後は|前)|現行)(?:同条(?:{_ADDRESS_NUMBER}項)(?:{_ADDRESS_NUMBER}号)?|"
    rf"{_DIGITS}[条條](?:[のノ]{_DIGITS})*(?:{_ADDRESS_NUMBER}項)?(?:{_DIGITS}号(?:[のノ]{_DIGITS})*)?)）\Z")

_PAREN_NUMBER = re.compile(r"(?:（[0-9０-９]+）|\([0-9０-９]+\))\Z")

_PAREN_LETTER = re.compile(r"（[a-zａ-ｚ]）\Z")

_PAREN_OTHER_LOCATOR = re.compile(r"（(?:様式[0-9０-９]+号|別表[0-9０-９]+号)）\Z")

def _source_retained_labels(raw, address, notes):
    """Retain literal labels without asserting an invented XML hierarchy."""
    path = address['path']
    if any('AppdxTable' in node for node in path) and all(_PAREN_NUMBER.fullmatch(note) for note in notes):
        reason = 'UNSTRUCTURED_LOCATOR'
    elif len(notes) == 1 and 'Article' in path[0] and (_PAREN_NUMBER.fullmatch(notes[0]) or _PAREN_OTHER_LOCATOR.fullmatch(notes[0])):
        reason = 'AMBIGUOUS_LOCATOR'
    elif (len(notes) == 1 and _PAREN_LETTER.fullmatch(notes[0])
          and any(mark in raw[:-len(notes[0])] for mark in ('条約', '協定', '議事録'))
          and any('Article' in node or 'Paragraph' in node for node in path)):
        reason = 'UNSTRUCTURED_LOCATOR'
    else:
        return address
    return validate({**{k: v for k, v in address.items() if k != 'annotations_raw'},
                     'unstructured': [{'raw': note, 'reason': reason} for note in notes]})

def source_scope_note(raw, address):
    """Project explicit scope/omission wording from an authenticated source address."""
    if not isinstance(address, dict) or set(address) - {'path', 'heading', 'annotations_raw', 'sentence_parts'} or 'path' not in address:
        return address
    notes = address.get('annotations_raw')
    if not isinstance(notes, list) or not notes or not all(isinstance(note, str) and note for note in notes):
        return address
    if not raw.endswith(''.join(notes)):
        return address
    if len(notes) != 1:
        return _source_retained_labels(raw, address, notes)
    note = notes[0]
    path = address['path']
    if (set(address) == {'path', 'annotations_raw'}
            and len(path) >= 2 and 'Article' in path[0]):
        if (note == '（本文）' and 'Paragraph' in path[-1]
                and re.search(r'[0-9０-９]+項（本文）\Z', raw)):
            return validate({'path': path, 'sentence_parts': [
                {'sentence_part_type': 'main', 'raw': note, 'after_path_index': len(path) - 1}]})
        if ('Item' in path[-2] and 'Subitem1' in path[-1]
                and re.fullmatch(r'\([0-9０-９]+\)|（[0-9０-９]+）', note)
                and raw.endswith(path[-1]['Subitem1']['Subitem1Title'] + note)):
            return validate({'path': path + [{'Subitem2': {'Subitem2Title': note}}]})
    if _SCOPE_LOCATOR.fullmatch(note):
        reason = 'UNSTRUCTURED_LOCATOR'
    elif 'Article' in path[0] and (_MIXED_VERSION_LOCATOR.fullmatch(note)
            or re.fullmatch(rf'（(?:明治|大正|昭和|平成|令和){_DIGITS}年{_DIGITS}月{_DIGITS}日の改正で{_ADDRESS_NUMBER}[条條]となる）', note)):
        reason = 'UNSTRUCTURED_LOCATOR'
    elif _OMISSION.fullmatch(note) or _CIVIL_TOPIC.fullmatch(raw):
        reason = 'SUPPLEMENTARY_TEXT'
    elif match := _ALTERNATIVE_LOCATOR.fullmatch(note):
        reason = 'UNSTRUCTURED_LOCATOR' if match['version'] else 'AMBIGUOUS_LOCATOR'
    else:
        return _source_retained_labels(raw, address, notes)
    return validate({**{k: v for k, v in address.items() if k != 'annotations_raw'},
                     'unstructured': [{'raw': note, 'reason': reason}]})

_HIERARCHY_TYPES = {'編': 'Part', '篇': 'Part', '章': 'Chapter', '節': 'Section', '款': 'Subsection', '目': 'Division'}

_HIERARCHY_NOTE = re.compile(r'第?(?P<num>[0-9０-９]+)(?P<kind>[編篇章節款目])(?P<note>（[一-龯々ぁ-ゖァ-ヺー]+）)?')

def source_heading_note(raw, law, address):
    """Interpret complete numbered hierarchy + literal title tokens, not partial matches."""
    if (not isinstance(address, dict) or set(address) - {'path', 'heading', 'annotations_raw'}
            or not address.get('path') or not address.get('annotations_raw')
            or not raw.startswith(law)):
        return address
    tail = raw[len(law):]
    notes = []
    terminal_note = None
    for node in address['path']:
        match = _HIERARCHY_NOTE.match(tail)
        if match is None or node != {_HIERARCHY_TYPES[match['kind']]: {'Num': str(int(match['num']))}}:
            return address
        terminal_note = match['note']
        if terminal_note is not None:
            notes.append(terminal_note)
        tail = tail[match.end():]
    heading = address.get('heading')
    if heading is not None:
        if not tail.startswith(heading):
            return address
        tail = tail[len(heading):]
        if not re.fullmatch(r'（[一-龯々ぁ-ゖァ-ヺー]+）', tail):
            return address
        notes.append(tail)
        tail = ''
    elif terminal_note is None:
        return address
    if tail or notes != address['annotations_raw']:
        return address
    result = {'path': address['path'], 'heading': heading or notes[-1][1:-1]}
    supplementary = notes if heading is not None else notes[:-1]
    if supplementary:
        result['unstructured'] = [{'raw': note, 'reason': 'SUPPLEMENTARY_TEXT'} for note in supplementary]
    return validate(result)
