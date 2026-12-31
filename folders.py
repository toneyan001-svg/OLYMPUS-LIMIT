"""Read-only Windows handles and explicit, bounded snapshots for user-selected folders."""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path, PurePosixPath
import io
import msvcrt
import os
import secrets
import threading
import time
import zipfile
from rules import RuleBook, MAX_RULES
from smart import Monitor, Recovery
import ntfs
from vault import Problem, require, verify, log, sha, capacity, rows, MIB

kernel=ct.WinDLL('kernel32',use_last_error=True)
def win(name,result,*args):
    f=getattr(kernel,name)
    f.argtypes=args
    f.restype=result
    return f

open_native=win('CreateFileW',wt.HANDLE,wt.LPCWSTR,wt.DWORD,wt.DWORD,wt.LPVOID,wt.DWORD,wt.DWORD,wt.HANDLE)
close_native=win('CloseHandle',wt.BOOL,wt.HANDLE)
drive_type=win('GetDriveTypeW',wt.UINT,wt.LPCWSTR)
class FileInfo(ct.Structure):
    _fields_=[('attrs',wt.DWORD),('created',wt.FILETIME),('access',wt.FILETIME),('modified',wt.FILETIME),
              ('volume',wt.DWORD),('size_hi',wt.DWORD),('size_lo',wt.DWORD),('links',wt.DWORD),
              ('index_hi',wt.DWORD),('index_lo',wt.DWORD)]
get_info=win('GetFileInformationByHandle',wt.BOOL,wt.HANDLE,ct.POINTER(FileInfo))
INVALID=ct.c_void_p(-1).value
REPARSE=0x400
MAX_FILES,MAX_DIRS,MAX_SNAPSHOT=2000,300,64*MIB

def pin(path,directory):
    # FILE_SHARE_READ for files. No FILE_SHARE_DELETE on the directory itself.
    h=open_native(str(path),0x80000000,3 if directory else 1,None,3,0x00200000|0x02000000,None)
    if h==INVALID:
        raise ct.WinError(ct.get_last_error())
    try:
        info=FileInfo()
        if not get_info(h,ct.byref(info)):
            raise ct.WinError(ct.get_last_error())
        if info.attrs & (REPARSE|0x1000) or bool(info.attrs & 0x10)!=directory or (not directory and info.links!=1):
            raise OSError('Unsupported link, offline item or type')
        return h, (info.size_hi<<32)+info.size_lo
    except BaseException:
        close_native(h)
        raise

def root_identity(g):
    info=FileInfo()
    if not get_info(g.dirs[g.root][0],ct.byref(info)):
        raise ct.WinError(ct.get_last_error())
    require(info.index_hi or info.index_lo,'Диск не поддерживает проверку идентификатора папки.')
    return ''.join(f'{v:08x}' for v in (info.volume,info.index_hi,info.index_lo,
                                        info.created.dwHighDateTime,info.created.dwLowDateTime))

def validate_root(value,private):
    require(value,'Папка не выбрана.')
    path=Path(value)
    require(path.is_absolute() and len(path.drive)==2 and path.drive[1]==':' and len(path.parts)>1
            and not any(x in ('.','..') or ':' in x for x in path.parts[1:])
            and drive_type(path.anchor)==3, 'Выбери отдельную папку на локальном диске.')
    # Check each ancestor before walking. Never traverse junctions, symlinks or network roots.
    for parent in reversed([path,*path.parents][:-1]):
        require(not (parent.lstat().st_file_attributes & REPARSE),'Точки повторного анализа и облачные ссылки не поддерживаются.')
    path=path.resolve(strict=True)
    require(path.is_dir() and path.parent!=path and len(path.drive)==2,'Нужна локальная папка.')
    forbidden=[Path(os.environ[k]).resolve() for k in ('SystemRoot','ProgramFiles','ProgramFiles(x86)','ProgramData','LOCALAPPDATA','APPDATA') if k in os.environ]
    forbidden.extend([private.resolve(),Path.home().resolve()])
    for p in forbidden:
        require(not (path==p or p.is_relative_to(path) or (p!=Path.home().resolve() and path.is_relative_to(p))),
                'Системные папки, весь профиль и каталог LIMIT выбирать нельзя.')
    return path

class Guard:
    def __init__(self,root):
        self.root=root
        self.dirs={}
        self.files={}
        self.issues=[]
        self.missed=0
        self.checked=0
        self.since=int(time.time())

    def close(self):
        for handle,_ in self.files.values():
            close_native(handle)
        for handle,_ in self.dirs.values():
            close_native(handle)
        self.files.clear()
        self.dirs.clear()

    def issue(self,path,reason):
        self.missed+=1
        if len(self.issues)<6:
            self.issues.append(str(path.relative_to(self.root))+' — '+reason)

    def scan(self):
        self.issues=[]
        self.missed=0
        stack=[self.root]
        discovered=0
        while stack:
            folder=stack.pop()
            try:
                if folder not in self.dirs:
                    if len(self.dirs)>=MAX_DIRS:
                        self.issue(folder,'предел числа папок')
                        break
                    self.dirs[folder]=pin(folder,True)
                with os.scandir(folder) as entries:
                    for item in entries:
                        discovered+=1
                        if discovered>MAX_FILES+MAX_DIRS:
                            self.issue(folder,'достигнут предел обхода')
                            stack.clear()
                            break
                        f=Path(item.path)
                        try:
                            if item.stat(follow_symlinks=False).st_file_attributes & REPARSE:
                                self.issue(f,'ссылка или облачный файл')
                            elif item.is_dir(follow_symlinks=False):
                                stack.append(f)
                            elif f not in self.files:
                                if len(self.files)>=MAX_FILES:
                                    self.issue(f,'предел числа файлов')
                                    stack.clear()
                                    break
                                self.files[f]=pin(f,False)
                        except OSError:
                            self.issue(f,'занят, недоступен или является ссылкой')
            except OSError:
                self.issue(folder,'нет доступа к папке')
        self.checked=int(time.time())

    def status(self):
        return dict(path=str(self.root),files=len(self.files),folders=len(self.dirs),issues=list(self.issues),
                    missed=self.missed,since=self.since,checked=self.checked)

    def capture(self):
        require(not self.missed,'Снимок отменён. Закрой занятые файлы, исключи ссылки и проверь доступ ко всем папкам.',409)
        require(self.files,'В папке нет доступных файлов.')
        total=sum(n for h,n in self.files.values())
        require(total<=MAX_SNAPSHOT,'Для одного снимка выбери до 64 МиБ файлов.')
        result={}
        for f in list(self.files):
            rel=f.relative_to(self.root).as_posix()
            require(safe_name(rel),'Недопустимое имя в папке.')
            handle,n=self.files.pop(f)
            try:
                fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
            except BaseException:
                close_native(handle)
                raise
            with os.fdopen(fd,'rb') as stream:
                data=stream.read(n+1)
            require(len(data)==n,'Файл изменился во время чтения. Повтори операцию.',409)
            result[rel]=data
        return result

def safe_name(name):
    path=PurePosixPath(name)
    return (bool(name) and not path.is_absolute() and name==path.as_posix() and '..' not in path.parts
            and not any(c in name for c in ('\\',':','\0')) and all(part.rstrip(' .')==part for part in path.parts))

@contextmanager
def opened(root):
    g=Guard(root)
    try:
        g.scan()
        yield g
    finally:
        g.close()

def verify_snapshots(c):
    for shot in c.execute('SELECT * FROM snapshots'):
        count=size=0
        for row in c.execute('SELECT rel,data,digest FROM snapfiles WHERE snapshot=?',(shot['id'],)):
            require(safe_name(row['rel']) and sha(row['data'])==row['digest'],'Снимок повреждён.',409)
            count+=1
            size+=len(row['data'])
        require((count,size)==(shot['count'],shot['total']),'Неполный снимок папки.',409)

class FolderService:
    def __init__(self,vault,picker=None,*,persistent=False):
        self.vault=vault
        self.pick=picker
        self.guards={}
        self.monitors={}
        self.mutex=threading.RLock()
        self.stop_event=threading.Event()
        self.worker=None
        self.book=RuleBook(vault.path) if persistent else None
        self.warning=''
        self.rules={}
        self.waiting={}
        # Pauses are deliberately session-only. Restart always retries.
        self.paused={}
        if self.book:
            try:
                self.rules=self.book.read()
            except Problem as e:
                self.warning=str(e)
            if self.rules:
                self.restore()
                self.start_watcher()

    def start_watcher(self):
        if not self.worker:
            worker=threading.Thread(target=self.watch,name='LIMIT folder coverage',daemon=True)
            worker.start()
            self.worker=worker

    def save_rules(self,records):
        require(not self.warning,self.warning)
        if self.book:
            self.book.write(records)
        self.rules=records

    def _point(self,key):
        return Recovery(self.vault.path,key)

    @staticmethod
    def _failure(reason):
        return dict(reason=reason,count=0,examples=[],ts=int(time.time()))

    def _arm(self,key,guard,*,new=False):
        point=self._point(key)
        monitor=Monitor(guard)
        try:
            if new:
                # Capture through separately pinned handles so any strict rule
                # remains active until the recovery point and policy are durable.
                first=monitor.index()
                with opened(guard.root) as frozen:
                    require(root_identity(frozen)==root_identity(guard),'Папка изменилась. Выбери её ещё раз.')
                    point.save(frozen.capture())
                point.checkpoint(first)
                previous=first
            else:
                point.read()
                previous=point.checkpoint()
            alert=monitor.start(previous)
            self.monitors[key]=monitor
            return alert
        except BaseException:
            monitor.detach()
            raise

    def smart_local(self,selection):
        require(self.book is not None and self.pick is not None,'Выбор папки доступен в настольной версии.')
        chosen,identity=selection
        path=validate_root(chosen,self.vault.path)
        with self.mutex:
            self._room(path)
            guard=Guard(path)
            key=secrets.token_hex(12)
            try:
                guard.dirs[path]=pin(path,True)
                require(root_identity(guard)==identity,'Папка изменилась. Выбери её ещё раз.')
                alert=self._arm(key,guard,new=True)
                record=dict(path=str(path),identity=identity,quick=True,smart=True)
                self.start_watcher()
                self.save_rules({**self.rules,key:record})
            except BaseException:
                if key in self.monitors:
                    self.monitors.pop(key).detach()
                guard.close()
                self._point(key).discard()
                raise
            if alert:
                self._trip(key,alert)
            return key

    def system_local(self,selection):
        """Create a new user-confirmed NTFS rule from a native selection only."""
        require(self.book is not None and self.pick is not None,'Выбор папки доступен в настольной версии.')
        path,identity=selection
        path=validate_root(path,self.vault.path)
        with self.mutex:
            self._room(path)
            key=secrets.token_hex(12)
            self._enable_system(key,dict(path=str(path),identity=identity,quick=True))
            return key

    def _enable_system(self,key,record):
        require(self.book and record.get('quick') and not record.get('smart') and 'ntfs' not in record)
        path=validate_root(record['path'],self.vault.path)
        original=self.rules
        guard=Guard(path)
        try:
            guard.dirs[path]=pin(path,True)
            require(root_identity(guard)==record['identity'],'Папка изменилась. Выбери её ещё раз.')
            guard.scan()
            undo=ntfs.prepare(guard)
            self.start_watcher()
            # Durably record exactly what will change before applying Windows permissions.
            self.save_rules({**original,key:{**record,'ntfs':undo}})
            try:
                ntfs.apply(guard,undo)
                self.save_rules({**original,key:{**record,'ntfs':{**undo,'phase':'active'}}})
            except BaseException:
                try:
                    ntfs.remove(guard,undo)
                    self.save_rules(original)
                except Exception:
                    self.waiting[key]=ntfs.PARTIAL
                    if key in self.guards:
                        self.waiting.pop(key,None)
                        self.guards[key].issue(path,ntfs.PARTIAL)
                    raise Problem(ntfs.PARTIAL) from None
                raise
            previous=self.guards.get(key)
            self.guards[key]=guard
            if previous:
                previous.close()
        except BaseException as exc:
            guard.close()
            if isinstance(exc,Problem) or not isinstance(exc,Exception):
                raise
            raise Problem(ntfs.UNSUPPORTED) from None

    def _disable_system(self,key,*,forget):
        record=self.rules[key]
        require(key in self.guards,ntfs.CHANGED)
        g=self.guards[key]
        require(root_identity(g)==record['identity'],ntfs.CHANGED)
        undo=record['ntfs']
        # Always leave an actionable record until removal and verification succeed.
        self.save_rules({**self.rules,key:{**record,'ntfs':{**undo,'phase':'removing'}}})
        try:
            ntfs.remove(g,undo)
            new=dict(self.rules)
            if forget:
                del new[key]
            else:
                new[key]={k:v for k,v in record.items() if k!='ntfs'}
            self.save_rules(new)
        except Exception as exc:
            g.issue(g.root,ntfs.PARTIAL)
            if isinstance(exc,Problem):
                raise
            raise Problem(ntfs.PARTIAL) from None
        if forget:
            self.guards.pop(key).close()
        return record['path']

    def _verify_system(self,key,g):
        rec=self.rules[key].get('ntfs')
        if rec and (rec['phase']!='active' or not ntfs.verified(g,rec)):
            g.issue(g.root,ntfs.UNVERIFIED)

    def _convert(self,key):
        # Hold the original locks until both the recovery point and new rule are durable.
        require(key in self.guards and not self.rules[key].get('smart'),'Проверь защиту папок')
        old=self.guards[key]
        guard=Guard(old.root)
        try:
            guard.dirs[old.root]=pin(old.root,True)
            require(root_identity(guard)==self.rules[key]['identity'],'Папка изменилась. Выбери её ещё раз.')
            alert=self._arm(key,guard,new=True)
            self.save_rules({**self.rules,key:{**self.rules[key],'smart':True}})
        except BaseException:
            if key in self.monitors:
                self.monitors.pop(key).detach()
            guard.close()
            self._point(key).discard()
            raise
        self.guards.pop(key).close()
        if alert:
            self._trip(key,alert)

    def _trip(self,key,alert):
        monitor=self.monitors.pop(key,None)
        guard=monitor.detach() if monitor else self.guards[key]
        self.guards[key]=guard
        try:
            guard.scan()
        except Exception:
            guard.issue(guard.root,'не удалось завершить обход')
        alert['examples']=[s[-130:] for s in alert['examples'][:4]]
        updated={**self.rules,key:{**self.rules[key],'alert':alert}}
        try:
            self.save_rules(updated)
        except Exception:
            # Keep locks in memory even if storage fails.
            self.rules=updated
            self.warning='Не удалось сохранить тревогу. Проверь свободное место.'

    def check_changes(self,force=False):
        with self.mutex:
            for key,monitor in list(self.monitors.items()):
                try:
                    alert=monitor.poll(force)
                except Exception:
                    alert=self._failure('checks')
                if alert:
                    self._trip(key,alert)

    def _smart_action(self,key,action,destination):
        point=self._point(key)
        if action=='export':
            point.export(destination)
            return
        if action=='lock':
            require(key in self.monitors,'Проверь защиту папок')
            self._trip(key,self._failure('manual'))
            return
        if action=='update':
            require(key in self.monitors,'Проверь защиту папок')
            self.check_changes(True)
            require(key in self.monitors,'Проверь защиту папок')
            monitor=self.monitors[key]
            with opened(monitor.root) as frozen:
                require(root_identity(frozen)==self.rules[key]['identity'],'Папка изменилась. Выбери её ещё раз.')
                content=frozen.capture()
                self.check_changes(True)
                require(key in self.monitors,'Проверь защиту папок')
                point.save(content)
                point.checkpoint(monitor.burst.index)
            return
        if action=='rearm':
            require(key in self.guards and self.rules[key].get('alert'),'Проверь защиту папок')
            guard=self.guards[key]
            point.read()
            fresh=Guard(guard.root)
            monitor=None
            try:
                fresh.dirs[fresh.root]=pin(fresh.root,True)
                require(root_identity(fresh)==self.rules[key]['identity'],'Папка изменилась. Выбери её ещё раз.')
                monitor=Monitor(fresh)
                monitor.start()
                point.checkpoint(monitor.burst.index)
                record=dict(self.rules[key])
                del record['alert']
                self.save_rules({**self.rules,key:record})
            except BaseException:
                if monitor:
                    monitor.detach()
                fresh.close()
                raise
            self.monitors[key]=monitor
            self.guards.pop(key).close()
            return
        if action=='retry' and key in self.waiting:
            self.restore()
            return
        raise Problem('Неизвестная команда.')

    def set_control(self,enabled):
        with self.mutex:
            require(self.book is not None and type(enabled) is bool)
            previous=self.book.control
            self.book.control=enabled
            try:
                self.save_rules(self.rules)
            except BaseException:
                self.book.control=previous
                raise

    @property
    def control(self):
        return bool(self.book and self.book.control)

    def restore(self):
        """Reacquire only a user-selected folder with the recorded filesystem identity."""
        with self.mutex:
            if self.stop_event.is_set():
                return
            for key,rec in self.rules.items():
                if key in self.guards or key in self.monitors:
                    continue
                if self.paused.get(key,0)>time.monotonic():
                    continue
                self.paused.pop(key,None)
                g=None
                try:
                    require(rec.get('quick') is True or self.vault.db.is_file(),'База отсутствует. Проверь архив.')
                    path=validate_root(rec['path'],self.vault.path)
                    require(not any(x.root.is_relative_to(path) or path.is_relative_to(x.root)
                                    for x in [*self.guards.values(),*self.monitors.values()]),'Папки пересекаются.')
                    g=Guard(path)
                    g.dirs[path]=pin(path,True)
                    require(root_identity(g)==rec['identity'],
                            'По этому пути другой каталог. Удали прежнее правило и выбери папку заново.')
                    if rec.get('smart') and not rec.get('alert'):
                        try:
                            alert=self._arm(key,g)
                        except Exception:
                            self.guards[key]=g
                            alert=self._failure('copy')
                        if alert:
                            self._trip(key,alert)
                    else:
                        g.scan()
                        self._verify_system(key,g)
                        self.guards[key]=g
                    self.waiting.pop(key,None)
                except BaseException as e:
                    if g:
                        g.close()
                    if not isinstance(e,Exception):
                        raise
                    self.waiting[key]=str(e) if isinstance(e,Problem) else 'Нет доступа к исходной папке. Проверю снова.'

    def watch(self):
        deadline=time.monotonic()+4
        while not self.stop_event.wait(.15):
            with self.mutex:
                self.check_changes()
                if time.monotonic()<deadline:
                    continue
                deadline=time.monotonic()+4
                for key,g in self.guards.items():
                    try:
                        g.scan()
                        self._verify_system(key,g)
                    except Exception:
                        g.issue(g.root,'не удалось завершить обход')
                if self.waiting or self.paused:
                    self.restore()

    def close(self):
        self.stop_event.set()
        with self.mutex:
            self.check_changes(True)
            for key,monitor in self.monitors.items():
                try:
                    self._point(key).checkpoint(monitor.burst.index)
                except Exception:
                    pass
                monitor.close()
            self.monitors.clear()
            for g in self.guards.values():
                g.close()
            self.guards.clear()
            self.waiting.clear()
            self.paused.clear()

    def status(self):
        with self.mutex:
            items=[]
            for key,rec in self.rules.items():
                if key in self.guards:
                    row=self.guards[key].status()
                else:
                    why=self.waiting.get(key)
                    row=dict(path=rec['path'],files=0,folders=0,issues=[why] if why else [],
                             missed=int(bool(why)),since=0,checked=0)
                monitor=self.monitors.get(key)
                if monitor:
                    row['checked']=monitor.checked
                items.append(dict(id=key,**row,quick=rec.get('quick') is True,
                                  system='ntfs' in rec,system_ok=bool(rec.get('ntfs',{}).get('phase')=='active' and key in self.guards and not row['missed']),
                                  smart=bool(rec.get('smart')),alert=rec.get('alert'),
                                  observed=len(monitor.burst.index) if monitor else 0,
                                  waiting=key in self.waiting,paused=self.paused.get(key,0)))
            return items

    def summary(self):
        with self.mutex:
            return dict(guarded=len(self.guards),watching=len(self.monitors),paused=len(self.paused),waiting=len(self.waiting),
                        files=sum(len(g.files) for g in self.guards.values()),
                        missed=sum(g.missed for g in self.guards.values()),warning=self.warning)

    def _room(self,path):
        require(not self.stop_event.is_set(),'Сервер завершает работу.')
        require(not self.warning,self.warning)
        require(len(self.rules)<MAX_RULES,'Одновременно можно держать до 4 папок.')
        require(not any(Path(r['path']).is_relative_to(path) or path.is_relative_to(Path(r['path']))
                        for r in self.rules.values()),'Эта папка уже пересекается с защищённой.')

    def preview(self,chosen):
        """Only called with the result of the native folder dialog. No locks survive preview."""
        path=validate_root(chosen,self.vault.path)
        with self.mutex:
            self._room(path)
        g=Guard(path)
        try:
            g.dirs[path]=pin(path,True)
            return path,root_identity(g)
        finally:
            g.close()

    def protect_local(self,selection):
        # Quick locks are a separate opt-in desktop feature, never an HTTP action.
        require(self.book is not None and self.pick is not None,'Выбор папки доступен в настольной версии.')
        chosen,identity=selection
        path=validate_root(chosen,self.vault.path)
        return self._protect(path,expected=identity)

    def _protect(self,path,*,expected=None,user=None):
        with self.mutex:
            self._room(path)
            g=Guard(path)
            try:
                g.dirs[path]=pin(path,True)
                identity=root_identity(g)
                record=dict(path=str(path),identity=identity)
                if user is None:
                    require(expected==identity,'Папка изменилась. Выбери её ещё раз.')
                    record['quick']=True
                g.scan()
                key=secrets.token_hex(12)
                new={**self.rules,key:record}
                self.start_watcher()
                if user is None:
                    self.save_rules(new)
                else:
                    previous=self.rules
                    try:
                        with self.vault.tx() as c:
                            log(c,user,'Включено чтение без записи',str(path),str(len(g.files))+' файлов')
                            self.save_rules(new)
                    except BaseException:
                        if self.rules is new:
                            self.save_rules(previous)
                        raise
                self.guards[key]=g
                return dict(id=key,**g.status())
            except BaseException:
                g.close()
                raise

    def _remove(self,key):
        require(key in self.rules,'Защита уже снята.',409)
        if 'ntfs' in self.rules[key]:
            return self._disable_system(key,forget=True)
        path=self.rules[key]['path']
        smart=self.rules[key].get('smart')
        self.save_rules({k:r for k,r in self.rules.items() if k!=key})
        self.waiting.pop(key,None)
        self.paused.pop(key,None)
        guard=self.guards.pop(key,None)
        if guard:
            guard.close()
        if smart:
            if key in self.monitors:
                self.monitors.pop(key).close()
            try:
                self._point(key).discard()
            except OSError:
                raise Problem('Правило снято. Не удалось удалить локальную копию.') from None
        return path

    def local_action(self,key,action,*,authorized=False,destination=None):
        """Only the interactive Windows session may change a quick rule."""
        with self.mutex:
            require(not self.stop_event.is_set(),'Сервер завершает работу.')
            require(self.rules.get(key,{}).get('quick') is True,'Нужен владелец.',403)
            if self.control and action not in ('lock','resume','retry'):
                require(authorized is True,'Нужен владелец.',403)
            if action=='forget':
                self._remove(key)
            elif 'ntfs' in self.rules[key]:
                if action=='retry':
                    self.restore()
                elif action=='local_only':
                    self._disable_system(key,forget=False)
                else:
                    raise Problem('Сначала отключи системную защиту.')
            elif action=='system':
                require(key in self.guards and not self.rules[key].get('smart'),'Проверь защиту папок')
                self._enable_system(key,self.rules[key])
            elif self.rules[key].get('smart'):
                self._smart_action(key,action,destination)
            elif action=='convert':
                self._convert(key)
            elif action=='pause':
                require(key in self.guards,'Не удалось открыть папку.')
                self.paused[key]=time.monotonic()+300
                self.guards.pop(key).close()
            elif action=='resume':
                self.paused.pop(key,None)
                self.restore()
            else:
                raise Problem('Неизвестная команда.')

    def dispatch(self,user,act,p):
        with self.vault.tx(False) as c:
            require(user=='owner','Нужен владелец.',403)
            if act=='folders':
                return dict(active=self.status(),desktop=self.pick is not None,warning=self.warning,remember=self.book is not None,
                        shots=rows(c,'SELECT * FROM snapshots ORDER BY id DESC'))
            verify(c,user,p['password'])
        if act=='release':
            with self.mutex:
                path=self._remove(p['id'])
            with self.vault.tx() as c:
                log(c,user,'Правило снято',path)
            return {}
        if act=='exportshot':
            with self.vault.tx() as c:
                shot=c.execute('SELECT * FROM snapshots WHERE id=?',(p['id'],)).fetchone()
                require(shot,'Снимок недоступен.',404)
                buf=io.BytesIO()
                n=total=0
                with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_STORED) as z:
                    for r in c.execute('SELECT * FROM snapfiles WHERE snapshot=?',(shot['id'],)):
                        require(safe_name(r['rel']) and sha(r['data'])==r['digest'],'Ошибка проверки снимка.',409)
                        z.writestr(r['rel'],r['data'])
                        n+=1
                        total+=len(r['data'])
                require((n,total)==(shot['count'],shot['total']),'Неполный снимок.',409)
                log(c,user,'Выгрузка снимка',shot['location'],'№'+str(shot['id']))
                return buf.getvalue()
        require(act in ('protect','snapshot','compare'),'Неизвестная команда.')
        require(self.pick is not None,'Выбор папки доступен в настольной версии.',409)
        # HTTP callers never provide a path, only an action. The desktop selects locally.
        path=validate_root(self.pick(act),self.vault.path)
        if act=='protect':
            return self._protect(path,user=user)
        with opened(path) as guard:
            data=guard.capture()
        with self.vault.tx() as c:
            if act=='compare':
                prev=c.execute('SELECT location FROM snapshots WHERE id=?',(p['id'],)).fetchone()
                require(prev and Path(prev[0])==path,'Выбери ту же папку, для которой делался снимок.')
                index=dict(c.execute('SELECT rel,digest FROM snapfiles WHERE snapshot=?',(p['id'],)).fetchall())
                return dict(added=sorted(data.keys()-index.keys()),missing=sorted(index.keys()-data.keys()),
                            changed=sorted(k for k in index.keys() & data.keys() if index[k]!=sha(data[k])))
            total=sum(len(b) for b in data.values())
            capacity(c,total+len(data)*8192)
            sid=c.execute('INSERT INTO snapshots(location,ts,count,total) VALUES(?,?,?,?)',
                    (str(path),int(time.time()),len(data),total)).lastrowid
            c.executemany('INSERT INTO snapfiles VALUES(?,?,?,?)',((sid,k,b,sha(b)) for k,b in data.items()))
            log(c,user,'Создан снимок папки',str(path),'№'+str(sid))
            return dict(id=sid,count=len(data),total=total)
