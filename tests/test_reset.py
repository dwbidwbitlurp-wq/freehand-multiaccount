"""Offline reset tests: no installed client, real accounts or profile locations."""
import fcntl
import json
import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


worker = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'wsl/fh-reset'))
Refused = worker['Refused']


class ResetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.cfg = self.home / '.config/freehand-multi'
        self.root = self.home / 'browsers/chrome'
        self.cfg.mkdir(parents=True)
        self.slot = self.home / '.freehand-1'
        self.browser = self.root / 'Freehand-1'
        self.shared = self.home / '.freehand-shared/sessions/chat'
        self.other = self.home / '.freehand-10'
        self.neighbor = self.root / 'Freehand-10'
        for folder in (self.slot, self.browser, self.shared, self.other, self.neighbor):
            folder.mkdir(parents=True)
            (folder / 'data').write_text('test')
        (self.slot / 'auth.json').write_text('{}')
        (self.slot / 'skills').symlink_to(self.shared)
        self.meta = self.root / 'Local State'
        self.meta.write_text(json.dumps({
            'profile': {'info_cache': {'Freehand-1': {}, 'Freehand-10': {'name': 'Other'}},
                        'last_used': 'Freehand-1', 'profiles_order': ['Freehand-10', 'Freehand-1'],
                        'last_active_profiles': ['Freehand-1']},
            'variations_google_groups': {'Freehand-1': [], 'Freehand-10': []},
            'os_crypt': {'marker': 'keep me'}
        }))
        self.stamp = worker['slot_stamp'](self.slot)
        self.nonce = '1' * 32

    def reset(self, n='1'):
        return worker['reset'](self.home, self.cfg, self.root, n, self.stamp, self.nonce)

    def assert_neighbors(self):
        for directory in (self.shared, self.other, self.neighbor):
            self.assertEqual((directory / 'data').read_text(), 'test')

    def test_single_profile_only(self):
        self.assertEqual(self.reset(), 'cleared')
        self.assertFalse(self.slot.exists())
        self.assertFalse(self.browser.exists())
        self.assertTrue((self.root / ('.fh-clear-' + self.nonce) / 'data').exists())
        self.assert_neighbors()
        info = json.loads(self.meta.read_bytes())
        self.assertEqual(info['os_crypt']['marker'], 'keep me')
        self.assertEqual(info['profile']['profiles_order'], ['Freehand-10'])
        self.assertNotIn('last_used', info['profile'])
        self.assertEqual(info['profile']['info_cache'], {'Freehand-10': {'name': 'Other'}})
        self.assertEqual(info['variations_google_groups'], {'Freehand-10': []})

    def test_busy_and_stale(self):
        for lock in (self.cfg / 'refresh.lock', self.slot / '.menu-web.lock',
                     self.cfg / 'slot-1.lock', self.slot / '.limits-link.lock'):
            with lock.open('a') as f:
                fcntl.flock(f, fcntl.LOCK_EX)
                with self.assertRaisesRegex(Refused, 'busy'):
                    self.reset()
        with subprocess.Popen(['sleep', '5'], env=dict(os.environ, FREEHAND_HOME=str(self.slot))) as proc:
            try:
                with self.assertRaisesRegex(Refused, 'busy'):
                    self.reset()
            finally:
                proc.terminate()
        (self.slot / 'auth.json').rename(self.slot / 'old')
        (self.slot / 'auth.json').write_text('{"different":true}')
        with self.assertRaisesRegex(Refused, 'changed'):
            self.reset()
        self.assertTrue(self.browser.exists() and self.slot.exists())
        self.assert_neighbors()

    def test_no_redirect(self):
        for bad in ('', '0', '../10', '01', '501', 'all', '-1'):
            with self.assertRaises(Refused):
                self.reset(bad)
        for path, dst in ((self.slot, self.other), (self.browser, self.neighbor)):
            backup = path.with_suffix('.original')
            path.rename(backup)
            path.symlink_to(dst)
            with self.assertRaises(Refused):
                self.reset()
            path.unlink()
            backup.rename(path)
        self.assert_neighbors()

    def test_write_failure_rolls_back(self):
        original = self.meta.read_bytes()
        with patch.object(Path, 'replace', side_effect=OSError('locked')):
            with self.assertRaises(OSError):
                self.reset()
        self.assertEqual(original, self.meta.read_bytes())
        self.assertTrue(self.browser.exists() and self.slot.exists())
        self.assert_neighbors()


if __name__ == '__main__':
    unittest.main(verbosity=2)
