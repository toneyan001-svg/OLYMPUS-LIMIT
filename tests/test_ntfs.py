# SPDX-License-Identifier: MPL-2.0
"""NTFS behaviour tests on bounded, temporary non-system directories only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import os
import win32security as ws
import ntfs
from folders import opened
from limit import Service, Vault, Problem


def create_personal_folder(path):
    """Start an empty fixture with a known inheritable ACL independent of the CI drive."""
    path.mkdir(exist_ok=False)
    owner=ntfs.user()
    acl=ws.ACL()
    for sid in (owner,ws.CreateWellKnownSid(ws.WinLocalSystemSid),ws.CreateWellKnownSid(ws.WinBuiltinAdministratorsSid)):
        acl.AddAccessAllowedAceEx(ws.ACL_REVISION,ntfs.INHERIT,0x1f01ff,sid)
    ws.SetNamedSecurityInfo(str(path),ws.SE_FILE_OBJECT,ws.DACL_SECURITY_INFORMATION |
                            ws.PROTECTED_DACL_SECURITY_INFORMATION | ws.OWNER_SECURITY_INFORMATION,
                            owner,None,acl,None)


def personal_fixture(*paths):
    """Give only the freshly created test objects the owner of a normal user document.
    Elevated Windows runners may default to the Administrators group as owner.
    """
    sid=ntfs.user()
    for path in paths:
        if path.is_symlink() or path.is_junction():
            raise AssertionError('Unexpected link in test fixture')
        if ws.GetNamedSecurityInfo(str(path),ws.SE_FILE_OBJECT,ws.OWNER_SECURITY_INFORMATION).GetSecurityDescriptorOwner()!=sid:
            ws.SetNamedSecurityInfo(str(path),ws.SE_FILE_OBJECT,ws.OWNER_SECURITY_INFORMATION,sid,None,None,None)


class NtfsRule(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(dir=Path.cwd().parent)
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.root=self.base/'Personal documents'
        self.child=self.root/'Nested'
        create_personal_folder(self.root)
        self.child.mkdir()
        self.top=self.root/'First.txt'
        self.doc=self.child/'Second.txt'
        for path in [self.top,self.doc]:
            path.write_bytes(b'demo')
        personal_fixture(self.root,self.child,self.top,self.doc)
        self.initial=self.permissions()
        self.addCleanup(self.cleanup_acl)
        self.restart()

    def permissions(self):
        return [ntfs.entries(ws.GetNamedSecurityInfo(str(p),ws.SE_FILE_OBJECT,ntfs.DACL))
                for p in (self.root,self.child,self.top,self.doc)]

    def cleanup_acl(self):
        if not self.root.exists():
            return
        with opened(self.root) as g:
            with ntfs.edit_root(g) as h:
                sd=ntfs.description(h)
                entries=ntfs.entries(sd)
                if ntfs.marker(ntfs.user()) in entries:
                    acl=sd.GetSecurityDescriptorDacl()
                    acl.DeleteAce(entries.index(ntfs.marker(ntfs.user())))
                    ntfs.set_acl(h,acl)

    def restart(self):
        self.app=Service(Vault(self.base/'profile'),lambda _:self.root)
        self.addCleanup(self.app.close)
        self.f=self.app.folders

    def enable(self):
        return self.f.system_local(self.f.preview(self.root))

    def check_offline(self):
        for p in [self.doc,self.top]:
            self.assertEqual(p.read_bytes(),b'demo')
            with self.assertRaises(PermissionError):
                p.open('ab').close()
            with self.assertRaises(PermissionError):
                p.rename(p.with_suffix('.other'))
            with self.assertRaises(PermissionError):
                p.unlink()
        with self.assertRaises(PermissionError):
            (self.root/'new').touch()
        with self.assertRaises(PermissionError):
            (self.child/'folder').mkdir()
        (self.base/'unrelated').write_bytes(b'outside')

    def test_offline_both_levels_and_restart(self):
        key=self.enable()
        self.assertTrue(self.f.status()[0]['system_ok'])
        self.app.close()
        self.check_offline()
        self.restart()
        self.assertTrue(self.f.status()[0]['system_ok'])
        self.f.local_action(key,'forget')
        self.assertEqual(self.permissions(),self.initial)
        self.assertFalse(self.f.rules)
        self.doc.write_bytes(b'edit')
        (self.root/'new').touch()

    def test_quick_upgrade_and_downgrade(self):
        key=self.f.protect_local(self.f.preview(self.root))['id']
        self.f.local_action(key,'system')
        for action in ['convert','pause','resume','system']:
            with self.assertRaises(Problem):
                self.f.local_action(key,action)
        self.f.local_action(key,'local_only')
        self.assertEqual(self.permissions(),self.initial)
        with self.assertRaises(PermissionError):
            self.top.open('ab').close()
        self.app.close()
        self.top.open('ab').close()

    def test_control_cannot_be_skipped(self):
        self.f.set_control(True)
        key=self.enable()
        for action in ['forget','local_only']:
            with self.assertRaises(Problem):
                self.f.local_action(key,action)
        self.assertTrue(self.f.status()[0]['system_ok'])
        self.f.local_action(key,'forget',authorized=True)

    def test_persist_failure_no_change(self):
        with patch.object(self.f.book,'write',side_effect=Problem('disk')):
            with self.assertRaises(Problem):
                self.enable()
        self.assertEqual(self.permissions(),self.initial)
        self.assertFalse(self.f.rules)

    def test_second_write_failure_rolls_back(self):
        save=self.f.book.write
        def fail_active(records):
            if any(v.get('ntfs',{}).get('phase')=='active' for v in records.values()):
                raise Problem('disk')
            save(records)
        with patch.object(self.f.book,'write',side_effect=fail_active):
            with self.assertRaises(Problem):
                self.enable()
        self.assertEqual(self.permissions(),self.initial)
        self.assertFalse(self.f.rules)

    def test_interrupted_enable_recoverable(self):
        with patch.object(ntfs,'verified',return_value=False),patch.object(ntfs,'remove',side_effect=OSError):
            with self.assertRaises(Problem):
                self.enable()
        self.app.close()
        self.check_offline()
        self.restart()
        row=self.f.status()[0]
        self.assertTrue(row['system'] and not row['system_ok'])
        self.f.local_action(row['id'],'forget')
        self.assertEqual(self.permissions(),self.initial)

    def test_interrupted_removal_idempotent(self):
        key=self.enable()
        save=self.f.book.write
        def fail_empty(records):
            if not records:
                raise Problem('disk')
            save(records)
        with patch.object(self.f.book,'write',side_effect=fail_empty):
            with self.assertRaises(Problem):
                self.f.local_action(key,'forget')
        self.app.close()
        self.restart()
        self.assertFalse(self.f.status()[0]['system_ok'])
        self.f.local_action(key,'forget')
        self.assertEqual(self.permissions(),self.initial)

    def test_hardlink_and_busy_file_refused(self):
        sibling=self.base/'elsewhere'
        os.link(self.doc,sibling)
        with self.assertRaises(Problem):
            self.enable()
        sibling.unlink()
        with self.top.open('ab'):
            with self.assertRaises(Problem):
                self.enable()
        self.assertEqual(self.permissions(),self.initial)

    def test_preserves_other_explicit_permissions(self):
        key=self.enable()
        with opened(self.root) as guard:
            with ntfs.edit_root(guard) as h:
                current=ntfs.description(h).GetSecurityDescriptorDacl()
                ace=ntfs.marker(ntfs.user())
                self.assertEqual(current.GetAce(0),ace)
                acl=ws.ACL(current.GetAclSize()+128)
                acl.AddAccessDeniedAceEx(2,ntfs.INHERIT,ntfs.MASK,ntfs.user())
                acl.AddAccessAllowedAceEx(2,0,0x80,ntfs.user())
                for i in range(1,current.GetAceCount()):
                    (_,flags),mask,who=current.GetAce(i)
                    acl.AddAccessAllowedAceEx(2,flags,mask,who)
                ntfs.set_acl(h,acl)
        self.f.local_action(key,'forget')
        self.assertEqual(self.permissions()[0][0],((ws.ACCESS_ALLOWED_ACE_TYPE,0),0x80,ntfs.user()))

    def test_folder_identity_change_refused(self):
        selection=self.f.preview(self.root)
        old=self.base/'original'
        self.root.rename(old)
        try:
            self.root.mkdir()
            with self.assertRaises(Problem):
                self.f.system_local(selection)
            self.assertFalse(self.f.rules)
            self.root.rmdir()
        finally:
            old.rename(self.root)
