"""Bounded, exact-commit Linux agent source archives. No runtime state or secrets."""
import ast
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import zipfile

SHA = re.compile(r'[a-f0-9]{40}')
DIGEST = re.compile(r'[a-f0-9]{64}')
MAX_ARCHIVE = 4 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
PREFIX = 'my-ai-cloud-prototype/'
REQUIRED = {'my-ai-cloud/linux_agent.py','my-ai-cloud/linux_ota.py','my-ai-cloud/linux_release.py',
            'my-ai-cloud/laptop.py','my-ai-cloud/tests/test_linux_agent.py','local-bridge/bridge.py'}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def allowed(name):
    parts=PurePosixPath(name).parts
    if '\\' in name or ':' in name or name.startswith('/') or '..' in parts or '/'.join(parts)!=name:
        return False
    if len(parts)==2 and parts[0] in ('my-ai-cloud','local-bridge'):
        return bool(re.fullmatch(r'[a-z][a-z0-9_]*\.py',parts[1]))
    return len(parts)==3 and parts[:2]==('my-ai-cloud','tests') and bool(re.fullmatch(r'test_[a-z0-9_]+\.py',parts[2]))


def version(files):
    for stmt in ast.parse(files['my-ai-cloud/linux_agent.py']).body:
        if isinstance(stmt,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='VERSION' for x in stmt.targets):
            value=ast.literal_eval(stmt.value)
            if type(value) is str and re.fullmatch(r'\d+\.\d+\.\d+',value):return value
    raise ValueError('Invalid agent source version')


def make_archive(commit, files):
    if not SHA.fullmatch(commit) or not REQUIRED.issubset(files) or len(files)>400 or any(not allowed(n) for n in files):
        raise ValueError('Invalid Linux release tree')
    if sum(map(len,files.values()))>MAX_EXPANDED or any(len(b)>2*1024*1024 for b in files.values()):
        raise ValueError('Linux release too large')
    manifest=dict(schema=1,commit=commit,version=version(files),files={n:digest(b) for n,b in sorted(files.items())})
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name,raw in sorted(dict(files,**{'release.json':json.dumps(manifest,sort_keys=True).encode()}).items()):
            info=zipfile.ZipInfo(name,(1980,1,1,0,0,0));info.external_attr=0o100600<<16
            z.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED)
    raw=out.getvalue()
    if len(raw)>MAX_ARCHIVE:raise ValueError('Linux release too large')
    return raw


def _read_archive(raw, commit, sha):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_ARCHIVE or not SHA.fullmatch(commit) or not DIGEST.fullmatch(sha) or digest(raw)!=sha:
        raise ValueError('Linux release digest mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries=z.infolist()
        names={i.filename for i in entries}
        if len(names)!=len(entries) or len(entries)>401 or 'release.json' not in names or not REQUIRED.issubset(names):
            raise ValueError('Incomplete or duplicate Linux release')
        if any(i.is_dir() or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG) or i.file_size>2*1024*1024 or
               i.filename!='release.json' and not allowed(i.filename) for i in entries) or sum(i.file_size for i in entries)>MAX_EXPANDED:
            raise ValueError('Unsafe Linux release paths or size')
        manifest=json.loads(z.read('release.json'))
        files={name:z.read(name) for name in names-{'release.json'}}
    if manifest!=dict(schema=1,commit=commit,version=version(files),files={n:digest(b) for n,b in files.items()}):
        raise ValueError('Linux release manifest mismatch')
    return manifest,files


def read_archive(raw,commit,sha):
    try:return _read_archive(raw,commit,sha)
    except (zipfile.BadZipFile,RuntimeError,KeyError,TypeError,SyntaxError,UnicodeError,AttributeError) as exc:
        raise ValueError('Malformed Linux release archive') from exc


def from_git(repo, commit):
    """Read committed blobs only, not the coordinator's mutable config/state."""
    if not SHA.fullmatch(commit):raise ValueError('Invalid revision')
    data=subprocess.run(['git','archive','--format=zip',commit,PREFIX+'my-ai-cloud',PREFIX+'local-bridge'],
                        cwd=repo,check=True,capture_output=True,timeout=30).stdout
    if len(data)>32*1024*1024:raise ValueError('Source archive unexpectedly large')
    files={}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for entry in z.infolist():
            if not entry.filename.startswith(PREFIX) or entry.is_dir():continue
            name=entry.filename[len(PREFIX):]
            if allowed(name):
                if stat.S_IFMT(entry.external_attr>>16) not in (0,stat.S_IFREG) or entry.file_size>2*1024*1024:
                    raise ValueError('Nonregular committed source')
                files[name]=z.read(entry)
    return make_archive(commit,files)
