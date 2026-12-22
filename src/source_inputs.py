import json
import sqlite3
from hashlib import file_digest, sha256
from contextlib import closing


def require(predicate, detail):
    if not predicate:
        raise ValueError(detail)


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def json_file(path):
    return json.loads(path.read_bytes())


def read_db(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)




def database_profile(path):
    """Compare the full Court A import independently of SQLite page layout."""
    def encode(value):
        return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()

    tables={'source_snapshot','case_detail_field','case_detail_field_link','parse_receipt'}
    with closing(read_db(path)) as db:
        schema=db.execute('select type,name,tbl_name,sql from sqlite_master order by type,name').fetchall()
        definitions={name:sql for kind,name,_,sql in schema if kind=='table'}
        require(definitions.keys()==tables,'A原始DBの表構成が不一致')
        require(db.execute('pragma integrity_check').fetchall()==[('ok',)],'A原始DBの整合性違反')
        require(db.execute('pragma foreign_key_check').fetchone() is None,'A原始DBの外部キー違反')
        rows={}
        for name,sql in definitions.items():
            columns=db.execute(f'pragma table_info({name})').fetchall()
            order=','.join('"'+col[1].replace('"','""')+'"' for col in sorted(columns,key=lambda c:c[5]) if col[5])
            require(order,f'主キーなし {name}')
            h=sha256(sql.encode())
            count=0
            for row in db.execute(f'select * from {name} order by {order}'):
                h.update(encode(row)+b'\n')
                count+=1
            rows[name]=[count,h.hexdigest()]
    return {'schema_sha256':sha256(encode(schema)).hexdigest(),'rows':rows}


def save_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8',newline='\n') as out:
        json.dump(value,out,ensure_ascii=False,indent=2)
        out.write('\n')
