# SPDX-License-Identifier: MPL-2.0
"""Password-portable snapshots. The scheduled worker stores only a DPAPI-wrapped derived key."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import os
import secrets
import shutil
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from history import History
from smart import MAX_BYTES
from vault import MIB,Problem,require

MAGIC=b'OLIMIT01'
BOUND=MAX_BYTES+8*MIB+52
DRIVE='Подключи выбранный диск и проверь свободное место.'
INVALID='Неверный пароль или повреждённая внешняя копия.'
SEPARATE='Выбери папку на другом томе, например на USB-диске.'


def derive(password,salt):
    require(12<=len(password)<=128,'Пароль должен содержать 12–128 символов.')
    return PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=1_200_000).derive(password.encode())


def encrypt(data,cfg):
    nonce=secrets.token_bytes(12)
    head=MAGIC+bytes.fromhex(cfg['salt'])+nonce
    return head+AESGCM(bytes.fromhex(cfg['secret'])).encrypt(nonce,data,head)


def decrypt(data,password):
    require(52<len(data)<=BOUND and data.startswith(MAGIC),INVALID)
    try:
        key=derive(password,data[8:24])
        return AESGCM(key).decrypt(data[24:36],data[36:],data[:36])
    except Exception:
        raise Problem(INVALID) from None


def outside(f,parent,external=False):
    from folders import validate_root
    path=validate_root(parent,f.vault.path,external=external)
    with f.mutex:
        require(not any(path.is_relative_to(Path(r['path'])) for r in f.rules.values()),
                'Выбери место вне защищённых папок.')
    return path


def distinct(path,identity,rec):
    return path.drive.lower()!=Path(rec['path']).drive.lower() and identity[:8]!=rec['identity'][:8]


@contextmanager
def target(f,key,cfg):
    from folders import Guard,pin,root_identity
    path=outside(f,cfg['path'],True)
    guard=Guard(path)
    try:
        guard.dirs[path]=pin(path,True)
        identity=root_identity(guard)
        require(distinct(path,identity,f.rules[key]),SEPARATE)
        require(cfg.get('identity',identity)==identity,DRIVE)
        yield path,identity
    finally:
        guard.close()


def setup(f,key,path,password):
    salt=secrets.token_bytes(16)
    cfg=dict(path=str(path),salt=salt.hex(),secret=derive(password,salt).hex())
    with target(f,key,cfg) as (_,identity):
        cfg['identity']=identity
    return cfg


def write(f,key,cfg,row):
    """Never replace old versions. Verify bytes on disk before recording success."""
    from folders import read_pinned
    with target(f,key,cfg) as (parent,_):
        name='LIMIT-'+time.strftime('%Y%m%d-%H%M%S',time.localtime(row['created']))+'-'+row['uid']+'.limit'
        path=parent/name
        if cfg.get('last')==row['uid'] and path.is_file():
            require(cfg['checksum']==checksum(path),DRIVE)
            return cfg
        raw=f.history.read(key,row['uid'])
        # A power loss after rename but before saving the local receipt leaves
        # a complete version behind. Only recover that exact encrypted snapshot.
        if path.exists():
            require('last' in cfg,DRIVE)
            saved=read_pinned(path,BOUND)
            require(len(saved)>52 and saved[:24]==MAGIC+bytes.fromhex(cfg['salt']),DRIVE)
            try:
                restored=AESGCM(bytes.fromhex(cfg['secret'])).decrypt(saved[24:36],saved[36:],saved[:36])
            except Exception:
                raise Problem(DRIVE) from None
            require(restored==raw,DRIVE)
            return dict(cfg,last=row['uid'],checksum=hashlib.sha256(saved).hexdigest(),saved=int(time.time()))
        data=encrypt(raw,cfg)
        require(shutil.disk_usage(parent).free>=len(data)+16*MIB,DRIVE)
        require(not path.exists(),'Имя внешней копии занято. Выбери другую папку.')
        tmp=parent/('.limit-'+secrets.token_hex(16)+'.tmp')
        out=tmp.open('xb')
        try:
            with out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            require(read_pinned(tmp,BOUND)==data,DRIVE)
            tmp.rename(path)  # Windows fails if the target already exists.
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass  # A disconnected drive can leave an encrypted temporary file.
            raise
        return dict(cfg,last=row['uid'],checksum=hashlib.sha256(data).hexdigest(),saved=int(time.time()))


def checksum(path):
    from folders import read_pinned
    return hashlib.sha256(read_pinned(path,BOUND)).hexdigest()


def restore(f,filename,password,parent):
    from folders import read_pinned,validate_root
    file=Path(filename)
    require(file.suffix.lower()=='.limit' and not os.path.isreserved(file.name),INVALID)
    folder=validate_root(file.parent,f.vault.path,external=True)
    raw=decrypt(read_pinned(folder/file.name,BOUND),password)
    return History.restore_raw(raw,outside(f,parent))
