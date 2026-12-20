"""Read-only local preflight for an existing completed workflow. Never posts jobs."""
import argparse
import contextlib
import io
from pathlib import Path
import sqlite3
import zipfile
from common import Problem, strict_json
from manufacturing import split
from print_exports import export_parts, MAX_FILE
from print_previews import scenes_for_parts
from assembly import engineer, archive


def check(database,workflow,height,size):
    with contextlib.closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute('SELECT w.data,p.job,p.glb FROM workflows w JOIN asset_previews p ON p.workflow=w.id WHERE w.id=?',(workflow,)).fetchone()
    if not row:raise SystemExit('No attached model for this workflow.')
    asset=strict_json(row[0])['tasks']['asset']
    if asset.get('state')!='completed' or asset.get('jobId')!=row[1]:
        raise SystemExit('Attachment does not match a completed job.')
    raw=row[2]
    settings=dict(printer='x1c',sizeMm=size,colors=2,manufacturing=dict(height=height,bottom='#F1EADB',top='#B87333'))
    parts,dims=split(raw,settings)
    for mode in ('ams','no-ams'):
        output=export_parts(parts,mode,dims)[0]
        preview=scenes_for_parts(parts,dims,mode,'x1c')
        verify(output,preview)
        print(mode,'geometry and preview passed at',height,'%')
    for gap in (.4,.5):
        joint=dict(pair='1-2',diameter=4,length=8,clearance=gap,endClearance=.3)
        parts,dims,plans,count=engineer(raw,settings,[joint])
        verify(archive(parts,plans,count,settings),scenes_for_parts(parts,dims,'no-ams','x1c'))
        print('Socket clearance',gap,'mm passed')


def verify(output,preview):
    if max(len(output),len(preview))>MAX_FILE:raise SystemExit('File exceeds download limit.')
    with zipfile.ZipFile(io.BytesIO(output)) as package:
        if package.testzip():raise SystemExit('Invalid package.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database',type=Path)
    parser.add_argument('workflow')
    parser.add_argument('--height',type=float,default=75)
    parser.add_argument('--size',type=float,default=120)
    args=parser.parse_args()
    try:check(args.database,args.workflow,args.height,args.size)
    except Problem as error:raise SystemExit(error.message)
