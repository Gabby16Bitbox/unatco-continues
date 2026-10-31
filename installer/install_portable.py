"""UNATCO Continues installer: Python 3.9+ standard library, Windows/Wine/Linux.

Install only the manifest's packages and validated map patches. All content is
prepared before committing files; original maps are never installation targets.
"""
import argparse
import base64
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import zlib

COMMANDS = {'unatcostart': 'UCCampaign', 'unatco': 'UCDbgMenu', 'unatcopaul': 'UCDbgHotel'}
STATE = '.unatco-install.json'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def child(directory, name):
    """Use real casing on Linux, reject ambiguous duplicates and path traversal."""
    if not name or name in ('.', '..') or any(c in name for c in '/\\:\0'):
        raise ValueError('Invalid file name: ' + repr(name))
    matches = [p for p in directory.iterdir() if p.name.casefold() == name.casefold()] if directory.is_dir() else []
    if len(matches) > 1:
        raise ValueError('Ambiguous file names in ' + str(directory) + ': ' + name)
    return matches[0] if matches else directory / name


def below(root, *names):
    out = root
    for name in names:
        out = child(out, name)
    if out.resolve() != root.resolve() and root.resolve() not in out.resolve().parents:
        raise ValueError('A link points outside the selected directory: ' + str(out))
    return out


def payload_file(root, relative):
    if not isinstance(relative, str) or relative.startswith(('/', '\\')):
        raise ValueError('Invalid payload path')
    return below(root, *relative.replace('\\', '/').split('/'))


def patch_map(patch, maps):
    if patch[:8] != b'UCPATCH1':
        raise ValueError('Invalid map patch')
    decoder = zlib.decompressobj(-15)
    data = decoder.decompress(patch[8:], 256 * 1024 * 1024 + 1)
    if len(data) > 256 * 1024 * 1024 or not decoder.eof or decoder.unused_data:
        raise ValueError('Invalid or excessive map patch')
    offset = 0

    def read(size):
        nonlocal offset
        if offset + size > len(data):
            raise ValueError('Truncated map patch')
        result = data[offset:offset+size]
        offset += size
        return result

    def number(fmt):
        return struct.unpack(fmt, read(struct.calcsize(fmt)))[0]

    count = number('<I')
    if count > 32:
        raise ValueError('Too many source maps')
    sources = []
    for _ in range(count):
        name = read(number('<H')).decode('latin1')
        size, digest = number('<Q'), read(32).hex()
        source = below(maps, name)
        if not source.is_file():
            raise ValueError('Required original map missing: ' + str(source))
        content = source.read_bytes()
        if len(content) != size or sha(content) != digest:
            raise ValueError('Original map differs from the supported release: ' + str(source))
        sources.append(content)
    size, digest = number('<Q'), read(32).hex()
    if size > 256 * 1024 * 1024:
        raise ValueError('Map is too large')
    out = bytearray()
    while offset < len(data):
        kind = number('<B')
        if kind == 1:
            index, start, length = number('<B'), number('<Q'), number('<I')
            if index >= len(sources) or start + length > len(sources[index]):
                raise ValueError('Invalid source range in map patch')
            out.extend(sources[index][start:start+length])
        elif kind == 2:
            out.extend(read(number('<I')))
        else:
            raise ValueError('Invalid map patch operation')
        if len(out) > size:
            raise ValueError('Map patch exceeds its declared size')
    if len(out) != size or sha(out) != digest:
        raise ValueError('Map patch result failed verification')
    return bytes(out)


def decode_ini(data):
    if data.startswith(b'\xff\xfe'):
        return data.decode('utf-16'), 'utf-16'
    if data.startswith(b'\xef\xbb\xbf'):
        return data.decode('utf-8-sig'), 'utf-8-sig'
    try:
        return data.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        return data.decode('latin1'), 'latin1'


def section(text, name):
    return re.search(r'(?ms)^\[' + re.escape(name) + r'\][^\r\n]*\r?\n.*?(?=^\[|\Z)', text, re.I)


def edit_section(text, name, edit, fallback=''):
    match = section(text, name)
    if match:
        return text[:match.start()] + edit(match.group()) + text[match.end():]
    nl = '\r\n' if '\r\n' in text else '\n'
    return text.rstrip('\r\n') + nl + nl + edit('[' + name + ']' + nl + fallback)


def paths_ini(text, target):
    for name in (('Core.System', 'RevisionInternal.LaunchSystem') if target == 'revision' else ('Core.System',)):
        def add(body):
            nl = '\r\n' if '\r\n' in body else '\n'
            # Independently repair both paths and ensure the mod wins over originals.
            body = re.sub(r'(?mi)^Paths\s*=\s*\.\.[\\/]UnatcoMaps[\\/]\*\.(?:dx|u)\s*\r?\n', '', body)
            head, rest = body.split('\n', 1)
            return head + '\n' + 'Paths=..\\UnatcoMaps\\*.dx' + nl + 'Paths=..\\UnatcoMaps\\*.u' + nl + rest
        text = edit_section(text, name, add)
    return text


def input_ini(text, active):
    original = section(text, 'Engine.Input')
    fallback = original.group().split('\n', 1)[1] if original else ''
    for name in dict.fromkeys(('Engine.Input', active)):
        def edit(body):
            nl = '\r\n' if '\r\n' in body else '\n'
            for command in COMMANDS:
                value = '(Command="exec ' + command + '.txt",Alias=' + command + ')'
                old = re.search(r'(?mi)^Aliases\[(\d+)\]=\([^\r\n]*Alias=' + command + r'\)[^\S\r\n]*(?=\r?$)', body)
                if old:
                    body = body[:old.start()] + 'Aliases[' + old[1] + ']=' + value + body[old.end():]
                    continue
                free = re.search(r'(?mi)^Aliases\[(\d+)\]=\(Command="",Alias=None\)[^\r\n]*', body)
                if free:
                    body = body[:free.start()] + 'Aliases[' + free[1] + ']=' + value + body[free.end():]
                else:
                    used = {int(i) for i in re.findall(r'(?mi)^Aliases\[(\d+)\]=', body)}
                    index = next((i for i in range(40) if i not in used), None)
                    if index is not None:
                        body = body.rstrip('\r\n') + nl + 'Aliases[' + str(index) + ']=' + value + nl
            home = re.search(r'(?mi)^Home=([^\r\n]*)', body)
            if not home:
                body = body.rstrip('\r\n') + nl + 'Home=exec unatco.txt' + nl
            elif home[1].strip().lower() in ('', 'unatco', 'exec unatco.txt'):
                body = body[:home.start()] + 'Home=exec unatco.txt' + body[home.end():]
            return body
        text = edit_section(text, name, edit, fallback)
    return text


def ini_delta(before, after):
    """Record individual changed lines for uninstall after unrelated user edits."""
    result = []
    names = re.findall(r'(?m)^\[([^\]]+)\]', after)
    for name in names:
        old, new = section(before, name), section(after, name)
        old_lines = old.group().splitlines()[1:] if old else []
        new_lines = new.group().splitlines()[1:] if new else []
        removed = [line for line in old_lines if line not in new_lines]
        added = [line for line in new_lines if line not in old_lines]
        result.append({'section': name, 'before': old.group() if old else None, 'after': new.group(),
                       'removed': removed, 'added': added})
    return result


def undo_ini(current, changes):
    for change in changes:
        name = change['section']
        match = section(current, name)
        if not match:
            continue
        if match.group() == change['after']:
            replacement = change['before'] or ''
        else:
            nl = '\r\n' if '\r\n' in match.group() else '\n'
            lines = match.group().splitlines()
            # In a newly created input section leave the inherited key bindings;
            # remove only this installer's commands if the section was edited.
            added = change['added'] if change['before'] is not None else [line for line in change['added'] if
                'UnatcoMaps' in line or 'exec unatco' in line]
            for line in added:
                if line not in lines:
                    continue
                index = lines.index(line)
                key = line.split('=', 1)[0].casefold()
                previous = next((old for old in change['removed'] if old.split('=',1)[0].casefold() == key), None)
                if previous is None:
                    lines.pop(index)
                else:
                    lines[index] = previous
            # Restore an old search path only if it has not already been retained.
            for old in change['removed']:
                if old.lower().startswith('paths=') and old not in lines:
                    lines.append(old)
            replacement = nl.join(lines) + nl
        current = current[:match.start()] + replacement + current[match.end():]
    return current


def documents():
    if os.name == 'nt':
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
            return [Path(buffer.value)]
    return []


def config_candidates(game, target, prefix=None):
    system = below(game, 'System')
    if target == 'revision':
        return [system]
    roots = documents()
    if prefix:
        users = below(Path(prefix).expanduser().resolve(), 'drive_c', 'users')
        if users.is_dir():
            for user in users.iterdir():
                if user.is_dir() and user.name.lower() not in ('public', 'all users'):
                    roots.extend([child(user, 'Documents'), child(user, 'My Documents')])
    candidates = []
    # A shared Documents profile is relevant only when this game has Kentie's package.
    if child(system, 'DeusExe.u').exists():
        for root in roots:
            cfg = child(child(root, 'Deus Ex'), 'System')
            if child(cfg, 'DeusEx.ini').is_file() and cfg.resolve() not in [p.resolve() for p in candidates]:
                candidates.append(cfg)
    return candidates + [system]


def running_game(target):
    names = {'revision.exe'} if target == 'revision' else {'deusex.exe'}
    if os.name == 'nt':
        from ctypes import wintypes
        class Entry(ctypes.Structure):
            _fields_ = [('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),
                        ('heap',ctypes.c_void_p),('module',wintypes.DWORD),('threads',wintypes.DWORD),
                        ('parent',wintypes.DWORD),('priority',wintypes.LONG),('flags',wintypes.DWORD),('exe',wintypes.WCHAR*260)]
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateToolhelp32Snapshot(2, 0)
        if handle == ctypes.c_void_p(-1).value:
            raise OSError('Could not check running games; close the game and retry.')
        try:
            entry = Entry(); entry.size = ctypes.sizeof(entry)
            more = kernel.Process32FirstW(handle, ctypes.byref(entry))
            while more:
                if entry.exe.casefold() in names:
                    return True
                more = kernel.Process32NextW(handle, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(handle)
    elif Path('/proc').is_dir():
        for path in Path('/proc').glob('[0-9]*/cmdline'):
            try:
                args = path.read_bytes().decode('utf-8', 'replace').lower().split('\0')
            except (OSError, PermissionError):
                continue
            if any(arg.replace('\\','/').rsplit('/',1)[-1] in names for arg in args):
                return True
    return False


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.unatco-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def transaction(writes):
    previous = []
    try:
        for path, content in writes:
            previous.append((path, path.read_bytes() if path.exists() else None))
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content)
    except Exception:
        for path, content in reversed(previous):
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content)
        raise


@contextlib.contextmanager
def installer_lock(path):
    handle = path.open('x')
    try:
        with handle:
            yield
    finally:
        path.unlink(missing_ok=True)


def layout(game, target):
    game = Path(game).expanduser().resolve()
    if target == 'revision' and not child(child(game, 'System'), 'Revision.exe').is_file():
        game = below(game, 'Revision')
    system = below(game, 'System')
    executable = child(system, 'Revision.exe' if target == 'revision' else 'DeusEx.exe')
    if not executable.is_file() or not child(game, 'Maps').is_dir():
        raise ValueError('Choose the game folder containing System and Maps: ' + str(game))
    return game, system, below(game, 'UnatcoMaps')


def install(payload, game, config_dir=None, prefix=None, check=False):
    payload = Path(payload).resolve()
    manifest = json.loads((payload/'manifest.json').read_text('utf-8'))
    target = manifest['target']
    if manifest.get('schema') != 1 or target not in ('vanilla','revision'):
        raise ValueError('Invalid installer manifest')
    game, system, mod = layout(game, target)
    if running_game(target):
        raise ValueError('Close ' + ('Revision' if target == 'revision' else 'Deus Ex') + ' before installing.')
    candidates = config_candidates(game, target, prefix or os.environ.get('WINEPREFIX'))
    config = Path(config_dir).expanduser().resolve() if config_dir else candidates[0]
    ini = child(config, 'Revision.ini' if target == 'revision' else 'DeusEx.ini')
    user = child(config, 'RevisionUser.ini' if target == 'revision' else 'User.ini')
    if not ini.is_file():
        raise ValueError('Configuration not found: ' + str(ini) + '. Use --config-dir to choose the INI folder.')
    writes = []
    for kind in ('packages','patches'):
        for item in manifest[kind]:
            source = payload_file(payload, item['source'])
            content = source.read_bytes()
            if sha(content) != item['sha256']:
                raise ValueError('Installer content failed verification: ' + str(source))
            name = item['name']
            if kind == 'patches':
                if not name.lower().endswith('.dx'):
                    raise ValueError('Invalid map destination')
                content = patch_map(content, child(game,'Maps'))
            elif name not in ('UnatcoContinues.u','UCAnims.u','UCModels.u'):
                raise ValueError('Unexpected package: ' + name)
            writes.append((below(mod, name), content, 'file', None))
    for command, actor in COMMANDS.items():
        lines = ['summon UnatcoContinues.' + actor]
        if target == 'vanilla':
            lines = ['set DeusExPlayer bCheatsEnabled True'] + lines + ['set DeusExPlayer bCheatsEnabled False']
        writes.append((below(system, command+'.txt'), ('\r\n'.join(lines)+'\r\n').encode('ascii'), 'file', None))
    before, encoding = decode_ini(ini.read_bytes())
    active = re.search(r'(?mi)^Input\s*=\s*([A-Za-z0-9_.]+)', before)
    active = active[1] if active else 'Extension.InputExt'
    after = paths_ini(before, target)
    writes.append((ini, after.encode(encoding), 'ini', ini_delta(before,after)))
    user_bytes = user.read_bytes() if user.exists() else b'[Engine.Input]\r\n'
    before, encoding = decode_ini(user_bytes)
    after = input_ini(before, active)
    writes.append((user, after.encode(encoding), 'ini', ini_delta(before,after)))
    if len({str(p.resolve()).casefold() for p,_,_,_ in writes}) != len(writes):
        raise ValueError('Repeated destination in installer')
    print('Game:', game); print('Configuration:', config)
    print('Verified:', len(manifest['packages']), 'packages and', len(manifest['patches']), 'maps')
    if check:
        print('Check complete; no files changed.')
        return
    mod.mkdir(parents=True, exist_ok=True)
    lock = below(mod,'.installer.lock')
    with installer_lock(lock):
        try:
            state_path = below(mod, STATE)
            old = json.loads(state_path.read_text('utf-8')) if state_path.exists() else None
            if old and (old.get('target') != target or Path(old['config']).resolve() != config.resolve()):
                raise ValueError('This mod is installed with another profile. Uninstall it before selecting a different INI folder.')
            records = {r['path']:r for r in old['files']} if old else {}
            committed = []
            for index,(path,content,kind,delta) in enumerate(writes):
                current = path.read_bytes() if path.exists() else None
                record = records.get(str(path))
                if record and kind != 'ini' and current is not None and sha(current) not in (record['sha256'],sha(content)):
                    raise ValueError('A mod file was edited after installation; back it up before reinstalling: ' + str(path))
                if not record:
                    record = {'path':str(path),'before':base64.b64encode(current).decode('ascii') if current is not None else None,'kind':kind}
                elif kind == 'ini':
                    # Merge uninstall deltas across idempotent repairs/upgrades.
                    original_bytes = base64.b64decode(record['before']) if record['before'] is not None else b''
                    initial, _ = decode_ini(original_bytes)
                    final, _ = decode_ini(content)
                    delta = ini_delta(initial,final)
                record.update(sha256=sha(content),delta=delta)
                records[str(path)] = record
                committed.append((path,content))
            state = {'schema':1,'target':target,'version':manifest['version'],'game':str(game),'config':str(config),'files':list(records.values())}
            committed.append((state_path,json.dumps(state,indent=2,ensure_ascii=True).encode('utf-8')))
            transaction(committed)
            print('Installed. Load a game, press T, delete Say, and enter: exec unatcostart.txt')
        finally:
            pass


def uninstall(game, target, check=False):
    game, system, mod = layout(game, target)
    if running_game(target):
        raise ValueError('Close the game before uninstalling.')
    state_path = below(mod,STATE)
    if not state_path.is_file():
        raise ValueError('No portable-installer record found. Do not use the legacy PowerShell uninstaller for this installation.')
    state = json.loads(state_path.read_text('utf-8'))
    if state.get('schema') != 1 or state['target'] != target or Path(state['game']).resolve() != game:
        raise ValueError('Installer record belongs to another game')
    config = Path(state['config']).resolve()
    allowed_ini = {child(config,'DeusEx.ini'),child(config,'User.ini')} if target == 'vanilla' else {child(config,'Revision.ini'),child(config,'RevisionUser.ini')}
    allowed_commands = {below(system,n+'.txt') for n in COMMANDS}
    writes, retained = [], []
    for record in state['files']:
        path = Path(record['path'])
        if path not in allowed_ini and path not in allowed_commands and path not in [below(mod,path.name)]:
            raise ValueError('Invalid destination in installer record')
        if not path.exists():
            continue
        current = path.read_bytes()
        original = base64.b64decode(record['before']) if record['before'] is not None else None
        if sha(current) == record['sha256']:
            writes.append((path,original))
        elif record['kind'] == 'ini':
            text, encoding = decode_ini(current)
            writes.append((path,undo_ini(text,record['delta']).encode(encoding)))
        else:
            print('Kept edited file:', path)
            retained.append(record)
    if retained:
        state['files'] = retained
        writes.append((state_path,json.dumps(state,indent=2).encode('utf-8')))
    else:
        writes.append((state_path,None))
    if check:
        print('Uninstall check complete; no files changed.')
        return
    transaction(writes)
    print('Uninstalled. Your original maps and saves were preserved.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('install','check','uninstall','uninstall-check'))
    parser.add_argument('--game',required=True,help='Game folder containing System and Maps (or Deus Ex root for Revision)')
    parser.add_argument('--payload',default=str(Path(__file__).resolve().parent))
    parser.add_argument('--target',choices=('vanilla','revision'),default='vanilla',help='Required for uninstalling Revision')
    parser.add_argument('--config-dir',help='Folder of the INI files actually used by the launcher')
    parser.add_argument('--prefix',help='Wine/Bottles prefix; used to locate Kentie Documents settings on Linux')
    parser.add_argument('--log',help='Write diagnostics to this file')
    args = parser.parse_args(argv)
    def run():
        try:
            if args.action in ('uninstall','uninstall-check'):
                uninstall(args.game,args.target,args.action=='uninstall-check')
            else:
                install(args.payload,args.game,args.config_dir,args.prefix,args.action=='check')
            return 0
        except (OSError,ValueError,KeyError,zlib.error,struct.error) as exc:
            print('ERROR:', str(exc))
            return 1
    if args.log:
        with Path(args.log).open('w',encoding='utf-8') as output, contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return run()
    return run()


if __name__ == '__main__':
    sys.exit(main())
