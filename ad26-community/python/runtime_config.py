"""One pinned release for production clients; candidates remain isolated."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(connection=None):
    connection = Path(connection) if connection else ROOT / 'connection.json'
    config = json.loads(connection.read_text(encoding='utf-8'))
    if config.get('server_name') != 'altium-ad26' or set(config) != {'server_name', 'profile'}:
        raise ValueError('Invalid AD26 connection configuration')
    manifest = json.loads((ROOT / 'runtime-release.json').read_text(encoding='utf-8'))
    if manifest['schema'] != 1 or manifest['status'] not in ('partial', 'verified'):
        raise ValueError('Invalid release manifest')
    if Path(config['profile']).resolve() != Path(manifest['profile']).resolve():
        raise ValueError('Connection and release point to different candidates; migrate as a unit')
    if digest(config['profile']) != manifest['profile_sha256']:
        raise ValueError('Release profile changed; no automatic fallback')
    import client
    profile = client.load_profile(config['profile'])
    for key in ('revision', 'protocol_version', 'capabilities', 'exe'):
        if profile[key] != manifest[key]:
            raise ValueError('Release mismatch: ' + key)
    settings = json.loads((Path(profile['workspace']) / 'mcp_config.json').read_text(encoding='utf-8-sig'))
    expected_idle=manifest.get('policy',{}).get('native_idle_ms',0)
    if settings.get('auto_shutdown_ms') != expected_idle:
        raise ValueError('Runtime auto_shutdown_ms differs from pinned idle policy')
    return profile, manifest


def check_handshake(handshake, manifest):
    if handshake['version']['data'].get('version') != manifest['ad_version']:
        raise ValueError('Native AD version differs from pinned release')
    if handshake['ping']['data'].get('cast_errors') != 0:
        raise ValueError('Native runtime reports interface cast errors')
    return handshake
