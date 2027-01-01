# SPDX-License-Identifier: MPL-2.0
"""Windows self-contained executable smoke test, isolated data directory and loopback port."""
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import build_opener,ProxyHandler
from browser import test, PW
from vault import Vault

def main():
    exe=Path('dist/OLYMPUS-LIMIT.exe').resolve(strict=True)
    with TemporaryDirectory() as d:
        v=Vault(d)
        v.setup(PW)
        v.close()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}/'
        client=build_opener(ProxyHandler({}))
        proc=subprocess.Popen([str(exe),'--headless','--port',str(port),'--data',d],
                cwd=d,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for i in range(100):
                if proc.poll() is not None:
                    raise RuntimeError('Test instance stopped.')
                try:
                    with client.open(url,timeout=0.25) as response:
                        if b'LIMIT' in response.read():
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError('Test instance did not start.')
            test(url)
        finally:
            if proc.poll() is None:
                subprocess.run(['taskkill.exe','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,check=True)
                proc.wait(timeout=10)
        v=Vault(d).unlock(PW)
        assert v.dispatch('owner','check',{})['count']==6
        v.close()
        print('Packaged Windows x64 binary: OK, reopened database contains six versions.')

if __name__=='__main__':
    main()
