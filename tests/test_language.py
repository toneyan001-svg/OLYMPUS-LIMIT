# SPDX-License-Identifier: MPL-2.0
"""Offline UI contracts. All language writes target disposable profiles."""
import ast
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from language import Language, CATALOG
from limit import Service, Vault, STATIC, Problem


class LocaleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Temp on Windows can use an 8.3 alias. Match the resolved vault root.
        self.path = Path(temp.name).resolve()
        self.app = Service(Vault(self.path))
        self.addCleanup(self.app.close)

    def test_before_unlock_and_after_restart(self):
        self.assertEqual(self.app.ready()['language'], 'ru')
        for code in ('hy', 'en', 'ru'):
            self.app.handle('language', {'code':code}, '')
            self.assertEqual(self.app.ready()['language'], code)
            self.assertEqual(Language(self.path).code, code)
            self.assertEqual(self.app.sessions, {})
            self.assertFalse(self.app.vault.db.exists())
            with self.assertRaises(Problem):
                self.app.handle('state', {}, '')

    def test_reject_invalid_language(self):
        for code in ('', 'fr', None, True, ['hy'], '../en', 'en\n'):
            with self.assertRaises(ValueError):
                self.app.handle('language', {'code':code}, '')
        self.assertFalse(self.app.language.file.exists())
        self.app.language.file.write_bytes(b'\xff')
        self.assertEqual(Language(self.path).code, 'ru')

    def test_preference_failure_retains_previous_language(self):
        self.app.language.set('hy')
        with patch('language.os.replace',side_effect=OSError):
            with self.assertRaises(OSError):
                self.app.language.set('en')
        self.assertEqual(self.app.language.code, 'hy')
        self.assertEqual(Language(self.path).code, 'hy')
        self.assertEqual(list(self.path.iterdir()), [self.app.language.file])

    def test_translation_coverage(self):
        script = (STATIC/'app.js').read_text(encoding='utf-8')
        keys = set(re.findall(r'\bt\("([^"]+)"\)', script))
        for file in STATIC.parent.glob('*.py'):
            tree = ast.parse(file.read_text(encoding='utf-8'))
            keys.update(n.value for n in ast.walk(tree) if isinstance(n,ast.Constant)
                        and isinstance(n.value,str) and re.search('[А-Яа-яЁё]',n.value))
        self.assertFalse(keys - CATALOG.keys(), keys - CATALOG.keys())
        for key,pair in CATALOG.items():
            self.assertEqual(len(pair), 2)
            for text in pair:
                self.assertTrue(text.strip(), key)
                self.assertFalse(any(c in text for c in '<>"&'), key)
                if key!='Русский':
                    self.assertIsNone(re.search('[а-яА-ЯёЁ]', text), key)
