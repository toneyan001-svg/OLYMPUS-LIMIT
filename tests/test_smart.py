# SPDX-License-Identifier: MPL-2.0
"""Defensive folder monitoring and recovery. Disposable files, registry and vault only."""
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path
import winreg
from zipfile import ZipFile

from integration import Explorer,submit,consume
from limit import Service,Vault,Problem
from smart import Burst,Recovery


class SmartFolder(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.folder=self.base/'Sample'
        child=self.folder/'Nested'
        child.mkdir(parents=True)
        self.docs=[(child if i%2 else self.folder)/(str(i)+'.txt') for i in range(12)]
        for f in self.docs:
            f.write_bytes(b'local test data '+f.name.encode())
        self.open()

    def open(self):
        self.app=Service(Vault(self.base/'store'),lambda _:self.folder)
        self.addCleanup(self.app.close)
        self.f=self.app.folders

    def start(self):
        self.key=self.f.smart_local(self.f.preview(self.folder))
        self.point=Recovery(self.app.vault.path,self.key)
        return self.f.status()[0]

    def test_windows_detection_resume_recovery(self):
        originals={p.relative_to(self.folder).as_posix():p.read_bytes() for p in self.docs}
        self.assertEqual(self.start()['observed'],12)
        self.assertNotIn(b'local test data',self.point.path.read_bytes())
        for f in self.docs[:5]:
            f.write_bytes(b'edit')
        deadline=time.monotonic()+7
        while time.monotonic()<deadline and not self.f.status()[0]['alert']:
            time.sleep(.04)
        row=self.f.status()[0]
        self.assertEqual(row['alert']['reason'],'changes')
        self.assertEqual(row['files'],12)
        for f in self.docs:
            with self.assertRaises(PermissionError):
                f.open('ab').close()
        self.app.close()
        self.open()
        self.assertEqual(self.f.status()[0]['alert'],row['alert'])
        with self.assertRaises(PermissionError):
            self.docs[-1].open('ab').close()
        out=self.base/'saved.zip'
        self.f.local_action(self.key,'export',destination=out)
        with ZipFile(out) as z:
            self.assertEqual({name:z.read(name) for name in z.namelist()},originals)
        with self.assertRaises(Problem):
            self.f.local_action(self.key,'export',destination=out)
        self.f.local_action(self.key,'rearm')
        self.assertEqual(self.docs[0].read_bytes(),b'edit')
        self.docs[0].write_bytes(b'checked edit')
        self.f.local_action(self.key,'update')
        self.f.local_action(self.key,'export',destination=self.base/'new.zip')
        with ZipFile(self.base/'new.zip') as z:
            self.assertEqual(z.read('0.txt'),b'checked edit')
        self.f.local_action(self.key,'forget')
        self.assertFalse(self.point.path.exists())
        self.assertTrue(out.exists())
        self.assertEqual(len(list(self.folder.rglob('*.txt'))),12)

    def test_conversion_keeps_locks_until_success(self):
        key=self.f.protect_local(self.f.preview(self.folder))['id']
        with patch.object(self.f.book,'write',side_effect=Problem('test')):
            with self.assertRaises(Problem):
                self.f.local_action(key,'convert')
        self.assertFalse(self.f.status()[0]['smart'])
        self.assertFalse(Recovery(self.app.vault.path,key).path.exists())
        with self.assertRaises(PermissionError):
            self.docs[0].open('ab').close()
        self.f.local_action(key,'convert')
        self.assertEqual(self.f.status()[0]['observed'],12)
        self.assertEqual(self.f.status()[0]['id'],key)
        self.docs[0].open('ab').close()

    def test_one_document_and_additions(self):
        self.start()
        for i in range(15):
            self.docs[0].write_bytes(b'x'*(i+1))
            (self.folder/('new'+str(i))).write_bytes(b'created')
            self.f.check_changes(True)
        self.assertFalse(self.f.status()[0]['alert'])
        self.assertEqual(self.f.status()[0]['observed'],27)
        self.f.local_action(self.key,'lock')
        self.assertEqual(self.f.status()[0]['files'],27)
        with self.assertRaises(Problem):
            self.f.local_action(self.key,'update')

    def test_old_events_expire_and_zeroes(self):
        current={str(i):(10,0) for i in range(9)}
        burst=Burst(dict(current))
        for i in range(9):
            current[str(i)]=(11,i)
            self.assertIsNone(burst.observe(dict(current),11*i))
        for i in range(3):
            current[str(i)]=(0,i)
        self.assertEqual(burst.observe(current,100)['reason'],'empty')

    def test_restart_after_offline_removal(self):
        self.start()
        self.app.close()
        for f in self.docs[:3]:
            f.unlink()
        self.open()
        self.assertEqual(self.f.status()[0]['alert']['reason'],'removed')
        self.assertEqual(self.f.status()[0]['files'],9)

    def test_unreadable_recovery(self):
        self.start()
        self.app.close()
        self.point.path.write_bytes(b'bad')
        self.open()
        self.assertEqual(self.f.status()[0]['alert']['reason'],'copy')
        with self.assertRaises(Problem):
            self.f.local_action(self.key,'rearm')
        out=self.base/'saved.zip'
        with self.assertRaises(Problem):
            self.f.local_action(self.key,'export',destination=out)
        self.assertFalse(out.exists())
        with self.assertRaises(PermissionError):
            self.docs[1].open('ab').close()

    def test_owner_approval(self):
        password=secrets.token_urlsafe(22)
        self.app.owner_check(password,create=True)
        self.assertTrue(self.app.vault.locked)
        self.assertFalse(self.app.sessions)
        self.f.set_control(True)
        self.start()
        self.app.close()
        self.open()
        self.assertTrue(self.f.control)
        with self.assertRaises(Problem):
            self.app.owner_check(password+'wrong')
        self.assertTrue(self.app.vault.locked)
        self.f.local_action(self.key,'lock')
        for act in ('rearm','export','update','forget'):
            with self.assertRaises(Problem) as err:
                self.f.local_action(self.key,act)
            self.assertEqual(err.exception.status,403)
        self.app.owner_check(password)
        self.f.local_action(self.key,'forget',authorized=True)
        key=self.f.protect_local(self.f.preview(self.folder))['id']
        for act in ('pause','forget'):
            with self.assertRaises(Problem):
                self.f.local_action(key,act)
        token=self.app.handle('login',dict(user='owner',password=password),'')['token']
        self.app.owner_check(password)
        self.assertEqual(list(self.app.sessions),[token])
        self.f.set_control(False)
        self.f.local_action(key,'pause')
        self.docs[1].open('ab').close()

    def test_failed_capture_and_failed_refresh(self):
        with patch.object(Recovery,'save',side_effect=OSError):
            with self.assertRaises(OSError):
                self.start()
        self.assertFalse(self.f.rules)
        self.docs[0].open('ab').close()
        self.start()
        original=self.point.path.read_bytes()
        self.docs[0].write_bytes(b'different')
        with patch.object(Recovery,'_write',side_effect=OSError):
            with self.assertRaises(OSError):
                self.f.local_action(self.key,'update')
        self.assertEqual(original,self.point.path.read_bytes())

    def test_selection_handoff_only_once(self):
        submit(self.base,self.folder)
        self.assertEqual(consume(self.base),self.folder)
        self.assertIsNone(consume(self.base))
        with patch('integration.time.time',return_value=10):
            submit(self.base,self.folder)
        self.assertIsNone(consume(self.base))
        self.assertFalse(self.f.rules)

    def test_shell_verb_does_not_replace_foreign_entries(self):
        key=r'Software\OlympusLimitTest'+secrets.token_hex(12)
        shell=Explorer(Path(__file__),key)
        self.addCleanup(shell.set,False)
        shell.set(True)
        self.assertTrue(shell.enabled())
        shell.set(False)
        self.assertFalse(shell.enabled())
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,key) as entry:
            winreg.SetValueEx(entry,'',0,winreg.REG_SZ,'fixture')
        try:
            with self.assertRaises(Problem):
                shell.set(True)
            shell.set(False)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as entry:
                self.assertEqual(winreg.QueryValueEx(entry,'')[0],'fixture')
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,key)
