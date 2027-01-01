# SPDX-License-Identifier: MPL-2.0
"""OLYMPUS LIMIT 0.9.0 (local Windows pilot)."""
import argparse
import json
import logging
import os
from pathlib import Path
import secrets
import queue
import sqlcipher3 as sqlite3
import sqlite3 as legacy_sqlite
from language import Language
from folders import FolderService
import sys
import threading
import time
from http import HTTPStatus
from waitress import create_server
from vault import Vault, Problem, require, verify, log, MIB

VERSION="0.9.0"
STATIC=Path(__file__).resolve().parent/'static'
ASSETS={'/':('index.html','text/html; charset=utf-8'),'/mark.svg':('mark.svg','image/svg+xml'),
        '/vault.svg':('vault.svg','image/svg+xml'),'/strings.json':('strings.json','application/json; charset=utf-8'),
        '/style.css':('style.css','text/css'),'/app.js':('app.js','text/javascript')}
HEADERS=[('Cache-Control','no-store'),('X-Frame-Options','DENY'),('X-Content-Type-Options','nosniff'),
         ('Referrer-Policy','no-referrer'),('Cross-Origin-Resource-Policy','same-origin'),
         ('Content-Security-Policy',"default-src 'none'; img-src 'self'; script-src 'self'; style-src 'self'; "
          "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")]

class Service:
    def __init__(self,vault,picker=None):
        self.vault=vault
        self.language=Language(vault.path)
        if isinstance(picker,Picker):
            picker.translate=self.language
        self.start_token=secrets.token_urlsafe(32)
        self.lock=threading.RLock()
        self.folders=FolderService(vault,picker,persistent=picker is not None)
        self.last_use=time.monotonic()
        self.sessions={}
        self.failures=[]
        self.host=None

    def url(self):
        return 'http://'+self.host+'/'

    def first_url(self):
        return self.url()+('' if self.vault.db.exists() else '#'+self.start_token)

    def ready(self):
        return dict(language=self.language.code,ready=self.vault.initialized(),sealed=self.vault.locked,
                    legacy=self.vault.legacy.exists() and not self.vault.db.exists())

    def close(self):
        self.folders.close()
        self.vault.close()

    def idle(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            if time.monotonic()-self.last_use >= 900 and not self.vault.locked:
                self.sessions.clear()
                self.vault.close()
        finally:
            self.lock.release()

    def handle(self,act,p,token):
        with self.lock:
            self.idle()
            now=time.monotonic()
            if act=='ready':
                return self.ready()
            if act=='language':
                # Appearance only. This also works before the first unlock.
                self.language.set(p['code'])
                return {'language':self.language.code}
            self.sessions={k:v for k,v in self.sessions.items() if now-v[1]<900 and now-v[2]<28800}
            self.failures=[x for x in self.failures if now-x<60]
            if act in ('login','setup','migrate') or 'password' in p:
                require(len(self.failures)<8,'Слишком много попыток. Подожди минуту.',429)
            try:
                if act in ('login','setup','migrate'):
                    if act in ('setup','migrate'):
                        require(secrets.compare_digest(self.start_token,p['key']),
                                'Нажми «Открыть LIMIT» в окне программы и повтори вход.',403)
                        self.vault.setup(p['password'],migrate=act=='migrate')
                        self.start_token=secrets.token_urlsafe(32)
                        user='owner'
                    else:
                        user=p['user']
                        if self.vault.locked:
                            require(user=='owner','Сначала владелец должен открыть зашифрованный архив.',403)
                            self.vault.unlock(p['password'])
                        with self.vault.tx() as c:
                            verify(c,user,p['password'])
                            log(c,user,'Вход')
                    new=secrets.token_urlsafe(32)
                    if len(self.sessions)>=100:
                        self.sessions.pop(next(iter(self.sessions)))
                    self.sessions[new]=(user,now,now)
                    self.last_use=now
                    return {'token':new}
                require(token in self.sessions and not self.vault.locked,'Сеанс завершён. Войди снова.',401)
                user,_,created=self.sessions[token]
                if act=='presence':
                    return {'active':True,'language':self.language.code}
                if act=='logout':
                    del self.sessions[token]
                    return {}
                if act=='seal':
                    require(user=='owner','Нужен владелец.',403)
                    self.sessions.clear()
                    self.vault.close()
                    return {}
                if act not in ('state','folders'):
                    self.sessions[token]=(user,now,created)
                    self.last_use=now
                if act in ('folders','protect','release','snapshot','compare','exportshot'):
                    return self.folders.dispatch(user,act,p)
                result=self.vault.dispatch(user,act,p)
                if isinstance(result,dict) and 'logout' in result:
                    if result.get('rekey'):
                        self.sessions.clear()
                    else:
                        self.sessions={k:v for k,v in self.sessions.items() if v[0]!=result['logout']}
                return result
            except Problem as err:
                if err.status==403 and 'password' in p:
                    self.failures.append(now)
                raise

    def owner_check(self,password,*,create=False):
        """One native approval. Do not retain a session or replace a signed-in user."""
        with self.lock:
            self.idle()
            sealed=self.vault.locked
            try:
                if create:
                    require(not self.folders.control and not self.ready()['legacy'],'Нужен владелец.',403)
                    auth=self.handle('setup',dict(password=password,key=self.start_token),'')
                else:
                    auth=self.handle('login',dict(user='owner',password=password),'')
                self.sessions.pop(auth['token'],None)
            finally:
                if sealed:
                    self.vault.close()

    def __call__(self,env,start):
        status=200
        mime='application/json; charset=utf-8'
        extra=[]
        try:
            require(self.host and env.get('HTTP_HOST')==self.host,'Неверный адрес.',403)
            route=env.get('PATH_INFO','')
            if env['REQUEST_METHOD']=='GET' and route in ASSETS:
                path,mime=ASSETS[route]
                result=(STATIC/path).read_bytes()
            else:
                require(env['REQUEST_METHOD']=='POST' and route=='/api','Нет такого адреса.',404)
                require(env.get('HTTP_ORIGIN')==self.url()[:-1] and env.get('HTTP_X_LIMIT')=='1'
                        and env.get('CONTENT_TYPE')=='application/json','Недопустимый источник.',403)
                length=int(env.get('CONTENT_LENGTH') or 0)
                require(1<=length<=34*MIB,'Превышен размер запроса.',413)
                p=json.loads(env['wsgi.input'].read(length).decode('utf-8'))
                require(type(p) is dict and isinstance(p.get('act'),str))
                result=self.handle(p.pop('act'),p,env.get('HTTP_X_SESSION',''))
                if isinstance(result,bytes):
                    mime='application/octet-stream'
                    extra=[('Content-Disposition','attachment; filename="document.bin"')]
        except Problem as e:
            status=e.status
            result={'error':str(e)}
        except (KeyError,ValueError,TypeError,OverflowError,RecursionError,sqlite3.ProgrammingError):
            status=400
            result={'error':'Проверь параметры запроса.'}
        except (sqlite3.Error,legacy_sqlite.Error,OSError):
            status=503
            result={'error':'Хранилище недоступно. Проверь место на диске и обнови список перед повтором.'}
        except Exception:
            status=500
            result={'error':'Операция не подтверждена. Обнови список и проверь журнал.'}
        body=result if isinstance(result,bytes) else json.dumps(result,ensure_ascii=True).encode()
        start(f'{status} {HTTPStatus(status).phrase}',HEADERS+extra+[('Content-Type',mime),('Content-Length',str(len(body)))])
        return [body]

class Picker:
    """Only a local interactive desktop can return a folder. No paths from HTTP."""
    def __init__(self,root):
        self.root=root
        self.translate=str
        self.requests=queue.Queue()
        self.stopped=threading.Event()
        root.after(100,self.poll)

    def __call__(self,act):
        done=threading.Event()
        data=[]
        self.requests.put((act,done,data))
        while not done.wait(.25):
            require(not self.stopped.is_set(),'Окно выбора закрыто.',409)
        return data[0] if data else ''

    def poll(self):
        from tkinter.filedialog import askdirectory
        try:
            act,done,data=self.requests.get_nowait()
        except queue.Empty:
            pass
        else:
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.attributes('-topmost',True)
                captions={'snapshot':'Сохранить зашифрованный снимок','protect':'Запретить изменение файлов до отключения защиты',
                          'compare':'Сравнить файлы с зашифрованным снимком'}
                data.append(askdirectory(parent=self.root,title='LIMIT • '+self.translate(captions[act]),mustexist=True))
            finally:
                self.root.attributes('-topmost',False)
                done.set()
        if not self.stopped.is_set():
            self.root.after(150,self.poll)

def server_for(vault, port=0,picker=None,app=None):
    if app is None:
        app=Service(vault,picker)
    server=create_server(app,host='127.0.0.1',port=port,threads=4,max_request_body_size=35*MIB,
                         max_request_header_size=16384,connection_limit=48,channel_timeout=45,
                         inbuf_overflow=36*MIB,outbuf_overflow=70*MIB,expose_tracebacks=False,ident='LIMIT')
    app.host='127.0.0.1:'+str(server.effective_port)
    return app,server

def acquire(directory):
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    f=open(directory/'limit.lock','a+b')
    try:
        if os.name=='nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise Problem('Этот архив уже открыт или заблокирован. Проверь окно OLYMPUS LIMIT.')
    return f

def profile():
    return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'OlympusLimit'/'Vault'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,default=profile())
    parser.add_argument('--port',type=int,default=0)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--select',type=Path,help='Preview a local folder in the Windows app.')
    mode.add_argument('--headless',action='store_true')
    mode.add_argument('--background',action='store_true',help='Start folder protection in the Windows notification area.')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:
        from vault import drill
        from folders import opened
        import tempfile
        from tkinter import Tk
        root=Tk()
        root.withdraw()
        if sys.platform=='win32':
            root.iconbitmap(str(STATIC/'mark.ico'))
        root.update()
        root.destroy()
        for file, _ in ASSETS.values():
            (STATIC/file).read_bytes()
        result=drill()
        with tempfile.TemporaryDirectory() as staging:
            here=Path(staging)
            fixture=here/'demo'
            fixture.mkdir()
            example=fixture/'sample.txt'
            example.write_bytes(b'demo')
            with opened(fixture) as guard:
                require(len(guard.files)==1,'Cannot hold test document')
                try:
                    with example.open('ab'):
                        raise RuntimeError('Test writer was permitted.')
                except PermissionError:
                    pass
            archive=Vault(here/'vault')
            try:
                pw=secrets.token_urlsafe(32)
                archive.setup(pw)
                archive.backup(pw)
                archive.close()
                archive.unlock(pw)
            finally:
                archive.close()
        if sys.stdout:
            print(json.dumps(result))
        return
    if not args.headless:
        import tkinter as tk
        from tkinter import messagebox
        from desktop import Panel,request_show
        root=tk.Tk()
        root.withdraw()
        if sys.platform=='win32':
            root.iconbitmap(str(STATIC/'mark.ico'))
    try:
        directory=args.data.resolve()
        try:
            lease=acquire(directory)
        except Problem:
            if args.select:
                from integration import submit
                submit(directory,args.select)
            if not args.headless and (request_show(directory) if not args.background else True):
                root.destroy()
                return
            raise
        picker=None if args.headless else Picker(root)
        vault=Vault(directory)
        app=Service(vault,picker)
        if args.headless:
            _,server=server_for(vault,args.port,app=app)
    except Exception as exc:
        if args.headless:
            raise
        messagebox.showerror('OLYMPUS LIMIT',Language(args.data)(str(exc)))
        return
    if args.headless:
        print(app.first_url(),flush=True)
        def expire():
            while not app.folders.stop_event.wait(10):
                app.idle()
        threading.Thread(target=expire,daemon=True).start()
        with lease:
            try:
                server.run()
            finally:
                app.close()
        return
    with lease:
        try:
            panel=Panel(root,app,STATIC/'mark.ico',
                        default_profile=(directory==profile().resolve()))
            if not args.background:
                panel.show()
                if args.select:
                    panel.from_explorer(args.select)
            root.mainloop()
        except Exception as exc:
            app.close()
            messagebox.showerror('OLYMPUS LIMIT',Language(args.data)(str(exc)))
            raise


if __name__=='__main__':
    logging.disable(logging.INFO)
    main()
