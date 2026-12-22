"""Article mappings in KGraphNavi's caseinfo and dbpedia exports."""
import gzip
import json
import re
from urllib.parse import unquote

from .source_inputs import require

DBP = 'http://ja.dbpedia.org/resource/'
WIKI = 'https://ja.wikipedia.org/wiki/'


def statements(lines):
    prefix = False
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('@prefix'):
            if line.startswith('@prefix dbp:'):
                require(line == f'@prefix dbp: <{DBP}> .','DBpediaの名前空間が変更されています')
                prefix = True
            continue
        require(prefix, 'DBpediaの名前空間がありません')
        yield line
    require(prefix, 'DBpediaの名前空間がありません')


def urls(slug):
    require(not re.search(r'[\s#?<>]|%(?![a-fA-F0-9]{2})',slug),'記事URIの形式不明')
    return DBP + slug, WIKI + slug


def case_articles(lines):
    articles = {}
    rows = statements(lines)
    for line in rows:
        subject = re.fullmatch(r'caselaw:(C\S+)(?:\s+rdf:type caselawo:CaseNumber;\s+rdfs:seeAlso dbp:(\S+) \.)?',line)
        require(subject, '事件記事の構文が変更されています')
        number, slug = subject.groups()
        entry = articles.setdefault(number,dict(casenumber=number,sameAs=[],seeAlso=[]))
        if slug:
            uri, wiki = urls(slug)
            label = unquote(slug,errors='strict').replace('_',' ')
            entry['seeAlso'].append(dict(label=label,uri=uri,wikipedia_url=wiki))
            continue
        require(next(rows,None) == 'rdf:type caselawo:CaseNumber;' and
                next(rows,None) == f'rdfs:label "{number}"@ja;', '事件番号の不一致')
        comment = re.fullmatch(r'rdfs:comment (".*")@ja;',next(rows,''))
        name = re.fullmatch(r'caselawp:popularname (".*")@ja;',next(rows,''))
        article = re.fullmatch(r'owl:sameAs dbp:(\S+);',next(rows,''))
        require(comment and name and article and next(rows,None) == '.', '事件記事の対応が不明です')
        label = json.loads(name[1])
        uri, wiki = urls(article[1])
        require(label == unquote(article[1],errors='strict').replace('_',' '), '通称と記事が一致しません')
        entry['sameAs'].append(dict(label=label,uri=uri,wikipedia_url=wiki,comment=json.loads(comment[1])))
    return articles


def law_articles(lines):
    articles = {}
    for line in statements(lines):
        if line.startswith('law:') and not line.split(maxsplit=1)[-1].startswith('rdfs:comment '):
            match = re.fullmatch(r'law:(\S+) owl:sameAs dbp:(\S+) \.',line)
            require(match, '法令記事の構文が変更されています')
            pair = urls(match[2])
            require(articles.setdefault(match[1],pair) == pair, '同じ法令に複数の記事があります')
    return articles


def read_articles(paths):
    ontology = paths['ontology'].read_text(encoding='utf8')
    require('caselawp:reflawCore a owl:ObjectProperty ; rdfs:label "判断の中で参照している法令"@ja' in ontology,
            'reflawCore の語彙を確認してください')
    with gzip.open(paths['caseinfo'],'rt',encoding='utf8') as stream:
        cases = case_articles(stream)
    with gzip.open(paths['dbpedia'],'rt',encoding='utf8') as stream:
        return cases, law_articles(stream)
