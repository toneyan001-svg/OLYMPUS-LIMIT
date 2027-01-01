# SPDX-License-Identifier: MPL-2.0
"""User-visible Explorer verb, preview handoff and Windows crash restart registration."""
import ctypes
import json
import os
from pathlib import Path
import tempfile
import time
import winreg
import win32crypt
from vault import Problem

VERB=r'Software\Classes\Directory\shell\OlympusLimit'
TITLE='OLYMPUS LIMIT'


class Explorer:
    def __init__(self,binary,verb=VERB):
        self.verb=verb
        self.binary=Path(binary).resolve(strict=True)
        self.command='"'+str(self.binary)+'" --select "%1"'
        self.icon='"'+str(self.binary)+'",0'

    def enabled(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.verb) as key:
                with winreg.OpenKey(key,'command') as command:
                    return (winreg.QueryValueEx(command,'')==(self.command,winreg.REG_SZ)
                            and winreg.QueryValueEx(key,'Icon')==(self.icon,winreg.REG_SZ)
                            and winreg.QueryValueEx(key,'')==(TITLE,winreg.REG_SZ)
                            and winreg.QueryInfoKey(key)[:2]==(1,2)
                            and winreg.QueryInfoKey(command)[:2]==(0,1))
        except FileNotFoundError:
            return False

    def set(self,enabled):
        if self.enabled():
            if enabled:
                return
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,self.verb+r'\command')
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,self.verb)
        elif enabled:
            try:
                winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.verb).Close()
            except FileNotFoundError:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER,self.verb) as key:
                    winreg.SetValueEx(key,'',0,winreg.REG_SZ,TITLE)
                    winreg.SetValueEx(key,'Icon',0,winreg.REG_SZ,self.icon)
                    with winreg.CreateKey(key,'command') as command:
                        winreg.SetValueEx(command,'',0,winreg.REG_SZ,self.command)
            else:
                raise Problem('В Проводнике уже есть другая команда LIMIT.')
        ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)


def restart_on_crash(enabled):
    kernel=ctypes.windll.kernel32
    if enabled:
        return kernel.RegisterApplicationRestart(ctypes.c_wchar_p('--background'),12)==0
    return kernel.UnregisterApplicationRestart()==0


def submit(directory,path):
    # This message can only preselect a path, never activate protection.
    data=json.dumps([time.time(),str(path)]).encode()
    blob=win32crypt.CryptProtectData(data,'LIMIT selection',None,None,None,1)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
            tmp=Path(f.name)
            f.write(blob)
        os.replace(tmp,directory/'selection.dpapi')
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def consume(directory):
    msg=directory/'selection.dpapi'
    try:
        if not msg.is_file() or msg.is_symlink():
            return
        try:
            with msg.open('rb') as f:
                blob=f.read(65536)
        finally:
            msg.unlink(missing_ok=True)
        label,data=win32crypt.CryptUnprotectData(blob,None,None,None,1)
        stamp,path=json.loads(data)
        if label=='LIMIT selection' and 0<=time.time()-stamp<30 and isinstance(path,str):
            return Path(path)
    except Exception:
        return
