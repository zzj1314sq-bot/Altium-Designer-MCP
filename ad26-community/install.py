"""Install a fresh, local Windows MCP instance. Does not run Altium."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid
import venv

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def install(dest, exe):
    if os.name != 'nt':
        raise OSError('Windows required')
    dest, exe = dest.resolve(), exe.resolve(strict=True)
    if exe.name.lower() != 'x2.exe' or not exe.is_file():
        raise ValueError('Specify the AD26 X2.EXE')
    if not re.fullmatch(r'[A-Za-z]:\\[A-Za-z0-9_ .\\-]+', str(dest)) or len(str(dest)) > 90:
        raise ValueError('Use a short, local ASCII destination')
    if dest.is_relative_to(ROOT):
        raise ValueError('Choose a new directory outside the source tree')
    catalog = json.loads((ROOT / 'catalog.json').read_text(encoding='utf-8'))
    inventory = json.loads((ROOT / 'checksums.json').read_text(encoding='utf-8'))
    for rel, expected in inventory.items():
        if digest(ROOT / rel) != expected:
            raise ValueError('Source integrity mismatch: ' + rel)
    dest.mkdir(parents=True, exist_ok=False)
    sid = uuid.uuid4().hex
    workspace = dest / 'ipc' / sid
    workspace.mkdir(parents=True)
    base = dest / 'candidates' / sid
    scripts = base / 'scripts'
    scripts.mkdir(parents=True)
    for rel in inventory:
        if rel.startswith('python/'):
            shutil.copyfile(ROOT / rel, dest / Path(rel).name)
    files = {}
    for name in catalog['native']:
        template = ROOT / 'native' / (name + '.in')
        data = template.read_text(encoding='utf-8')
        data = data.replace('@SESSION@', sid).replace('@WORKSPACE@', str(workspace))
        data = data.replace('@GUARD@', str(workspace).upper())
        if re.search(r'@[A-Z]+@', data):
            raise ValueError('Unresolved native placeholder in ' + name)
        path = scripts / name
        bom = b'\xef\xbb\xbf' if name.endswith('.PrjScr') else b''
        path.write_bytes(bom + data.replace('\n', '\r\n').encode('latin1'))
        files[name] = dict(source_sha256=digest(template), candidate_sha256=digest(path))
    profile = base / 'profile.json'
    shared = dict(revision=catalog['revision'], protocol_version=26,
                  capabilities=catalog['commands'], exe=str(exe))
    write(profile, dict(shared, status='partial', instance_id='ad26', session_id=sid,
                        workspace=str(workspace), scripts=str(scripts), files=files))
    write(workspace / 'mcp_config.json', dict(auto_shutdown_ms=30000))
    write(dest / 'connection.json', dict(server_name='altium-ad26', profile=str(profile)))
    write(dest / 'runtime-release.json', dict(shared, schema=1, status='partial',
          ad_version=catalog['ad_version'], profile=str(profile), profile_sha256=digest(profile),
          policy=dict(native_idle_ms=30000, retry_unknown_write=False, force_kill=False)))
    write(dest / 'latest.json', dict(profile=str(profile)))
    (dest / 'supervisor.pause').touch()
    venv.EnvBuilder(with_pip=False).create(dest / '.venv')
    config = dict(command=str(dest / '.venv/Scripts/python.exe'),
                  args=['-I', str(dest / 'entry.py')])
    write(dest / 'mcp-ad26.fragment.json', dict(mcpServers={'altium-ad26': config}))
    (dest / 'codex.fragment.toml').write_text('[mcp_servers.altium-ad26]\ncommand = ' +
        json.dumps(config['command']) + '\nargs = ' + json.dumps(config['args']) + '\n', encoding='utf-8')
    print(dest / 'mcp-ad26.fragment.json')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', required=True, type=Path)
    parser.add_argument('--exe', required=True, type=Path)
    options = parser.parse_args()
    install(options.dest, options.exe)
