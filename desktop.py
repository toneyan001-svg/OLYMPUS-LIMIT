# SPDX-License-Identifier: MPL-2.0
"""Windows control panel, visible notification area icon and user-controlled startup."""
import hashlib
import os
import threading
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk, filedialog
from tkinter import font as tkfont
import ctypes
import math
import queue
import time
from pathlib import Path
from vault import Problem
from archive_ui import ArchiveUI
from history_ui import HistoryUI
from history import UNAVAILABLE
from center_ui import Center,CENTER
from integration import Explorer,consume,restart_on_crash
from smart import REASONS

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

    def alert(self,reason='Проверь папку. LIMIT пытается остановить запись.'):
        try:
            gui.Shell_NotifyIcon(gui.NIM_MODIFY,(self.hwnd,1,gui.NIF_INFO,0,0,'',
                self.t(reason),10000,'OLYMPUS LIMIT',2))
        except (pywintypes.error,gui.error,TypeError):
            pass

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
                    gui.AppendMenu(menu,wc.MF_STRING,2,self.t('Выбрать папку'))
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


BG='#0b1320'
BAR='#0d1725'
CARD='#152131'
WHITE='#f1f6fd'
MUTED='#a9bfd3'
MINT='#67e9c5'
AMBER='#ffc489'
LINE='#233449'
W,H=904,668
ICONS='lock pause file device folder add check down back dots play alert settings'.split()


def font(size,bold=False):
    return ('Segoe UI',-size,'bold' if bold else 'normal')


class Panel:
    """Native shell. Never starts a server and never opens a browser."""
    def __init__(self,root,app,icon,*,default_profile=False):
        self.root=root
        self.app=app
        self.t=app.language
        self.closed=False
        self.seal_pending=False
        self.pending=None
        self.busy=False
        self.result=queue.SimpleQueue()
        self.tab='folders'
        self.buttons={}
        self.state=None
        self.notice=''
        self.notice_until=0
        self.modal=None
        self.event=win32event.CreateEvent(None,False,False,signal_name(app.vault.path))
        self.links=current_shortcuts() if default_profile else None
        self.shell=Explorer(self.links.binary) if self.links else None
        self.shell_on=False
        self.restart=False
        self.reported=set()
        self.backup_notices=set()
        self.onlogin=tk.BooleanVar(root,False)
        self.tray=Tray(icon,lambda action:root.after_idle(self.invoke,action),self.t)
        self.records=[]
        self.archive=ArchiveUI(self)
        self.copies=HistoryUI(self)
        self.center=Center(self)
        root.title('OLYMPUS LIMIT')
        root.configure(bg=BG)
        root.resizable(False,False)
        left,top,right,bottom=win32api.GetMonitorInfo(win32api.MonitorFromPoint((0,0)))['Work']
        width,height=min(W,right-left-20),min(H,bottom-top-54)
        root.geometry(f'{width}x{height}+{max(0,left+(right-left-width)//2)}+{max(0,top+(bottom-top-height-34)//2)}')
        container=tk.Frame(root,bg=BG)
        container.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(container,width=W,height=H,highlightthickness=0,bg=BG,scrollregion=(0,0,W,H))
        if width<W:
            bar=ttk.Scrollbar(container,orient='horizontal',command=self.canvas.xview)
            bar.pack(side='bottom',fill='x')
            self.canvas.configure(xscrollcommand=bar.set)
        if height<H or width<W:
            bar=ttk.Scrollbar(container,orient='vertical',command=self.canvas.yview)
            bar.pack(side='right',fill='y')
            self.canvas.configure(yscrollcommand=bar.set)
            root.bind('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120),'units')
                      if not isinstance(e.widget,ttk.Treeview) else None)
        self.canvas.pack(fill='both',expand=True)
        self.logo=tk.PhotoImage(file=str(icon.with_suffix('.png')))
        sheet=tk.PhotoImage(file=str(icon.parent/'desktop.png'))
        def crop(x,y,w,h):
            img=tk.PhotoImage(width=w,height=h)
            img.tk.call(img,'copy',sheet,'-from',x,y,x+w,y+h)
            return img
        self.art=crop(0,0,840,224)
        self.pictures={(name,j):crop(i*20,230+j*20,20,20) for i,name in enumerate(ICONS) for j in range(4)}
        self.skin=[(crop(270+i*30,230,28,28),crop(270+i*30,262,28,28)) for i in range(12)]
        self.styles()
        self.sync_login()
        root.protocol('WM_DELETE_WINDOW',self.hide)
        root.bind('<Control-o>',lambda e:self.choose() if not self.busy and not self.modal else None)
        root.bind('<Escape>',self.escape)
        root.update_idletasks()
        try:
            dark=ctypes.c_int(1)
            hwnd=ctypes.c_void_p(gui.GetParent(root.winfo_id()))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),4)
        except (AttributeError,OSError):
            pass
        self.update()

    def styles(self):
        s=ttk.Style(self.root)
        s.theme_use('clam')
        s.configure('Treeview',bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,background=CARD,fieldbackground=CARD,borderwidth=0,
                    foreground=WHITE,rowheight=36,font=font(14))
        s.configure('Treeview.Heading',background='#1c3044',foreground=MUTED,borderwidth=0,
                    relief='flat',font=font(13,True),padding=7)
        s.map('Treeview.Heading',background=[('active','#223b50')])
        s.map('Treeview',background=[('selected','#194b47')],foreground=[('selected',MINT)])
        s.configure('Vertical.TScrollbar',background='#345066',troughcolor=BG,gripcount=0,
                    arrowcolor=MUTED,bordercolor=BG,lightcolor=BG,darkcolor=BG)
        s.map('Vertical.TScrollbar',background=[('disabled',CARD),('active','#345066')])
        self.backings=[]
        for name,i,color in [('primary',0,'#092c25'),('normal',2,WHITE),('flat',4,MUTED),
                             ('chosen',6,MINT),('red',8,'#ffb8bd'),('quiet',10,MUTED)]:
            for surface,background in [('base',BG),('bar',BAR),('card',CARD),('hero','#122d36')]:
                if (surface=='bar' and name not in ('flat','chosen')) or (surface=='hero' and name not in ('primary','normal','chosen')):
                    continue
                def backed(image):
                    tile=tk.PhotoImage(width=28,height=28)
                    tile.put(background,to=(0,0,28,28))
                    tile.tk.call(tile,'copy',image,'-compositingrule','overlay')
                    self.backings.append(tile)
                    return tile
                element=surface+name+'.edge'
                s.element_create(element,'image',backed(self.skin[i][0]),('focus',backed(self.skin[i][1])),
                                 ('active',backed(self.skin[i+1][0])),border=11,padding=0,sticky='nsew')
                key=(surface if surface!='base' else '')+name+'.TButton'
                s.layout(key,[(element,{'sticky':'nswe','children':[('Button.padding',
                         {'sticky':'nswe','children':[('Button.label',{'sticky':'nswe'})]})]})])
                s.configure(key,padding=(5,0),foreground=color,background=background,
                            font=font(14 if name=='primary' else 13,True),anchor='center')
                s.map(key,foreground=[('disabled','#7593a6')])

    def text(self,x,y,value,size=14,fg=WHITE,bold=False,width=None,anchor='nw'):
        return self.canvas.create_text(x,y,text=value,font=font(size,bold),fill=fg,anchor=anchor,width=width or 0)

    def fit(self,value,width,size=14,bold=False,middle=False):
        ft=tkfont.Font(font=font(size,bold))
        if ft.measure(value)<=width:
            return value
        n=len(value)
        while n:
            s=(value[:n//2]+'…'+value[-max(1,n//2):]) if middle else value[:n]+'…'
            if ft.measure(s)<=width:
                return s
            n-=1
        return '…'

    def title(self,x,y,value,width=467):
        for size in range(28,17,-1):
            if tkfont.Font(font=font(size,True)).measure(value)<=width:
                break
        self.text(x,y,self.fit(value,width,size,True),size,WHITE,True)

    def picture(self,x,y,name,tone=0):
        self.canvas.create_image(x,y,image=self.pictures[name,tone],anchor='nw')

    def rect(self,x,y,w,h,color=CARD,r=13):
        c=self.canvas
        c.create_rectangle(x+r,y,x+w-r,y+h,fill=color,outline='')
        c.create_rectangle(x,y+r,x+w,y+h-r,fill=color,outline='')
        for a,b in ((x,y),(x+w-2*r,y),(x,y+h-2*r),(x+w-2*r,y+h-2*r)):
            c.create_oval(a,b,a+2*r,b+2*r,fill=color,outline='')

    def button(self,key,x,y,w,text,fn,kind='normal',icon='',h=38):
        surface='card' if (self.tab=='copies' and 160<=y<=575) or (self.tab=='center' and 155<=y<=521) else 'bar' if y<80 else 'hero' if 255<=y<=265 and x<530 else 'card' if (self.tab=='folders' and y>370) or (self.tab=='settings' and y<480) else ''
        btn=ttk.Button(self.canvas,text=text,style=surface+kind+'.TButton',command=fn,cursor='hand2')
        if icon:
            btn.configure(image=self.pictures[icon,2 if kind=='primary' else 0 if kind=='chosen' else 1],
                          compound='left',text=('  '+text if text else ''))
        if self.busy:
            btn.state(['disabled'])
        self.canvas.create_window(x,y,window=btn,anchor='nw',height=h,width=w)
        self.buttons[key]=btn
        return btn

    def draw(self):
        if self.closed:
            return
        t=self.t
        c=self.canvas
        focus=None
        try:
            active=self.root.focus_get()
            focus=next((k for k,v in self.buttons.items() if v==active),None)
        except (KeyError,tk.TclError):
            pass
        for widget in c.winfo_children():
            widget.destroy()
        self.buttons={}
        c.delete('all')
        c.create_rectangle(0,0,W,80,fill=BAR,outline='')
        c.create_line(0,80,W,80,fill=LINE)
        c.create_image(28,16,image=self.logo,anchor='nw')
        self.text(85,15,'LIMIT',23,WHITE,True)
        self.text(86,46,'O L Y M P U S',10,MUTED,True)
        for key,x,w,label in [('folders',158,128,'Защита'),('copies',288,87,'Копии'),('archive',377,100,'Хранилище'),('settings',479,135,'Настройки')]:
            self.button(key,x,21,w,t(label),lambda key=key:self.navigate(key),'chosen' if key==self.tab else 'flat')
        for i,(code,label) in enumerate(LANGUAGES.items()):
            self.button(code,616+i*86,23,84,label,lambda code=code:self.switch(code),
                        'chosen' if self.t.code==code else 'flat',h=34)
        if self.tab=='folders':
            self.folders_page()
        elif self.tab=='copies':
            self.copies.draw()
        elif self.tab=='center':
            self.center.draw()
        elif self.tab=='settings':
            self.preferences()
        else:
            self.archive.draw()
        c.create_line(32,614,872,614,fill=LINE)
        if self.busy or self.notice:
            self.text(34,632,self.fit(t('Подожди…') if self.busy else self.notice,829),14,MINT,True)
        else:
            c.create_oval(36,637,44,645,fill=MINT,outline='')
            self.text(55,630,t('Работает в фоне'),13,MUTED)
            if self.links:
                self.text(865,630,t('Автозапуск включён' if self.onlogin.get() else 'Автозапуск выключен'),13,MUTED,anchor='ne')
            else:
                self.text(865,630,'OLYMPUS LIMIT   /   0.9.0',13,MUTED,anchor='ne')
        if focus in self.buttons:
            self.buttons[focus].focus_set()

    def folders_page(self):
        t=self.t
        records=self.records
        files=sum(g['files'] for g in records)
        gaps=sum(g['missed'] for g in records)
        paused=sum(bool(g['paused']) for g in records)
        warning=self.app.folders.warning
        alarms=sum(bool(g['alert']) for g in records)
        permanent=sum(g['system_ok'] for g in records)
        watching=sum(g['observed'] for g in records)
        live=any(g['smart'] and not g['alert'] and not g['waiting'] for g in records)
        self.canvas.create_image(32,104,image=self.art,anchor='nw')
        self.picture(60,129,'alert' if warning or gaps or alarms else 'pause' if paused else 'lock',3 if warning or gaps or alarms else 0)
        self.text(89,129,t('Папки Windows'),14,AMBER if warning or gaps or alarms else MINT,True)
        if self.pending:
            path=self.pending[0]
            self.title(60,158,path.name,351)
            self.text(61,202,self.fit(str(path),465,13,middle=True),13,MUTED)
            self.text(61,224,t('Выбери режим защиты'),14,MUTED,width=465)
            self.button('protect',59,260,145,t('Только чтение'),self.protect,'normal',h=45)
            self.button('smart',211,260,201,t('Умная защита'),self.smart,'chosen',h=45)
            self.button('system',419,260,106,'NTFS',self.system_protect,'primary','lock',45)
            self.button('cancel',419,157,106,t('Отмена'),self.cancel,h=36)
        elif not records and not warning:
            self.title(60,159,t('Выбери папку для защиты'))
            self.text(61,205,t('Запрети запись или работай как обычно с проверкой массовых изменений.'),15,'#bdd5df',width=445)
            self.button('choose',59,261,231,t('Выбрать папку'),self.choose,'primary','folder',45)
        else:
            title=('Проверь защиту папок' if warning or gaps else 'Проверь тревогу' if alarms else 'Системная защита включена' if permanent==len(records) and records else 'Умная защита включена' if live else 'Защита на паузе' if paused==len(records)
                   else 'Есть папки на паузе' if paused else 'Запись в файлы заблокирована' if files else 'В папках пока нет файлов')
            self.title(60,159,t(title))
            stat=f"{t('Файлы под защитой')}  {files}     ·     {t('Пропусков')}  {gaps}"
            if live or alarms:
                stat=f"{t('Наблюдение')}  {watching}    ·    {t('Только чтение')}  {files}    ·    {t('Пропусков')}  {gaps}"
            self.text(61,205,t(warning) if warning else stat,14,AMBER if warning or gaps or alarms else MUTED,width=462)
            if not warning and len(records)<4:
                self.button('choose',59,261,225,t('Добавить папку'),self.choose,'primary','add',45)
                if any(g['quick'] for g in records):
                    self.button('center',295,261,208,t(CENTER),lambda:self.navigate('center'),'chosen',h=45)
            elif not warning:
                self.button('center',59,261,225,t(CENTER),lambda:self.navigate('center'),'chosen',h=45)
        if not records or self.pending:
            self.text(34,354,t('Как это работает'),18,WHITE,True)
            self.rect(32,394,840,197)
            for i,(ic,head,sub) in enumerate([
                ('file','Только чтение','Запись запрещена, пока работает LIMIT. Можно включить паузу на 5 минут.'),
                ('device','Умная защита','Можно редактировать. Автоматические копии до 64 МиБ и тревога при опасных изменениях.'),
                ('lock','Системная защита NTFS','Windows блокирует запись для твоей учётной записи, даже когда LIMIT закрыт.')]):
                y=402+i*60
                self.picture(56,y+12,ic)
                self.text(94,y,t(head),15,WHITE,True)
                self.text(94,y+24,t(sub),14,MUTED,width=760)
        else:
            self.text(34,345,t('Мои папки'),18,WHITE,True)
            self.text(870,348,f'{len(records)} / 4',14,MUTED,True,anchor='ne')
            for i,g in enumerate(records):
                self.folder_row(g,381+i*56)
            if len(records)<4:
                self.text(36,393+len(records)*56,t('Запрет NTFS действует и после выхода из LIMIT.' if permanent else 'Новые файлы проверяются примерно каждые 4 секунды. Занятые файлы могут быть пропущены.'),
                          13,MUTED,width=820)

    def folder_row(self,g,y):
        t=self.t
        key=g['id']
        self.rect(32,y,840,51,r=10)
        self.picture(49,y+15,'alert' if g['missed'] or g['alert'] else 'pause' if g['paused'] else 'folder',
                     3 if g['missed'] or g['paused'] or g['alert'] else 0)
        self.text(82,y+4,self.fit(Path(g['path']).name,267,15,True),15,WHITE,True)
        if g['auto']:
            label='Проверь копии' if g['backup_error'] else 'Копии на паузе' if g['alert'] or g['missed'] or g['paused'] else 'Автокопирование'
            tag=t(label)
            path=self.fit(g['path'],max(52,251-tkfont.Font(font=font(12)).measure(tag)),12,middle=True)
            self.text(82,y+26,tag+'  ·  '+path,12,AMBER if g['backup_error'] or g['alert'] or g['missed'] or g['paused'] else MINT)
        else:
            self.text(82,y+26,self.fit(g['path'],266,12,middle=True),12,MUTED)
        if g['system']:
            label=('NTFS   ·   '+str(g['files'])) if g['system_ok'] else t('Проверь NTFS')
            self.text(364,y+15,self.fit(label,174,14,True),14,MINT if g['system_ok'] else AMBER,True)
            self.button('action'+key,542,y+7,176,t('Возобновить' if g['waiting'] else 'Снять защиту'),
                        (lambda:self.local(key,'retry')) if g['waiting'] else (lambda:self.system_remove(g)),h=37)
            self.button('details'+key,724,y+7,136,t('Подробнее'),lambda:self.system_info(g),h=37)
            return
        if g['smart']:
            label=('Папка без защиты' if g['waiting'] else 'Тревога' if g['alert'] else 'Наблюдение')
            count=g['alert']['count'] if g['alert'] else g['observed']
            self.text(364,y+15,self.fit(t(label)+('  '+str(count) if count or not g['alert'] else ''),174,14,True),14,AMBER if g['alert'] or g['missed'] else MINT,True)
            caption='Возобновить' if g['waiting'] else 'Разобрать' if g['alert'] else 'Запретить запись'
            action=(lambda:self.local(key,'retry')) if g['waiting'] else (lambda:self.review(g)) if g['alert'] else (lambda:self.local(key,'lock'))
            self.button('action'+key,542,y+7,176,t(caption),action,'red' if g['alert'] else 'normal',h=37)
            self.button('details'+key,724,y+7,136,t('Действия'),lambda:self.actions(g),h=37)
            return
        if g['paused']:
            remaining=max(0,math.ceil(g['paused']-time.monotonic()))
            label=f"{t('Пауза')}  {remaining//60}:{remaining%60:02}"
        elif g['waiting']:
            label=t('Папка без защиты')
        elif g['missed']:
            label=f"{t('Пропусков')}  {g['missed']}"
        else:
            label=f"{t('Файлы')}  {g['files']}"
        self.text(364,y+15,self.fit(label,175,14,True),14,AMBER if g['missed'] or g['paused'] else MINT,True)
        if g['quick']:
            act='resume' if g['paused'] or g['waiting'] else 'pause'
            self.button('action'+key,542,y+7,176,t('Возобновить' if act=='resume' else 'Пауза на 5 минут'),
                        lambda:self.local(key,act),'chosen' if act=='resume' else 'normal',h=37)
        else:
            self.button('manage'+key,542,y+7,176,t('Снять запрет'),lambda:self.archive.release(g),icon='lock',h=37)
        if g['quick'] and not g['paused'] and not g['waiting']:
            self.button('details'+key,724,y+7,136,t('Действия'),lambda:self.quick_menu(g),h=37)
            return
        caption='Подробнее' if not g['quick'] or g['missed'] else 'Снять запрет'
        self.button('details'+key,724,y+7,136,t(caption),lambda:self.details(g),h=37)

    def preferences(self):
        t=self.t
        self.title(33,103,t('Настройки'))
        self.button('center',630,99,242,t(CENTER),lambda:self.navigate('center'),'chosen')
        options=[
            ('login','device','Запускать при входе в Windows','После входа LIMIT проверит выбранные папки в фоне.',self.onlogin.get(),self.configure_login),
            ('shell','folder','Меню Проводника','Правый клик по папке → OLYMPUS LIMIT. Режим выбираешь в программе.',self.shell_on,self.configure_shell),
            ('control','lock','Пароль владельца','Запрашивать пароль для паузы, снятия защиты, экспорта копии и полного выхода.',self.app.folders.control,self.configure_control)]
        for i,(key,icon,title,body,enabled,fn) in enumerate(options):
            y=153+i*96
            self.rect(32,y,840,88)
            self.picture(56,y+15,icon)
            self.text(90,y+11,t(title),16,WHITE,True)
            self.text(90,y+38,t(body),13,MUTED,width=555)
            if self.links or key=='control':
                self.button(key,680,y+25,165,t('Выключить' if enabled else 'Включить'),fn,'chosen' if enabled else 'normal')
        self.text(36,455,t('Границы защиты'),15,AMBER,True)
        self.text(36,481,t('После полного выхода остаётся только системный запрет NTFS. Обычные блокировки и наблюдение приостанавливаются.'),14,MUTED,width=815)
        self.text(35,553,'OLYMPUS LIMIT    /    0.9.0',14,MUTED,True)
        self.button('quit',637,545,235,t('Полностью выйти…'),self.quit,'red')

    def sync_login(self):
        if self.links:
            try:
                self.onlogin.set(self.links.enabled())
                self.shell_on=self.shell.enabled()
                if self.onlogin.get()!=self.restart:
                    if restart_on_crash(self.onlogin.get()):
                        self.restart=self.onlogin.get()
            except Exception:
                self.notify(self.t('Проверь ярлык в автозагрузке'))

    def authorize(self,callback,*,toggle=False):
        if self.app.folders.safety.state['hello']:
            if toggle:
                return self.error(Problem('Сначала отключи Windows Hello в центре защиты.'))
            self.center.challenge(lambda:self.password(callback))
        else:
            self.password(callback,toggle=toggle)

    def password(self,callback,*,toggle=False):
        protected=self.app.folders.control
        if not protected and not toggle:
            callback()
            return
        create=toggle and not protected and not self.app.vault.db.exists()
        if create and self.app.vault.legacy.exists():
            return self.error(Problem('Сначала владелец должен открыть зашифрованный архив.'))
        fields=[('password','Пароль владельца',None)]
        msg=self.t('Подтверди действие паролем владельца хранилища.')
        if create:
            msg=self.t('Будет создано хранилище. Запомни пароль, восстановить его нельзя.')+' '+self.t('Пароль должен содержать 12–128 символов.')
            fields=[('password','Новый пароль',None),('confirm','Повтори пароль',None)]
        data=self.prompt('Пароль владельца',msg,fields,'Продолжить')
        if data is None:
            return
        if create and data['password']!=data.get('confirm'):
            return self.error(Problem('Пароли не совпадают.'))
        def approve():
            self.app.owner_check(data['password'],create=create)
            if toggle:
                self.app.folders.set_control(not protected)
        self.run(approve,lambda _:callback())

    def configure_control(self):
        self.authorize(lambda:self.notify(self.t('Список обновлён')),toggle=True)

    def configure_shell(self):
        try:
            self.shell.set(not self.shell_on)
        except Exception as exc:
            self.error(exc)
        self.sync_login()
        self.draw()

    def configure_login(self):
        def switch():
            try:
                if self.onlogin.get():
                    self.links.disable()
                else:
                    self.links.enable()
            except Exception as exc:
                self.error(exc)
            self.sync_login()
            self.draw()
        if self.onlogin.get():
            self.authorize(switch)
        else:
            switch()

    def prompt(self,title,body='',fields=(),accept='Продолжить',danger=False):
        """A local modal. Password values are never stored in preferences or session state."""
        if self.modal or self.busy:
            return None
        win=tk.Toplevel(self.root)
        self.modal=win
        win.withdraw()
        win.title(self.t(title))
        win.configure(bg=CARD,padx=24,pady=20)
        win.transient(self.root)
        win.resizable(False,False)
        def line(text,sz,color,bold=False):
            tk.Label(win,text=text,font=font(sz,bold),bg=CARD,fg=color,wraplength=465,
                     justify='left',anchor='w').pack(fill='x',pady=(0,10))
        line(self.t(title),21,WHITE,True)
        if body:
            if len(body)>295 or body.count('\n')>5:
                frame=tk.Frame(win,bg=BG)
                frame.pack(fill='x',pady=(0,12))
                label=tk.Text(frame,font=font(14),fg=MUTED,bg=BG,width=55,height=9,
                              padx=10,pady=8,borderwidth=0,wrap='word')
                bar=ttk.Scrollbar(frame,command=label.yview)
                bar.pack(side='right',fill='y')
                label.configure(yscrollcommand=bar.set)
                label.pack(fill='x')
                label.insert('end',body)
                label.configure(state='disabled')
            else:
                line(body,14,MUTED)
        inputs={}
        for key,caption,default in fields:
            line(self.t(caption),14,WHITE,True)
            ent=tk.Entry(win,relief='flat',font=font(16),fg=WHITE,bg=BG,insertbackground=MINT,
                         highlightthickness=1,highlightbackground=LINE,highlightcolor=MINT,
                         show='●' if default is None else '',width=44,exportselection=False)
            ent.pack(fill='x',ipady=7,pady=(0,12))
            ent.insert(0,default or '')
            inputs[key]=ent
        values=[]
        def submit(event=None):
            values.append({key:e.get() for key,e in inputs.items()})
            win.destroy()
        bottom=tk.Frame(win,bg=CARD)
        bottom.pack(fill='x',pady=(10,0))
        ok=ttk.Button(bottom,text=self.t(accept),style='red.TButton' if danger else 'primary.TButton',command=submit)
        ok.pack(side='right',ipady=4)
        cancel=ttk.Button(bottom,text=self.t('Отмена'),style='normal.TButton',command=win.destroy)
        if accept!='Закрыть':
            cancel.pack(side='right',padx=9,ipady=4)
        win.bind('<Escape>',lambda _:win.destroy())
        if not danger:
            for e in inputs.values():
                e.bind('<Return>',submit)
        win.update_idletasks()
        x=self.root.winfo_rootx()+max(0,(self.root.winfo_width()-win.winfo_reqwidth())//2)
        y=self.root.winfo_rooty()+max(0,(self.root.winfo_height()-win.winfo_reqheight())//2)
        win.geometry(f'+{x}+{y}')
        win.deiconify()
        win.grab_set()
        win.after(20,lambda:next(iter(inputs.values()),cancel if danger else ok).focus_set())
        try:
            self.root.wait_window(win)
        finally:
            self.modal=None
        return values[0] if values else None

    def details(self,g):
        t=self.t
        def issue(text):
            part,sep,reason=text.rpartition(' — ')
            return part+sep+t(reason)
        lines=[g['path'],f"{t('Файлы под защитой')}  {g['files']}     ·     {t('Пропусков')}  {g['missed']}"]
        if g['checked']:
            lines.append(t('Обход')+'   '+time.strftime('%H:%M:%S',time.localtime(g['checked'])))
        if g['issues']:
            lines.extend(issue(s)[:110] for s in g['issues'][:5])
        lines.append(t('Правило будет удалено. Снимки хранилища и история копий сохранятся.'))
        if self.prompt('Снять запрет записи?','\n\n'.join(lines),accept='Снять запрет',danger=True) is not None:
            if g['quick']:
                self.local(g['id'],'forget')
            else:
                self.archive.release(g)

    def navigate(self,key):
        if self.busy or self.modal:
            return
        self.tab=key
        self.notice=''
        self.canvas.yview_moveto(0)
        if key=='settings':
            self.sync_login()
        if key=='copies':
            self.copies.revision=-1
        if key=='archive' and self.archive.token:
            self.archive.refresh()
        else:
            self.draw()

    def switch(self,code):
        try:
            self.t.set(code)
            self.notice=''
        except OSError:
            self.error(Problem('Не удалось сохранить язык.'))
        self.state=None
        self.redraw()

    def notify(self,msg):
        self.notice=msg
        self.notice_until=time.monotonic()+5

    def error(self,exc):
        text=str(exc) if isinstance(exc,(Problem,RuntimeError)) else 'Не удалось выполнить действие. Проверь доступ и повтори попытку.'
        messagebox.showerror('OLYMPUS LIMIT',self.t(text),parent=self.root)

    def choose(self):
        if self.busy or self.modal:
            return
        self.tab='folders'
        self.pending=None
        self.draw()
        path=filedialog.askdirectory(parent=self.root,mustexist=True,title=self.t('Выбрать папку'))
        if path:
            self.run(lambda:self.app.folders.preview(path),self.preview)

    def preview(self,selection):
        self.pending=selection
        self.draw()
        self.buttons['protect'].focus_set()

    def cancel(self):
        self.pending=None
        self.draw()

    def protect(self):
        selection=self.pending
        if selection and not self.busy:
            self.pending=None
            self.run(lambda:self.app.folders.protect_local(selection),
                     lambda r:self.notify(self.t('Часть файлов осталась без защиты. Проверь список.' if r['missed']
                                                else 'В папках пока нет файлов' if not r['files'] else 'Защита папок работает')))

    def from_explorer(self,path):
        if self.busy or self.modal:
            return
        self.navigate('folders')
        self.pending=None
        self.run(lambda:self.app.folders.preview(path),self.preview)

    def smart(self):
        selection=self.pending
        if selection and not self.busy:
            self.pending=None
            self.run(lambda:self.app.folders.smart_local(selection),
                     lambda _:self.notify(self.t('Копия зашифрована. Наблюдение включено.')))

    def system_protect(self,g=None):
        t=self.t
        selection=self.pending
        if self.busy or (g is None and not selection):
            return
        path=g['path'] if g else str(selection[0])
        body=path+'\n\n'+t('Windows запретит изменение, создание и удаление файлов для твоей учётной записи даже после выхода из LIMIT. Чтение останется доступным.')+'\n\n'+t('Для редактирования открой LIMIT и нажми «Снять защиту». Сними запрет до удаления программы или переноса папки.')
        if self.prompt('Системная защита',body,accept='Включить',danger=True) is None:
            return
        if g:
            self.local(g['id'],'system')
        else:
            def apply():
                self.pending=None
                self.run(lambda:self.app.folders.system_local(selection),
                         lambda _:self.notify(t('Запрет NTFS действует и после выхода из LIMIT.')))
            self.authorize(apply)

    def system_remove(self,g,keep=False):
        t=self.t
        msg=('Запрет NTFS будет снят. Обычная защита продолжится, пока работает LIMIT.' if keep else
             'LIMIT снимет свой запрет NTFS и удалит правило. Остальные разрешения Windows и история копий сохранятся.')
        if self.prompt('Только в LIMIT' if keep else 'Снять защиту',g['path']+'\n\n'+t(msg),
                       accept='Продолжить',danger=True) is not None:
            self.local(g['id'],'local_only' if keep else 'forget')

    def system_info(self,g):
        t=self.t
        lines=[g['path'],t('Запрет NTFS действует и после выхода из LIMIT.' if g['system_ok'] else 'Системная защита не подтверждена.'),
               t('Запрет относится к твоей учётной записи. Владелец или администратор может изменить права Windows.')]
        for issue in g['issues'][:3]:
            name,sep,reason=issue.rpartition(' — ')
            lines.append(name+sep+t(reason))
        lines.append(t('Чтобы оставить только обычную защиту, выбери «Только в LIMIT».'))
        if self.prompt('Системная защита','\n\n'.join(lines),
                       accept='Закрыть' if g['waiting'] else 'Только в LIMIT') is not None and not g['waiting']:
            self.system_remove(g,keep=True)

    def quick_menu(self,g):
        self.archive.menu('details'+g['id'],[('Системная защита NTFS',lambda:self.system_protect(g)),
                                             ('Умная защита',lambda:self.convert(g)),
                                             ('Подробнее' if g['missed'] else 'Снять запрет',lambda:self.details(g))])

    def convert(self,g):
        t=self.t
        body=g['path']+'\n\n'+t('Можно редактировать. Автоматические копии до 64 МиБ и тревога при опасных изменениях.')+'\n\n'+t('Запись разрешена. Первая серия изменений может пройти до блокировки.')
        if self.prompt('Умная защита',body,accept='Разрешить запись',danger=True) is not None:
            self.local(g['id'],'convert')

    def actions(self,g):
        key=g['id']
        items=[('Подробнее',lambda:self.review(g)),('Сохранить ZIP',lambda:self.export_point(key))]
        if not (g['waiting'] or g['alert']):
            items.append(('Обновить копию',lambda:self.refresh_point(key)))
        items.extend([('',None),('Снять защиту',lambda:self.forget_smart(g))])
        self.archive.menu('details'+key,items)

    def review(self,g):
        t=self.t
        a=g['alert']
        lines=[g['path']]
        if a:
            lines.extend([t(REASONS.get(a['reason'],REASONS['checks'])),time.strftime('%Y-%m-%d   %H:%M:%S',time.localtime(a['ts']))])
            if a['count']:
                lines.append(t('Затронуто файлов')+'   '+str(a['count']))
                lines.extend(a['examples'])
            lines.append(t('Для восстановления выбери «Действия» → «Сохранить ZIP». Проверь файлы перед возобновлением. Изменения не отменяются.'))
        else:
            lines.append(t('Запись разрешена. Первая серия изменений может пройти до блокировки.'))
        if g['missed']:
            lines.append(t('Пропусков')+'   '+str(g['missed']))
            lines.extend(g['issues'][:3])
        can_resume=a and not g['waiting'] and a['reason']!='copy'
        if self.prompt('Умная защита','\n'.join(lines),accept='Разрешить запись' if can_resume else 'Закрыть',danger=bool(can_resume)) is not None and can_resume:
            self.local(g['id'],'rearm')

    def export_point(self,key):
        if self.prompt('Сохранить ZIP',self.t('ZIP не зашифрован. Выбери безопасное место и новое имя. Оригиналы не изменятся.'),accept='Сохранить ZIP') is None:
            return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.zip',initialfile='LIMIT-'+time.strftime('%Y%m%d-%H%M%S')+'.zip',filetypes=[('ZIP','*.zip')])
        if path:
            self.local(key,'export',path)

    def refresh_point(self,key):
        if self.prompt('Обновить копию',self.t('Текущие файлы заменят прежнюю копию. Сначала проверь содержимое папки.'),accept='Обновить копию',danger=True) is not None:
            self.local(key,'update')

    def forget_smart(self,g):
        if self.prompt('Снять защиту',g['path']+'\n\n'+self.t('Исходная копия умного режима будет удалена. При необходимости сохрани ZIP. История на вкладке «Копии» останется.'),accept='Снять защиту',danger=True) is not None:
            self.local(g['id'],'forget')

    def local(self,key,act,destination=None):
        def execute():
            label={'system':'Запрет NTFS действует и после выхода из LIMIT.','convert':'Копия зашифрована. Наблюдение включено.','forget':'Правило снято','pause':'Через 5 минут LIMIT снова проверит папку.',
                   'export':'ZIP сохранён','update':'Копия обновлена'}.get(act,'Список обновлён')
            self.run(lambda:self.app.folders.local_action(key,act,authorized=True,destination=destination),
                     lambda _:self.notify(self.t(label)))
        if act in ('resume','retry','lock'):
            execute()
        else:
            self.authorize(execute)

    def run(self,operation,success):
        if self.busy or self.closed:
            return
        self.busy=True
        self.notice=''
        self.draw()
        def work():
            try:
                value=operation()
            except Exception as exc:
                self.result.put((None,exc))
            else:
                self.result.put((success,value))
        threading.Thread(target=work,name='LIMIT task',daemon=True).start()
        self.root.after(35,self.finish)

    def finish(self):
        try:
            callback,value=self.result.get_nowait()
        except queue.Empty:
            self.root.after(40,self.finish)
            return
        self.busy=False
        if self.seal_pending:
            self.finish_seal()
        elif callback:
            try:
                callback(value)
            except Exception as exc:
                self.error(exc)
        else:
            if isinstance(value,Problem) and value.status==401:
                self.archive.clear()
            self.error(value)
        if not self.busy and not self.closed:
            self.state=None
            self.redraw()

    def escape(self,event):
        if not self.busy and not self.modal and event.widget.winfo_toplevel()==self.root:
            if self.tab!='folders':
                self.navigate('folders')
            elif self.pending:
                self.cancel()

    def show(self):
        self.sync_login()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if not self.busy:
            self.state=None
            self.redraw()

    def seal(self):
        if not self.app.lock.acquire(blocking=False):
            return False
        try:
            self.app.sessions.clear()
            self.app.vault.close()
            self.archive.clear()
            return True
        finally:
            self.app.lock.release()

    def hide(self):
        if self.modal:
            self.modal.destroy()
        self.pending=None
        self.tab='folders'
        self.notice=''
        if not self.tray.visible:
            self.root.iconify()
        else:
            self.root.withdraw()
        self.finish_seal()

    def finish_seal(self):
        if self.closed:
            return
        self.seal_pending=self.busy or not self.seal()
        if not self.seal_pending:
            self.state=None
            self.redraw()

    def invoke(self,action):
        if self.closed or self.modal:
            return
        if action==1:
            self.show()
        elif action==2:
            self.show()
            self.choose()
        elif action==3:
            self.finish_seal()
        elif action==4:
            self.quit()

    def redraw(self):
        if self.busy or self.closed:
            return
        t=self.t
        if not self.app.folders.mutex.acquire(timeout=.045):
            if self.state is None and not self.closed:
                self.root.after(75,self.redraw)
            return
        try:
            self.records=self.app.folders.status()
        finally:
            self.app.folders.mutex.release()
        warning=self.app.folders.warning
        alarms={(g['id'],g['alert']['ts']) for g in self.records if g['alert']}
        if alarms-self.reported:
            self.tray.alert()
        self.reported=alarms
        safety=self.app.folders.safety
        backups={g['id'] for g in self.records if g['backup_error'] or g['id'] in safety.disk or
                 safety.report.get(g['id'],(0,''))[1]==UNAVAILABLE}
        if backups-self.backup_notices:
            self.tray.alert('Проверь копирование')
        self.backup_notices=backups
        issue=warning or alarms or backups or safety.fault or any(r['missed'] or r['backup_error'] for r in self.records)
        paused=any(r['paused'] for r in self.records)
        count=sum(r['files']+r['observed'] for r in self.records)
        text=('Нужна проверка защиты' if issue else 'Есть папки на паузе' if paused else
              'Папки ещё не выбраны' if not self.records else 'В папках пока нет файлов' if not count else 'Защита папок работает')
        self.tray.update('OLYMPUS LIMIT · '+t(text)+' · '+t('Файлы')+' '+str(count))
        version=(t.code,self.tab,self.notice,warning,safety.revision,self.app.folders.history_revision,[(r['id'],r['files'],r['observed'],r['alert'],r['system'],r['system_ok'],r['auto'],r['backup_error'],r['missed'],r['waiting'],
                 max(0,math.ceil(r['paused']-time.monotonic()))) for r in self.records])
        if self.tab not in ('folders','copies','center') and self.state and self.state[:3]==version[:3]:
            return
        if self.state!=version:
            self.state=version
            self.draw()

    def update(self):
        if self.closed:
            return
        if not self.busy:
            self.app.idle()
            if self.archive.token and self.archive.token not in self.app.sessions:
                self.archive.clear()
                if self.modal:
                    self.modal.destroy()
                self.state=None
            if self.notice and time.monotonic()>=self.notice_until:
                self.notice=''
            if self.tab=='folders' or not self.modal:
                self.redraw()
        if win32event.WaitForSingleObject(self.event,0)==win32event.WAIT_OBJECT_0:
            self.show()
            selected=consume(self.app.vault.path)
            if selected:
                self.from_explorer(selected)
        self.root.after(500,self.update)

    def quit(self):
        self.show()
        if self.busy or self.modal:
            return
        if self.prompt('Остановить LIMIT?',self.t('Системный запрет NTFS сохранится. Остальные блокировки и наблюдение остановятся. Выйти из LIMIT?'),
                       accept='Полностью выйти…',danger=True) is not None:
            self.authorize(self.shutdown)

    def shutdown(self):
        if self.closed:
            return
        self.closed=True
        self.root.withdraw()
        if hasattr(self.app.folders.pick,'stopped'):
            self.app.folders.pick.stopped.set()
        if self.restart:
            restart_on_crash(False)
        self.tray.close()
        self.event.Close()
        self.app.close()
        self.root.destroy()
