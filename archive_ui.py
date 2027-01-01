# SPDX-License-Identifier: MPL-2.0
"""Optional encrypted workspace. Service calls stay inside the desktop process."""
import base64
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from vault import Problem, require, MIB, OP


def date(row):
    return time.strftime('%d.%m.%Y   %H:%M',time.localtime(row['ts']))


def read_file(path):
    with Path(path).open('rb') as stream:
        data=stream.read(12*MIB+1)
    require(len(data)<=12*MIB,'Размер файла превышает 12 МиБ.')
    return dict(name=Path(path).name,data=base64.b64encode(data).decode('ascii'))


class ArchiveUI:
    def __init__(self,panel):
        self.p=panel
        self.t=panel.t
        self.app=panel.app
        self.clear()

    def clear(self):
        self.token=''
        self.state=None
        self.section='docs'
        self.extras=[]
        self.origin=None
        self.filter=''
        self.tree=None
        self.rows=[]

    def request(self,act,**data):
        return self.app.handle(act,data,self.token)

    def refresh(self,section=None):
        section=section or self.section
        def load():
            state=self.request('state')
            if section=='shots':
                more=self.request('folders')['shots']
            elif section=='log':
                more=self.request('audit')['list']
            elif section=='versions':
                more=self.request('history',doc=self.origin['id'])['list']
            elif section=='recover':
                more=self.request('plan')
            else:
                more=[]
            return state,more
        def done(result):
            self.state,self.extras=result
            self.section=section
        self.p.run(load,done)

    def draw(self):
        p,t=self.p,self.t
        if not self.token or not self.state:
            meta=self.app.ready()
            p.canvas.create_image(32,104,image=p.art,anchor='nw')
            p.picture(60,129,'lock')
            p.text(89,129,t('Локальное хранилище'),14,'#67e9c5',True)
            p.title(60,158,t('Зашифрованные копии'))
            p.text(61,196,t('Сохраняй снимки папок и версии документов отдельно от оригиналов. Для открытия нужен пароль.'),14,'#bdd5df',width=456)
            caption='Перенос из 0.1' if meta['legacy'] else 'Войти' if meta['ready'] else 'Создать хранилище'
            p.button('loginVault',59,261,263,t(caption),self.login,'primary','lock',45)
            p.text(35,371,t('Когда нужен архив'),19,bold=True)
            p.rect(32,414,840,143)
            p.text(56,438,t('Для запрета записи в обычную папку пароль и архив не требуются. Используй вкладку «Защита».'),15,width=780)
            p.text(56,492,t('Сохрани пароль. Без него открыть хранилище и резервные копии не получится.'),14,'#a9bfd3',width=780)
            return
        s=self.state
        owner=s['owner']
        section=self.section
        stats=s['stats']
        p.text(34,109,p.fit(s['user'],138,19,True),19,bold=True)
        usage=f"{t('Личный лимит')}  {stats['mine']}/{stats['peruser']}   ·   {t('Общий лимит')}  {stats['used']}/{stats['files']}"
        p.text(181,113,usage,12,'#a9bfd3')
        p.button('tools',680,100,192,t('Действия'),self.tools,'normal','down')
        tabs=[('docs','Документы'),('trash','Корзина'),('review','Проверка')]
        if owner:
            tabs.extend([('shots','Снимки'),('log','Журнал')])
        for i,(key,name) in enumerate(tabs):
            label=t(name)
            if key=='review' and s['pending']:
                label+='  '+str(len(s['pending']))
            p.button(key,32+i*168,154,163,label,lambda key=key:self.refresh(key),
                     'chosen' if section==key else 'flat',h=39)
        heads,rows,buttons=self.content()
        self.rows=rows
        self.table(heads,rows)
        step=844//max(1,len(buttons))
        for i,(name,callback) in enumerate(buttons):
            p.button('cmd'+str(i),32+i*step,552,step-7,t(name),callback,
                     'primary' if not i else 'normal',h=41)

    def table(self,heads,rows):
        frame=tk.Frame(self.p.canvas,bg='#152131')
        self.p.canvas.create_window(32,208,window=frame,width=840,height=328,anchor='nw')
        tree=ttk.Treeview(frame,columns=list(range(len(heads))),show='headings',selectmode='extended')
        self.tree=tree
        scroll=ttk.Scrollbar(frame,orient='vertical',command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        tree.pack(fill='both',expand=True)
        for i,(name,width) in enumerate(heads):
            tree.column(i,width=width,stretch=i==0,minwidth=48)
            tree.heading(i,text=self.t(name),anchor='w')
        for i,(data,values) in enumerate(rows):
            tree.insert('',tk.END,iid=str(i),values=values)
        if not rows:
            tree.insert('',tk.END,iid='empty',values=[self.t('Пока нет записей')])
        else:
            tree.bind('<Double-Button-1>',lambda e:self.inspect() if tree.identify_row(e.y) else None)
            tree.bind('<Return>',lambda _:self.inspect())

    def content(self):
        s,t,k=self.state,self.t,self.section
        owner=s['owner']
        if k in ('docs','trash'):
            items=[x for x in s['docs'] if bool(x['deleted'])==(k=='trash')
                   and (k=='trash' or self.filter.casefold() in x['name'].casefold())]
            rows=[(x,[x['name'],('✓ ' if x['guarded'] else '')+'v'+str(x['head']),x['actor'],date(x)]) for x in items]
            actions=[('Версии',self.versions)]
            if k=='docs':
                actions=[('Добавить',lambda:self.submit('new')),('Версии',self.versions),
                         ('Скачать',self.download),('Поиск',self.search),('Изменить',self.edit)]
            return [('Имя',310),('Версии',110),('Автор',130),('Дата',156)],rows,actions
        if k=='versions':
            rows=[(r,[r['name'],'v'+str(r['id']),t(OP[r['op']]),date(r)]) for r in self.extras]
            actions=[('Скачать',self.download)]
            if owner:
                actions.append(('Вернуть',self.restore))
            if len(rows) and len(rows)%100==0:
                actions.append(('Показать ещё',self.more))
            return [('Имя',270),('Версии',95),('Действие',177),('Дата',160)],rows,actions
        if k=='shots':
            rows=[(x,[x['location'],x['count'],str(round(x['total']/MIB,2)),date(x)]) for x in self.extras]
            return [('Папки',330),('Файлы',100),('МиБ',80),('Дата',160)],rows,[
                    ('Создать снимок',lambda:self.shot('snapshot')),('Сравнить',lambda:self.shot('compare')),
                    ('Скачать ZIP',lambda:self.shot('exportshot'))]
        if k=='review':
            rows=[(x,[x['name'],t(OP[x['op']]),x['actor'],date(x)]) for x in s['pending']]
            actions=[('Копия',self.download),('Отозвать',lambda:self.review('cancel'))]
            if owner:
                actions=[('Одобрить',lambda:self.review('approve')),('Отклонить',lambda:self.review('reject'))]+actions
            return [('Имя',285),('Действие',182),('Автор',136),('Дата',160)],rows,actions
        if k=='team':
            rows=[(x,[x['username'],t('Владелец' if x['role']=='owner' else 'Сотрудник' if x['active'] else 'Отключён')]) for x in s['people']]
            return [('Логин',350),('Доступ',260)],rows,[('Новый сотрудник',self.add_user),('Отозвать доступ',self.disable)]
        if k=='recover':
            rows=[(x,[x['name'],x['actor'],t(x['reason']) or x['original']]) for x in self.extras['plan']]
            return [('Имя',250),('Автор',126),('Групповой возврат',375)],rows,[('Вернуть выбранные',self.recover)]
        rows=[(x,[t(x['event']),x['subject'],x['actor'],date(x)]) for x in self.extras]
        return [('Действие',215),('Объект',262),('Автор',110),('Дата',161)],rows,[('Показать ещё',self.more),('Подробнее',self.inspect)]

    def choice(self,many=False):
        items=[self.rows[int(i)][0] for i in self.tree.selection() if i.isdigit()]
        if not items or (not many and len(items)!=1):
            self.p.notify(self.t('Сначала выбери запись в списке.'))
            self.p.draw()
            return None
        return items if many else items[0]

    def inspect(self):
        item=self.choice()
        if not item:
            return
        if self.section in ('docs','trash'):
            return self.versions()
        row=next(values for entry,values in self.rows if entry==item)
        details='\n'.join(str(v) for v in row)
        if item.get('digest'):
            details+='\nSHA-256  '+item['digest']
        if item.get('details'):
            details+='\n'+self.t(item['details']).replace(' · подтверждение ',self.t(' · подтверждение ')).replace(' · из v',self.t(' · из v'))
        self.p.prompt('Подробнее',details,accept='Закрыть')

    def menu(self,key,items):
        btn=self.p.buttons[key]
        menu=tk.Menu(self.p.root,tearoff=False,bg='#162638',fg='#f0f6ff',activebackground='#204a49',
                     activeforeground='#82f1d1',font=('Segoe UI',-14))
        try:
            for text,fn in items:
                if text:
                    menu.add_command(label=self.t(text),command=fn)
                else:
                    menu.add_separator()
            menu.tk_popup(btn.winfo_rootx(),btn.winfo_rooty()+btn.winfo_height())
        finally:
            menu.grab_release()
            menu.destroy()

    def tools(self):
        items=[]
        if self.state['owner']:
            items=[('Импорт владельца',self.import_files),('Запретить запись в папку',self.protect_owner),
                   ('Создать копию',self.backup),
                   ('Проверить базу',self.check),('Испытание',self.demo),('',None),
                   ('Сотрудники',lambda:self.refresh('team')),('Изменить лимиты',self.limits),
                   ('Проверить изменения',self.checkpoint),('Групповой возврат',lambda:self.refresh('recover')),('',None)]
        items.extend([('Изменить пароль',self.password),('Выйти',self.logout),('Запереть архив',self.p.finish_seal)])
        self.menu('tools',items)

    def info(self,title,text):
        messagebox.showinfo(self.t(title),text,parent=self.p.root)

    def login(self):
        r=self.app.ready()
        if r['legacy']:
            act='migrate'
            args=self.p.prompt('Перенос из 0.1',self.t('Введи пароль owner. LIMIT проверит старую базу и создаст зашифрованную копию. Прежний limit.db останется открытым для чтения с диска. Старая версия и новая больше не синхронизируются.'),[('password','Пароль владельца',None)],'Перенести в новый архив')
        elif not r['ready']:
            act='setup'
            args=self.p.prompt('Создание хранилища',self.t('Пароль должен содержать 12–128 символов.')+'  '+self.t('Сохрани пароль. Без него открыть хранилище и резервные копии не получится.'),
                               [('password','Новый пароль',None),('confirm','Повтори пароль',None)],'Создать хранилище')
            if args and args.pop('confirm')!=args['password']:
                self.p.error(Problem('Пароли не совпадают.'))
                return
        else:
            act='login'
            args=self.p.prompt('Вход в хранилище',self.t('Архив заперт. Сначала войди как owner, чтобы открыть базу.' if r['sealed'] else 'Сеанс закроется через 15 минут бездействия.'),
                               [('user','Логин','owner'),('password','Пароль',None)],'Войти')
        if args:
            def done(result):
                self.token=result['token']
                self.refresh('docs')
            self.p.run(lambda:self.request(act,key=self.app.start_token,**args),done)

    def logout(self):
        self.p.run(lambda:self.request('logout'),lambda _:self.clear())

    def owner(self,title,body='',accept='Продолжить',danger=False):
        return self.p.prompt(title,body,[('password','Пароль владельца',None)],accept,danger)

    def perform(self,act,args,msg,section=None):
        def done(_):
            self.refresh(section)
            self.p.notify(self.t(msg))
        self.p.run(lambda:self.request(act,**args),done)

    def protect_owner(self):
        data=self.owner('Запретить запись в папку',self.t('Будет запрещена запись в открытые LIMIT файлы, в том числе для тебя. Сохрани работу и закрой редакторы. Начни с отдельной тестовой папки.'),'Выбрать папку')
        if data:
            self.p.run(lambda:self.request('protect',**data),lambda _:self.p.navigate('folders'))

    def release(self,g):
        data=self.owner('Снять запрет записи?',g['path'],'Разблокировать',True)
        if not data:
            return
        def release_owner():
            if self.state and self.state['owner']:
                return self.request('release',id=g['id'],**data)
            locked=self.app.vault.locked
            session=self.request('login',user='owner',**data)['token']
            try:
                self.app.handle('release',dict(id=g['id'],**data),session)
            finally:
                self.app.handle('seal' if locked else 'logout',{},session)
        self.p.run(release_owner,lambda _:self.p.notify(self.t('Запись разрешена')))

    def search(self):
        values=self.p.prompt('Поиск по имени',fields=[('filter','Имя',self.filter)],accept='Поиск')
        if values is not None:
            self.filter=values['filter']
            self.p.draw()

    def versions(self):
        x=self.choice()
        if x:
            self.origin=x
            self.refresh('versions')

    def more(self):
        if not self.extras:
            return
        args=dict(before=self.extras[-1]['id'])
        if self.section=='versions':
            args['doc']=self.origin['id']
        self.p.run(lambda:self.request('history' if 'doc' in args else 'audit',**args),
                   lambda result:self.extras.extend(result['list']))

    def save(self,name,fn):
        path=filedialog.asksaveasfilename(parent=self.p.root,initialfile=Path(name).name,
                                        title=self.t('Скачать'))
        if not path:
            return
        def write():
            require(not Path(path).exists(),'Выбери новое имя файла.')
            blob=fn()
            with open(path,'xb') as f:
                f.write(blob)
        self.p.run(write,lambda _:self.p.notify(self.t('Копия готова')))

    def download(self):
        row=self.choice()
        if not row:
            return
        if self.section=='review':
            if not row['digest'] or not self.state['owner']:
                return self.p.error(Problem('Запрос недоступен.'))
            self.save('review-'+row['name'],lambda:self.request('pendingfile',ticket=row['ticket']))
        else:
            self.save(row['name'],lambda:self.request('get',version=row.get('head',row['id'])))

    def shot(self,act):
        item=None if act=='snapshot' else self.choice()
        if act!='snapshot' and not item:
            return
        title={'snapshot':'Создать снимок','compare':'Сравнить со снимком','exportshot':'Выгрузить копию?'}[act]
        if act=='exportshot':
            args=self.owner(title,self.t('ZIP будет без шифрования. Сохрани его на доверенном носителе и распакуй в новую пустую папку. Оригиналы не затрагиваются.'),'Скачать ZIP')
            if args:
                self.save('LIMIT-'+str(item['id'])+'.zip',lambda:self.request(act,id=item['id'],**args))
            return
        args=self.owner(title,item['location'] if item else self.t('Сохраняются обычные файлы из выбранной папки и её подпапок. До 64 МиБ и 2 000 файлов. При ошибке весь снимок отменяется. Содержимое исходной папки не меняется.'),'Выбрать папку')
        if args:
            if item:
                def compared(data):
                    text=[]
                    for name,key in [('Изменены','changed'),('Отсутствуют','missing'),('Добавлены','added')]:
                        text.append(self.t(name)+'   '+str(len(data[key])))
                        text.extend(data[key])
                    self.p.prompt(title,'\n'.join(text),accept='Закрыть')
                self.p.run(lambda:self.request(act,id=item['id'],**args),compared)
            else:
                self.perform(act,args,'Создан снимок папки')

    def import_files(self):
        paths=filedialog.askopenfilenames(parent=self.p.root,title=self.t('Выбери документы'))
        if not paths:
            return
        data=self.owner('Импорт владельца',self.t('Создаёт новые документы без расхода лимитов. Существующие документы перезаписать нельзя.')+'\n\n'+self.t('Файлы')+'   '+str(len(paths)),'Импортировать')
        if data:
            def upload():
                require(len(paths)<=250,'Выбери 1–250 документов.')
                files=[]
                total=0
                for path in paths:
                    item=read_file(path)
                    total+=len(item['data'])
                    require(total<=32*MIB+1000,'Общий размер больше 24 МиБ.')
                    files.append(item)
                return self.request('seed',files=files,**data)
            self.filter=''
            self.p.run(upload,lambda _:self.refresh('docs'))

    def edit(self):
        x=self.choice()
        if not x:
            return
        entries=[('Заменить',lambda:self.submit('replace',x)),('Переименовать',lambda:self.submit('rename',x)),
                 ('В корзину',lambda:self.submit('delete',x))]
        if self.state['owner']:
            entries.append(('Снять правило' if x['guarded'] else 'Защитить с первой правки',lambda:self.guard(x)))
        self.menu('cmd4',entries)

    def submit(self,op,x=None):
        path=None
        data=dict(op=op,doc=x['id'] if x else 0,base=x['head'] if x else 0)
        if op in ('new','replace'):
            path=filedialog.askopenfilename(parent=self.p.root,title=self.t('Выбери документ'))
            if not path:
                return
            if op=='new':
                data['name']=Path(path).name
        if op=='rename':
            values=self.p.prompt('Переименовать',fields=[('name','Новое имя',x['name'])])
            if not values:
                return
            data.update(values)
        if op in ('delete','replace'):
            if self.p.prompt('В корзину' if op=='delete' else 'Заменить содержимое',x['name'],
                             accept='В корзину' if op=='delete' else 'Заменить',danger=True) is None:
                return
        def submit_file():
            if path:
                data['data']=read_file(path)['data']
            return self.request('submit',**data)
        def result(value):
            if value.get('blocked'):
                answer=self.p.prompt('Запись остановлена',self.t(value['blocked']),accept='Отправить на проверку')
                if answer is not None:
                    self.perform('submit',dict(data,request=True),'Запрос отправлен','review')
            else:
                self.filter=''
                self.refresh('docs')
        self.p.run(submit_file,result)

    def guard(self,x):
        data=self.owner('Снять правило?' if x['guarded'] else 'Подтверждать каждую правку?',x['name'],'Сохранить правило')
        if data:
            self.perform('guard',dict(data,doc=x['id'],base=x['head'],guarded=not x['guarded']),'Правило обновлено')

    def restore(self):
        row=self.choice()
        if row:
            args=self.owner('Восстановить',row['name']+'   ·   v'+str(row['id']),'Восстановить')
            if args:
                self.perform('restore',dict(args,doc=self.origin['id'],base=self.origin['head'],source=row['id']),
                             'Версия восстановлена','docs')

    def review(self,op):
        selected=self.choice(many=True)
        if not selected:
            return
        if op=='cancel':
            if len(selected)!=1 or selected[0]['actor']!=self.state['user']:
                return self.p.error(Problem('Запрос недоступен.'))
            self.perform('cancel',dict(ticket=selected[0]['ticket']),'Запрос отозван')
            return
        body='\n\n'.join(f"{self.t(OP[x['op']])}   ·   {x['actor']}   ·   v{x['base']}\n{x['name']}\n{x['digest'] or ''}" for x in selected)
        args=self.owner('Одобрить запросы',body,'Подтвердить') if op=='approve' else self.p.prompt('Отклонить запросы',body,accept='Отклонить',danger=True)
        if args is not None:
            self.perform(op,dict(args,tickets=[x['ticket'] for x in selected]),'Запросы обработаны')

    def recover(self):
        items=self.choice(many=True)
        if not items:
            return
        if any(x['reason'] for x in items):
            return self.p.error(Problem('Выбери только документы без конфликтов.'))
        args=self.owner('Групповой возврат',self.t('Выбери документы для возврата к состоянию перед первой обычной правкой периода. История и счётчики сохранятся. Сначала отзови доступ у скомпрометированного сотрудника.')+'\n'+self.t('Документы')+'   '+str(len(items)),'Вернуть выбранные')
        if args:
            self.perform('recover',dict(args,docs=[v['doc'] for v in items],stamp=self.extras['stamp']),'Версия восстановлена','docs')

    def checkpoint(self):
        s=self.state
        if not s['changed']:
            return self.info('Проверка',self.t('Пока нет записей'))
        body=self.t('Проверь текущие версии. После подтверждения все пользователи снова смогут расходовать лимиты. Очередь запросов останется отдельной.')
        items=[x for x in s['docs'] if x['id'] in s['changed']]
        body+='\n\n'+self.t('Изменено документов ·')+' '+str(len(items))
        body+='\n'+'\n'.join(x['name']+'   v'+str(x['head']) for x in items)
        args=self.owner('Проверить изменения',body,'Принять изменения')
        if args:
            self.perform('checkpoint',dict(args,fingerprint=s['fingerprint']),'Начат новый период')

    def limits(self):
        fields=[(key,title,str(self.state['stats'][key])) for key,title in [
                  ('files','Всего документов'),('peruser','Документов на человека'),('mib','Общий объём изменений, МиБ')]]
        args=self.p.prompt('Лимиты периода',self.t('Счётчики сохранятся. Личный лимит не может быть выше общего.'),
                           fields+[('password','Пароль владельца',None)],'Сохранить')
        if args:
            try:
                for key,_,_ in fields:
                    args[key]=int(args[key])
            except ValueError:
                return self.p.error(Problem('Неверные данные.'))
            self.perform('limits',args,'Лимиты обновлены')

    def add_user(self):
        args=self.p.prompt('Новый сотрудник',self.t('Сотрудник увидит все документы и их историю. Передай пароль по защищённому каналу.'),
                           [('username','Логин сотрудника',''),('secret','Пароль сотрудника, от 12 символов',None),
                            ('password','Пароль владельца',None)],'Добавить')
        if args:
            self.perform('adduser',args,'Профиль добавлен')

    def disable(self):
        x=self.choice()
        if x:
            args=self.owner('Отозвать доступ?',x['username']+' '+self.t('будет отключён. Его ожидающие запросы будут отменены. История изменений сохранится. Этот логин будет недоступен для повторной регистрации.'),'Отключить',True)
            if args:
                self.perform('disable',dict(args,username=x['username']),'Доступ отозван')

    def password(self):
        args=self.p.prompt('Изменить пароль',self.t('Архив будет заново зашифрован. Понадобится место для второй копии базы. Старые резервные копии останутся под старым паролем. Сеансы завершатся.') if self.state['owner'] else '',
                          [('password','Текущий пароль',None),('new','Новый пароль',None),('confirm','Повтори новый пароль',None)],
                          'Сменить и выйти')
        if args:
            if args.pop('confirm')!=args['new']:
                return self.p.error(Problem('Новые пароли не совпадают.'))
            self.p.run(lambda:self.request('password',**args),lambda _:self.clear())

    def backup(self):
        args=self.owner('Создать копию базы?',self.t('Копия будет записана на том же устройстве в папку backups. Для защиты от отказа диска перенеси её на отдельный носитель.'),'Создать копию')
        if args:
            self.p.run(lambda:self.request('backup',**args),lambda r:self.info('Копия готова',r['path']))

    def check(self):
        self.p.run(lambda:self.request('check'),lambda r:self.info('Проверка завершена',self.t('Структура базы и контрольные суммы в порядке. Проверено версий —')+' '+str(r['count'])))

    def demo(self):
        self.p.run(lambda:self.request('demo'),lambda r:self.info('Проверка пройдена',self.t('Совпали после восстановления —')+' '+str(r['matched'])))
