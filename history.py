# SPDX-License-Identifier: MPL-2.0
"""Account-bound snapshot history. Plaintext never enters SQLite."""
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import time
import zipfile
import win32crypt
from smart import MAX_BYTES,Recovery
from vault import Problem,require,MIB

KEEP=5
CAPACITY=1024*MIB
FULL='Недостаточно места для копий. Проверь свободное место и лимит истории в 1 ГиБ.'
BROKEN='Не удалось проверить копию. Попробуй другую версию.'
UNAVAILABLE='История копий недоступна. Проверь профиль Windows и свободное место.'


def seal(key,uid,kind,data):
    label='OLYMPUS LIMIT history 1 '+kind
    context=(key+'|'+uid).encode('ascii')
    packed=win32crypt.CryptProtectData(data,label,context,None,None,1)
    require(unseal(key,uid,kind,packed)==data,BROKEN)
    return packed


def unseal(key,uid,kind,packed):
    try:
        label,data=win32crypt.CryptUnprotectData(packed,(key+'|'+uid).encode('ascii'),None,None,1)
        require(label=='OLYMPUS LIMIT history 1 '+kind,BROKEN)
        return data
    except Exception:
        raise Problem(BROKEN,409) from None


def details(key,uid,packed):
    try:
        meta=json.loads(unseal(key,uid,'info',packed))
        return dict(key=key,uid=uid,path=meta['path'],created=int(meta['created']),
                    count=int(meta['count']),size=int(meta['size']),digest=meta['digest'])
    except Exception:
        raise Problem(BROKEN,409) from None


class History:
    def __init__(self,profile):
        self.path=Path(profile)/'history.sqlite3'

    @contextmanager
    def connect(self,write=False):
        require(not self.path.is_symlink() and not self.path.is_junction(),UNAVAILABLE)
        try:
            db=sqlite3.connect(self.path,timeout=3)
            try:
                db.execute('PRAGMA trusted_schema=OFF')
                db.execute('PRAGMA synchronous=FULL')
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,MAX_BYTES+12*MIB)
                if write:
                    db.execute('CREATE TABLE IF NOT EXISTS copies (seq INTEGER PRIMARY KEY AUTOINCREMENT, '
                               'folder TEXT NOT NULL,uid TEXT UNIQUE NOT NULL,info BLOB NOT NULL,body BLOB NOT NULL)')
                    db.execute('BEGIN IMMEDIATE')
                with db:
                    yield db
            finally:
                db.close()
        except sqlite3.Error:
            raise Problem(UNAVAILABLE,503) from None

    def list(self):
        if not self.path.exists():
            return []
        result=[]
        with self.connect() as db:
            for key,uid,info in db.execute('SELECT folder,uid,info FROM copies ORDER BY seq DESC'):
                try:
                    result.append(details(key,uid,info))
                except Problem:
                    result.append(dict(key=key,uid=uid,path='',created=0,count=0,size=0,broken=True))
        return result

    @staticmethod
    def prepare(key,path,files):
        raw=Recovery.pack(files)
        require(len(raw)<=MAX_BYTES+8*MIB,FULL)
        uid=secrets.token_hex(16)
        meta=dict(path=str(path),created=int(time.time()),count=len(files),
                  size=sum(map(len,files.values())),digest=hashlib.sha256(raw).hexdigest())
        info=seal(key,uid,'info',json.dumps(meta,ensure_ascii=True).encode())
        body=seal(key,uid,'zip',raw)
        return key,uid,info,body,meta

    def store(self,prepared):
        key,uid,info,body,meta=prepared
        with self.connect(True) as db:
            old=db.execute('SELECT seq,uid,info FROM copies WHERE folder=? ORDER BY seq',(key,)).fetchall()
            if old:
                _,last,previous=old[-1]
                if details(key,last,previous)['digest']==meta['digest']:
                    # Never treat a corrupt last copy as a successful backup.
                    self.checked(db,key,last)
                    return False
            # Keep the first point and only rotate the oldest rolling points.
            # A failed insert or verification rolls back the entire transaction.
            if len(old)>=KEEP:
                db.executemany('DELETE FROM copies WHERE seq=?',[(x[0],) for x in old[1:len(old)-KEEP+2]])
            used=db.execute('SELECT COALESCE(SUM(length(body)+length(info)),0) FROM copies').fetchone()[0]
            require(used+len(info)+len(body)<=CAPACITY and
                    shutil.disk_usage(self.path.parent).free>=2*len(body)+128*MIB,FULL)
            db.execute('INSERT INTO copies(folder,uid,info,body) VALUES(?,?,?,?)',(key,uid,info,body))
            self.checked(db,key,uid)
        return True

    @staticmethod
    def checked(db,key,uid):
        row=db.execute('SELECT info,body FROM copies WHERE folder=? AND uid=?',(key,uid)).fetchone()
        require(row,BROKEN,404)
        meta=details(key,uid,row[0])
        raw=unseal(key,uid,'zip',row[1])
        require(hashlib.sha256(raw).hexdigest()==meta['digest'],BROKEN)
        History.validate(raw,meta)
        return raw

    @staticmethod
    def validate(raw,meta=None):
        from folders import safe_name
        require(len(raw)<=MAX_BYTES+8*MIB,BROKEN)
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names=set()
                for f in z.infolist():
                    name=f.filename
                    require(f.orig_filename==name and len(name)<=32767 and safe_name(name) and name.casefold() not in names and
                            not any(os.path.isreserved(part) for part in name.split('/')) and
                            f.compress_type==zipfile.ZIP_STORED and f.compress_size==f.file_size and not f.is_dir(),BROKEN)
                    names.add(name.casefold())
                size=sum(f.file_size for f in z.infolist())
                require(0<len(names)<=2000 and size<=MAX_BYTES and not z.testzip(),BROKEN)
                if meta:
                    require(len(names)==meta['count'] and size==meta['size'],BROKEN)
        except (zipfile.BadZipFile,ValueError,RuntimeError):
            raise Problem(BROKEN,409) from None

    def read(self,key,uid):
        require(self.path.is_file(),BROKEN)
        with self.connect() as db:
            return self.checked(db,key,uid)

    def delete(self,key,uid):
        require(self.path.is_file(),BROKEN)
        with self.connect(True) as db:
            require(db.execute('DELETE FROM copies WHERE folder=? AND uid=?',(key,uid)).rowcount==1,BROKEN)

    def restore(self,key,uid,parent):
        """Unpack into a brand-new folder. Never overlay the protected tree."""
        return self.restore_raw(self.read(key,uid),parent)

    @staticmethod
    def restore_raw(raw,parent):
        History.validate(raw)
        root=Path(tempfile.mkdtemp(prefix='LIMIT-'+time.strftime('%Y%m%d-%H%M%S')+'-',dir=parent))
        from folders import pin,close_native
        handles={}
        try:
            handles[root]=pin(root,True)[0]
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for f in z.infolist():
                    directory=root
                    parts=f.filename.split('/')
                    for part in parts[:-1]:
                        directory=directory/part
                        if directory not in handles:
                            directory.mkdir()
                            handles[directory]=pin(directory,True)[0]
                    with (directory/parts[-1]).open('xb') as out:
                        out.write(z.read(f))
            return root
        except Exception:
            raise Problem('Восстановление не завершено. Проверь свободное место. Исходные файлы не изменены.') from None
        finally:
            for handle in handles.values():
                close_native(handle)
