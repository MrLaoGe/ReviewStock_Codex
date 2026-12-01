"""Launch using only runtimes contained in the portable folder."""
from pathlib import Path
import json
import os
import socket
import subprocess
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[2]


def main():
    config = json.loads((ROOT / 'config/config.local.json').read_text(encoding='utf-8-sig'))
    api_port = int(config.get('server', {}).get('port', 8130))
    ui_port = int(os.environ.get('XIAOXIE_PORTABLE_UI_PORT', '5173'))
    for port in (api_port, ui_port):
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1', port))
            except OSError:
                raise RuntimeError(f'Port {port} is in use. Close the existing XiaoXie first.')
    env = dict(os.environ)
    env.update(PYTHONHOME=str(ROOT / 'portable/python'), PYTHONPATH=str(ROOT / 'apps/backend'),
               PYTHONNOUSERSITE='1', PYTHONIOENCODING='utf-8',
               XIAOXIE_PORTABLE_API_PORT=str(api_port))
    env['PATH'] = os.pathsep.join([str(ROOT / 'portable/python'), str(ROOT / 'portable/python/Scripts'), str(ROOT / 'portable/node'), env.get('PATH','')])
    children = []
    try:
        children.append(subprocess.Popen([str(ROOT / 'portable/python/python.exe'), '-m', 'xiaoxie3.main'], cwd=ROOT / 'apps/backend', env=env))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(60):
            if children[0].poll() is not None:
                raise RuntimeError('Backend exited; see the message above.')
            try:
                with opener.open(f'http://127.0.0.1:{api_port}/api/health',timeout=2) as response:
                    health = json.load(response)
                if Path(health['repo_root']).resolve() != ROOT:
                    raise RuntimeError('Unexpected backend repository.')
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError('Backend startup timed out.')
        children.append(subprocess.Popen([str(ROOT / 'portable/node/node.exe'), str(ROOT / 'ops/scripts/portable_server.cjs')],cwd=ROOT,env=env))
        time.sleep(1)
        webbrowser.open(f'http://127.0.0.1:{ui_port}')
        print('XiaoXie is running. Keep this window open. Ctrl+C stops it.')
        while all(child.poll() is None for child in children):
            time.sleep(1)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f'Startup failed: {exc}')
        input('Press Enter to close...')
        raise
