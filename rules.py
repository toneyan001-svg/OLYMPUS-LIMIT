# SPDX-License-Identifier: MPL-2.0
"""Current-user folder preferences. No passwords, database keys or file contents."""
from pathlib import Path
import hashlib
import json
import os
import re
import tempfile
import win32crypt
import pywintypes
from vault import Problem, require

MAX_RULES=4
LABEL='OLYMPUS LIMIT · Folder choices'
UI_FORBIDDEN=1

class RuleBook:
    def __init__(self,directory):
        self.control=False
        self.path=Path(directory).resolve()/'folders.dpapi'
        self.entropy=hashlib.sha256(('OLYMPUS LIMIT folders v1|'+os.path.normcase(str(self.path.parent))).encode('utf8')).digest()

    def read(self):
        try:
            if not self.path.exists():
                return {}
            require(not self.path.is_symlink() and self.path.stat().st_size<=65536,
                    'Недопустимый файл настроек папок.')
            desc,data=win32crypt.CryptUnprotectData(self.path.read_bytes(),self.entropy,None,None,UI_FORBIDDEN)
            obj=json.loads(data)
            records=obj['folders']
            if type(obj.get('control',False)) is not bool:
                raise ValueError()
            self.control=obj.get('control',False)
            if desc!=LABEL or obj['version'] not in (1,2,3) or not isinstance(records,dict) or len(records)>MAX_RULES:
                raise ValueError()
            for key,entry in records.items():
                if not re.fullmatch('[0-9a-f]{24}',key) or not isinstance(entry['path'],str) or not re.fullmatch('[0-9a-f]{40}',entry['identity']):
                    raise ValueError()
                if type(entry.get('quick',False)) is not bool:
                    raise ValueError()
                if type(entry.get('smart',False)) is not bool or (entry.get('smart') and not entry.get('quick')):
                    raise ValueError()
                if 'auto' in entry and (obj['version']!=3 or not entry.get('quick') or type(entry['auto']) is not bool):
                    raise ValueError()
                if 'ntfs' in entry:
                    nt=entry['ntfs']
                    if not (obj['version'] in (2,3) and entry.get('quick') and not entry.get('smart')
                            and isinstance(nt,dict) and nt['phase'] in ('pending','active','removing')
                            and isinstance(nt['sid'],str) and nt['sid'].startswith('S-1-')
                            and isinstance(nt['before'],str) and nt['before'].startswith('D:')):
                        raise ValueError()
                if 'alert' in entry:
                    a=entry['alert']
                    if not (entry.get('smart') and isinstance(a,dict) and isinstance(a['reason'],str)
                            and type(a['ts']) is int and type(a['count']) is int
                            and isinstance(a['examples'],list) and all(isinstance(n,str) for n in a['examples'])):
                        raise ValueError()
                if not Path(entry['path']).is_absolute():
                    raise ValueError()
            return records
        except (OSError,pywintypes.error,KeyError,TypeError,ValueError,Problem,RecursionError):
            raise Problem('Список папок не прочитан. Проверь профиль Windows и файл folders.dpapi. Автоматическая защита не применена.',409) from None

    def write(self,records):
        tmp=None
        try:
            require(len(records)<=MAX_RULES,'Превышен лимит папок.')
            version=3 if any('auto' in r for r in records.values()) else 2 if any('ntfs' in r for r in records.values()) else 1
            raw=json.dumps(dict(version=version,folders=records,control=self.control),ensure_ascii=False).encode('utf8')
            blob=win32crypt.CryptProtectData(raw,LABEL,self.entropy,None,None,UI_FORBIDDEN)
            require(len(blob)<=65536,'Имена папок слишком длинные для сохранения.')
            with tempfile.NamedTemporaryFile(dir=self.path.parent,prefix='folders-',suffix='.partial',delete=False) as file:
                tmp=Path(file.name)
                file.write(blob)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp,self.path)
        except (OSError,pywintypes.error):
            raise Problem('Не удалось сохранить список папок. Изменение отменено.',503) from None
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
