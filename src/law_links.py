"""Read provider identifiers and unique enactment numbers from source archives."""
import csv
import io
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from .law_identity import decimal, number_key
from .source_inputs import require


ERA = {'Meiji':'明治','Taisho':'大正','Showa':'昭和','Heisei':'平成','Reiwa':'令和'}
FORMS = {'Act':'法律','ImperialOrder':'勅令','ImperialHouseholdOrdinance':'皇室令'}


def xml_number(prefix):
    root = re.search(rb'<Law\s[^>]*>',prefix)
    require(root is not None,'Missing Law tag')
    tag = ElementTree.fromstring(root[0]+b'</Law>')
    era = ERA.get(tag.get('Era'))
    form = FORMS.get(tag.get('LawType'))
    if tag.get('LawType')=='MilitaryOrdinance':
        form = tag.get('LawSubtype')
    year = tag.get('Year','')
    number = tag.get('Num','')
    if era and form and year.isdecimal() and number.isdecimal():
        return f'{era}{int(year)}年{form}第{int(number)}号'
    return None


def sources(egov, nagoya):
    with ZipFile(egov) as archive, archive.open('all_law_list.csv') as stream:
        for row in csv.DictReader(io.TextIOWrapper(stream,encoding='utf-8-sig')):
            yield 'egov',row['法令ID'],row['法令番号']
    with ZipFile(nagoya) as archive:
        for entry in archive.namelist():
            if entry.lower().endswith('.xml'):
                with archive.open(entry) as stream:
                    yield 'nagoya',PurePosixPath(entry).stem,xml_number(stream.read(4096))


def link(catalogue, number):
    key = number_key(number)
    if '人事院規則' in key:
        key = re.sub('[〇一二三四五六七八九十百千]+', decimal, key)
    ids = catalogue.by_number.get(key,())
    return next(iter(ids)) if (key.endswith('号') or '人事院規則' in key) and len(ids)==1 else None


def resolve(catalogue, rows, rules):
    pending = {(r['provider'],r['document']):r for r in rules}
    require(len(pending)==len(rules), 'Duplicate link decision')
    mapping = {}
    for provider,document,number in rows:
        key = provider,document
        candidate = link(catalogue,number)
        require(mapping.setdefault(key,candidate)==candidate, 'Conflicting law editions')
    for key,rule in pending.items():
        require(key in mapping and mapping[key]==rule['candidate'], 'Changed or absent law')
        require(rule['ndl_id'] in catalogue.laws, 'Absent NDL law')
        mapping[key] = rule['ndl_id']
    return {k:v for k,v in mapping.items() if v}
