# SPDX-License-Identifier: MPL-2.0
"""Benign checks on isolated documents created only by these tests."""
import io
from pathlib import Path
import secrets
import shutil
import sqlite3 as plain
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from limit import Service
from folders import FolderService, validate_root
import vault
from vault import Vault, Problem, account, change, commit_version, sha

PW='Проверка-կոդ-test-92378'

class SecureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=tempfile.TemporaryDirectory(dir=Path.cwd().parent)
        cls.root=Path(cls.base.name)
        v=Vault(cls.root/'seed')
        v.setup(PW)
        try:
            with v.tx() as c:
                account(c,'tester','Test-account-600','editor')
                commit_version(c,change(c,'new',name='confidential-example.txt',data=b'synthetic-private-content-482441'),'owner','owner')
        finally:
            v.close()

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        self.work=self.root/self._testMethodName
        self.work.mkdir()
        self.folder=self.work/'Documents'
        self.folder.mkdir()
        self.a=self.folder/'file1.txt'
        self.a.write_bytes(b'SYNTHETIC-DATA-IN-FOLDER-123429')
        self.nested=self.folder/'sub'
        self.nested.mkdir()
        self.b=self.nested/'пример.txt'
        self.b.write_bytes(b'sample')
        self.v=Vault(self.work/'database')
        shutil.copyfile(self.root/'seed'/'limit.secure.db',self.v.db)
        self.v.unlock(PW)
        self.f=FolderService(self.v,lambda act:str(self.folder))

    def tearDown(self):
        self.f.close()
        self.v.close()

    def call(self,action,**kw):
        return self.f.dispatch('owner',action,{'password':PW,**kw})

    def test_encrypted_database_and_backup(self):
        self.call('snapshot')
        copy=self.v.backup(PW)
        for path in (self.v.db,Path(copy['path'])):
            data=path.read_bytes()
            for marker in (b'SQLite format 3',b'confidential-example.txt',b'synthetic-private-content-482441',self.a.read_bytes(),PW.encode()):
                self.assertNotIn(marker,data)
            c=plain.connect(str(path))
            try:
                with self.assertRaises(plain.DatabaseError):
                    c.execute('SELECT count(*) FROM sqlite_master').fetchone()
            finally:
                c.close()
        check=Vault(self.work/'read')
        shutil.copyfile(copy['path'],check.db)
        with self.assertRaises(Problem):
            check.unlock('incorrect credential')
        try:
            check.unlock(PW)
            self.assertEqual(check.dispatch('owner','check',{})['count'],1)
        finally:
            check.close()

    def test_owner_rekey_retains_history_and_locks(self):
        s=Service(self.v)
        token=s.handle('login',dict(user='owner',password=PW),'')['token']
        staff=s.handle('login',dict(user='tester',password='Test-account-600'),'')['token']
        s.handle('password',dict(password=PW,new=PW+'new'),token)
        self.assertTrue(self.v.locked)
        self.assertFalse(s.sessions)
        with self.assertRaises(Problem):
            self.v.unlock(PW)
        self.v.unlock(PW+'new')
        with self.assertRaises(Problem):
            s.handle('state',{},staff)
        self.assertEqual(self.v.dispatch('owner','get',dict(version=1)),b'synthetic-private-content-482441')
        s.close()

    def test_failed_rotation_preserves_previous_archive(self):
        with patch('vault.os.replace',side_effect=OSError('simulated unavailable destination')):
            with self.assertRaises(OSError):
                self.v.rotate(PW,PW+'new')
        self.v.unlock(PW)
        self.assertEqual(self.v.dispatch('owner','check',{})['count'],1)

    def test_wrong_key_or_altered_database(self):
        self.v.close()
        # A dummy file with a single damaged byte should not pass the full read.
        data=bytearray(self.v.db.read_bytes())
        data[320]^=1
        self.v.db.write_bytes(data)
        with self.assertRaises(Problem):
            self.v.unlock(PW)
        self.assertTrue(self.v.locked)

    def test_legacy_preserved(self):
        old=Vault(self.work/'legacy')
        legacy=plain.connect(old.legacy)
        legacy.row_factory=plain.Row
        try:
            schema=vault.SCHEMA.split('CREATE TABLE IF NOT EXISTS snapshots')[0]+'PRAGMA user_version=1;'
            legacy.executescript(schema)
            account(legacy,'owner',PW,'owner')
            commit_version(legacy,change(legacy,'new',name='legacy.txt', data=b'old demo archive data'),'owner','owner')
            legacy.commit()
        finally:
            legacy.close()
        before=sha(old.legacy.read_bytes())
        with self.assertRaises(Problem):
            old.setup('incorrect password',migrate=True)
        self.assertFalse(old.db.exists())
        try:
            old.setup(PW,migrate=True)
            self.assertEqual(sha(old.legacy.read_bytes()),before)
            self.assertEqual(old.dispatch('owner','get',dict(version=1)),b'old demo archive data')
            self.assertNotIn(b'old demo archive data',old.db.read_bytes())
        finally:
            old.close()

    def test_folder_protection_and_release(self):
        result=self.call('protect',path='ignored')
        self.assertEqual(result['files'],2)
        self.assertEqual(result['missed'],0)
        for file in (self.a,self.b):
            data=file.read_bytes()
            with self.assertRaises(OSError):
                file.write_bytes(b'ordinary test edit')
            with self.assertRaises(OSError):
                file.rename(file.with_suffix('.renamed'))
            with self.assertRaises(OSError):
                file.unlink()
            self.assertEqual(data,file.read_bytes())
        with self.assertRaises(Problem):
            self.call('protect')
        self.call('release',id=self.f.status()[0]['id'])
        self.b.write_bytes(b'ordinary test edit')
        self.assertEqual(self.b.read_bytes(),b'ordinary test edit')

    def test_discovery_and_partial_coverage(self):
        with self.a.open('ab') as held:
            state=self.call('protect')
            self.assertEqual(state['missed'],1)
            self.assertEqual(state['files'],1)
            with self.assertRaises(Problem):
                self.call('snapshot')
            self.assertFalse(self.call('folders')['shots'])
        later=self.folder/'later.txt'
        later.write_bytes(b'new doc')
        deadline=time.monotonic()+10
        while self.f.status()[0]['files']<3 and time.monotonic()<deadline:
            time.sleep(.25)
        self.assertEqual(self.f.status()[0]['files'],3)
        with self.assertRaises(OSError):
            later.write_bytes(b'edit')
        self.f.close()
        later.write_bytes(b'edit')

    def test_folder_snapshot_diff_and_recovery(self):
        self.call('protect')
        shot=self.call('snapshot')
        self.call('release',id=self.f.status()[0]['id'])
        before=self.a.read_bytes()
        self.a.write_bytes(b'new content')
        self.b.unlink()
        (self.folder/'new.txt').write_bytes(b'new')
        diff=self.call('compare',id=shot['id'])
        self.assertEqual(diff,{'added':['new.txt'],'missing':['sub/пример.txt'],'changed':['file1.txt']})
        with zipfile.ZipFile(io.BytesIO(self.call('exportshot',id=shot['id']))) as z:
            self.assertEqual(z.read('file1.txt'),before)
            self.assertEqual(z.read('sub/пример.txt'),b'sample')
        self.assertEqual(self.a.read_bytes(),b'new content')

    def test_folder_permissions(self):
        for act in ('protect','release','compare','snapshot','folders','exportshot'):
            with self.assertRaises(Problem):
                self.f.dispatch('tester',act,dict(password=PW))
        for path in (self.work,self.v.path,self.work.anchor):
            with self.assertRaises(Problem):
                validate_root(path,self.v.path)
        with self.assertRaises(Problem):
            self.f.dispatch('owner','protect',dict(password=PW+'other'))
        self.assertFalse(self.f.status())

    def test_idle_lock_and_closed_vault(self):
        svc=Service(self.v)
        svc.last_use-=1000
        svc.idle()
        self.assertTrue(self.v.locked)
        with self.assertRaises(Problem):
            svc.handle('login',dict(user='tester',password='Test-account-600'),'')
        token=svc.handle('login',dict(user='owner',password=PW),'')['token']
        svc.handle('seal',{},token)
        self.assertTrue(self.v.locked)
        self.assertFalse(svc.sessions)
        svc.close()
