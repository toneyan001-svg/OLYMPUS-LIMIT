# SPDX-License-Identifier: MPL-2.0
"""OLYMPUS LIMIT. Storage authority. No file paths supplied by HTTP clients."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import os
import threading
import sqlite3 as legacy_sqlite
import sqlcipher3 as sqlite3
import time
import unicodedata
from contextlib import contextmanager

MIB = 1 << 20
MAX_FILE = 12 * MIB
MAX_DOCS = 5000
MAX_VOLUME = 2048 * MIB
SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
 username TEXT PRIMARY KEY, role TEXT NOT NULL, salt BLOB, verifier BLOB, active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS config (
 id INTEGER PRIMARY KEY CHECK(id=1), epoch INTEGER, files INTEGER, peruser INTEGER, mib INTEGER);
INSERT OR IGNORE INTO config VALUES(1,1,10,10,64);
CREATE TABLE IF NOT EXISTS docs (
 id INTEGER PRIMARY KEY, name TEXT, k TEXT NOT NULL UNIQUE, head INTEGER NOT NULL,
 guarded INTEGER NOT NULL DEFAULT 0 CHECK(guarded IN (0,1)));
CREATE TABLE IF NOT EXISTS versions (
 id INTEGER PRIMARY KEY, doc INTEGER NOT NULL REFERENCES docs, name TEXT, data BLOB,
 digest TEXT, size INTEGER, op TEXT, actor TEXT, ts INTEGER, parent INTEGER);
CREATE INDEX IF NOT EXISTS bydoc ON versions(doc,id);
CREATE TABLE IF NOT EXISTS changes (
 id INTEGER PRIMARY KEY, epoch INTEGER, doc INTEGER, head INTEGER, actor TEXT, cost INTEGER);
CREATE INDEX IF NOT EXISTS period ON changes(epoch);
CREATE TABLE IF NOT EXISTS pending (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, op TEXT, doc INTEGER, base INTEGER,
 name TEXT, data BLOB, digest TEXT, size INTEGER, ts INTEGER, ticket TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, ts INTEGER, actor TEXT, event TEXT, subject TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS snapshots (
 id INTEGER PRIMARY KEY, location TEXT NOT NULL, ts INTEGER NOT NULL, count INTEGER, total INTEGER);
CREATE TABLE IF NOT EXISTS snapfiles (
 snapshot INTEGER REFERENCES snapshots(id), rel TEXT, data BLOB NOT NULL, digest TEXT, PRIMARY KEY(snapshot,rel));
PRAGMA user_version=2;
"""
HEADS = """SELECT d.id,d.name,d.head,d.guarded,v.size,v.digest,v.actor,v.ts,v.op,v.data IS NULL AS deleted
           FROM docs d JOIN versions v ON v.id=d.head AND v.doc=d.id"""
OP = {'new': 'Документ добавлен', 'replace': 'Новая версия', 'delete': 'В корзину',
      'rename': 'Переименование', 'restore': 'Восстановление'}

class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def require(condition, message='Неверные данные.', status=400):
    if not condition:
        raise Problem(message, status)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def fingerprint(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode())

def unpack(encoded):
    require(isinstance(encoded, str) and len(encoded) <= 16 * MIB, 'Размер файла превышает 12 МиБ.')
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError:
        raise Problem('Ошибка чтения файла.') from None

def clean(s):
    require(isinstance(s, str))
    s = unicodedata.normalize('NFC', s)
    stem = s.split('.')[0].rstrip().upper()
    require(0 < len(s) <= 140 and len(s.encode('utf-8')) <= 220
            and s == s.strip() and not s.endswith('.') and not s.startswith('.')
            and not re.search(r'[\\/<>:"|?*]', s)
            and not any(unicodedata.category(c).startswith('C') for c in s)
            and not re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]', stem),
            'Имя недопустимо для Windows. Выбери другое имя без пути.')
    return s

def derive(pw, salt):
    require(isinstance(pw, str) and len(pw) <= 128, 'Пароль должен содержать 12–128 символов.')
    return hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=3, dklen=32, maxmem=64*MIB)

def account(c, user, pw, role):
    require(isinstance(user, str) and re.fullmatch('[a-z][a-z0-9_.-]{2,31}', user),
            'Логин — 3–32 знака, первая буква латинская, только строчные буквы, цифры, точка, дефис, подчёркивание.')
    require(isinstance(pw,str) and len(pw.strip()) >= 12, 'Нужно минимум 12 символов в пароле.')
    salt = secrets.token_bytes(16)
    require(not c.execute('SELECT 1 FROM people WHERE username=?',(user,)).fetchone(),
            'Логин уже использован.')
    c.execute('INSERT INTO people VALUES(?,?,?,?,1)',(user,role,salt,derive(pw,salt)))
    log(c,user,'Создан профиль',role)

def verify(c, user, pw):
    require(isinstance(user,str) and len(user)<=32)
    row = c.execute('SELECT * FROM people WHERE username=? AND active=1',(user,)).fetchone()
    key = derive(pw, row['salt'] if row else b'\0'*16)
    require(row and hmac.compare_digest(key,row['verifier']),'Проверь логин и пароль.',403)
    return row['role']

def log(c, user, event, subject='', details=''):
    c.execute('INSERT INTO audit(ts,actor,event,subject,details) VALUES(?,?,?,?,?)',
              (int(time.time()),user,event,subject,details))

def rows(c, sql, args=()):
    return [dict(x) for x in c.execute(sql,args)]

def check_data(v):
    raw = v['data']
    require((raw is None and v['digest'] is None and v['op']=='delete') or
            (raw is not None and len(raw)==v['size'] and sha(raw)==v['digest']),
            'Контрольная сумма не совпала. Запись остановлена, проверь резервную копию.',409)
    return raw

def stats(c, user):
    s = dict(c.execute('SELECT * FROM config').fetchone())
    s.update(c.execute("""SELECT count(distinct doc) AS used, coalesce(sum(cost),0) AS bytes,
                count(distinct case when actor=? then doc end) AS mine,count(*) AS operations
                FROM changes WHERE epoch=?""", (user,s['epoch'])).fetchone())
    return s

def snapshot(c):
    epoch = c.execute('SELECT epoch FROM config').fetchone()[0]
    items = rows(c, HEADS + """ WHERE d.id in (SELECT doc FROM changes WHERE epoch=?)
                ORDER BY d.id""",(epoch,))
    return items, fingerprint([epoch, items])

def change(c, op, doc=0, base=0, name='', data=None):
    require(op in ('new','replace','rename','delete'))
    require(type(doc) is int and type(base) is int and 0<=doc<2**62 and 0<=base<2**62)
    old = None
    if op == 'new':
        require(doc==base==0)
        require(c.execute('SELECT count(*) FROM docs').fetchone()[0] < MAX_DOCS,'Заполнено 5 000 мест в хранилище.')
    else:
        old = c.execute("""SELECT v.* FROM docs d JOIN versions v ON v.id=d.head
                           WHERE d.id=? AND d.head=? AND v.doc=d.id""",(doc,base)).fetchone()
        require(old and old['data'] is not None,'Версия изменилась. Обнови список и проверь документ.',409)
        check_data(old)
        if op != 'rename':
            name = old['name']
        if op == 'rename':
            data = old['data']
        if op == 'delete':
            data = None
    name = clean(name)
    require(not c.execute('SELECT 1 FROM docs WHERE k=? AND id<>?',(name.casefold(),doc)).fetchone(),
            'Имя уже занято, включая корзину. Для обновления выбери «Заменить».',409)
    if op != 'delete':
        require(isinstance(data,bytes) and len(data)<=MAX_FILE,'Не удалось прочитать документ. Максимум 12 МиБ.')
    digest = sha(data) if data is not None else None
    if old:
        require((name,digest)!=(old['name'],old['digest']),'Содержимое и имя уже совпадают.')
    return dict(doc=doc,base=base,op=op,name=name,data=data,digest=digest,size=len(data or b''))

def capacity(c, size):
    pages = c.execute('PRAGMA page_count').fetchone()[0]
    page_size = int(c.execute('PRAGMA page_size').fetchone()[0])
    free = c.execute('PRAGMA freelist_count').fetchone()[0]
    require((pages-free)*page_size+size+MIB < MAX_VOLUME,
            'Мало места в хранилище. Запись остановлена. Сохрани резервную копию.',507)

def commit_version(c, x, actor, approved_by=None, restore_from=0):
    """Caller holds BEGIN IMMEDIATE. Old rows are never overwritten."""
    capacity(c, x['size'])
    doc, name, base = x['doc'],x['name'],x['base']
    if not doc:
        doc = c.execute('INSERT INTO docs(name,k,head) VALUES(?,?,0)',(name,name.casefold())).lastrowid
    v = c.execute("""INSERT INTO versions(doc,name,data,digest,size,op,actor,ts,parent)
              VALUES(?,?,?,?,?,?,?,?,?)""",(doc,name,x['data'],x['digest'],x['size'],x['op'],
                                             actor,int(time.time()),base)).lastrowid
    ok = c.execute('UPDATE docs SET name=?,k=?,head=? WHERE id=? AND head=?',
                   (name,name.casefold(),v,doc,base)).rowcount
    require(ok==1,'Версия изменилась. Обнови список.',409)
    info = f'№{doc} · v{base} → v{v}'
    if approved_by:
        info += ' · подтверждение ' + approved_by
    if restore_from:
        info += ' · из v'+str(restore_from)
    log(c, actor, OP[x['op']], name, info)
    return {'id':doc,'head':v}

def submit(c, actor, x, request_only=False):
    s = stats(c,actor)
    doc = x['doc']
    cost = max(x['size'],c.execute('SELECT size FROM versions WHERE id=?',(x['base'],)).fetchone()[0] if doc else 0)
    seen = c.execute('SELECT count(*),sum(actor=?) FROM changes WHERE epoch=? AND doc=?',
                     (actor,s['epoch'],doc)).fetchone()
    reason = ''
    if doc and c.execute('SELECT guarded FROM docs WHERE id=?',(doc,)).fetchone()[0]:
        reason = 'На каждое изменение этого документа нужно согласие владельца.'
    elif not seen[0] and s['used'] >= s['files']:
        reason = 'Достигнут общий лимит документов.'
    elif not seen[1] and s['mine'] >= s['peruser']:
        reason = 'Достигнут личный лимит документов.'
    elif s['bytes']+cost > s['mib']*MIB:
        reason = 'Достигнут лимит объёма изменений.'
    elif s['operations'] >= 1000:
        reason = 'Достигнут лимит в 1 000 операций.'
    if request_only:
        n,b = c.execute('SELECT count(*),coalesce(sum(size),0) FROM pending').fetchone()
        require(n<64 and b+x['size']<=64*MIB,'Очередь заполнена. Попроси владельца проверить запросы.')
        capacity(c,x['size'])
        ticket = fingerprint([actor, {k:v for k,v in x.items() if k!='data'},secrets.token_hex(16)])
        require(not c.execute('''SELECT 1 FROM pending WHERE actor=? AND doc=? AND base=? AND name=?
                 AND op=? AND digest IS ?''',(actor,doc,x['base'],x['name'],x['op'],x['digest'])).fetchone(),
                'Этот запрос уже ждёт подтверждения.')
        c.execute('''INSERT INTO pending(actor,op,doc,base,name,data,digest,size,ts,ticket)
                      VALUES(?,?,?,?,?,?,?,?,?,?)''',(actor,x['op'],doc,x['base'],x['name'],
                       x['data'],x['digest'],x['size'],int(time.time()),ticket))
        log(c,actor,'Отправлено на проверку',x['name'], OP[x['op']])
        return {'pending':True}
    if reason:
        log(c,actor,'Запись остановлена', x['name'],reason)
        return {'blocked': reason}
    result=commit_version(c,x,actor)
    c.execute('INSERT INTO changes(epoch,doc,head,actor,cost) VALUES(?,?,?,?,?)',
              (s['epoch'],result['id'],result['head'],actor,cost))
    return result

def restore(c, actor, doc, base, source):
    v = c.execute('SELECT * FROM versions WHERE id=? AND doc=?',(source,doc)).fetchone()
    cur = c.execute('SELECT * FROM versions WHERE id=? AND doc=?',(base,doc)).fetchone()
    require(v and v['data'] is not None and base!=source and cur and
            c.execute('SELECT 1 FROM docs WHERE id=? AND head=?',(doc,base)).fetchone(),
            'Неверная или устаревшая версия.',409)
    check_data(cur)
    data = check_data(v)
    require(not c.execute('SELECT 1 FROM docs WHERE k=? AND id<>?',(v['name'].casefold(),doc)).fetchone(),
            'Прежнее имя занято. Скачай версию отдельно.',409)
    return commit_version(c,dict(doc=doc,base=base,op='restore',name=v['name'],data=data,
                          digest=v['digest'],size=v['size']),actor,actor,source)

def recovery_plan(c):
    items, key = snapshot(c)
    plan=[]
    for item in items:
        doc=item['id']
        actions=rows(c,'''SELECT head,actor FROM changes WHERE doc=? AND
                        epoch=(SELECT epoch FROM config) ORDER BY head''',(doc,))
        first=actions[0]['head']
        parent=c.execute('SELECT parent FROM versions WHERE id=?',(first,)).fetchone()[0]
        old=c.execute('SELECT id,name,digest FROM versions WHERE id=? AND doc=?',(parent,doc)).fetchone()
        reason=''
        if not old or old['digest'] is None:
            reason='Новый документ. Исходной версии нет.'
        elif len({a['actor'] for a in actions})>1:
            reason='Несколько авторов. Проверь историю.'
        elif len(actions)!=c.execute('SELECT count(*) FROM versions WHERE doc=? AND id>=?',(doc,first)).fetchone()[0]:
            reason='После правки было одобрение или восстановление.'
        elif c.execute('SELECT 1 FROM docs WHERE k=? AND id<>?',(old['name'].casefold(),doc)).fetchone():
            reason='Прежнее имя занято.'
        plan.append(dict(doc=doc,base=item['head'],source=parent,name=item['name'],actor=item['actor'],
                         original=old['name'] if old else '',reason=reason))
    return dict(plan=plan,stamp=fingerprint([key,plan]))

def examine(c):
    require(c.execute('PRAGMA integrity_check').fetchall()[0][0]=='ok' and
            not c.execute('PRAGMA foreign_key_check').fetchone(), 'Ошибка структуры базы.',409)
    n = 0
    for v in c.execute('SELECT * FROM versions'):
        check_data(v)
        n += 1
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone():
        from folders import verify_snapshots
        verify_snapshots(c)
    for v in c.execute('SELECT * FROM pending'):
        check_data(v)
    require(not c.execute("""SELECT 1 FROM docs d LEFT JOIN versions v ON d.head=v.id
            WHERE v.id IS NULL OR v.doc<>d.id OR d.name<>v.name OR d.head<>(SELECT max(id) FROM versions WHERE doc=d.id)""").fetchone(),
            'Ошибка связи документов и версий.',409)
    return n


def cipher_connection(path, password, *, create=False):
    require(isinstance(password,str) and 12 <= len(password) <= 128 and '\0' not in password,
            'Для открытия нужен пароль владельца от 12 до 128 символов.',403)
    if not create:
        require(path.is_file() and path.stat().st_size>0, 'База недоступна. Проверь папку хранилища.',409)
    c=sqlite3.connect(str(path),isolation_level=None,check_same_thread=False,timeout=15)
    try:
        c.row_factory=sqlite3.Row
        # Pass a passphrase through the SQLCipher C API, never a SQL literal.
        c.set_key(('OLYMPUS-LIMIT-2:'+password).encode('utf-8'))
        require(c.execute('PRAGMA cipher_version').fetchone()[0].startswith('4.'),'SQLCipher недоступен.',503)
        c.execute('PRAGMA temp_store=MEMORY')
        c.execute('PRAGMA trusted_schema=OFF')
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA synchronous=FULL')
        c.execute('SELECT count(*) FROM sqlite_master').fetchone()
        return c
    except BaseException:
        c.close()
        raise

def validate_db(c, full=False):
    require(c.execute('PRAGMA user_version').fetchone()[0]==2 and
            c.execute('PRAGMA quick_check').fetchone()[0]=='ok',
            'Другая версия или повреждённое хранилище.',409)
    if full:
        require(not c.execute('PRAGMA cipher_integrity_check').fetchone(),
                'Не удалось проверить целостность зашифрованных страниц.',409)
        return examine(c)

def import_legacy(path, dest, password):
    # Only copy rows matching our own schema. Do not copy SQL DDL from a legacy database.
    src=legacy_sqlite.connect(path.as_uri()+'?mode=ro',uri=True,isolation_level=None)
    src.row_factory=legacy_sqlite.Row
    try:
        src.execute('PRAGMA trusted_schema=OFF')
        src.execute('BEGIN')
        require(src.execute('PRAGMA user_version').fetchone()[0]==1,'Неверный формат старой базы.',409)
        require(verify(src,'owner',password)=='owner','Нужен владелец.',403)
        examine(src)
        dest.execute('DELETE FROM config')
        for t in ('people','config','docs','versions','changes','pending','audit'):
            require(src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone(),
                    'Старая база не соответствует формату.',409)
            cols=','.join(r[1] for r in dest.execute('PRAGMA table_info('+t+')'))
            marks=','.join('?' for _ in cols.split(','))
            dest.executemany(f'INSERT INTO {t}({cols}) VALUES({marks})',
                             (tuple(row) for row in src.execute(f'SELECT {cols} FROM {t}')))
        log(dest,'owner','Перенос в зашифрованную базу','0.1 → 0.2')
    finally:
        src.close()

class Vault:
    def __init__(self, directory):
        self.path=Path(directory).resolve()
        self.path.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=self.path/'limit.secure.db'
        self.legacy=self.path/'limit.db'
        self.mutex=threading.RLock()
        self.conn=None

    @property
    def locked(self):
        return self.conn is None

    def initialized(self):
        return self.db.exists() or self.legacy.exists()

    def close(self):
        with self.mutex:
            if self.conn is not None:
                self.conn.close()
                self.conn=None

    def unlock(self,password):
        with self.mutex:
            require(self.locked,'База уже открыта.',409)
            try:
                c=cipher_connection(self.db,password)
                try:
                    validate_db(c)
                    require(verify(c,'owner',password)=='owner','Нужен владелец.',403)
                except BaseException:
                    c.close()
                    raise
            except sqlite3.DatabaseError:
                raise Problem('Не удалось открыть архив. Проверь пароль владельца и целостность базы.',403) from None
            self.conn=c
            return self

    def setup(self,password, *, migrate=False):
        with self.mutex:
            require(self.locked and not self.db.exists() and migrate==self.legacy.exists(),
                    'Проверь состояние архива и открой приложение заново.',409)
            tmp=self.path/('new-'+secrets.token_hex(12)+'.partial')
            try:
                c=cipher_connection(tmp,password,create=True)
                try:
                    c.executescript('BEGIN IMMEDIATE;\n'+SCHEMA)
                    if migrate:
                        import_legacy(self.legacy,c,password)
                    else:
                        account(c,'owner',password,'owner')
                    c.commit()
                    validate_db(c,True)
                finally:
                    c.close()
                # Confirm the stored passphrase works from a new connection before publishing.
                c=cipher_connection(tmp,password)
                try:
                    verify(c,'owner',password)
                finally:
                    c.close()
                tmp.rename(self.db)
            finally:
                tmp.unlink(missing_ok=True)
            self.unlock(password)

    @contextmanager
    def tx(self, write=True):
        # One keyed connection. Batch, checkpoint, file snapshots and rekey serialize here.
        with self.mutex:
            c=self.conn
            require(c is not None,'Архив заперт. Войди как owner.',401)
            c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def _copy(self,file,password,*,rotate=False):
        tmp=file.parent/('backup-'+secrets.token_hex(12)+'.partial')
        try:
            target=cipher_connection(tmp,password,create=True)
            try:
                self.conn.backup(target)
                if rotate:
                    salt=secrets.token_bytes(16)
                    target.execute('BEGIN IMMEDIATE')
                    target.execute("UPDATE people SET salt=?,verifier=? WHERE username='owner'",
                                   (salt,derive(password,salt)))
                    log(target,'owner','Пароль и ключ архива изменены')
                    target.commit()
            finally:
                target.close()
            test=cipher_connection(tmp,password)
            try:
                verify(test,'owner',password)
                count=validate_db(test,True)
            finally:
                test.close()
            if rotate:
                self.close()
                os.replace(tmp,self.db)
            else:
                tmp.rename(file)
            return {'path':str(file),'count':count}
        finally:
            tmp.unlink(missing_ok=True)

    def backup(self,password):
        with self.mutex:
            require(not self.locked,'Архив заперт.',401)
            verify(self.conn,'owner',password)
            dest=self.path/'backups'
            dest.mkdir(exist_ok=True)
            file=dest/(time.strftime('LIMIT-%Y%m%d-%H%M%S-')+secrets.token_hex(3)+'.db')
            return self._copy(file,password)

    def rotate(self,current,new):
        with self.mutex:
            require(not self.locked,'Архив заперт.',401)
            verify(self.conn,'owner',current)
            require(isinstance(new,str) and len(new.strip())>=12 and new!=current,
                    'Введи другой пароль из 12–128 символов.')
            self._copy(self.db,new,rotate=True)
            return {'logout':'owner','rekey':True}

    def dispatch(self, user, act, p):
        if act=='password' and user=='owner':
            return self.rotate(p['password'],p['new'])
        read = act in ('state','history','get','check','pendingfile','audit','demo','backup','plan')
        with self.tx(not read) as c:
            row = c.execute('SELECT role FROM people WHERE username=? AND active=1',(user,)).fetchone()
            require(row,'Вход закрыт.',401)
            owner=row[0]=='owner'
            if act=='state':
                stats_now=stats(c,user)
                heads = rows(c,HEADS+' ORDER BY v.id DESC')
                review, key=snapshot(c)
                requests=rows(c,'''SELECT p.id,p.op,p.actor,p.doc,p.name,p.base,p.digest,p.ts,p.ticket,p.size,
                                d.name AS original,d.head AS current FROM pending p LEFT JOIN docs d ON d.id=p.doc
                                WHERE ? OR p.actor=? ORDER BY p.id''',(owner,user))
                return dict(user=user,owner=owner,stats=stats_now,docs=heads,changed=[d['id'] for d in review],
                            fingerprint=key,pending=requests,people=rows(c,'SELECT username,role,active FROM people') if owner else [],
                            audit=rows(c,'SELECT * FROM audit ORDER BY id DESC LIMIT 8') if owner else [],
                            size=self.db.stat().st_size,legacy=self.legacy.exists(),cipher=c.execute('PRAGMA cipher_version').fetchone()[0])
            if act=='submit':
                op = p['op']
                data = unpack(p['data']) if op in ('new','replace') else None
                x=change(c,op,p.get('doc',0),p.get('base',0),p.get('name',''),data)
                return submit(c,user,x,p.get('request') is True)
            if act=='get':
                v=c.execute('SELECT * FROM versions WHERE id=?',(p['version'],)).fetchone()
                require(v and v['data'] is not None,'Версия недоступна.',404)
                return check_data(v)
            if act=='history':
                return {'list':rows(c,'''SELECT id,doc,name,digest,size,actor,op,ts,parent FROM versions
                                      WHERE doc=? AND id<? ORDER BY id DESC LIMIT 100''',
                                      (p['doc'],p.get('before',2**62)))}
            if act=='password':
                verify(c,user,p['password'])
                new=p['new']
                require(isinstance(new,str) and len(new.strip())>=12,'Минимум 12 символов.')
                salt=secrets.token_bytes(16)
                c.execute('UPDATE people SET salt=?, verifier=? WHERE username=?',(salt,derive(new,salt),user))
                log(c,user,'Пароль изменён')
                return {'logout':user}
            if act=='cancel':
                q=c.execute('DELETE FROM pending WHERE actor=? AND ticket=?',(user,p['ticket']))
                require(q.rowcount==1,'Запрос недоступен.',409)
                log(c,user,'Запрос отозван')
                return {}
            require(owner,'Нужна учётная запись владельца.',403)
            if act=='audit':
                return {'list':rows(c,'SELECT * FROM audit WHERE id<? ORDER BY id DESC LIMIT 100',(p.get('before',2**62),))}
            if act=='check':
                return {'count':validate_db(c,True)}
            if act=='plan':
                return recovery_plan(c)
            if act=='pendingfile':
                v=c.execute('SELECT * FROM pending WHERE ticket=?',(p['ticket'],)).fetchone()
                require(v and v['data'] is not None,'Запрос недоступен.',409)
                return check_data(v)
            if act not in ('demo', 'reject'):
                verify(c,user,p['password'])
            if act=='seed':
                files=p['files']
                require(isinstance(files,list) and 1<=len(files)<=250,'Выбери 1–250 документов.')
                total=0
                for f in files:
                    data=unpack(f['data'])
                    total+=len(data)
                    require(total<=24*MIB,'Общий размер больше 24 МиБ.')
                    x=change(c,'new',name=f['name'],data=data)
                    commit_version(c,x,user,user)
                return {'count':len(files)}
            if act in ('approve','reject'):
                tickets=p['tickets']
                require(isinstance(tickets,list) and 1<=len(tickets)<=64)
                for ticket in tickets:
                    r=c.execute('SELECT * FROM pending WHERE ticket=?',(ticket,)).fetchone()
                    require(r,'Запрос изменился. Обнови список.',409)
                    if act=='approve':
                        require(c.execute('SELECT 1 FROM people WHERE username=? AND active=1',(r['actor'],)).fetchone(),
                                'Пользователь отключён.',409)
                        x=change(c,r['op'],r['doc'],r['base'],r['name'],check_data(r))
                        require(x['digest']==r['digest'] and x['name']==r['name'],'Содержание изменилось.',409)
                        commit_version(c,x,r['actor'],user)
                    log(c,user,'Одобрено' if act=='approve' else 'Отклонено',r['name'],r['actor']+' · '+ticket[:12])
                    c.execute('DELETE FROM pending WHERE ticket=?',(ticket,))
                return {'count':len(tickets)}
            if act=='restore':
                return restore(c,user,p['doc'],p['base'],p['source'])
            if act=='guard':
                target=p['guarded']
                require(type(target) is bool)
                record=c.execute('SELECT name FROM docs WHERE id=? AND head=? AND guarded<>?',
                                 (p['doc'],p['base'],target)).fetchone()
                require(record,'Документ или правило изменились. Обнови список.',409)
                c.execute('UPDATE docs SET guarded=? WHERE id=?',(target,p['doc']))
                log(c,user,'Подтверждать каждую правку' if target else 'Действуют общие лимиты',record['name'])
                return {}
            if act=='recover':
                plan=recovery_plan(c)
                require(plan['stamp']==p['stamp'],'Список изменился. Построй план заново.',409)
                ids=p['docs']
                require(isinstance(ids,list) and 1<=len(ids)<=500 and all(type(i) is int for i in ids))
                chosen=[z for z in plan['plan'] if z['doc'] in ids and not z['reason']]
                require(len(chosen)==len(ids),'Выбери только документы без конфликтов.',409)
                for z in chosen:
                    restore(c,user,z['doc'],z['base'],z['source'])
                log(c,user,'Групповой возврат',str(len(chosen))+' док.',plan['stamp'][:16])
                return {'count':len(chosen)}
            if act=='checkpoint':
                items,key=snapshot(c)
                require(key==p['fingerprint'] and items,'Список изменился. Проверь ещё раз.',409)
                c.execute('UPDATE config SET epoch=epoch+1')
                log(c,user,'Изменения приняты',str(len(items))+' док.',key[:20])
                return {}
            if act=='limits':
                f,u,m=p['files'],p['peruser'],p['mib']
                require(all(type(z) is int for z in (f,u,m)) and 1<=u<=f<=500 and 1<=m<=512,
                        'Личный лимит не выше общего. До 500 документов и 512 МиБ.')
                c.execute('UPDATE config SET files=?,peruser=?,mib=?',(f,u,m))
                log(c,user,'Изменены лимиты',f'{f} общих · {u} личных · {m} МиБ')
                return {}
            if act=='adduser':
                account(c,p['username'],p['secret'],'editor')
                log(c,user,'Добавлен сотрудник',p['username'])
                return {}
            if act=='disable':
                u=p['username']
                require(c.execute("UPDATE people SET active=0 WHERE username=? AND role='editor' AND active=1",(u,)).rowcount==1,
                        'Учётная запись недоступна.')
                c.execute('DELETE FROM pending WHERE actor=?',(u,))
                log(c,user,'Доступ отозван, запросы отменены',u)
                return {'logout':u}
            if act not in ('backup','demo'):
                raise Problem('Нет такой операции.',404)
        # Do not hold a write lock across the independent backup or test database.
        if act=='backup':
            result=self.backup(p['password'])
            with self.tx() as c:
                log(c,user,'Копия проверена',Path(result['path']).name)
            return result
        if act=='demo':
            return drill()

def drill():
    """Use the actual mutation functions against a separate transient SQLite vault."""
    c=sqlite3.connect(':memory:')
    c.row_factory=sqlite3.Row
    try:
        c.executescript(SCHEMA)
        c.execute('UPDATE config SET peruser=10')
        for i in range(1000):
            commit_version(c,change(c,'new',name=f'Example-{i}.txt',data=str(i).encode()),'lab','lab')
        c.commit()
        changed=[]
        blocked=0
        for i in range(1,1001):
            with c:
                c.execute('BEGIN IMMEDIATE')
                res=submit(c,'lab', change(c,'replace',i,i,data=b'edit'))
                if res.get('blocked'):
                    blocked+=1
                else:
                    changed.append((i,res['head']))
        with c:
            for i,head in changed:
                restore(c,'lab',i,head,i)
        examined=examine(c)
        ok=sum(check_data(v)==str(v['doc']-1).encode() for v in c.execute(
               'SELECT v.* FROM versions v JOIN docs d ON d.head=v.id'))
        require((len(changed),blocked,ok)==(10,990,1000),'Проверка не пройдена.',500)
        return dict(changed=len(changed),blocked=blocked,matched=ok,versions=examined)
    finally:
        c.close()
