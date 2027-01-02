"""Stage only the release sources and explicitly selected assets, never the live caches."""
import argparse
from pathlib import Path
import shutil
import zipfile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
BUILD=PROJECT/'.cache/desktop-build'
APP=BUILD/'app'
SOURCES=('README.md','LICENSE.txt','cloud.py','start.cmd','caps.cmd','卸载.cmd','all.cmd','runtime.cmd','offline.cmd')


def tree(root):
    for path in sorted(root.rglob('*')):
        rel=path.relative_to(root)
        if any(p.startswith('.') or p in {'__pycache__','cache','logs','configs','node_modules','bin','obj'} for p in rel.parts):
            continue
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            continue
        if path.suffix.lower() in {'.pyc','.log','.tmp','.local','.env','.jsonl'}:
            continue
        yield path


def copy(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,dest)


def stage():
    for path in tree(PROJECT/'ok_tasks'):
        copy(path,APP/'duel'/path.relative_to(PROJECT))
    copy(PROJECT/'cloud.py',APP/'duel/cloud.py')
    for path in tree(BUILD/'policy-stage/policy'):
        copy(path,APP/'duel/ok_tasks/wwduel/numeric/policy'/path.name)
    for name in ['worker.py','app.py','gamewindow.py','icon.ico','chrome.sha256','chrome-retired.sha256']:
        if (HERE/name).is_file():
            copy(HERE/name,APP/'desktop'/name)
    for name in ['ui','notices']:
        shutil.rmtree(APP/'desktop'/name,ignore_errors=True)
        for path in tree(HERE/name):
            copy(path,APP/'desktop'/path.relative_to(HERE))
    copy(PROJECT/'LICENSE.txt',APP/'LICENSE.txt')
    copy(PROJECT/'README.md',APP/'README.md')


def sources():
    # The package ships its own project sources, including the build
    # recipes. The runtime's OK-WW and ok-script code is already plain .py.
    paths=[PROJECT/name for name in SOURCES]
    for folder in ('ok_tasks','simulator','desktop','doc'):
        paths.extend(tree(PROJECT/folder))
    with zipfile.ZipFile(BUILD/'source.zip','w',zipfile.ZIP_DEFLATED,compresslevel=4) as archive:
        for path in paths:
            if path.parent==PROJECT/'simulator' and path.name.endswith('.bin.gz'):
                continue  # Optional offline simulation tables remain in the repository.
            archive.write(path,'WuwaBlockDuel/'+path.relative_to(PROJECT).as_posix())


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',action='store_true')
    args=parser.parse_args()
    stage()
    if args.source:
        sources()
