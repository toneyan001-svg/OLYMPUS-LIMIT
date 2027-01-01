# SPDX-License-Identifier: MPL-2.0
"""File operations never leave the disposable test directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import time

from folders import FolderService
from limit import Service
from vault import Problem, Vault


class QuickFolder(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.folder=self.root/'Example'
        self.folder.mkdir()
        self.doc=self.folder/'first.txt'
        self.doc.write_bytes(b'fixture')
        self.vault=Vault(self.root/'store')
        self.addCleanup(self.vault.close)
        self.start()

    def start(self):
        self.f=FolderService(self.vault,lambda _:self.folder,persistent=True)
        self.addCleanup(self.f.close)

    def lock(self):
        return self.f.protect_local(self.f.preview(self.folder))['id']

    def write(self):
        self.doc.open('ab').close()

    def test_fresh_profile_and_restart(self):
        selection=self.f.preview(self.folder)
        self.write()
        self.assertFalse(self.f.status())
        key=self.f.protect_local(selection)['id']
        self.assertFalse(self.vault.db.exists())
        self.assertEqual(self.doc.read_bytes(),b'fixture')
        with self.assertRaises(PermissionError):
            self.write()
        self.f.close()
        self.start()
        with self.assertRaises(PermissionError):
            self.write()
        self.f.local_action(key,'forget')
        self.write()
        self.assertEqual(self.f.book.read(),{})

    def test_pause_auto_resume_and_restart(self):
        key=self.lock()
        self.f.local_action(key,'pause')
        self.write()
        self.assertEqual(self.f.summary()['paused'],1)
        self.assertFalse(self.f.summary()['guarded'])
        self.f.restore()
        self.write()
        with self.f.mutex:
            self.f.paused[key]=time.monotonic()-1
            self.f.restore()
        with self.assertRaises(PermissionError):
            self.write()
        self.f.local_action(key,'pause')
        self.f.close()
        self.start()
        with self.assertRaises(PermissionError):
            self.write()

    def test_replaced_folder_before_click_or_while_paused(self):
        selection=self.f.preview(self.folder)
        saved=self.folder.rename(self.root/'saved')
        self.folder.mkdir()
        self.doc.write_bytes(b'different')
        with self.assertRaises(Problem):
            self.f.protect_local(selection)
        self.assertFalse(self.f.status())
        key=self.lock()
        self.f.local_action(key,'pause')
        self.folder.rename(self.root/'moved')
        saved.rename(self.folder)
        self.f.local_action(key,'resume')
        self.assertTrue(self.f.status()[0]['waiting'])
        self.write()

    def test_quick_cannot_change_vault_rule(self):
        password='isolated-demo-passphrase'
        self.vault.setup(password)
        self.f.dispatch('owner','protect',dict(password=password))
        entry=self.f.status()[0]
        self.assertFalse(entry['quick'])
        for act in ('pause','resume','forget'):
            with self.assertRaises(Problem):
                self.f.local_action(entry['id'],act)
        with self.assertRaises(PermissionError):
            self.write()

    def test_conflict_and_unavailable_files_are_explicit(self):
        with self.doc.open('ab'):
            key=self.lock()
            self.assertTrue(self.f.status()[0]['missed'])
            with self.assertRaises(Problem):
                self.f.preview(self.folder)
        self.f.local_action(key,'pause')
        self.f.local_action(key,'resume')
        self.assertEqual(self.f.status()[0]['missed'],0)
        with self.assertRaises(PermissionError):
            self.write()

    def test_no_ghost_on_save_failure_and_no_web_access(self):
        with patch.object(self.f.book,'write',side_effect=Problem('test')):
            with self.assertRaises(Problem):
                self.lock()
            self.assertFalse(self.f.status())
            self.write()
        key=self.lock()
        with patch.object(self.f.book,'write',side_effect=Problem('test')):
            with self.assertRaises(Problem):
                self.f.local_action(key,'forget')
        with self.assertRaises(PermissionError):
            self.write()
        app=Service(self.vault)
        self.addCleanup(app.close)
        for act in ('protect_local','local_action','pause','forget','preview'):
            with self.assertRaises(Problem):
                app.handle(act,{'id':key},'')
