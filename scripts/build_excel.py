"""Build the Excel workbook from the verified release and its original source spans."""
import argparse
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_release import RECEIPT, checked_spans, records
from src.excel_book import write_excel
from src.excel_rows import tables
from src.source_inputs import digest, json_file, require


def build(dist=Path('dist')):
    dist = Path(dist)
    root = dist.parent
    work = root/'data/work'
    target = work/'excel'
    require(not target.exists(),f'出力先が既に存在します {target}')
    manifest = json_file(dist/'manifest.json')
    payload = manifest['payload']
    source = dist/'jcl-data.json.gz'
    require(payload['file']==source.name and payload['sha256']==digest(source),'配布JSONが不一致')
    spans = checked_spans(dist)
    changes = spans.with_name('court-b-changes.jsonl')
    require(json_file(root/RECEIPT)['products'].get(changes.relative_to(root).as_posix())==digest(changes),
            '補正記録が生成記録と不一致')
    with gzip.open(source) as stream:
        data = json.load(stream)
    with TemporaryDirectory(dir=work) as tmp:
        stage = Path(tmp)/'excel'
        stage.mkdir()
        with spans.open('rb') as positions, \
             (stage/'omissions.jsonl').open('x',encoding='utf8',newline='\n') as audit:
            write_excel(stage/'jcl-data.xlsx',tables(data,map(json.loads,positions),audit,records(changes)),
                        manifest.get('release_tag'))
        stage.rename(target)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=Path('dist'))
    build(parser.parse_args().dist)
