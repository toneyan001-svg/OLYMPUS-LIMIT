# SPDX-License-Identifier: MPL-2.0
"""Opt-in NTFS read-only mode for a user's own ordinary document folders.

One inheritable deny at the root, scoped to the current account. Never change
the owner, turn off inheritance, grant rights or deny read / change-permissions.
The service records a DPAPI-protected undo entry before touching the ACL.
"""
from contextlib import contextmanager
import win32api
import win32con as wc
import win32file
import win32security as ws
from vault import Problem,require

# Write/append data (add file/subdirectory), write EA/attributes, delete children, delete.
MASK=0x0002|0x0004|0x0010|0x0040|0x0100|0x10000
INHERIT=wc.OBJECT_INHERIT_ACE|wc.CONTAINER_INHERIT_ACE
DACL=ws.DACL_SECURITY_INFORMATION
UNSUPPORTED='Для системной защиты нужна личная папка NTFS с обычными наследуемыми правами. Проверь владельца, ссылки и открытые файлы.'
CHANGED='Права NTFS изменились. Проверь папку и разрешения Windows.'
PARTIAL='Проверь права NTFS. LIMIT не смог подтвердить снятие запрета.'
UNVERIFIED='Системная защита не подтверждена.'


def user():
    token=ws.OpenProcessToken(win32api.GetCurrentProcess(),wc.TOKEN_QUERY)
    try:
        return ws.GetTokenInformation(token,ws.TokenUser)[0]
    finally:
        token.Close()


def description(h):
    return ws.GetSecurityInfo(h,ws.SE_FILE_OBJECT,DACL|ws.OWNER_SECURITY_INFORMATION)


def entries(sd):
    acl=sd.GetSecurityDescriptorDacl()
    require(acl is not None and acl.GetAceCount(),UNSUPPORTED)
    return [acl.GetAce(i) for i in range(acl.GetAceCount())]


def marker(sid,folder=True,child=False):
    flags=(INHERIT if folder else 0)|(ws.INHERITED_ACE if child else 0)
    return ((ws.ACCESS_DENIED_ACE_TYPE,flags),MASK,sid)


def before_text(sd):
    return ws.ConvertSecurityDescriptorToStringSecurityDescriptor(sd,1,DACL)


def baseline(record):
    return ws.ConvertStringSecurityDescriptorToSecurityDescriptor(record['before'],1)


def validate_account(record):
    sid=user()
    require(ws.ConvertSidToStringSid(sid)==record['sid'],CHANGED)
    return sid


@contextmanager
def edit_root(g):
    # The Guard already pins the checked directory without FILE_SHARE_DELETE.
    handle=win32file.CreateFile(str(g.root),wc.READ_CONTROL|wc.WRITE_DAC,3,None,
                               wc.OPEN_EXISTING,0x02200000,None)
    try:
        from folders import root_identity
        from types import SimpleNamespace
        view=SimpleNamespace(root=g.root,dirs={g.root:(int(handle),0)})
        require(root_identity(view)==root_identity(g),CHANGED)
        yield handle
    finally:
        handle.Close()


def nodes(g):
    for path,(handle,_) in g.dirs.items():
        yield handle,True,path!=g.root
    for handle,_ in g.files.values():
        yield handle,False,True


def prepare(g):
    require(not g.missed and win32api.GetVolumeInformation(g.root.anchor)[-1]=='NTFS',UNSUPPORTED)
    sid=user()
    for handle,folder,child in nodes(g):
        sd=description(handle)
        require(sd.GetSecurityDescriptorOwner()==sid,UNSUPPORTED)
        if child:
            require(not sd.GetSecurityDescriptorControl()[0]&ws.SE_DACL_PROTECTED,UNSUPPORTED)
        for ace in entries(sd):
            kind,flags=ace[0]
            require(kind==ws.ACCESS_ALLOWED_ACE_TYPE and (not child or flags&ws.INHERITED_ACE),UNSUPPORTED)
    with edit_root(g) as h:
        root=description(h)
        record=dict(sid=ws.ConvertSidToStringSid(sid),before=before_text(root),phase='pending')
        require(entries(baseline(record))==entries(root),UNSUPPORTED)
        return record


def set_acl(handle,acl):
    ws.SetSecurityInfo(handle,ws.SE_FILE_OBJECT,DACL,None,None,acl,None)


def apply(g,record):
    sid=validate_account(record)
    with edit_root(g) as h:
        sd=description(h)
        require(sd.GetSecurityDescriptorOwner()==sid and before_text(sd)==record['before'],CHANGED)
        old=sd.GetSecurityDescriptorDacl()
        rev=old.GetAclRevision()
        acl=ws.ACL(old.GetAclSize()+128)
        acl.AddAccessDeniedAceEx(rev,INHERIT,MASK,sid)
        for (kind,flags),mask,who in entries(sd):
            require(kind==ws.ACCESS_ALLOWED_ACE_TYPE,UNSUPPORTED)
            acl.AddAccessAllowedAceEx(rev,flags,mask,who)
        set_acl(h,acl)
    g.scan()
    require(verified(g,record),UNVERIFIED)


def verified(g,record):
    try:
        if g.missed:
            return False
        sid=validate_account(record)
        for h,folder,child in nodes(g):
            sd=description(h)
            if sd.GetSecurityDescriptorOwner()!=sid or entries(sd)[0]!=marker(sid,folder,child):
                return False
        return True
    except Exception:
        return False


def remove(g,record):
    """Remove only our exact ACE, preserving unrelated live permission changes."""
    sid=validate_account(record)
    require(marker(sid) not in entries(baseline(record)),CHANGED)
    with edit_root(g) as h:
        sd=description(h)
        require(sd.GetSecurityDescriptorOwner()==sid,CHANGED)
        current=entries(sd)
        mine=marker(sid)
        if mine in current:
            require(current.count(mine)==1,CHANGED)
            index=current.index(mine)
            require(len(current)>1,CHANGED)
            acl=sd.GetSecurityDescriptorDacl()
            acl.DeleteAce(index)
            set_acl(h,acl)
            require(entries(description(h))==current[:index]+current[index+1:],PARTIAL)
        # Idempotent after interruption. Do not report success with a stale inherited deny.
        g.scan()
        require(not g.missed,PARTIAL)
        for handle,folder,child in nodes(g):
            require(marker(sid,folder,child) not in entries(description(handle)),PARTIAL)
