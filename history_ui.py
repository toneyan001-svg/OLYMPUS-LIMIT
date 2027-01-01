# SPDX-License-Identifier: MPL-2.0
"""Version selection and explicit recovery to a new folder in the desktop app."""
from pathlib import Path
import time
from tkinter import filedialog,messagebox
from history import UNAVAILABLE
from center_ui import EDIT


class HistoryUI:
    def __init__(self,panel):
        self.p=panel
        self.t=panel.t
        self.f=panel.app.folders
        self.key=None
        self.rows=[]
        self.revision=-1
        self.error=False

    def pick(self,key):
        self.key=key
        self.p.navigate('copies')

    def select(self,groups):
        items=[]
        for key,path in groups.items():
            caption=self.p.fit(path,590,13,middle=True)
            if not any(g['id']==key for g in self.p.records):
                caption+='  ·  '+self.t(EDIT if key.startswith('edit-') else 'Без правила')+' '+key[-4:]
            items.append((caption,lambda k=key:self.pick(k)))
        self.p.archive.menu('sources',items)

    def draw(self):
        p,t=self.p,self.t
        mint,white,muted,amber='#67e9c5','#edf5fc','#a9bfd3','#ffc489'
        revision=self.f.history_revision
        if self.revision!=revision:
            try:
                self.rows=self.f.history.list()
                self.error=False
                self.revision=revision
            except Exception:
                self.error=True
                self.rows=[]
        active={g['id']:g for g in p.records if g['quick']}
        groups={key:g['path'] for key,g in active.items()}
        for row in self.rows:
            groups.setdefault(row['key'],row['path'] or t('Копия повреждена'))
        p.title(34,103,t('Резервные копии'),450)
        if self.error:
            p.text(36,190,t(UNAVAILABLE),16,amber,width=740)
            return
        if not groups:
            p.rect(32,164,840,190)
            p.picture(57,195,'folder')
            p.text(94,191,t('Добавь папку в разделе «Защита»'),18,white,True,width=725)
            p.text(94,234,t('В умном режиме копии создаются автоматически. Для остальных папок включи их здесь.'),14,muted,width=720)
            p.button('selectFolder',94,289,224,t('Выбрать папку'),p.choose,'primary','folder',42)
            return
        if self.key not in groups:
            self.key=next(iter(groups))
        key=self.key
        g=active.get(key)
        items=[x for x in self.rows if x['key']==key]
        label=Path(groups[key]).name
        if g is None:
            label+='  ·  '+t(EDIT if key.startswith('edit-') else 'Без правила')
        p.button('sources',502,101,370,p.fit(label,302,13,True)+'    ▾',lambda:self.select(groups),icon='folder',h=42)
        p.rect(32,160,840,122)
        blocked=g and (g['alert'] or g['waiting'] or g['paused'] or g['missed'])
        problem=g and g['backup_error']
        status=('Копирование приостановлено.' if blocked else 'Проверь копирование' if problem else
                'Автокопирование включено' if g and g['auto'] else 'Автокопирование выключено' if g else 'Сохранённые версии')
        p.picture(54,178,'alert' if blocked or problem else 'lock',3 if blocked or problem else 0)
        p.text(87,176,p.fit(t(status),450,16,True),16,amber if blocked or problem else mint,True)
        p.text(56,208,p.fit(groups[key],463,13,middle=True),13,white)
        hint=(problem or ('При тревоге новые копии не создаются.' if blocked else
              'Сохраняются только изменения. До 64 МиБ на папку.' if g else 'Версия сохранена в разделе «Копии».' if key.startswith('edit-') else 'Правило снято. Версии доступны для восстановления.'))
        p.text(56,233,t(hint),13,muted,width=465)
        if g:
            p.button('autosave',537,199,126,t('Выключить' if g['auto'] else 'Включить'),
                     lambda:self.toggle(key,g['auto']),'chosen' if g['auto'] else 'normal',h=42)
            if not blocked:
                p.button('copyNow',672,199,181,t('Создать копию'),lambda:self.action(key,'now'),'primary',h=42)
        p.text(34,300,t('История версий'),17,white,True)
        p.text(870,303,str(len(items))+' / 5',14,muted,True,anchor='ne')
        if not items:
            p.text(36,365,t('Здесь появится первая зашифрованная копия.'),15,muted,width=800)
        for i,row in enumerate(items):
            y=335+i*47
            broken=row.get('broken')
            p.rect(32,y,840,43,r=9)
            p.picture(51,y+11,'alert' if broken else 'file',3 if broken else 0)
            stamp=t('Копия повреждена') if broken else time.strftime('%d.%m.%Y   %H:%M:%S',time.localtime(row['created']))
            p.text(82,y+11,stamp,14,amber if broken else white,True)
            if not broken:
                size=row['size']
                size=f'{size/1048576:.1f} MiB' if size>=1048576 else f'{max(1,(size+1023)//1024)} KiB'
                p.text(258,y+11,f"{t('Файлы')}  {row['count']}   ·   {size}",13,muted)
                if i==len(items)-1:
                    p.text(452,y+11,p.fit(t('Первая'),116,13,True),13,mint,True)
                p.button('recover'+str(i),578,y+5,161,t('Восстановить'),lambda r=row:self.restore(r),'chosen',h=33)
                p.button('zip'+str(i),746,y+5,55,'ZIP',lambda r=row:self.export(r),h=33)
            p.button('removeCopy'+str(i),809,y+5,47,'×',lambda r=row:self.remove(r),'red',h=33)
        p.text(35,576,t('Первая копия и четыре последние версии хранятся на этом ПК. Нужна также копия на другом носителе.'),13,muted,width=832)

    def toggle(self,key,on):
        msg=('Новые версии больше не будут создаваться автоматически. Сохранённые копии останутся.' if on else
             'LIMIT сохранит первую и четыре последние версии в этом профиле Windows. После снятия правила копии останутся в истории.')
        if self.p.prompt('Автокопирование',self.t(msg),accept='Выключить' if on else 'Включить',danger=on) is not None:
            self.action(key,'auto_off' if on else 'auto_on')

    def restore(self,row):
        if self.p.prompt('Восстановить',self.t('Выбери место вне защищённых папок. LIMIT создаст новую папку с незашифрованными файлами. Оригиналы не изменятся.'),accept='Продолжить') is None:
            return
        parent=filedialog.askdirectory(parent=self.p.root,mustexist=True,title=self.t('Восстановить'))
        if parent:
            self.action(row['key'],'restore_version',row['uid'],parent)

    def export(self,row):
        if self.p.prompt('Сохранить ZIP',self.t('ZIP не зашифрован. Выбери безопасное место и новое имя. Оригиналы не изменятся.'),accept='Сохранить ZIP') is None:
            return
        name=time.strftime('LIMIT-%Y%m%d-%H%M%S.zip',time.localtime(row['created']))
        path=filedialog.asksaveasfilename(parent=self.p.root,defaultextension='.zip',initialfile=name,filetypes=[('ZIP','*.zip')])
        if path:
            self.action(row['key'],'zip_version',row['uid'],path)

    def remove(self,row):
        if self.p.prompt('Удалить версию?',self.t('Эта копия будет удалена без возможности отмены. Оригиналы и другие версии останутся.'),accept='Удалить',danger=True) is not None:
            self.action(row['key'],'delete_version',row['uid'])

    def action(self,key,act,uid=None,destination=None):
        def done(result):
            self.revision=-1
            if act=='restore_version':
                messagebox.showinfo('OLYMPUS LIMIT',self.t('Файлы восстановлены в новой папке')+'\n\n'+str(result),parent=self.p.root)
                return
            label={'auto_off':'Автокопирование выключено','delete_version':'Версия удалена','zip_version':'ZIP сохранён'}
            self.p.notify(self.t(label.get(act,'Копия создана' if result else 'Изменений нет. Копия уже сохранена.')))
        self.p.authorize(lambda:self.p.run(lambda:self.f.copies_action(key,act,uid=uid,destination=destination,authorized=True),done))
