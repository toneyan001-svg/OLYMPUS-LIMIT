# SPDX-License-Identifier: MPL-2.0
"""Verify PyInstaller notices and package the exact, already tested executable."""
from pathlib import Path
import os
import re
import shutil
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

from PyInstaller.archive.readers import CArchiveReader


ROOT = Path(__file__).resolve().parents[1]
REPO = 'toneyan001-svg/OLYMPUS-LIMIT'


def source_note(root):
    """Only link a particular revision in an official, clean Actions checkout."""
    note = 'OLYMPUS LIMIT source code is available under the Mozilla Public License 2.0.\n'
    sha = os.environ.get('GITHUB_SHA', '')
    if (os.environ.get('GITHUB_REPOSITORY') == REPO and
            os.environ.get('GITHUB_ACTIONS') == 'true' and
            os.environ.get('GITHUB_REF') == 'refs/heads/main' and
            re.fullmatch('[0-9a-f]{40}', sha)):
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        status = subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True)
        if head != sha or status.strip():
            raise RuntimeError('Cannot identify clean release sources')
        return note + f'Corresponding source for this build\nhttps://github.com/{REPO}/tree/{sha}\n'
    return (note + 'Local build. Before distributing, provide the exact covered source, '
            'including changes, and replace this note with its location.\n'
            f'Upstream project\nhttps://github.com/{REPO}\n')


def package(root=ROOT):
    dist = root / 'dist'
    exe = dist / 'OLYMPUS-LIMIT.exe'
    archive = CArchiveReader(str(exe))
    embedded = {name.replace('\\', '/'): name for name in archive.toc}
    license_file = root / 'LICENSE'
    notices = sorted((root / 'notices').glob('*.txt'))
    if not notices:
        raise RuntimeError('Missing third-party notices')
    for file in [license_file, *notices]:
        key = 'notices/' + file.name
        if key not in embedded or archive.extract(embedded[key]) != file.read_bytes():
            raise RuntimeError(f'Missing or incorrect embedded notice: {key}')

    note = source_note(root)
    shutil.copyfile(license_file, dist / 'LICENSE')
    (dist / 'SOURCE.txt').write_text(note, encoding='utf-8')
    target = dist / 'OLYMPUS-LIMIT-Windows-x64.zip'
    temp = target.with_suffix('.partial')
    try:
        # Allow-list distribution files. Never include a user's data or a signing key.
        with ZipFile(temp, 'w', ZIP_DEFLATED) as out:
            for file in [exe, dist / 'LICENSE', dist / 'SOURCE.txt']:
                out.write(file, file.name)
            for file in notices:
                out.write(file, 'notices/' + file.name)
        with ZipFile(temp) as result:
            if result.testzip() or result.read('LICENSE') != license_file.read_bytes():
                raise RuntimeError('Package verification failed')
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    print(f'Verified embedded license and {len(notices)} notices. Created {target.name}')


if __name__ == '__main__':
    package()
