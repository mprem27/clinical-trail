"""Extract the intake rows from a delivered Excel form without changing it."""

import argparse
import csv
from datetime import date, timedelta
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = {'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
DATES = {'week_of','assessed_on','reviewed_on'}


def convert(source, target):
    with ZipFile(source) as book:
        shared=[]
        if 'xl/sharedStrings.xml' in book.namelist():
            strings=ET.fromstring(book.read('xl/sharedStrings.xml'))
            shared=[''.join(node.itertext()) for node in strings.findall('s:si',NS)]
        sheet=ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
    rows={}
    for row in sheet.findall('.//s:row',NS):
        values={}
        for cell in row.findall('s:c',NS):
            if cell.find('s:f',NS) is not None:
                continue
            val=cell.findtext('s:v',default='',namespaces=NS)
            kind=cell.get('t','n')
            if kind=='s' and val:
                val=shared[int(val)]
            elif kind=='inlineStr':
                val=''.join(cell.find('s:is',NS).itertext())
            elif kind=='d':
                val=val[:10]
            values[re.match('[A-Z]+',cell.get('r')).group()]=(val,kind)
        rows[int(row.get('r'))]=values
    keys={col:key for col,(key,_) in rows.get(5,{}).items() if key not in ('whole_reviews','reviews_per_100') and key}
    if not keys or not {'site_id','assignment_id'}&set(keys.values()):
        raise ValueError('Expected the delivered intake form with machine field names on row 5.')
    count=0
    with target.open('w',newline='',encoding='utf-8') as file:
        writer=csv.writer(file)
        writer.writerow(keys.values())
        for index, row in rows.items():
            if index<=5:
                continue
            values=[]
            for col,key in keys.items():
                val,kind=row.get(col,('','n'))
                if key in DATES and val and kind=='n':
                    val=(date(1899,12,30)+timedelta(days=int(float(val)))).isoformat()
                values.append(val)
            if any(values):
                writer.writerow(values)
                count+=1
    print(f'Exported {count} observation rows.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xlsx',type=Path)
    parser.add_argument('csv',type=Path)
    args=parser.parse_args()
    convert(args.xlsx,args.csv)
