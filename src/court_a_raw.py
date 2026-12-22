"""Store captured Court A HTML and select the exact originals for a snapshot."""

import csv
import gzip
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

from src.source_inputs import require


MANIFEST_COLUMNS = ('hanrei_id', 'html_sha256', 'html_bytes')
IDENTITY = re.compile(r'[a-f0-9]{64}')


def open_raw(path):
    db = sqlite3.connect(path)
    db.executescript("""
        pragma foreign_keys=on;
        create table if not exists raw_html(
            sha256 text primary key, byte_size integer not null, html_gzip blob not null
        ) without rowid;
        create table if not exists capture(
            kind text not null check(kind in ('search','detail')), source_key text not null,
            sha256 text not null references raw_html, source_url text, fetched_utc text,
            origin text not null, primary key(kind,source_key,sha256,origin)
        ) without rowid;
    """)
    return db


def detail_url(case):
    return f'https://www.courts.go.jp/hanrei/{case}/detail2/index.html'


def store_html(db, kind, key, body, *, url=None, fetched_utc=None, origin=''):
    fingerprint = sha256(body).hexdigest()
    if db.execute('select 1 from raw_html where sha256=?',(fingerprint,)).fetchone() is None:
        db.execute('insert into raw_html values(?,?,?)',
                   (fingerprint,len(body),gzip.compress(body,compresslevel=6,mtime=0)))
    db.execute("""
        insert into capture values(?,?,?,?,?,?)
        on conflict(kind,source_key,sha256,origin) do nothing
    """,(kind,key,fingerprint,url,fetched_utc,origin))
    return fingerprint,len(body)


def manifest_entry(row):
    value,digest,size=row
    require(isinstance(value,str) and re.fullmatch(r'[1-9][0-9]*',value)
            and isinstance(digest,str) and IDENTITY.fullmatch(digest)
            and isinstance(size,str) and re.fullmatch(r'[1-9][0-9]*',size),
            f'A原本マニフェストの形式 {value}')
    return int(value),(digest,int(size))


def read_manifest(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.reader(stream)
        require(tuple(next(reader,()))==MANIFEST_COLUMNS,'A原本マニフェストの見出し')
        rows={}
        for row in reader:
            require(len(row)==len(MANIFEST_COLUMNS),'A原本マニフェストの列数')
            case,value=manifest_entry(row)
            require(case not in rows,f'A原本マニフェストでhanrei_idが重複 {case}')
            rows[case]=value
    require(rows,'A原本マニフェストが空です')
    return rows


def write_manifest(path, entries):
    require(entries,'A原本マニフェストが空です')
    if path.exists():
        raise FileExistsError(path)
    with NamedTemporaryFile(dir=path.parent,mode='w',encoding='utf-8',newline='',
                            prefix='.manifest-',delete=False) as stream:
        staged=Path(stream.name)
        try:
            writer=csv.writer(stream,lineterminator='\n')
            writer.writerow(MANIFEST_COLUMNS)
            for case,(fingerprint,size) in sorted(entries.items()):
                row=(str(case),fingerprint,str(size))
                manifest_entry(row)
                writer.writerow(row)
            stream.close()
            path.hardlink_to(staged)
        finally:
            stream.close()
            staged.unlink()


def read_detail(db, case, expected):
    fingerprint,size=expected
    row=db.execute("""
      select sha256,byte_size,html_gzip from raw_html
      where sha256=? and exists (
        select 1 from capture where kind='detail' and source_key=? and sha256=?
      )
    """,(fingerprint,str(case),fingerprint)).fetchone()
    require(row is not None and row[1]==size,f'A原本SQLiteに指定された詳細HTMLがありません {case}')
    body=gzip.decompress(row[2])
    require((sha256(body).hexdigest(),len(body))==expected,f'A詳細HTMLの原本指紋が不一致 {case}')
    return body
