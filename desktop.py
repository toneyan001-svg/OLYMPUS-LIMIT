"""Windows control panel, visible notification area icon and user-controlled startup."""
import hashlib
import os
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser

import win32api
import win32con as wc
import win32event
import win32gui as gui
import pywintypes
from winstart import current_shortcuts

def signal_name(directory):
    tag=hashlib.sha256(os.path.normcase(str(directory)).encode('utf8')).hexdigest()[:32]
    return 'Local\\Olympus.Limit.Show.'+tag

def request_show(directory):
    try:
        ev=win32event.OpenEvent(0x0002,False,signal_name(directory))
    except pywintypes.error:
        return False
    try:
        win32event.SetEvent(ev)
        return True
    finally:
        ev.Close()

class Tray:
    def __init__(self,icon,dispatch):
        self.dispatch=dispatch
        self.visible=False
        self.callback=wc.WM_USER+48
        self.recreate=gui.RegisterWindowMessage('TaskbarCreated')
        self.cls=gui.WNDCLASS()
        self.cls.hInstance=win32api.GetModuleHandle(None)
        self.cls.lpszClassName='Olympus.Limit.Tray.'+str(os.getpid())+'.'+str(id(self))
        self.cls.lpfnWndProc=self.proc
        gui.RegisterClass(self.cls)
        self.hwnd=gui.CreateWindow(self.cls.lpszClassName,'OLYMPUS LIMIT',0,0,0,0,0,0,0,self.cls.hInstance,None)
        self.icon=gui.LoadImage(0,str(icon),wc.IMAGE_ICON,0,0,wc.LR_LOADFROMFILE|wc.LR_DEFAULTSIZE)
        self.tip=''
        self.update('OLYMPUS LIMIT · Запуск защиты')

    def update(self,text):
        if text==self.tip and self.visible:
            return
        args=(self.hwnd,1,gui.NIF_MESSAGE|gui.NIF_ICON|gui.NIF_TIP,self.callback,self.icon,text[:120])
        try:
            gui.Shell_NotifyIcon(gui.NIM_MODIFY if self.visible else gui.NIM_ADD,args)
            self.visible=True
            self.tip=text
        except (pywintypes.error,gui.error):
            self.visible=False

    def proc(self,hwnd,msg,wparam,lparam):
        if msg==self.recreate:
            self.visible=False
            return 0
        if msg==self.callback:
            if lparam==wc.WM_LBUTTONUP:
                self.dispatch(1)
            elif lparam in (wc.WM_RBUTTONUP,wc.WM_CONTEXTMENU):
                menu=gui.CreatePopupMenu()
                try:
                    gui.AppendMenu(menu,wc.MF_STRING,1,'Панель защиты')
                    gui.AppendMenu(menu,wc.MF_STRING,2,'Открыть LIMIT')
                    gui.AppendMenu(menu,wc.MF_STRING,3,'Запереть архив')
                    gui.AppendMenu(menu,wc.MF_SEPARATOR,0,'')
                    gui.AppendMenu(menu,wc.MF_STRING,4,'Полностью выйти…')
                    x,y=gui.GetCursorPos()
                    gui.SetForegroundWindow(hwnd)
                    choice=gui.TrackPopupMenu(menu,wc.TPM_RIGHTBUTTON|wc.TPM_RETURNCMD,x,y,0,hwnd,None)
                    gui.PostMessage(hwnd,wc.WM_NULL,0,0)
                    if choice:
                        self.dispatch(choice)
                finally:
                    gui.DestroyMenu(menu)
            return 0
        return gui.DefWindowProc(hwnd,msg,wparam,lparam)

    def close(self):
        if self.visible:
            try:
                gui.Shell_NotifyIcon(gui.NIM_DELETE,(self.hwnd,1))
            except pywintypes.error:
                pass
        self.visible=False
        gui.DestroyWindow(self.hwnd)
        gui.DestroyIcon(self.icon)
        gui.UnregisterClass(self.cls.lpszClassName,self.cls.hInstance)

class Panel:
    def __init__(self,root,app,icon,start_server,*,default_profile=False):
        self.root=root
        self.app=app
        self.start_server=start_server
        self.server=None
        self.closed=False
        self.event=win32event.CreateEvent(None,False,False,signal_name(app.vault.path))
        self.links=current_shortcuts() if default_profile else None
        self.onlogin=tk.BooleanVar(root,False)
        self.tray=Tray(icon,lambda action:root.after_idle(self.invoke,action))
        root.title('OLYMPUS LIMIT · Фоновая защита')
        root.configure(bg='#0d141c',padx=25,pady=22)
        root.resizable(False,False)
        def label(text,pt,fg,bold=False):
            return tk.Label(root,text=text,fg=fg,bg='#0d141c',anchor='w',justify='left',
                            wraplength=380,font=('Segoe UI',pt,'bold' if bold else 'normal'))
        label('OLYMPUS    /    LIMIT',18,'#f3f7fb',True).pack(anchor='w')
        self.status=label('',11,'#79e7ca',True)
        self.status.pack(fill='x',pady=(13,3))
        self.note=label('',10,'#bfd0dd')
        self.note.pack(fill='x')
        label('Закрытие окна запирает архив. Защита папок продолжает работать в области уведомлений Windows.',10,
              '#b2c4d5').pack(fill='x',pady=(12,8))
        if self.links:
            self.toggle=tk.Checkbutton(root,text='Запускать при входе в Windows',variable=self.onlogin,
                  command=self.configure_login,bg='#0d141c',fg='#dcebf7',activebackground='#0d141c',
                  activeforeground='#79e7ca',selectcolor='#1a3541',font=('Segoe UI',10),anchor='w')
            self.toggle.pack(fill='x',pady=(0,10))
            self.sync_login()
        tk.Button(root,text='Открыть LIMIT',font=('Segoe UI',11,'bold'),bg='#79e9c9',fg='#0b2721',
                  padx=50,pady=8,borderwidth=0,command=self.open).pack(fill='x')
        tk.Button(root,text='Полностью выйти…',font=('Segoe UI',10),bg='#0d141c',fg='#f1bea6',
                  activebackground='#0d141c',activeforeground='#fff',borderwidth=0,
                  pady=5,command=self.quit).pack(fill='x',pady=(8,0))
        root.protocol('WM_DELETE_WINDOW',self.hide)
        self.update()

    def sync_login(self):
        if self.links:
            try:
                self.onlogin.set(self.links.enabled())
            except Exception:
                self.toggle.config(text='Проверь ярлык в автозагрузке',state='disabled')

    def configure_login(self):
        try:
            if self.onlogin.get():
                self.links.enable()
            else:
                self.links.disable()
        except Exception as exc:
            messagebox.showerror('Автозапуск LIMIT',str(exc),parent=self.root)
        self.sync_login()

    def show(self):
        self.sync_login()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def seal(self):
        if not self.app.lock.acquire(blocking=False):
            return False
        try:
            self.app.sessions.clear()
            self.app.vault.close()
            return True
        finally:
            self.app.lock.release()

    def hide(self):
        if not self.tray.visible:
            self.root.iconify()
        else:
            self.root.withdraw()
        if not self.seal() and not self.closed:
            self.root.after(300,self.finish_seal)

    def finish_seal(self):
        if not self.closed and not self.seal():
            self.root.after(300,self.finish_seal)

    def open(self):
        try:
            if self.server is None:
                self.server=self.start_server()
                threading.Thread(target=self.server.run,name='LIMIT local UI',daemon=True).start()
            if not webbrowser.open(self.app.first_url(),new=2):
                raise OSError('Не удалось открыть браузер.')
        except Exception as exc:
            self.show()
            messagebox.showerror('OLYMPUS LIMIT',str(exc),parent=self.root)

    def invoke(self,action):
        if self.closed:
            return
        if action==1:
            self.show()
        elif action==2:
            self.open()
        elif action==3:
            self.finish_seal()
        elif action==4:
            self.quit()

    def update(self):
        if self.closed:
            return
        self.app.idle()
        if win32event.WaitForSingleObject(self.event,0)==win32event.WAIT_OBJECT_0:
            self.show()
        data=self.app.folders.summary()
        problem=data['warning'] or data['missed'] or data['waiting']
        note='Архив заперт' if self.app.vault.locked else 'Архив открыт'
        summary=f"Папок — {data['guarded']}   ·   Файлов — {data['files']}"
        if problem:
            head='●  Нужна проверка защиты'
            note+='\n'+(data['warning'] or f"Недоступно папок — {data['waiting']}. Пропусков — {data['missed']}.")
        elif data['guarded']:
            head='●  Защита папок работает'
        else:
            head='●  Папки ещё не выбраны'
        self.status.configure(text=head,fg='#ffbb92' if problem else '#79e7ca')
        self.note.configure(text=summary+'\n'+note)
        self.tray.update('OLYMPUS LIMIT · '+head[3:]+' · '+summary)
        self.root.after(850,self.update)

    def quit(self):
        self.show()
        if messagebox.askyesno('Остановить LIMIT?',
                'Блокировки файлов будут сняты до следующего запуска. Список папок сохранится. Полностью выйти?',
                icon='warning',parent=self.root):
            self.shutdown()

    def shutdown(self):
        if self.closed:
            return
        self.closed=True
        self.root.withdraw()
        self.app.folders.pick.stopped.set()
        self.tray.close()
        self.event.Close()
        if self.server:
            self.server.task_dispatcher.shutdown(cancel_pending=False,timeout=15)
            self.server.close()
        self.app.close()
        self.root.destroy()
