import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import runtime_config as config


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.profile = dict(revision='test', protocol_version=26,
                            capabilities=['application.ping'], exe='AD26', workspace=str(self.root))
        (self.root / 'profile.json').write_text(json.dumps(self.profile), encoding='utf-8')
        (self.root / 'connection.json').write_text(json.dumps(dict(
            server_name='altium-ad26', profile=str(self.root / 'profile.json'))), encoding='utf-8')
        self.manifest = dict(schema=1, status='partial', profile=str(self.root / 'profile.json'),
                             profile_sha256=config.digest(self.root / 'profile.json'), ad_version='26.7.1.25',
                             **{k:self.profile[k] for k in ('revision','protocol_version','capabilities','exe')})
        (self.root / 'mcp_config.json').write_text('{"auto_shutdown_ms":0}', encoding='utf-8')
        self.write_manifest()
        self.addCleanup(patch.stopall)
        patch.object(config, 'ROOT', self.root).start()
        patch('client.load_profile', return_value=self.profile).start()

    def write_manifest(self):
        (self.root / 'runtime-release.json').write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_valid_pinned_release(self):
        self.assertEqual(config.load()[0], self.profile)

    def test_changed_profile_rejected(self):
        with (self.root / 'profile.json').open('a', encoding='utf-8') as stream:
            stream.write(' ')
        with self.assertRaisesRegex(ValueError, 'profile changed'):
            config.load()

    def test_different_candidate_rejected(self):
        self.manifest['profile'] = str(self.root / 'other.json')
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'different candidates'):
            config.load()

    def test_capability_drift_rejected(self):
        self.manifest['capabilities'].append('lo.sync')
        self.profile['capabilities'] = ['application.ping']
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'Release mismatch'):
            config.load()

    def test_idle_shutdown_rejected(self):
        (self.root / 'mcp_config.json').write_text('{"auto_shutdown_ms":600000}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'auto_shutdown'):
            config.load()

    def test_wrong_native_version_and_cast_errors_rejected(self):
        hand = dict(version=dict(data=dict(version='22.5')), ping=dict(data=dict(cast_errors=0)))
        with self.assertRaises(ValueError):
            config.check_handshake(hand, self.manifest)
        hand['version']['data']['version'] = '26.7.1.25'
        hand['ping']['data']['cast_errors'] = 1
        with self.assertRaises(ValueError):
            config.check_handshake(hand, self.manifest)


if __name__ == '__main__':
    unittest.main()
