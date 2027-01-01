# SPDX-License-Identifier: MPL-2.0
"""Offline signature verification and an opt-in, metadata-only release check."""
import hashlib
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from vault import Problem

CHECK_ERROR='Не удалось проверить обновления. Повтори позже.'
RELEASE_PAGE='https://github.com/toneyan001-svg/OLYMPUS-LIMIT/releases'
MAX_METADATA=256*1024


def _version(text):
    if not isinstance(text,str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}',text):
        raise ValueError()
    return tuple(map(int,text.split('.')))


def latest_version():
    """Request only the public stable release. Do not follow redirects or open assets."""
    from limit import VERSION
    try:
        conn=HTTPSConnection('api.github.com',timeout=10)
        try:
            conn.request('GET','/repos/toneyan001-svg/OLYMPUS-LIMIT/releases/latest',
                         headers={'User-Agent':'Olympus-Limit','Accept':'application/vnd.github+json'})
            with conn.getresponse() as response:
                if response.status!=200:
                    raise ValueError()
                body=response.read(MAX_METADATA+1)
        finally:
            conn.close()
        if len(body)>MAX_METADATA:
            raise ValueError()
        release=json.loads(body.decode('utf-8'))
        if release['draft'] is not False or release['prerelease'] is not False:
            raise ValueError()
        tag=release['tag_name']
        if not isinstance(tag,str) or not tag.startswith('v'):
            raise ValueError()
        version=tag[1:]
        numeric=_version(version)
        names={a['name'] for a in release['assets'] if a['state']=='uploaded'}
        exe='OLYMPUS-LIMIT-'+version+'.exe'
        if not {exe,exe+'.sig'}<=names:
            raise ValueError()
        return version if numeric>_version(VERSION) else None
    except Exception:
        raise Problem(CHECK_ERROR) from None

PUBLIC='73505ff96772b74e54717b05206629c8bc18ef9b52d9fbec799457c9102d658d'


def message(version,path):
    with path.open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').digest()
    return b'OLYMPUS LIMIT release v1\x00'+version.encode('ascii')+b'\x00'+digest


def verify_release(filename):
    from limit import VERSION
    try:
        path=Path(filename)
        match=re.fullmatch(r'OLYMPUS-LIMIT-([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})\.exe',path.name)
        if not match or path.is_symlink() or not path.is_file():
            raise ValueError()
        tag=match[1]
        if tuple(map(int,tag.split('.')))<tuple(map(int,VERSION.split('.'))):
            raise ValueError()
        with Path(str(path)+'.sig').open('rb') as f:
            signature=f.read(65)
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(signature,message(tag,path))
        return tag
    except Exception:
        raise Problem('Подпись не подтверждена. Проверь версию, имя файла и соседний файл .sig. Не запускай этот EXE.') from None
