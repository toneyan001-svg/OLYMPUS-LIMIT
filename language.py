# SPDX-License-Identifier: MPL-2.0
"""Local interface preference shared by the tray and the loopback UI."""
import json
import os
from pathlib import Path
import tempfile
import threading

LANGUAGES = {'ru': 'Русский', 'en': 'English', 'hy': 'Հայերեն'}
CATALOG = json.loads((Path(__file__).parent/'static'/'strings.json').read_text(encoding='utf-8'))


class Language:
    def __init__(self, directory):
        self.file = Path(directory)/'language.txt'
        self._lock = threading.Lock()
        try:
            with self.file.open('rb') as stream:
                value = stream.read(3).decode('ascii')
        except (OSError, UnicodeError):
            value = 'ru'
        self.code = value if value in LANGUAGES else 'ru'

    def set(self, code):
        if not isinstance(code, str) or code not in LANGUAGES:
            raise ValueError('Invalid language')
        with self._lock:
            if self.code == code:
                return
            tmp = tempfile.NamedTemporaryFile(dir=self.file.parent, delete=False)
            try:
                with tmp:
                    tmp.write(code.encode('ascii'))
                os.replace(tmp.name, self.file)
                self.code = code
            finally:
                Path(tmp.name).unlink(missing_ok=True)

    def __call__(self, text):
        code = self.code
        if code == 'ru' or text not in CATALOG:
            return text
        return CATALOG[text][0 if code == 'en' else 1]
