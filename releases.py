# SPDX-License-Identifier: MPL-2.0
"""Offline release verification. Never executes the selected file."""
import hashlib
from pathlib import Path
import re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from vault import Problem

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
