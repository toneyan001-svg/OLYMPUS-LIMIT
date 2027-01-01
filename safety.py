# SPDX-License-Identifier: MPL-2.0
"""Desktop-only safety options and event history. Nothing is sent over the network."""
from pathlib import Path
import hashlib
import json
import os
import secrets
import shutil
import tempfile
import threading
import time
from history import seal,unseal,History,UNAVAILABLE
from smart import LEVELS,Burst
from vault import Problem,require,MIB
import portable

SETTINGS='Не удалось прочитать настройки центра защиты.'
SMART='Сначала включи умную защиту для этой папки.'
CHECK='Проверь защиту папок'
AUTO='Сначала включи автокопирование.'
GOOD='Проверка пройдена'


def event_candidate(xml,paths):
    from xml.etree import ElementTree
    if len(xml)>65536 or '<!' in xml:
        return None
    data={e.get('Name'):e.text for e in ElementTree.fromstring(xml).findall('.//{*}EventData/{*}Data')}
    if (data.get('ObjectType')=='File' and os.path.normcase(data.get('ObjectName') or '') in paths
            and int(data.get('AccessMask') or '0',0)&0x10116):
        return Path(data.get('ProcessName') or '').name[:96]


def recent_writer(root,examples):
    """Optional correlation only. No policy changes, elevation or broad log collection."""
    if not examples:
        return ''
    try:
        import win32evtlog as ev
        paths={os.path.normcase(str(root/name)) for name in examples}
        query='*[System[(EventID=4663) and TimeCreated[timediff(@SystemTime) <= 12000]]]'
        flags=ev.EvtQueryChannelPath|ev.EvtQueryReverseDirection
        handle=ev.EvtQuery('Security',flags,query)
        for event in ev.EvtNext(handle,64,200):
            name=event_candidate(ev.EvtRender(event,ev.EvtRenderEventXml),paths)
            if name:
                return name
    except Exception:
        return ''
    return ''


class Safety:
    def __init__(self,folders):
        self.f=folders
        self.path=folders.vault.path/'safety.dpapi'
        self.lock=threading.RLock()
        self.background=threading.Lock()
        self.revision=0
        self.report={}
        self.disk={}
        self.due={}
        self.next_check=0
        self.fault=''
        self.state={'options':{},'events':[],'hello':False}
        try:
            if self.path.exists():
                require(not self.path.is_symlink() and self.path.stat().st_size<=4*MIB,SETTINGS)
                state=json.loads(unseal('limit','09','safety',self.path.read_bytes()))
                require(isinstance(state['options'],dict) and isinstance(state['events'],list)
                        and isinstance(state['hello'],bool),SETTINGS)
                self.state=state
        except Exception:
            self.fault=SETTINGS

    def save(self,**changes):
        with self.lock:
            require(not self.fault,SETTINGS)
            state={**self.state,**changes}
            data=seal('limit','09','safety',json.dumps(state,ensure_ascii=True).encode())
            require(len(data)<=4*MIB,SETTINGS)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            try:
                os.replace(tmp.name,self.path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
            self.state=state
            self.revision+=1

    def option(self,key):
        return self.state['options'].get(key,{})

    def update(self,key,**changes):
        with self.lock:
            options={k:v for k,v in self.state['options'].items() if k in self.f.rules}
            require(key in self.f.rules,CHECK)
            options[key]={**self.option(key),**changes}
            self.save(options=options)

    def log(self,key,alert,guard):
        entry=dict(alert,path=str(guard.root)[-768:],blocked=len(guard.files),missed=guard.missed,
                   candidate=recent_writer(guard.root,alert['examples']))
        entry['examples']=[s[-130:] for s in alert['examples'][:4]]
        with self.lock:
            try:
                self.save(events=[entry,*self.state['events'][:199]])
            except Exception:
                self.fault=SETTINGS

    def sensitivity(self,key,level):
        with self.f.mutex:
            require(key in self.f.monitors and level in LEVELS,SMART)
            self.update(key,level=level)
            self.f.monitors[key].burst.level=level

    def sensor(self,key,monitor):
        from folders import read_pinned
        if self.fault:
            return Burst.signal('checks',[])
        mark=self.option(key).get('marker')
        monitor.burst.marker=mark['name'] if mark else None
        def check():
            try:
                if hashlib.sha256(read_pinned(monitor.root/mark['name'],1024)).hexdigest()==mark['digest']:
                    return None
            except Exception:
                return Burst.signal('marker',[mark['name']])
            return Burst.signal('marker',[mark['name']])
        monitor.sensor=check if mark else None
        return check() if mark else None

    def marker(self,key,enable):
        with self.f.mutex:
            m=self.f.monitors.get(key)
            require(m or (not enable and self.option(key).get('marker')),SMART)
            mark=None
            if enable:
                require(not self.option(key).get('marker'),CHECK)
                name='LIMIT-Sensor-'+secrets.token_hex(6)+'.txt'
                raw=b'OLYMPUS LIMIT - integrity marker. Do not edit.\r\n'+secrets.token_hex(32).encode()
                with (m.root/name).open('xb') as out:
                    out.write(raw)
                mark=dict(name=name,digest=hashlib.sha256(raw).hexdigest())
            self.update(key,marker=mark)
            if m:
                self.sensor(key,m)

    def diagnose(self):
        f=self.f
        with f.mutex:
            f.check_changes(True)
            for key,g in f.guards.items():
                if 'ntfs' in f.rules[key]:
                    f._verify_system(key,g)
            rows=f.status()
        latest={}
        try:
            for version in f.history.list():
                latest.setdefault(version['key'],version)
            healthy=shutil.disk_usage(f.vault.path).free>=128*MIB
        except Exception:
            healthy=False
        report={}
        for item in rows:
            key=item['id']
            reason=self.fault or f.warning or self.disk.get(key,'')
            if item['alert'] or item['waiting'] or item['paused'] or item['missed'] or (item['system'] and not item['system_ok']):
                reason=CHECK
            elif not healthy:
                reason=UNAVAILABLE
            elif item['auto']:
                try:
                    f.history.read(key,latest[key]['uid'])
                    reason=reason or item['backup_error']
                except Exception:
                    reason=UNAVAILABLE
            report[key]=(int(time.time()),reason)
        self.report=report
        self.next_check=time.monotonic()+3600
        self.revision+=1
        return report

    def connect(self,key,path,password):
        with self.background:
            require(self.f.wants_backup(self.f.rules.get(key,{})),AUTO)
            cfg=portable.setup(self.f,key,path,password)
            self.f.backup(key)
            self.sync(key,cfg)

    def reconnect(self,key,path):
        """A drive letter can change. Keep the original volume and folder identity."""
        with self.background:
            current=self.option(key).get('disk')
            require(current and current.get('identity') and key in self.f.rules,portable.DRIVE)
            candidate=dict(current,path=str(path))
            # sync checks the existing identity under a directory handle,
            # then persists the new path only after successful verification.
            self.sync(key,candidate)

    def disconnect(self,key):
        with self.background:
            self.update(key,disk=None)
            self.disk.pop(key,None)

    def sync(self,key,cfg):
        with self.f.mutex:
            self.f._source(key)
            require(self.f.wants_backup(self.f.rules[key]),AUTO)
        latest=next((r for r in self.f.history.list() if r['key']==key),None)
        require(latest,UNAVAILABLE)
        result=portable.write(self.f,key,cfg,latest)
        if result!=self.option(key).get('disk'):
            self.update(key,disk=result)
        self.disk.pop(key,None)
        self.due[key]=time.monotonic()+60

    def tick(self,force=False):
        with self.background:
            now=time.monotonic()
            for g in self.f.status():
                if self.f.stop_event.is_set():
                    return
                k=g['id']
                cfg=self.option(k).get('disk')
                if not cfg or (not force and now<self.due.get(k,0)):
                    continue
                try:
                    self.sync(k,cfg)
                except Exception as exc:
                    self.disk[k]=str(exc) if isinstance(exc,Problem) else portable.DRIVE
                    self.due[k]=now+60
                self.revision+=1
            if force or now>=self.next_check or any(g['id'] not in self.report for g in self.f.status()):
                self.diagnose()

    def document(self,key,filename):
        """Read just the selected document, pinned against replacement and links."""
        from folders import pin,close_native,read_pinned,safe_name
        file=Path(filename)
        with self.f.mutex:
            source=self.f._source(key)
            root=source.root
            require(file.is_relative_to(root) and safe_name(file.relative_to(root).as_posix())
                    and file!=root and not any(os.path.isreserved(p) for p in file.relative_to(root).parts),CHECK)
            handles=[]
            try:
                folder=root
                for part in file.relative_to(root).parts[:-1]:
                    folder=folder/part
                    handles.append(pin(folder,True)[0])
                data=read_pinned(file,64*MIB)
            finally:
                for handle in handles:
                    close_native(handle)
        return file,data

    def save_edit(self,key,filename,original,data):
        path=Path(filename)
        require(len(data)<=64*MIB,'Для одного снимка выбери до 64 МиБ файлов.')
        with self.f.copy_lock:
            file,current=self.document(key,path)
            require(current==original,'Файл изменился во время чтения. Повтори операцию.')
            uid='edit-'+hashlib.sha256((key+'|'+os.path.normcase(str(file))).encode()).hexdigest()[:24]
            self.f.history.store(History.prepare(uid,file,{file.name:data}))
            self.f.history_revision+=1
            return uid

    def working_copy(self,key,filename,parent):
        path,data=self.document(key,filename)
        folder=portable.outside(self.f,parent)
        out=Path(tempfile.mkdtemp(prefix='LIMIT-edit-',dir=folder))
        from folders import pin,close_native
        handle=pin(out,True)[0]
        try:
            with (out/path.name).open('xb') as f:
                f.write(data)
            return out
        finally:
            close_native(handle)
