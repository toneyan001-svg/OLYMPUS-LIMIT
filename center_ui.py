# SPDX-License-Identifier: MPL-2.0
"""Native protection center. All file and account operations require a user gesture."""
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import win32gui
import hello
import portable
import releases
from safety import GOOD,SMART,AUTO
from smart import REASONS
from vault import Problem,MIB

LEVEL={'high':'Высокая','normal':'Обычная','low':'Низкая'}
MINT,WHITE,MUTED,AMBER='#67e9c5','#edf5fc','#a9bfd3','#ffc489'
CENTER='Центр защиты'
DISK='Внешние копии'
EDIT='Редактор'
JOURNAL='Журнал тревог'
VERIFY='Проверить EXE'
UPDATES='Обновления'
HELLO='Windows Hello'


def stamp(ts):
    return time.strftime('%d.%m.%Y   %H:%M',time.localtime(ts))


class Center:
    def __init__(self,p):
        self.p=p
        self.t=p.t
        self.f=p.app.folders
        self.s=self.f.safety
        self.key=None

    def pick(self,key):
        self.key=key
        self.p.draw()

    def draw(self):
        p,t,s=self.p,self.t,self.s
        folders={r['id']:r for r in p.records if r['quick']}
        if self.key not in folders:
            self.key=next(iter(folders),None)
        k=self.key
        opt=s.option(k)
        g=folders.get(k,{})
        p.title(34,100,t(CENTER))
        p.button('updates',385,98,221,t(UPDATES),self.updates)
        p.button('events',625,98,245,t(JOURNAL)+'   ·   '+str(len(s.state['events'])),lambda:p.authorize(self.events))
        p.rect(32,155,840,134)
        p.picture(54,177,'folder')
        p.text(92,173,p.fit(g.get('path',t('Выбери папку для защиты')),511,16,True,True),16,WHITE,True)
        if len(folders)>1:
            choices=[(p.fit(r['path'],480,14,middle=True),lambda key=key:self.pick(key)) for key,r in folders.items()]
            p.button('folderList',631,168,218,t('Выбрать папку')+'  ▾',lambda:p.archive.menu('folderList',choices),h=33)
        ts,issue=s.report.get(k,(0,''))
        issue=s.fault or s.disk.get(k) or g.get('backup_error') or issue
        if g.get('alert') or g.get('missed') or g.get('paused') or g.get('waiting'):
            issue='Проверь защиту папок'
        status=t(issue or (GOOD if ts else 'Проверить сейчас'))
        p.text(55,216,p.fit(status,548,15,True),15,AMBER if issue else MINT,True)
        p.text(55,246,(stamp(ts)+'   ·   ' if ts else '')+t('Проверка каждый час'),13,MUTED)
        p.button('check',631,220,218,t('Проверить сейчас'),self.check,'primary')
        p.rect(32,303,411,221)
        p.picture(54,322,'device')
        p.text(91,322,t('Умная защита'),16,WHITE,True)
        mark=opt.get('marker')
        if g.get('smart'):
            status=t('Чувствительность')+'  ·  '+t(LEVEL[opt.get('level','normal')])
        else:
            status=t(SMART)
        p.text(55,355,status,13,MUTED,width=362)
        p.button('levels',53,398,366,t('Чувствительность')+'  ▾',lambda:self.levels(k))
        p.button('marker',53,452,366,t('Отключить датчик' if mark else 'Добавить контрольный файл'),lambda:self.marker(k,mark))
        for b in ('levels','marker'):
            if not (g.get('smart') and not g.get('alert')) and not (b=='marker' and mark):
                p.buttons[b].state(['disabled'])
        p.rect(457,303,415,221)
        p.picture(478,322,'file')
        p.text(516,322,t('Документы и копии'),16,WHITE,True)
        cfg=opt.get('disk')
        status=(t(DISK)+'  ·  '+stamp(cfg['saved'])) if cfg else t('Можно подключить другой диск.')
        p.text(479,355,status,13,AMBER if s.disk.get(k) else MUTED,width=370)
        p.button('edit',478,398,372,t('Работать с файлом')+'  ▾',lambda:self.edits(k,g))
        p.button('external',478,452,372,t(DISK)+'  ▾',lambda:self.external(k,cfg,g))
        if not k:
            for b in ('check','edit'):
                p.buttons[b].state(['disabled'])
        p.button('hello',33,546,278,HELLO+'  ·  '+t('Выключить' if s.state['hello'] else 'Включить'),self.hello)
        p.button('verify',324,546,261,t(VERIFY),self.verify)
        p.button('history',598,546,273,t('Резервные копии'),lambda:p.navigate('copies'),'chosen')

    def check(self):
        self.p.run(lambda:self.s.tick(True),lambda _:self.p.notify(self.t('Список обновлён')))

    def perform(self,fn,done=None):
        self.p.authorize(lambda:self.p.run(fn,done or (lambda _:self.p.notify(self.t('Список обновлён')))))

    def levels(self,key):
        items=[(v,lambda l=l:self.perform(lambda:self.s.sensitivity(key,l))) for l,v in LEVEL.items()]
        self.p.archive.menu('levels',items)

    def marker(self,key,mark):
        msg=('LIMIT перестанет проверять этот файл. Сам файл останется в папке.' if mark else
             'LIMIT создаст маленький текстовый файл. Его изменение или удаление вызовет тревогу и блокировку доступных файлов.')
        if self.p.prompt('Контрольный файл',self.t(msg),accept='Выключить' if mark else 'Включить') is not None:
            self.perform(lambda:self.s.marker(key,not mark))

    def events(self):
        t=self.t
        lines=[]
        for e in self.s.state['events']:
            lines.extend([stamp(e['ts'])+'   ·   '+t(REASONS.get(e['reason'],REASONS['checks'])),e['path'],
                          t('Затронуто файлов')+'   '+str(e['count'])+'   ·   '+t('Только чтение')+'   '+str(e['blocked'])+
                          '   ·   '+t('Пропусков')+'   '+str(e['missed'])])
            lines.extend(e['examples'])
            lines.append(t('Возможная программа по журналу Windows')+'   ·   '+(e['candidate'] or t('Нет данных')))
            lines.append('')
        self.p.prompt(JOURNAL,'\n'.join(lines) or t('Тревог пока нет.'),accept='Закрыть')

    def external(self,k,cfg,g):
        items=[]
        if k:
            if cfg:
                items.append(('Указать прежнюю папку диска',lambda:self.reconnect(k)))
                items.append(('Отключить диск',lambda:self.disconnect(k,cfg)))
            else:
                items.append(('Подключить диск',lambda:self.connect(k,g)))
        items.append(('Восстановить из .limit',lambda:self.p.authorize(self.restore)))
        self.p.archive.menu('external',items)

    def reconnect(self,k):
        folder=filedialog.askdirectory(parent=self.p.root,title=self.t('Указать прежнюю папку диска'),mustexist=True)
        if folder:
            self.perform(lambda:self.s.reconnect(k,folder))

    def disconnect(self,k,cfg):
        if self.p.prompt(DISK,cfg['path']+'\n\n'+self.t('Сохранённые копии останутся на диске.'),accept='Выключить') is not None:
            self.perform(lambda:self.s.disconnect(k))

    def connect(self,k,g):
        p,t=self.p,self.t
        if not g['auto']:
            return p.error(Problem(AUTO))
        folder=filedialog.askdirectory(parent=p.root,title=t(portable.SEPARATE),mustexist=True)
        if not folder:
            return
        msg=t('На другом томе будут храниться зашифрованные копии без автоудаления. Для восстановления нужен пароль. Запиши его отдельно.')+' '+t('Пароль должен содержать 12–128 символов.')
        a=p.prompt(DISK,folder+'\n\n'+msg,[('pw','Новый пароль',None),('again','Повтори пароль',None)],'Включить')
        if a is not None:
            if a['pw']!=a['again']:
                return p.error(Problem('Пароли не совпадают.'))
            self.perform(lambda:self.s.connect(k,folder,a['pw']),lambda _:p.notify(t('Копия создана')))

    def restore(self):
        p,t=self.p,self.t
        name=filedialog.askopenfilename(parent=p.root,filetypes=[('LIMIT','*.limit')])
        if not name:
            return
        confirm=p.prompt(DISK,t('Выбери место вне защищённых папок. LIMIT создаст новую папку с незашифрованными файлами. Оригиналы не изменятся.'),[('pw','Пароль',None)])
        if confirm is not None:
            parent=filedialog.askdirectory(parent=p.root,mustexist=True)
            if parent:
                p.run(lambda:portable.restore(self.f,name,confirm['pw'],parent),self.saved)

    def saved(self,path):
        messagebox.showinfo('OLYMPUS LIMIT',str(path),parent=self.p.root)

    def edits(self,key,g):
        self.p.archive.menu('edit',[
            ('Изменить текст в LIMIT',lambda:self.p.authorize(lambda:self.select(key,g,True))),
            ('Создать рабочую копию',lambda:self.p.authorize(lambda:self.select(key,g,False)))])

    def select(self,key,g,edit):
        p,t=self.p,self.t
        name=filedialog.askopenfilename(parent=p.root,initialdir=g['path'],filetypes=[('UTF-8','*.txt *.md *.csv *.json *.log *.xml *.ini *.yaml *.yml')] if edit else [])
        if not name:
            return
        if edit:
            p.run(lambda:self.s.document(key,name),lambda result:self.editor(key,*result))
        elif p.prompt('Создать рабочую копию',t('Копия будет доступна для записи и не зашифрована. Оригинал останется под защитой.')) is not None:
            parent=filedialog.askdirectory(parent=p.root,mustexist=True)
            if parent:
                p.run(lambda:self.s.working_copy(key,name,parent),self.saved)

    def editor(self,key,file,original):
        p,t=self.p,self.t
        try:
            if len(original)>MIB or b'\0' in original:
                raise ValueError()
            text=original.decode('utf-8-sig')
        except ValueError:
            return p.error(Problem('Редактор поддерживает текст UTF-8 до 1 МиБ. Для других файлов создай рабочую копию.'))
        win=tk.Toplevel(p.root)
        win.transient(p.root)
        p.modal=win
        win.title(t(EDIT)+'   ·   '+file.name)
        win.configure(bg='#162638',padx=18,pady=16)
        tk.Label(win,text=t('Новая версия появится в разделе «Копии». Оригинал не изменится.'),
                 fg=MINT,bg='#162638',font=('Segoe UI',-14),wraplength=600).pack(anchor='w')
        area=tk.Text(win,bg='#0e1b29',fg=WHITE,insertbackground=MINT,font=('Consolas',-15),wrap='word',
                     borderwidth=0,padx=12,pady=10,undo=True,width=68,height=18)
        area.pack(fill='both',expand=True,pady=14)
        area.insert('1.0',text.replace('\r\n','\n'))
        area.focus_set()
        result=[]
        def submit():
            value=area.get('1.0','end-1c')
            if '\r\n' in text and '\n' not in text.replace('\r\n',''):
                value=value.replace('\n','\r\n')
            result.append(value.encode('utf-8-sig' if original.startswith(b'\xef\xbb\xbf') else 'utf8'))
            win.destroy()
        ttk.Button(win,text=t('Сохранить версию'),style='primary.TButton',command=submit).pack(side='right',ipady=6)
        ttk.Button(win,text=t('Отмена'),style='normal.TButton',command=win.destroy).pack(side='right',padx=10,ipady=6)
        win.grab_set()
        try:
            p.root.wait_window(win)
        finally:
            p.modal=None
        if result:
            def done(uid):
                p.copies.pick(uid)
                p.notify(t('Версия сохранена в разделе «Копии».'))
            p.run(lambda:self.s.save_edit(key,file,original,result[0]),done)

    def challenge(self,done):
        hwnd=win32gui.GetAncestor(self.p.root.winfo_id(),2)
        self.p.run(lambda:hello.confirm(hwnd),lambda _:done())

    def hello(self):
        p,t=self.p,self.t
        on=self.s.state['hello']
        if not self.f.control:
            return p.prompt(HELLO,t('Сначала включи пароль владельца в настройках. Он нужен для отключения Windows Hello при потере доступа.'),accept='Закрыть')
        msg=t('Для важных действий LIMIT запросит Windows Hello и пароль владельца. Отключить Windows Hello можно паролем владельца.')
        if p.prompt(HELLO,msg,accept='Выключить' if on else 'Включить') is None:
            return
        def save():
            self.s.save(hello=not on)
            p.notify(t('Список обновлён'))
        p.password(save if on else lambda:self.challenge(save))

    def updates(self):
        from limit import VERSION
        p,t=self.p,self.t
        info=t('LIMIT проверит последнюю стабильную версию на GitHub. GitHub увидит твой IP-адрес. Файлы и настройки не отправляются. Установка вручную.')
        if p.prompt(UPDATES,'OLYMPUS LIMIT '+VERSION+'\n\n'+info,accept='Проверить на GitHub') is None:
            return
        def show(version):
            if not version:
                return p.prompt(UPDATES,t('Более новой версии нет.')+'  ·  '+VERSION,accept='Закрыть')
            text=t('Доступна новая версия')+'  ·  '+version+'\n\n'+t('Сохрани EXE и файл .exe.sig рядом. Перед запуском выбери «Проверить EXE».')
            if p.prompt(UPDATES,text+'\n\n'+releases.RELEASE_PAGE,accept='Открыть GitHub') is not None:
                import webbrowser
                webbrowser.open(releases.RELEASE_PAGE)
        p.run(releases.latest_version,show)

    def verify(self):
        p,t=self.p,self.t
        if p.prompt(VERIFY,t('Распакуй ZIP релиза. Выбери EXE рядом с .sig. LIMIT проверит подпись проекта без запуска программы. Это отдельная проверка от подписи Windows.')) is not None:
            file=filedialog.askopenfilename(parent=p.root,filetypes=[('OLYMPUS LIMIT','OLYMPUS-LIMIT-*.exe')])
            if file:
                p.run(lambda:releases.verify_release(file),lambda version:p.notify(t('Подпись проекта подтверждена')+'   ·   '+version))
