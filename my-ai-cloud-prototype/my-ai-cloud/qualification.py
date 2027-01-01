"""Read-only qualification evidence. Never launch detected applications.

Only fixed OS package records are consulted. No user paths, app command lines,
credentials, scripts, project files, installer recipes, or execution grants.
An installation version is not a verified functional workflow.
"""
from pathlib import Path
import os
import re
import subprocess
import sys

SOURCES = frozenset(('windows-registry','rpm','dpkg'))
# Deliberately reject URLs, paths, HTML, whitespace and arbitrary display text.
VERSION = re.compile(r'[vV]?[0-9][A-Za-z0-9.+:~_-]{0,79}\Z')
PACKAGES = {
    'ollama': ('ollama','ollama-base'),
    'blender': ('blender',),
    'openscad': ('openscad',),
    'freecad': ('freecad','freecad-python3'),
    'ffmpeg': ('ffmpeg','ffmpeg-free'),
    'libreoffice': ('libreoffice-core',),
    'prusa': ('prusa-slicer','prusaslicer'),
    'orca': ('orca-slicer',),
    'bambu': ('bambu-studio',),
    'meshlab': ('meshlab',),
    'cura': ('cura',),
    'obs': ('obs-studio',),
    'audacity': ('audacity',),
    'kdenlive': ('kdenlive',),
    'shotcut': ('shotcut',),
    'gimp': ('gimp',),
    'krita': ('krita',),
    'inkscape': ('inkscape',),
    'kicad': ('kicad',),
    'arduino': ('arduino','arduino-ide'),
    'arduinocli': ('arduino-cli',),
    'lmms': ('lmms',),
}

def sanitize_evidence(value):
    if not isinstance(value,dict):
        return None
    version, source = value.get('version'),value.get('source')
    if not isinstance(version,str) or not VERSION.fullmatch(version):
        return None
    if not isinstance(source,str) or source not in SOURCES:
        return None
    return dict(version=version,source=source)

def parse_rows(raw, source, requested):
    """Package manager may return missing package diagnostics and nonzero exit."""
    if not isinstance(raw,str) or len(raw)>65536 or source not in ('rpm','dpkg'):
        return {}
    wanted = {pkg for tool in requested for pkg in PACKAGES.get(tool,())}
    observations = {}
    for line in raw.splitlines():
        items = line.split('\t')
        if source=='dpkg':
            if len(items)!=3 or items[2].strip()!='ii':
                continue
            package,version,_ = items
            package=package.split(':',1)[0]
        else:
            if len(items)!=2:continue
            package,version=items
        if package not in wanted:continue
        record = sanitize_evidence(dict(version=version,source=source))
        if record:
            observations.setdefault(package,set()).add(record['version'])
    result={}
    for tool in requested:
        versions={v for pkg in PACKAGES.get(tool,()) for v in observations.get(pkg,())}
        if len(versions)==1:
            result[tool]=dict(version=next(iter(versions)),source=source)
    return result

def installed_versions(detected):
    if not sys.platform.startswith('linux') or os.name=='nt':
        return {}
    requested = set(detected) & PACKAGES.keys()
    packages = sorted({pkg for tool in requested for pkg in PACKAGES[tool]})
    if not packages:return {}
    # One bounded read-only package query, without a shell, custom executable,
    # package installation, or network fetch. Missing metadata is inconclusive.
    choices = (
        ('dpkg', '/usr/bin/dpkg-query', ['-W','-f=${binary:Package}\\t${Version}\\t${db:Status-Abbrev}\\n']),
        ('rpm', '/usr/bin/rpm', ['-q','--qf','%{NAME}\\t%{VERSION}-%{RELEASE}\\n']),
    )
    for source, exe, flags in choices:
        if not Path(exe).is_file():continue
        try:
            reply = subprocess.run([exe,*flags,*packages],stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,timeout=4,check=False,text=True,encoding='utf-8',
                errors='replace',env=dict(os.environ,LC_ALL='C'))
            result = parse_rows(reply.stdout,source,requested)
        except (ValueError,OSError,subprocess.TimeoutExpired):
            continue
        if result:return result
    return {}
