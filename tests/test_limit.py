# SPDX-License-Identifier: MPL-2.0
import unittest
from concurrent.futures import ThreadPoolExecutor
import base64
import io
import json
import os
from pathlib import Path
import shutil
import sqlcipher3 as sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
import limit
import vault
from vault import Vault, Problem, MIB, account, change, submit, commit_version, examine

PW='synthetic-test-words-781'
def enc(raw):
    return base64.b64encode(raw).decode()

class TestLimit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.temp.name)
        v=Vault(cls.root/'seed')
        v.setup(PW)
        with v.tx() as c:
            for name in ('anna','stepan'):
                account(c,name,PW,'editor')
            for i in range(16):
                commit_version(c,change(c,'new',name=f'test{i}.txt',data=f'initial{i}'.encode()),'owner','owner')

        v.close()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.home=self.root/self._testMethodName
        self.home.mkdir()
        shutil.copyfile(self.root/'seed'/'limit.secure.db',self.home/'limit.secure.db')
        if hasattr(self,'v'):self.v.close()
        self.v=Vault(self.home).unlock(PW)

    def tearDown(self):
        self.v.close()

    def own(self,act,**kw):
        return self.v.dispatch('owner',act,dict(password=PW,**kw))
    def edit(self,i,raw=b'new',base=None,who='anna',request=False):
        return self.v.dispatch(who,'submit',dict(doc=i,base=base or i,op='replace',data=enc(raw),request=request))
    def state(self):
        return self.own('state')
    def read(self,head):
        return self.own('get',version=head)

    def test_concurrent_distinct(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            results=list(pool.map(self.edit,range(1,17)))
        self.assertEqual(sum('blocked' in x for x in results),6)
        self.assertEqual(self.state()['stats']['used'],10)
        if hasattr(self,'v'):self.v.close()
        self.v=Vault(self.home).unlock(PW)
        target=next(k+1 for k,x in enumerate(results) if 'blocked' in x)
        self.assertIn('blocked',self.edit(target,who='stepan'))
        self.assertEqual(self.own('check')['count'],26)

    def test_compare_and_swap(self):
        def writer(n):
            try:
                return self.edit(1,str(n).encode())['head']
            except Problem as p:
                self.assertEqual(p.status,409)
        with ThreadPoolExecutor(max_workers=8) as pool:
            ok=[x for x in pool.map(writer,range(8)) if x]
        self.assertEqual(len(ok),1)
        self.assertEqual(self.read(1),b'initial0')

    def test_bytes_per_user_and_repeat(self):
        self.own('limits',files=3,peruser=1,mib=1)
        a=self.edit(1,b'x'*MIB)
        self.assertIn('blocked',self.edit(2))
        self.assertIn('blocked',self.edit(1,b'y',base=a['head']))
        self.assertEqual(self.state()['stats']['bytes'],MIB)

    def test_personal(self):
        self.own('limits',files=3,peruser=1,mib=2)
        a=self.edit(1)
        self.assertIn('blocked',self.edit(2))
        self.edit(1,b'again',base=a['head'])
        self.assertIn('head',self.edit(2,who='stepan'))
        self.assertEqual(self.state()['stats']['used'],2)

    def test_rename_delete_restore(self):
        a=self.v.dispatch('anna','submit',dict(doc=1,base=1,op='rename',name='Արխիվ.txt'))
        d=self.v.dispatch('anna','submit',dict(doc=1,base=a['head'],op='delete'))
        self.assertTrue(self.state()['docs'][0]['deleted'])
        r=self.own('restore',doc=1,base=d['head'],source=1)
        self.assertEqual(self.read(r['head']),b'initial0')
        self.assertEqual(self.state()['stats']['used'],1)
        self.assertEqual(self.state()['docs'][0]['name'],'test0.txt')

    def test_recovery_plan(self):
        self.edit(1)
        a=self.edit(2)
        self.edit(2,b'other',base=a['head'],who='stepan')
        self.edit(3)
        plan=self.own('plan')
        self.assertTrue(plan['plan'][1]['reason'])
        with self.assertRaises(Problem):
            self.own('recover',stamp=plan['stamp'],docs=[1,2,3])
        self.assertEqual(self.own('recover',stamp=plan['stamp'],docs=[1,3])['count'],2)
        for n in (1,3):
            got=next(x for x in self.state()['docs'] if x['id']==n)
            self.assertEqual(self.read(got['head']),self.read(n))
        with self.assertRaises(Problem):
            self.own('recover',stamp=plan['stamp'],docs=[1])
        self.assertEqual(self.state()['stats']['used'],3)

    def test_approval_batch_all_or_nothing(self):
        self.edit(1,request=True)
        self.edit(2,request=True)
        tickets=[x['ticket'] for x in self.state()['pending']]
        self.edit(2,b'conflict')
        with self.assertRaises(Problem):
            self.own('approve',tickets=tickets)
        self.assertEqual(self.own('check')['count'],17)
        self.assertEqual(len(self.state()['pending']),2)
        self.own('approve',tickets=tickets[:1])
        with self.assertRaises(Problem):
            self.own('approve',tickets=tickets[:1])
        self.own('reject',tickets=tickets[1:])
        self.assertFalse(self.state()['pending'])

    def test_checkpoint_is_snapshot_bound(self):
        self.edit(1)
        key=self.state()['fingerprint']
        self.edit(2)
        with self.assertRaises(Problem):
            self.own('checkpoint',fingerprint=key)
        self.own('checkpoint',fingerprint=self.state()['fingerprint'])
        self.assertEqual(self.state()['stats']['used'],0)
        self.assertEqual(self.state()['stats']['epoch'],2)

    def test_backup_reopened(self):
        a=self.edit(1)
        result=self.own('backup')
        dest=self.home/'restore'
        dest.mkdir()
        shutil.copyfile(result['path'],dest/'limit.secure.db')
        restored=Vault(dest).unlock(PW)
        self.assertEqual(restored.dispatch('owner','get',{'version':a['head']}),b'new')
        with restored.tx(False) as c:
            self.assertEqual(examine(c),17)
            self.assertEqual(vault.verify(c,'owner',PW),'owner')
        restored.close()

    def test_failed_write_rolls_back(self):
        with self.v.tx() as c:
            c.execute("""CREATE TRIGGER t BEFORE INSERT ON changes BEGIN SELECT RAISE(ABORT,'fault injection'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.edit(1)
        self.assertEqual(self.own('check')['count'],16)
        self.assertEqual(self.state()['stats']['used'],0)
        self.assertEqual(self.read(1),b'initial0')

    def test_full(self):
        with patch.object(vault,'MAX_VOLUME',0):
            with self.assertRaises(Problem):
                self.edit(1)
        self.assertEqual(self.own('check')['count'],16)
        self.assertEqual(self.state()['stats']['used'],0)

    def test_restart_after_interruption(self):
        code="""from vault import *
import sys,os
c=sqlite3.connect(sys.argv[1])
c.set_key(b'OLYMPUS-LIMIT-2:synthetic-test-words-781')
c.row_factory=sqlite3.Row
c.execute('BEGIN IMMEDIATE')
submit(c,'anna',change(c,'replace',1,1,data=b'q'*1048576))
os._exit(39)
"""
        self.assertEqual(subprocess.run([sys.executable,'-c',code,str(self.v.db)]).returncode,39)
        if hasattr(self,'v'):self.v.close()
        self.v=Vault(self.home).unlock(PW)
        self.assertEqual(self.state()['stats']['used'],0)
        self.assertEqual(self.own('check')['count'],16)

    def test_corrupt_data_stops_write(self):
        with self.v.tx() as c:
            c.execute("UPDATE versions SET data=X'4141' WHERE id=1")
        for fn in (lambda:self.read(1),lambda:self.edit(1),lambda:self.own('check')):
            with self.assertRaises(Problem):
                fn()

    def test_roles(self):
        for act in ('approve','seed','limits','backup','restore','adduser','disable','recover','audit','plan','check'):
            with self.assertRaises(Problem) as err:
                self.v.dispatch('anna',act,{'password':PW})
            self.assertEqual(err.exception.status,403)
        with self.assertRaises(Problem):
            self.v.dispatch('owner','limits',dict(password='incorrect'))
        self.edit(1,request=True)
        self.own('disable',username='anna')
        self.assertFalse(self.state()['pending'])
        with self.assertRaises(Problem):
            self.edit(1)

    def test_input_import(self):
        for s in ('../../test','NUL.txt','file:stream','test1.TXT','test.','c\\file','a\u202etxt','x\0y'):
            with self.assertRaises(Problem):
                self.v.dispatch('anna','submit',dict(op='new',name=s,data=''))
        with self.assertRaises(Problem):
            self.own('seed',files=[dict(name='a.txt',data=''),dict(name='A.txt',data='')])
        self.assertEqual(len(self.state()['docs']),16)
        a=self.own('seed',files=[dict(name='Счёт.txt',data='')])
        self.assertEqual(a['count'],1)

    def test_session_auth(self):
        app=limit.Service(self.v)
        with self.assertRaises(Problem):
            app.handle('state',{},'')
        token=app.handle('login',dict(user='anna',password=PW),'')['token']
        self.assertFalse(app.handle('state',{},token)['owner'])
        app.handle('logout',{},token)
        with self.assertRaises(Problem):
            app.handle('state',{},token)
        for _ in range(8):
            with self.assertRaises(Problem):
                app.handle('login',dict(user='anna',password='bad'),'')
        with self.assertRaises(Problem) as e:
            app.handle('login',dict(user='anna',password=PW),'')
        self.assertEqual(e.exception.status,429)

    def test_http_boundary(self):
        app=limit.Service(self.v)
        app.host='127.0.0.1:11222'
        def send(host,origin):
            body=b'{"act":"ready"}'
            s=[]
            app(dict(HTTP_HOST=host,HTTP_ORIGIN=origin,HTTP_X_LIMIT='1',PATH_INFO='/api',
                     CONTENT_TYPE='application/json',CONTENT_LENGTH=str(len(body)),
                     REQUEST_METHOD='POST',**{'wsgi.input':io.BytesIO(body)}),lambda x,y:s.append(x))
            return s[0].split()[0]
        self.assertEqual(send(app.host,'http://'+app.host),'200')
        self.assertEqual(send('other.invalid','http://'+app.host),'403')
        self.assertEqual(send(app.host,'https://other.invalid'),'403')

    def test_1000(self):
        self.assertEqual(vault.drill(),{'changed':10,'blocked':990,'matched':1000,'versions':1020})

    def test_guarded_first_change(self):
        self.own('guard',doc=1,base=1,guarded=True)
        if hasattr(self,'v'):self.v.close()
        self.v=Vault(self.home).unlock(PW)
        self.assertIn('blocked',self.edit(1))
        for op in ('rename','delete'):
            self.assertIn('blocked',self.v.dispatch('anna','submit',dict(op=op,doc=1,base=1,name='t.txt')))
        self.assertEqual(self.state()['stats']['used'],0)
        with self.assertRaises(Problem):
            self.v.dispatch('anna','guard',dict(doc=1,base=1,guarded=False))
        self.edit(1,request=True)
        self.own('approve',tickets=[self.state()['pending'][0]['ticket']])
        doc=self.state()['docs'][0]
        self.assertTrue(doc['guarded'])
        self.assertIn('blocked',self.edit(1,b'later',base=doc['head']))
        self.own('guard',doc=1,base=doc['head'],guarded=False)
        self.assertIn('head',self.edit(1,b'reviewed',base=doc['head']))

if __name__=='__main__':
    unittest.main()
