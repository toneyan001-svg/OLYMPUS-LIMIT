# SPDX-License-Identifier: MPL-2.0
"""Visible, reversible shell shortcuts only for this Windows account."""
from pathlib import Path
import os
import sys
import uuid
import pythoncom
from win32com.shell import shell, shellcon

NAME='OLYMPUS LIMIT'
LOGIN='--background'
BINARY='OLYMPUS-LIMIT.exe'

def folder(csid):
    return Path(shell.SHGetFolderPath(0,csid,0,0))

def location():
    return folder(shellcon.CSIDL_LOCAL_APPDATA)/'Programs'/NAME/BINARY

def shell_link():
    return pythoncom.CoCreateInstance(shell.CLSID_ShellLink,None,pythoncom.CLSCTX_INPROC_SERVER,shell.IID_IShellLink)

def readlink(path):
    link=shell_link()
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    return Path(link.GetPath(shell.SLGP_RAWPATH)[0]),link.GetArguments()

class Shortcuts:
    def __init__(self,binary,startup=None,menu=None):
        self.binary=Path(binary).resolve(strict=True)
        self.startup=(startup or folder(shellcon.CSIDL_STARTUP))/(NAME+'.lnk')
        self.menu=(menu or folder(shellcon.CSIDL_PROGRAMS))/(NAME+'.lnk')

    def ours(self,path,args):
        if not path.exists():
            return False
        target,arguments=readlink(path)
        if target!=self.binary or arguments!=args:
            raise RuntimeError('Уже есть другой ярлык OLYMPUS LIMIT. Он не изменён.')
        return True

    def enabled(self):
        return self.ours(self.startup,LOGIN)

    def _create(self,path,args):
        if self.ours(path,args):
            return
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_name('LIMIT-'+uuid.uuid4().hex+'.lnk')
        try:
            link=shell_link()
            link.SetPath(str(self.binary))
            link.SetWorkingDirectory(str(self.binary.parent))
            link.SetArguments(args)
            link.SetDescription('OLYMPUS LIMIT · '+('Фоновая защита папок при входе' if args else 'Открыть панель защиты'))
            link.SetIconLocation(str(self.binary),0)
            link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(tmp),1)
            if not self.ours(tmp,args):
                raise RuntimeError('Не удалось проверить созданный ярлык.')
            tmp.rename(path)
        finally:
            tmp.unlink(missing_ok=True)

    def enable(self):
        self._create(self.startup,LOGIN)

    def disable(self):
        if self.enabled():
            self.startup.unlink()

    def add_menu(self):
        self._create(self.menu,'')

    def remove_menu(self):
        if self.ours(self.menu,''):
            self.menu.unlink()

def current_shortcuts():
    if not getattr(sys,'frozen',False):
        return None
    # A copy opened from Downloads can manage the installed shortcut if it targets the same build.
    path=location()
    if path.is_file() and path.resolve()!=Path(sys.executable).resolve():
        from hashlib import file_digest
        with path.open('rb') as installed,open(sys.executable,'rb') as running:
            if file_digest(installed,'sha256').digest()==file_digest(running,'sha256').digest():
                return Shortcuts(path)
    return Shortcuts(sys.executable)
