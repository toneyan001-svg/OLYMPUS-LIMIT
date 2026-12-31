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
from language import LANGUAGES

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
    def __init__(self,icon,dispatch,translate):
        self.t=translate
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
        self.update('OLYMPUS LIMIT · '+self.t('Запуск защиты'))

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
                    gui.AppendMenu(menu,wc.MF_STRING,1,self.t('Панель защиты'))
                    gui.AppendMenu(menu,wc.MF_STRING,2,self.t('Открыть LIMIT'))
                    gui.AppendMenu(menu,wc.MF_STRING,3,self.t('Запереть архив'))
                    gui.AppendMenu(menu,wc.MF_SEPARATOR,0,'')
                    gui.AppendMenu(menu,wc.MF_STRING,4,self.t('Полностью выйти…'))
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
        self.tray=Tray(icon,lambda action:root.after_idle(self.invoke,action),app.language)
        self.translate=app.language
        self.current_language=None
        self.labels=[]
        self.buttons={}
        bg,card,mint,white,muted='#0b1320','#132335','#65e7c0','#f4f8fc','#b0c4d8'
        root.configure(bg=bg,padx=24,pady=21)
        root.resizable(False,False)
        unit=root.winfo_fpixels('1i')/96
        root.minsize(int(456*unit),1)
        def label(parent,pt,fg,bold=False):
            return tk.Label(parent,fg=fg,bg=parent['bg'],anchor='w',justify='left',borderwidth=0,
                            wraplength=int(400*unit),font=('Segoe UI',pt,'bold' if bold else 'normal'))
        def caption(widget,text):
            self.labels.append((widget,text))
            return widget
        top=tk.Frame(root,bg=bg)
        top.pack(fill='x')
        self.logo=tk.PhotoImage(file=str(icon.with_suffix('.png')))
        tk.Label(top,image=self.logo,bg=bg).pack(side='left',padx=(0,10))
        brand=tk.Frame(top,bg=bg)
        brand.pack(side='left')
        caption(label(brand,16,white,True),'LIMIT').pack(anchor='w')
        caption(label(brand,8,muted,True),'O L Y M P U S').pack(anchor='w')
        caption(label(top,9,muted),'v0.4.0').pack(side='right')
        languages=tk.Frame(root,bg='#172536',padx=4,pady=4)
        languages.pack(fill='x',pady=(18,15))
        for i,(code,name) in enumerate(LANGUAGES.items()):
            languages.columnconfigure(i,weight=1,uniform='languages')
            control=tk.Button(languages,text=name,command=lambda code=code:self.switch(code),
                              font=('Segoe UI',10),relief='flat',bd=0,pady=5,cursor='hand2',
                              activebackground='#285365',activeforeground=white)
            control.grid(column=i,row=0,sticky='ew')
            self.buttons[code]=control
        info=tk.Frame(root,bg=card,padx=16,pady=14,highlightbackground='#26415a',highlightthickness=1)
        info.pack(fill='x')
        self.status=label(info,12,mint,True)
        self.status.pack(fill='x')
        self.note=label(info,10,muted)
        self.note.pack(fill='x',pady=(6,0))
        caption(label(root,10,muted),'Закрытие окна запирает архив. LIMIT продолжает работать у часов Windows.').pack(fill='x',pady=(14,10))
        if self.links:
            self.toggle=caption(tk.Checkbutton(root,variable=self.onlogin,command=self.configure_login,
                bg=bg,fg=white,activebackground=bg,activeforeground=mint,selectcolor=card,
                font=('Segoe UI',10),anchor='w',cursor='hand2'),'Запускать при входе в Windows')
            self.toggle.pack(fill='x',pady=(0,9))
        caption(tk.Button(root,font=('Segoe UI',11,'bold'),bg=mint,fg='#062e26',cursor='hand2',
                  activebackground='#a0f9de',activeforeground='#09221f',pady=10,bd=0,command=self.open),
                  'Открыть LIMIT').pack(fill='x')
        caption(tk.Button(root,font=('Segoe UI',10),bg=bg,fg=muted,activebackground=bg,
                  activeforeground='#ffbdab',cursor='hand2',bd=0,pady=4,command=self.quit),
                  'Полностью выйти…').pack(fill='x',pady=(8,0))
        root.protocol('WM_DELETE_WINDOW',self.hide)
        self.update()

    def switch(self,code):
        try:
            self.translate.set(code)
        except OSError:
            messagebox.showerror('OLYMPUS LIMIT',self.translate('Не удалось сохранить язык.'),parent=self.root)
        self.redraw()

    def redraw(self):
        t=self.translate
        if self.current_language!=t.code:
            self.current_language=t.code
            self.root.title('OLYMPUS LIMIT · '+t('Фоновая защита'))
            for code,button in self.buttons.items():
                active=code==t.code
                button.configure(fg='#76f4d1' if active else '#bfd1e2',bg='#17403d' if active else '#172536')
            for widget,text in self.labels:
                widget.configure(text=t(text))
            self.sync_login()
        data=self.app.folders.summary()
        problem=data['warning'] or data['missed'] or data['waiting']
        note=t('Архив заперт' if self.app.vault.locked else 'Архив открыт')
        summary=f"{t('Папки')} — {data['guarded']}   ·   {t('Файлы')} — {data['files']}"
        if problem:
            head=t('Нужна проверка защиты')
            note+='\n'+(t(data['warning']) or f"{t('Недоступно папок')} — {data['waiting']} · {t('Пропусков')} — {data['missed']}")
        elif data['guarded']:
            head=t('Защита папок работает') if data['files'] else t('В папках пока нет файлов')
        else:
            head=t('Папки ещё не выбраны')
        self.status.configure(text='●  '+head,fg='#ffbc8f' if problem else '#72ecd0' if data['guarded'] else '#d6e7fa')
        self.note.configure(text=summary+'\n'+note)
        self.tray.update('OLYMPUS LIMIT · '+head+' · '+summary)

    def sync_login(self):
        if self.links:
            try:
                self.onlogin.set(self.links.enabled())
            except Exception:
                self.toggle.config(text=self.translate('Проверь ярлык в автозагрузке'),state='disabled')

    def configure_login(self):
        try:
            if self.onlogin.get():
                self.links.enable()
            else:
                self.links.disable()
        except Exception as exc:
            messagebox.showerror(self.translate('Автозапуск LIMIT'),self.translate(str(exc)),parent=self.root)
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
            messagebox.showerror('OLYMPUS LIMIT',self.translate(str(exc)),parent=self.root)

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
        self.redraw()
        self.root.after(850,self.update)

    def quit(self):
        self.show()
        if messagebox.askyesno(self.translate('Остановить LIMIT?'),
                self.translate('Блокировки файлов будут сняты до следующего запуска. Список папок сохранится. Полностью выйти?'),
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
