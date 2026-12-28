# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Build the Windows portable app and the files for its update feed."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from urllib.parse import quote
from zipfile import ZipFile, ZIP_DEFLATED

from updater import EXE, HELPER, VERSION, UpdateFeed, file_hash, managed_path


SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
DATA = ('blade-reel.npz','oppressor-reel.npz','reel-art.npz','prompts.npz','black-fairy-name.png','catch-notice.npz','rod_catalog.json',
        'kana.ico','../LICENSE','../NOTICE')
# The video player of OpenCV and the AVIF pictures of Pillow are never used.
UNUSED = ('cv2/opencv_videoio_ffmpeg*.dll','PIL/_avif*.pyd')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--feed',required=True,help='Public HTTPS manifest URL')
    args = parser.parse_args()
    # 1.0.4 went out with an empty address, so its update button could not work.
    UpdateFeed(ROOT,args.feed)
    if not (SRC/'report_link.py').exists():
        print('No report_link.py: this build keeps problem reports on the PC instead of sending them.')
    output = ROOT/'release'
    output.mkdir(exist_ok=True)
    build = output/'build'
    pyinstaller = [sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed',
                   '--onedir','--name','kana macro','--icon',str(SRC/'kana.ico'),'--workpath',str(build),
                   '--specpath',str(build),'--distpath',str(output/'portable')]
    for name in DATA:
        pyinstaller.extend(('--add-data',f'{(SRC/name).resolve()}:.'))
    subprocess.run([*pyinstaller,str(SRC/'fisch.py')],cwd=SRC,check=True)

    folder = output/'portable'/'kana macro'
    for pattern in UNUSED:
        for path in (folder/'_internal').glob(pattern):
            path.unlink()
    csc = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(csc),'/nologo','/target:winexe','/optimize+',
                    '/reference:System.Windows.Forms.dll',f'/out:{folder/HELPER}',f'/win32icon:{SRC/"kana.ico"}',
                    str(SRC/'KanaUpdate.cs')],check=True)
    (folder/'update-source.txt').write_text(args.feed+'\n',encoding='utf-8')
    (folder/'Start Here.txt').write_text(
        'kana macro for 64-bit Windows, made by kana (daunt404)\n'
        'https://github.com/daunt404/kana-fisch\n\n'
        'Extract the entire ZIP. Open kana macro.exe from the extracted folder.\n'
        'Keep the _internal folder beside the app. Python is included.\n\n'
        'Use Check for updates inside the app. Keep rods.json to retain settings and profiles.\n'
        'F8 starts fishing in focused Roblox. F10 stops. Change the keys in the Settings tab.\n',
        encoding='utf-8')

    archive = output/f'kana-macro-{VERSION}-windows-x64.zip'
    with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=6) as zip_file:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                zip_file.write(path,path.relative_to(folder.parent).as_posix())
    files = []
    with ZipFile(archive) as zip_file, archive.open('rb') as raw:
        for info in zip_file.infolist():
            name = info.filename.split('/',1)[1]
            if name not in (EXE,HELPER) and not name.startswith('_internal/'):
                continue
            managed_path(name)
            raw.seek(info.header_offset+26)
            name_size,extra_size = struct.unpack('<HH',raw.read(4))
            files.append(dict(path=name,size=info.file_size,sha256=file_hash(folder/name),
                              url=quote(archive.name),offset=info.header_offset+30+name_size+extra_size,
                              packed_size=info.compress_size))
    (output/'manifest.json').write_text(json.dumps(dict(version=VERSION,files=files),indent=2)+'\n',
                                       encoding='utf-8')
    print(f'{archive} ({archive.stat().st_size/1024**2:.1f} MB, {len(files)} managed files)')


if __name__=='__main__':
    main()
