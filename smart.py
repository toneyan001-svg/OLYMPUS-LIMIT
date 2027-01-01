# SPDX-License-Identifier: MPL-2.0
"""Local encrypted recovery points and change detection for explicitly chosen folders."""
from collections import deque
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import zipfile

import win32crypt
import win32event
import win32file
from vault import MIB, Problem, require

INTERVAL=10
MAX_BYTES=64*MIB
LEVELS={'high':(2,3,7),'normal':(3,5,12),'low':(6,10,24)}
REASONS={
    'marker':'Контрольный файл изменён или удалён',
    'manual':'Запрет записи включён вручную',
    'removed':'Массовое удаление или переименование',
    'empty':'Несколько файлов обнулены',
    'changes':'Массовое изменение файлов',
    'slow':'Серия изменений за минуту',
    'shrink':'Несколько файлов резко уменьшились',
    'loss':'В небольшой папке исчезли или опустели все документы',
    'checks':'Неполная проверка папки',
    'copy':'Не удалось проверить резервную копию',
}


class Burst:
    """Count distinct, previously present paths. Repeated saves do not inflate counts."""
    def __init__(self,index,level='normal'):
        self.level=level
        self.index=index
        self.events=deque()
        self.transient={}
        self.loss=None

    @staticmethod
    def signal(why,paths):
        return dict(reason=why,count=len(paths),examples=sorted(paths)[:4],ts=int(time.time()))

    def observe(self,current,now):
        added=current.keys()-self.index.keys()
        for k in added:
            if k.rsplit('/',1)[-1].startswith(('~$','.~lock.')) or k.lower().endswith(('.tmp','.swp')):
                self.transient[k]=now
        self.transient={k:v for k,v in self.transient.items() if now-v<10}
        before={k:v for k,v in self.index.items() if k not in self.transient}
        removed=before.keys()-current.keys()
        changed={k for k in before.keys() & current.keys() if before[k]!=current[k]}
        emptied={k for k in changed if before[k][0] and not current[k][0]}
        shrunk={k for k in changed if before[k][0]>=4096 and current[k][0]*5<=before[k][0]}
        self.transient={k:v for k,v in self.transient.items() if k in current}
        self.index=current
        # Ignore short gaps in replace-on-save operations. A surviving non-empty
        # document also prevents a rename from looking like a complete loss.
        live=any(v[0] and k!=getattr(self,"marker",None) and k not in self.transient for k,v in current.items())
        if live:
            self.loss=None
        elif self.loss:
            if now-self.loss[0]>=2:
                return self.signal('loss',self.loss[1])
        else:
            lost={k for k in removed|emptied if before[k][0]}
            if 0<len(lost)<=2:
                self.loss=(now,lost)
        while self.events and now-self.events[0][0]>=60:
            self.events.popleft()
        if removed or changed:
            self.events.append((now,removed,emptied,removed|changed,shrunk))
        loss,fast,slow=LEVELS[self.level]
        for i,why,threshold,seconds in ((1,'removed',loss,INTERVAL),(2,'empty',loss,INTERVAL),
                (4,'shrink',loss,INTERVAL),(3,'changes',fast,INTERVAL),(3,'slow',slow,60)):
            paths=set()
            for entry in reversed(self.events):
                if now-entry[0]>=seconds:
                    break
                paths.update(entry[i])
                if len(paths)>=threshold:
                    return self.signal(why,paths)
        return None


class Recovery:
    """One user-bound restore point, replaced only by a deliberate, successful refresh."""
    def __init__(self,directory,key):
        require(re.fullmatch('[0-9a-f]{24}',key) is not None)
        self.path=Path(directory)/('recovery-'+key+'.dpapi')
        self.context=hashlib.sha256(('OLYMPUS LIMIT recovery 1|'+os.path.normcase(str(self.path))).encode()).digest()
        self.label='OLYMPUS LIMIT recovery 1'

    def _write(self,data):
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent,prefix='recovery-',suffix='.partial',delete=False) as f:
                tmp=Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    @staticmethod
    def pack(files):
        from folders import safe_name
        require(files and len(files)<=2000 and sum(map(len,files.values()))<=MAX_BYTES,
                'Для одного снимка выбери до 64 МиБ файлов.')
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_STORED) as z:
            for name,data in sorted(files.items()):
                require(safe_name(name),'Недопустимое имя в папке.')
                z.writestr(zipfile.ZipInfo(name),data)
        return out.getvalue()

    def save(self,files):
        raw=self.pack(files)
        wrapped=win32crypt.CryptProtectData(raw,self.label,self.context,None,None,1)
        require(len(wrapped)<=MAX_BYTES+8*MIB,'Снимок отменён. Закрой занятые файлы, исключи ссылки и проверь доступ ко всем папкам.')
        require(win32crypt.CryptUnprotectData(wrapped,self.context,None,None,1)==(self.label,raw),
                'Ошибка проверки снимка.')
        self._write(wrapped)

    def read(self):
        from folders import safe_name
        try:
            if self.path.is_symlink() or self.path.stat().st_size>MAX_BYTES+8*MIB:
                raise ValueError()
            desc,raw=win32crypt.CryptUnprotectData(self.path.read_bytes(),self.context,None,None,1)
            if desc!=self.label:
                raise ValueError()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                entries=z.infolist()
                if not 1<=len(entries)<=2000 or sum(x.file_size for x in entries)>MAX_BYTES:
                    raise ValueError()
                if not all(safe_name(x.filename) and x.compress_type==zipfile.ZIP_STORED for x in entries) or z.testzip():
                    raise ValueError()
            return raw
        except Exception:
            raise Problem(REASONS['copy'],409) from None

    def export(self,destination):
        data=self.read()
        try:
            with Path(destination).open('xb') as f:
                f.write(data)
        except FileExistsError:
            raise Problem('Выбери новое имя файла.') from None

    def checkpoint(self,index=None):
        # Keep the last good index separate from the original, immutable copy.
        path=self.path.with_suffix('.index')
        if index is not None:
            data=json.dumps(index,ensure_ascii=True,separators=(',',':')).encode()
            wrapped=win32crypt.CryptProtectData(data,self.label+' index',self.context,None,None,1)
            tmp=None
            try:
                with tempfile.NamedTemporaryFile(dir=path.parent,prefix='index-',suffix='.partial',delete=False) as f:
                    tmp=Path(f.name)
                    f.write(wrapped)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp,path)
            finally:
                if tmp:
                    tmp.unlink(missing_ok=True)
            return
        if path.is_symlink() or path.stat().st_size>8*MIB:
            raise ValueError()
        desc,data=win32crypt.CryptUnprotectData(path.read_bytes(),self.context,None,None,1)
        if desc!=self.label+' index':
            raise ValueError()
        return {name:tuple(v) for name,v in json.loads(data).items()}

    def discard(self):
        # Only application-owned, key-specific files. Never remove originals.
        self.path.with_suffix('.index').unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)


class Monitor:
    """Keep the root pinned and query metadata on notification, with a periodic fallback."""
    def __init__(self,guard):
        self.guard=guard
        self.root=guard.root
        self.checked=0
        self.next_poll=0
        self.event=None
        self.burst=None
        self.last_change=0
        try:
            self.event=win32file.FindFirstChangeNotification(str(self.root),True,0x1b)
        except Exception:
            pass

    def detach(self):
        if self.event is not None:
            try:
                win32file.FindCloseChangeNotification(self.event)
            except Exception:
                pass
            self.event=None
        return self.guard

    def close(self):
        self.detach().close()

    def index(self):
        from folders import pin, close_native, MAX_FILES,MAX_DIRS,REPARSE
        entries={}
        stack=[self.root]
        pins=[]
        try:
            while stack:
                folder=stack.pop()
                with os.scandir(folder) as children:
                    for item in children:
                        path=Path(item.path)
                        info=item.stat(follow_symlinks=False)
                        if info.st_file_attributes & (REPARSE|0x1000):
                            raise OSError('Unsupported link')
                        if stat.S_ISDIR(info.st_mode):
                            if len(pins)+1>=MAX_DIRS:
                                raise OSError('Directory limit')
                            pins.append(pin(path,True)[0])
                            stack.append(path)
                        else:
                            if not stat.S_ISREG(info.st_mode) or len(entries)>=MAX_FILES:
                                raise OSError('Unsupported file or count')
                            name=path.relative_to(self.root).as_posix()
                            entries[name]=(info.st_size,info.st_mtime_ns,info.st_birthtime_ns)
            self.checked=int(time.time())
            return entries
        finally:
            for handle in pins:
                close_native(handle)

    def start(self,previous=None,level="normal"):
        now=time.monotonic()
        current=self.index()
        self.burst=Burst(current if previous is None else previous,level)
        self.sensor=None
        self.next_poll=now+3
        return self.burst.observe(current,now)

    def poll(self,force=False):
        now=time.monotonic()
        ready=force or now>=self.next_poll or (self.burst.loss and now-self.burst.loss[0]>=2)
        if self.event is not None:
            try:
                if win32event.WaitForSingleObject(self.event,0)==win32event.WAIT_OBJECT_0:
                    ready=True
                    win32file.FindNextChangeNotification(self.event)
            except Exception:
                self.detach()
                ready=True
        if not ready:
            return
        self.next_poll=now+(3 if self.event is not None else .5)
        try:
            current=self.index()
        except FileNotFoundError:
            # A normal atomic save can race a listing. Retry with a fresh enumeration.
            current=self.index()
        if self.sensor:
            alert=self.sensor()
            if alert:
                return alert
        if current!=self.burst.index:
            self.last_change=now
        return self.burst.observe(current,now)
