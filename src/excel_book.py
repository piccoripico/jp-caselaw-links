"""Stream rows into the header and formatting template without holding millions of cells."""
from datetime import date
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from .source_inputs import require

TEMPLATE = Path(__file__).resolve().parents[1]/'templates/jcl.xlsx'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006'
ESCAPES = re.compile(r'_(?=x[0-9a-fA-F]{4}_)')
RELEASE_URL = 'https://github.com/piccoripico/jp-caselaw-links/releases/tag/'


def worksheet(book, path, template, rows):
    root = ET.fromstring(template)
    widths = [int(float(col.get('width'))) for col in root.find('{*}cols')
              for _ in range(int(col.get('min')),int(col.get('max'))+1)]
    # The two blank sample rows define alternating text, link, emphasis, number and date styles.
    header,*samples = root.find('{*}sheetData')
    columns = [cell.attrib['r'].removesuffix('1') for cell in header]
    styles = [[c.get('s') for c in row] for row in samples]
    require(len(widths)==len(header) and len(styles)==2,'Excel見出し・書式が不正')
    head = template.split(b'</x:row>',1)[0]+b'</x:row>'
    n = 1
    with book.open(path,'w') as out:
        out.write(head)
        for n,row in enumerate(rows,2):
            require(len(row)==len(widths) and n<=1048576, f'Excel行・列数が不正 {path}/{n}')
            cells = []
            lines = 1
            style = styles[n%2]
            for col,value,width in zip(columns,row,widths,strict=True):
                ref = col+str(n)
                if value is None or value=='':
                    cells.append(f'<x:c r="{ref}" s="{style[0]}"/>')
                    continue
                if isinstance(value,date):
                    serial = (value-date(1899,12,30)).days
                    cells.append(f'<x:c r="{ref}" s="{style[4]}"><x:v>{serial}</x:v></x:c>')
                    continue
                if isinstance(value,int):
                    cells.append(f'<x:c r="{ref}" s="{style[3]}"><x:v>{value}</x:v></x:c>')
                    continue
                if isinstance(value,tuple):
                    label,url = value
                    require(len(url)<=255 and re.fullmatch(r'https?://[^"\s]+',url)
                            and len(label)<=255, f'リンクが不正 {ref}')
                    title = escape(label)
                    formula = 'HYPERLINK("'+escape(url)+'","'+title.replace('"','""')+'")'
                    cells.append(f'<x:c r="{ref}" s="{style[1]}" t="str">'
                                 f'<x:f>{formula}</x:f><x:v>{title}</x:v></x:c>')
                    continue
                fmt = style[2] if value=='◯' else style[0]
                require(len(value.encode('utf-16-le'))<=65534,f'Excel文字数超過 {ref}')
                if len(value)*2>width-4 or '\n' in value:
                    needed = sum(1+(len(s)*(1 if s.isascii() else 2))//(width-4)
                                 for s in value.split('\n'))
                    lines = max(lines,needed)
                value = escape(ESCAPES.sub('_x005F_',value)).replace('\r','&#13;')
                cells.append(f'<x:c r="{ref}" s="{fmt}" t="inlineStr"><x:is>'
                             f'<x:t xml:space="preserve">{value}</x:t></x:is></x:c>')
            height = min(405,lines*17+6)
            out.write((f'<x:row r="{n}" ht="{height}" customHeight="1">'+''.join(cells)+'</x:row>').encode())
        out.write(f'</x:sheetData><x:autoFilter ref="A1:{columns[-1]}{n}"/>'.encode())
        out.write(b'</x:worksheet>')


def write_excel(output, tables, release_tag=None):
    with ZipFile(TEMPLATE) as source, ZipFile(output,'x',ZIP_DEFLATED) as book:
        paths = [f'xl/worksheets/sheet{i}.xml' for i in range(1,4)]
        for name in source.namelist():
            if name in paths:
                continue
            content = source.read(name)
            if name=='[Content_Types].xml':
                content = content.replace(b'</Types>',b'<Override PartName="/docProps/core.xml" '
                    b'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
            if name=='_rels/.rels':
                content = content.replace(b'</Relationships>',f'<Relationship Id="credits" '
                    f'Type="{PACKAGE}/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>'.encode())
            with book.open(name, 'w') as part:
                part.write(content)
        title = f'JP Case Law Links ({release_tag})' if release_tag else 'JP Case Law Links'
        extra = (f'<dc:creator>piccoripico</dc:creator>'
                 f'<dc:description>{escape(RELEASE_URL + release_tag)}</dc:description>'
                 if release_tag else '')
        properties = (f'<cp:coreProperties xmlns:cp="{PACKAGE}/metadata/core-properties" '
                      f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{escape(title)}</dc:title>'
                      f'{extra}</cp:coreProperties>')
        with book.open('docProps/core.xml', 'w') as part:
            part.write(properties.encode())
        for path,rows in zip(paths,tables,strict=True):
            worksheet(book,path,source.read(path),rows)
