# SPDX-License-Identifier: MPL-2.0
"""Isolated logon/resume tests. No system startup folder changes."""
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from vault import Vault, Problem
from folders import FolderService
from rules import RuleBook
from winstart import Shortcuts, readlink, LOGIN
from limit import Service

class Background(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.folder=self.base/'Example Documents'
        self.folder.mkdir()
        self.doc=self.folder/'notes.txt'
        self.doc.write_bytes(b'Demo')
        self.password=secrets.token_urlsafe(25)
        self.v=Vault(self.base/'db')
        self.addCleanup(self.v.close)
        self.v.setup(self.password)
        self.pick=lambda _:str(self.folder)
        self.f=FolderService(self.v,self.pick,persistent=True)
        self.addCleanup(self.f.close)

    def call(self,action,**args):
        return self.f.dispatch('owner',action,dict(password=self.password,**args))

    def restart(self):
        self.f.close()
        self.v.close()
        self.f=FolderService(self.v,self.pick,persistent=True)
        self.addCleanup(self.f.close)
        self.assertTrue(self.v.locked)

    def test_reacquire_while_locked_then_forget_release(self):
        self.call('protect')
        raw=self.f.book.path.read_bytes()
        for data in (self.password.encode(),str(self.folder).encode(),self.doc.read_bytes()+b'Unexpected'):
            self.assertNotIn(data,raw)
        self.restart()
        self.assertEqual(self.f.summary()['files'],1)
        with self.assertRaises(OSError):
            self.doc.open('ab').close()
        self.v.unlock(self.password)
        self.call('release',id=self.f.status()[0]['id'])
        self.restart()
        self.assertEqual(self.f.summary()['guarded'],0)
        self.doc.open('ab').close()

    def test_original_unavailable_then_returned(self):
        self.call('protect')
        self.f.close()
        parked=self.folder.rename(self.base/'parked')
        self.restart()
        self.assertEqual(self.f.summary()['waiting'],1)
        self.folder.mkdir()
        another=self.folder/'another.txt'
        another.write_text('fixture')
        self.f.restore()
        self.assertEqual(self.f.summary()['waiting'],1)
        another.open('ab').close()
        self.folder.rename(self.base/'different')
        parked.rename(self.folder)
        self.f.restore()
        self.assertEqual(self.f.summary()['files'],1)
        with self.assertRaises(OSError):
            self.doc.open('ab').close()

    def test_corrupt_config_detected(self):
        self.call('protect')
        self.f.book.path.write_bytes(b'not a valid rule book')
        self.restart()
        self.assertTrue(self.f.warning)
        self.assertFalse(self.f.guards)
        self.v.unlock(self.password)
        with self.assertRaises(Problem):
            self.call('protect')
        self.assertFalse(self.f.guards)
        self.assertEqual(self.f.book.path.read_bytes(),b'not a valid rule book')

    def test_failure_does_not_claim_guard_or_release(self):
        with patch.object(self.f.book,'write',side_effect=Problem('test failure')):
            with self.assertRaises(Problem):
                self.call('protect')
            self.assertFalse(self.f.guards)
            self.doc.open('ab').close()
        self.call('protect')
        with patch.object(self.f.book,'write',side_effect=Problem('test failure')):
            with self.assertRaises(Problem):
                self.call('release',id=self.f.status()[0]['id'])
            with self.assertRaises(OSError):
                self.doc.open('ab').close()

    def test_shortcuts_are_visible_and_reversible(self):
        links=Shortcuts(sys.executable,self.base/'startup',self.base/'menu')
        self.assertFalse(links.enabled())
        links.enable()
        links.add_menu()
        self.assertEqual(readlink(links.startup),(Path(sys.executable).resolve(),LOGIN))
        self.assertEqual(readlink(links.menu),(Path(sys.executable).resolve(),''))
        links.enable()
        self.assertTrue(links.enabled())
        links.disable()
        self.assertFalse(links.enabled())
        self.assertTrue(links.menu.exists())
        links.remove_menu()

    def test_no_unauthorized_config_writes(self):
        self.call('protect')
        with self.assertRaises(Problem):
            self.f.dispatch('other','release',{'id':self.f.status()[0]['id'],'password':self.password})
        self.assertTrue(self.f.status())
        self.assertEqual(len(RuleBook(self.v.path).read()),1)
        svc=Service(self.v)
        token=svc.handle('login',{'user':'owner','password':self.password},'')['token']
        previous=svc.last_use
        self.assertTrue(svc.handle('presence',{},token)['active'])
        self.assertEqual(svc.last_use,previous)
        svc.handle('seal',{},token)
        with self.assertRaises(Problem):
            svc.handle('presence',{},token)

if __name__=='__main__':
    unittest.main()
