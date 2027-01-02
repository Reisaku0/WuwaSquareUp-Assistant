"""Build a Windows x64 application from the verified runtime and this project."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from stage import HERE, PROJECT, BUILD, APP, tree, stage, sources
from runtime import unused_component


def invoke(*cmd):
    subprocess.run(cmd,cwd=PROJECT,check=True)


def package():
    # No logs, per-user browser files, test inputs, or timestamps from a live run.
    site=APP/'engine/python/Lib/site-packages'
    entries=sorted(p for p in tree(APP) if not (p.is_relative_to(site) and unused_component(p.relative_to(site))))
    required={'engine/python/pythonw.exe','engine/working/config.py','desktop/worker.py',
              'desktop/app.py','desktop/gamewindow.py','desktop/icon.ico','desktop/chrome.sha256','desktop/chrome-retired.sha256',
              'engine/versions.json',*(f'engine/python/Lib/site-packages/PySide6/Qt6{x}.dll'
                                       for x in ('OpenGL','OpenGLWidgets','WebEngineCore')),
              'duel/ok_tasks/wwduel/endgame.py','duel/ok_tasks/wwduel/estimates.py',
              'desktop/notices/THIRD_PARTY_NOTICES.txt','duel/ok_tasks/wwduel/numeric/policy/DuelPolicy.exe',
              *(p.relative_to(PROJECT).as_posix() for p in (HERE/'ui').rglob('*') if p.is_file())}
    manifest=[]
    payload=BUILD/'payload.zip'
    with zipfile.ZipFile(payload,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
        for file in [*entries,BUILD/'source.zip']:
            name=file.relative_to(APP).as_posix() if file.is_relative_to(APP) else 'source.zip'
            if (name.split('/')[0] not in {'engine','desktop','duel','source.zip','README.md','LICENSE.txt'}
                    or any(part.lower() in ('user data','cookies','local state','login data','session storage',
                    'history','devtoolsactiveport','screenshots','chrome.exe','chrome.dll','logs','configs','cache')
                    for part in name.split('/'))):
                raise ValueError('Unexpected package file '+name)
            required.discard(name)
            with file.open('rb') as f:
                digest=hashlib.file_digest(f,'sha256').hexdigest()
            manifest.append(digest+'  '+name+'\n')
            compressed=file.suffix.lower() in {'.zip','.gz','.npz','.woff2','.png','.jpg','.webp'}
            archive.write(file,name,compress_type=zipfile.ZIP_STORED if compressed else zipfile.ZIP_DEFLATED)
        if required:
            raise ValueError(f'Missing release files: {sorted(required)}')
        archive.writestr('payload.sha256',''.join(manifest))
    print('Payload',len(manifest),'files',payload.stat().st_size,flush=True)
    with zipfile.ZipFile(payload) as archive:
        damaged=archive.testzip()
        if damaged:
            raise ValueError(damaged)
    return payload


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,help='OK-WW development app directory containing python and working')
    parser.add_argument('--reuse-engine',action='store_true',help='Reuse a verified local build of the dependencies')
    parser.add_argument('--out',type=Path,default=BUILD/'掷个大的！.exe')
    args=parser.parse_args()
    dest=args.out.resolve()
    if dest.is_relative_to(APP) or dest.is_relative_to(HERE):
        parser.error('Choose a destination outside the source and staging directories')
    if not args.reuse_engine:
        if not args.source:
            parser.error('Pass --source for a clean build')
        invoke(sys.executable,'-I','-B','-X','utf8',HERE/'runtime.py','--source',args.source.resolve(),
               '--dest',APP/'engine')
    # The decision engine is project code, even when reusing OK-WW and Python.
    invoke('pwsh','-NoProfile','-File',HERE/'policy/build.ps1','-Destination',BUILD/'policy-stage')
    invoke(APP/'engine/python/python.exe','-I','-B','-X','utf8',HERE/'icon.py')
    stage()
    sources()
    payload=package()
    invoke('pwsh','-NoProfile','-File',HERE/'bootstrap/build.ps1','-Payload',payload,
           '-Destination',dest,'-Icon',HERE/'icon.ico')


if __name__=='__main__':
    main()
