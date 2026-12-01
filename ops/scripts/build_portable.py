"""Create a private Windows x64 portable copy, excluding news/reports/logs.

Stop the source backend before running: DuckDB files must not be copied live.
The original databases are never modified.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = {'news', 'announcements', 'event_news', 'logs', 'reports', 'strategy_reports',
            'single_stock_analysis', 'task_center', '__pycache__'}
CLEAR_TABLES = {'task_runs', 'task_instances', 'scheduler_state', 'notifications'}


def permitted(path):
    parts = {p.lower() for p in path.parts}
    name = path.name.lower()
    return not (parts & EXCLUDED or name.endswith(('.log', '.log.err', '.pyc', '.pyo'))
                or 'news' in name or 'announcement' in name or 'report' in name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise RuntimeError('Output must be a new directory')
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1', 8130)) == 0:
            raise RuntimeError('Stop the source backend before snapshotting DuckDB')
    output.mkdir(parents=True)
    bundle = output / 'XiaoXie3-Portable'
    bundle.mkdir()
    manifest = {'created_at':time.strftime('%Y-%m-%dT%H:%M:%S'), 'platform':'Windows x64',
                'excluded':'news, announcements, reports, logs, browser profiles, test databases',
                'private_credentials_included':True, 'databases':{}, 'files':[]}

    def copy(src, rel):
        dest = bundle / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    paths = subprocess.check_output(['git','ls-files','-z'], cwd=ROOT).decode().split('\0')
    for text in paths:
        if not text:
            continue
        rel = Path(text)
        if rel.parts[0] in {'.github', 'review'} or 'outputs' in rel.parts:
            continue
        if text == 'index.html' or text.startswith('data/workspace/site/'):
            continue
        if text.startswith('data/workspace/inputs/') and not permitted(rel):
            continue
        if rel.suffix.lower() in {'.log','.pyc'}:
            continue
        if (ROOT / rel).is_file():
            copy(ROOT / rel, rel)
    for name in ['portable_launch.py','portable_server.cjs','build_portable.py']:
        copy(ROOT / 'ops/scripts' / name, Path('ops/scripts') / name)
    for rel in ['config/token.json', 'config/config.local.json']:
        if (ROOT / rel).exists():
            copy(ROOT / rel, rel)
    config_path = bundle / 'config/config.local.json'
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    if config.get('database',{}).get('mode','sqlite') != 'sqlite':
        raise RuntimeError('External MySQL requires a separate database migration')
    db_rel = Path(config.get('database',{}).get('sqlite_path','runtime/xiaoxie3.sqlite3'))
    source_db = db_rel if db_rel.is_absolute() else ROOT / db_rel
    config.setdefault('database',{})['sqlite_path'] = 'runtime/xiaoxie3.sqlite3'
    config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    target_db = bundle / 'runtime/xiaoxie3.sqlite3'
    target_db.parent.mkdir(parents=True,exist_ok=True)
    source = sqlite3.connect(source_db.resolve().as_uri()+'?mode=ro',uri=True)
    target = sqlite3.connect(target_db)
    source.backup(target)
    tables = [r[0] for r in target.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for table in tables:
        quoted = '"'+table.replace('"','""')+'"'
        count = source.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0]
        clear = table.startswith('news_') or table in CLEAR_TABLES
        if clear:
            target.execute(f'DELETE FROM {quoted}')
        manifest['databases'][table] = {'source_rows':count,'packed_rows':0 if clear else count}
    target.commit()
    target.execute('VACUUM')
    assert target.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    for table, counts in manifest['databases'].items():
        quoted = '"'+table.replace('"','""')+'"'
        assert target.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0] == counts['packed_rows']
    source.close(); target.close()
    print('SQLite backup and row counts verified',flush=True)
    roots = ['runtime/data_sources','runtime/market_crowding','runtime/market_heatmap',
             'runtime/market_risk_opportunity','runtime/market_events','runtime/mom_index',
             'data/runtime/mom_index','data/workspace/data','data/tools']
    count = 0
    for root_text in roots:
        root = ROOT / root_text
        if not root.exists():
            continue
        for src in root.rglob('*'):
            if not src.is_file() or not permitted(src.relative_to(root)):
                continue
            if 'main_uptrend_decision' in src.parts or 'model_research' in src.parts:
                continue
            copy(src, src.relative_to(ROOT)); count += 1
            if count % 20000 == 0:
                print(f'Copied {count} data files',flush=True)
    crowding = bundle / 'runtime/market_crowding/market_crowding.duckdb'
    import duckdb
    with duckdb.connect(str(crowding)) as conn:
        tables = conn.execute('SHOW TABLES').fetchall()
        manifest['duckdb_tables'] = {}
        for (name,) in tables:
            q = '"'+name.replace('"','""')+'"'
            manifest['duckdb_tables'][name] = conn.execute(f'SELECT COUNT(*) FROM {q}').fetchone()[0]
        conn.execute('CHECKPOINT')
    print('DuckDB recovered/checkpointed and row counts recorded',flush=True)
    pyroot = Path(sys.executable).parent
    def ignore_python(directory, names):
        excluded = {n for n in names if n == '__pycache__' or n.endswith(('.pyc', '.pyo'))}
        if Path(directory).resolve() == pyroot.resolve():
            excluded.update(set(names) & {'Doc','Tools','include','libs','Scripts'})
        return excluded
    shutil.copytree(pyroot, bundle / 'portable/python', ignore=ignore_python)
    node = Path(shutil.which('node'))
    copy(node, Path('portable/node/node.exe'))
    for name in ('msvcp140.dll','msvcp140_1.dll','msvcp140_2.dll','msvcp140_atomic_wait.dll','msvcp140_codecvt_ids.dll'):
        dll = Path(os.environ['SystemRoot']) / 'System32' / name
        if dll.exists():
            copy(dll, Path('portable/python') / name)
    dist = ROOT / 'apps/frontend/dist'
    if not (dist / 'index.html').exists():
        raise RuntimeError('Build frontend first')
    shutil.copytree(dist,bundle / 'apps/frontend/dist')
    (bundle / 'start-portable.bat').write_text('@echo off\r\ncd /d "%~dp0"\r\nset "PYTHONHOME=%~dp0portable\\python"\r\nset "PYTHONNOUSERSITE=1"\r\n"%~dp0portable\\python\\python.exe" "%~dp0ops\\scripts\\portable_launch.py"\r\npause\r\n',encoding='ascii')
    (bundle / 'READ-ME.txt').write_text('小蟹3.0 Windows 64位免安装版\n\n将整个文件夹复制到新电脑本地磁盘，双击 start-portable.bat。无需安装 Python、Node 或 npm。\n首次启动前关闭占用8130和5173端口的旧小蟹。保持启动窗口打开，按Ctrl+C停止。实时数据仍需联网和有效凭据。\n保留行情、资金流、拥挤度、情绪、自选股及配置；未搬入新闻、公告、历史报告和运行日志。数据库中新闻和任务日志仅在副本中清空。\n包内包含私人API凭据，只通过自己的移动硬盘或可信私有渠道传输，不要上传GitHub。\n程序不写入注册表、不安装计划任务。\n',encoding='utf-8-sig')
    print('Hashing portable files',flush=True)
    for src in sorted(bundle.rglob('*')):
        if src.is_file():
            with src.open('rb') as handle:
                digest = hashlib.file_digest(handle,'sha256').hexdigest()
            manifest['files'].append({'path':src.relative_to(bundle).as_posix(),'size':src.stat().st_size,'sha256':digest})
    (output / 'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Portable directory complete',len(manifest['files']),'files',flush=True)


if __name__ == '__main__':
    main()
