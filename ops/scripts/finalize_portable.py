"""Seal and verify the private migration archive after portable smoke tests."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sqlite3
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    bundle = output / 'XiaoXie3-Portable'
    manifest = json.loads((output / 'manifest.json').read_text(encoding='utf-8'))
    with sqlite3.connect(bundle / 'runtime/xiaoxie3.sqlite3') as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        for table, expected in manifest['databases'].items():
            quoted = '"'+table.replace('"','""')+'"'
            assert conn.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0] == expected['packed_rows'], table
    import duckdb
    with duckdb.connect(str(bundle / 'runtime/market_crowding/market_crowding.duckdb'),read_only=True) as conn:
        for table, expected in manifest['duckdb_tables'].items():
            quoted = '"'+table.replace('"','""')+'"'
            assert conn.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0] == expected, table
    archive = output / 'XiaoXie3-Portable-Windows-x64.zip'
    if archive.exists():
        raise RuntimeError('Archive already exists; choose a fresh output directory')
    manifest['files'] = []
    files = [p for p in sorted(bundle.rglob('*')) if p.is_file()
             and '__pycache__' not in p.parts and not p.name.endswith(('.pyc','.pyo'))]
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as target:
        for index, src in enumerate(files,1):
            rel = src.relative_to(bundle).as_posix()
            digest = hashlib.sha256()
            info = zipfile.ZipInfo.from_file(src, arcname='XiaoXie3-Portable/'+rel)
            info.compress_type = zipfile.ZIP_DEFLATED
            info._compresslevel = 1
            with src.open('rb') as reader, target.open(info,'w',force_zip64=True) as writer:
                while data := reader.read(1024*1024):
                    digest.update(data); writer.write(data)
            manifest['files'].append({'path':rel,'size':src.stat().st_size,'sha256':digest.hexdigest()})
            if index % 20000 == 0:
                print('Archived',index,'/',len(files),flush=True)
        manifest['verification'] = {'sqlite_integrity':'ok','retained_table_row_counts':'matched',
                                    'duckdb_table_row_counts':'matched',
                                    'relocated_runtime_and_http_smoke':'requires separate startup test'}
        data = json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
        target.writestr('manifest.json',data)
    (output / 'manifest.json').write_bytes(data)
    print('Verifying archive CRC for every member',flush=True)
    with zipfile.ZipFile(archive) as target:
        assert target.testzip() is None
        assert len(target.infolist()) == len(files)+1
    with archive.open('rb') as stream:
        checksum = hashlib.file_digest(stream,'sha256').hexdigest()
    (output / 'SHA256.txt').write_text(f'{checksum}  {archive.name}\n',encoding='ascii')
    print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,
                      'files':len(files),'uncompressed_bytes':sum(p['size'] for p in manifest['files']),
                      'sha256':checksum,'crc':'all passed'},ensure_ascii=False),flush=True)


if __name__ == '__main__':
    main()
