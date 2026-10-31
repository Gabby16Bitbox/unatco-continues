"""Build EXE (Windows/Wine) and native Linux ZIP from a reviewed payload snapshot.

No content is taken implicitly from a development build. --base-payload-dir has
vanilla/ and revision/ folders containing the old Setup payloads. Alternatively,
reuse an existing portable payload (manifest.json + files/ + patches/).
The Windows interpreter is the official embeddable win32 ZIP, supplied explicitly.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path(__file__).resolve().parent if Path(__file__).with_name('install_portable.py').exists() else ROOT/'installer'
RUNTIME_SHA = '4afd37bc88ed1391209a4c58deb902cd0741a476692412b23d340aff6e9285e7'
RUNTIME_URL = 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-win32.zip'
ISCC = Path.home()/'Documents/Unreal Projects/DeusEdix/build_tools/InnoSetup6/ISCC.exe'
LABELS = {'vanilla':'DeusEx','revision':'Revision'}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def zip_payload(stage, output):
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for file in sorted(stage.rglob('*')):
            if not file.is_file() or 'runtime' in file.relative_to(stage).parts or file.name == 'PYTHON-RUNTIME.txt':
                continue
            name = file.relative_to(stage).as_posix()
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry,file.read_bytes())


def stage_payload(base, output, target, version, runtime_zip=None):
    output.mkdir(parents=True,exist_ok=False)
    if (base/'manifest.json').is_file():
        original = json.loads((base/'manifest.json').read_text('utf-8'))
        if original['target'] != target:
            raise ValueError('Payload target mismatch')
        items = {kind:[(entry['name'],base/entry['source']) for entry in original[kind]] for kind in ('packages','patches')}
    else:
        core = base/('release/vanilla/UnatcoContinues.u' if target=='vanilla' else 'release/UnatcoContinues.u')
        items = {'packages':[(core.name,core)]+[(n+'.u',base/'dist'/(n+'.u')) for n in ('UCAnims','UCModels')],
                 'patches':[(p.stem+'.dx',p) for p in sorted((base/('maps/vanilla/patches' if target=='vanilla' else 'maps/patches')).glob('*.ucpatch'))]}
    manifest = {'schema':1,'target':target,'version':version,'contentVersion':'0.1.0','packages':[],'patches':[]}
    for kind, files in items.items():
        if not files:
            raise ValueError('Payload has no '+kind)
        folder = output/('files' if kind=='packages' else 'patches')
        folder.mkdir()
        for name, source in files:
            if not source.is_file():
                raise ValueError('Reviewed payload file missing: '+str(source))
            destination = folder/source.name
            shutil.copy2(source,destination)
            manifest[kind].append({'name':name,'source':destination.relative_to(output).as_posix(),'sha256':digest(source)})
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n','utf-8')
    for name in ('install_portable.py','install.sh','LINUX.md'):
        shutil.copy2(SOURCES/name,output/name)
    if (base/'NOTICE.md').is_file():
        shutil.copy2(base/'NOTICE.md',output/'NOTICE.md')
    title = 'Deus Ex original' if target=='vanilla' else 'Deus Ex: Revision'
    (output/'BEFORE.txt').write_text(
        'UNATCO Continues '+version+' for '+title+'\n\n'
        'Compatibility preview: Windows and Wine/Bottles/Proton. Linux gameplay testing is still required.\n'
        'This installer keeps the published 0.1.0 mod content. No game files or voices are included.\n'
        'Maps are reconstructed from your own game. All required original maps are verified before installation.\n\n'
        'Close the game first. In Bottles use Run executable inside the SAME bottle as the game.\n'
        'Choose the real game folder and the INI folder used by your launcher. Kentie may use Documents.\n'
        'For native installation on Linux see LINUX.md (Python 3.9+, no pip packages required).\n\n'
        'After installing, load a save or begin a game, press T, delete Say, and enter:\n'
        'exec unatcostart.txt\n'
        'Menu: exec unatco.txt (Home if not already assigned).\n','utf-8')
    if runtime_zip:
        if digest(runtime_zip) != RUNTIME_SHA:
            raise ValueError('Embedded Python checksum mismatch; expected the official Python 3.13.17 win32 ZIP')
        runtime = output/'runtime';runtime.mkdir()
        with zipfile.ZipFile(runtime_zip) as archive:
            for entry in archive.infolist():
                if Path(entry.filename).name != entry.filename:
                    raise ValueError('Unexpected runtime archive path')
            archive.extractall(runtime)
        (output/'PYTHON-RUNTIME.txt').write_text('Python 3.13.17 embedded win32\n'+RUNTIME_URL+'\nSHA256 '+RUNTIME_SHA+'\nLicense: runtime/LICENSE.txt\n','utf-8')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-payload-dir',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'build/installer/portable')
    parser.add_argument('--runtime-zip',type=Path)
    parser.add_argument('--version',default='0.1.1')
    parser.add_argument('--target',choices=('vanilla','revision','both'),default='both')
    parser.add_argument('--iscc',type=Path,default=ISCC)
    parser.add_argument('--zip-only',action='store_true')
    args=parser.parse_args(argv)
    if not args.zip_only and (not args.runtime_zip or not args.iscc.is_file()):
        parser.error('EXE builds need --runtime-zip and Inno Setup (--iscc)')
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=True)
    targets=LABELS if args.target=='both' else [args.target]
    records=[]
    for target in targets:
        stage=output/'payload'/target
        manifest=stage_payload(args.base_payload_dir/target,stage,target,args.version,None if args.zip_only else args.runtime_zip)
        native=output/('UNATCO-Continues-'+LABELS[target]+'-Linux-'+args.version+'.zip')
        zip_payload(stage,native)
        if not args.zip_only:
            subprocess.run([str(args.iscc),'/Q','/DTarget='+target,'/DAppVersion='+args.version,'/DStage='+str(stage),
                            '/DBuildOutput='+str(output),str(SOURCES/'UnatcoContinues.iss')],check=True)
        records.append(manifest)
    files={file.name:{'bytes':file.stat().st_size,'sha256':digest(file)} for file in output.iterdir() if file.is_file() and file.suffix in ('.exe','.zip')}
    (output/'BUILD-MANIFEST.json').write_text(json.dumps({'payloads':records,'files':files},indent=2),'utf-8')
    for name, metadata in files.items():
        print(name,metadata['bytes'],metadata['sha256'])


if __name__=='__main__':
    main()
