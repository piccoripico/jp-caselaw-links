"""Compare Python forward memberships to independent SQLite reverse queries."""
from collections import Counter, defaultdict
from itertools import groupby
import json
import re

from .source_inputs import require


def canonical(val):
    return json.dumps(val,ensure_ascii=False,separators=(",",":"),sort_keys=True)


def create(db):
    db.execute('pragma temp_store=memory')
    db.execute('''create table linked(origin text,sid text,hanrei_id integer,ns text,law text,address text,
               article text,primary key(origin,sid)) without rowid''')


def memberships(rows):
    index = {"law": defaultdict(set), "article": defaultdict(set), "address": defaultdict(set)}
    for court, sid, case, ns, law, location in rows:
        if law is None:
            continue
        key = ns, law
        marker = case, court, sid
        index["law"][key].add(marker)
        if court == 'B' and location == {'scope': 'unconfirmed'}:
            continue
        index["address"][(*key, canonical(location))].add(marker)
        for article in articles(location):
            index["article"][(*key, article)].add(marker)
    return index


def articles(location):
    if not location:
        return
    path = location.get('path')
    if path and set(path[0]) == {'Article'}:
        number = path[0]['Article'].get('Num')
        if isinstance(number, str) and re.fullmatch(r'[1-9][0-9]*(?:_[1-9][0-9]*)*', number):
            yield number
    for key in ('parts', 'grouped_locations'):
        for part in location.get(key, []):
            yield from articles(part)
    if 'range' in location:
        for end in ('start','end'):
            yield from articles(location['range'][end])


def compare(db, forward):
    db.execute('''create temp view if not exists article_index as
        select origin,sid,hanrei_id,ns,law,article from linked where origin='B' and article is not null
        union
        select l.origin,l.sid,l.hanrei_id,l.ns,l.law,json_extract(t.value,'$[0].Article.Num')
        from linked l, json_tree(l.address) t
        where l.origin='A' and t.key='path' and t.type='array'
        and json_extract(t.value,'$[0].Article.Num') is not null''')
    delivered = {}
    for scope_name, columns, where in (("law","ns,law","1"),("article","ns,law,article","article IS NOT NULL"),("address","ns,law,address","address IS NOT NULL")):
        source = "article_index" if scope_name=="article" else "linked"
        width = len(columns.split(","))
        outcome = Counter()
        data = db.execute(f"select {columns},hanrei_id,origin,sid from {source} where {where} order by {columns},hanrei_id,origin,sid")
        for key,rows in groupby(data,key=lambda r:r[:width]):
            values = [row[width:] for row in rows]
            require(values==sorted(forward[scope_name][key]) and len(values)==len(set(values)),(scope_name,key))
            outcome["keys"] += 1
            outcome["members"] += len(values)
            outcome["key_case_memberships"] += len({m[0] for m in values})
        require(outcome["keys"]==len(forward[scope_name]),"Reverse complete keys: "+scope_name)
        for size in (17,100):
            result = db.execute(f"""WITH g AS (SELECT DISTINCT {columns},hanrei_id FROM {source} WHERE {where}),
                pages AS (SELECT *, (ROW_NUMBER() OVER (PARTITION BY {columns} ORDER BY hanrei_id)-1)/? as p FROM g)
                SELECT * from pages ORDER BY {columns},p,hanrei_id""",(size,))
            paged = 0
            for key,rows in groupby(result,key=lambda r:r[:width]):
                cases = sorted({member[0] for member in forward[scope_name][key]})
                require([row[-2:] for row in rows]==[(case,i//size) for i,case in enumerate(cases)],"Reverse page boundary: "+scope_name)
                paged += (len(cases)+size-1)//size
            outcome[f"pages_{size}"] = paged
        delivered[scope_name] = dict(outcome)
    repeated_article, = db.execute("select count(*) from (select article from (select distinct article,ns,law from article_index where article is not null) group by article having count(*)>1)").fetchone()
    duplicate_law_source, = db.execute("select count(*) from (select origin,sid from linked group by origin,sid having count(*)>1)").fetchone()
    multi_a_b, = db.execute("select count(*) from (select ns,law,hanrei_id from linked group by ns,law,hanrei_id having count(distinct origin)=2)").fetchone()
    require(duplicate_law_source==0,"A source leaked under an unrelated law")
    return dict(delivered, different_laws_with_same_article=repeated_article,both_courts_same_case_law=multi_a_b,
                duplicate_cross_law_sources=duplicate_law_source)
