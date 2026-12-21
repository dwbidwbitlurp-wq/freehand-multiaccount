"""Offline receipts tests: only synthetic chat metadata, no Freehand process."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'wsl/agents'))
import fast_history
import seen_sync

SID = '20260621-123456-abcdef'
TOKEN = '12345678-abcd-abcd-abcd-123456789abc'


class TestSeen(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.dir = self.base / 'sessions' / SID
        (self.dir / '.state').mkdir(parents=True)
        for path in (self.dir / 'session.json', self.dir / '.state/meta.json'):
            path.write_text('{"turn":1}')
            os.utime(path, (100, 100))
        self.a, self.b = (seen_sync.Receipts(self.base) for _ in range(2))
        for store in (self.a, self.b):
            self.addCleanup(lambda s=store: s.db and s.db.close())

    def test_visibility_and_idle(self):
        self.assertEqual(self.b.snapshot([SID]), {})
        self.a.apply([[SID, 100, 'read', '']])
        self.assertEqual(self.b.snapshot([SID]), {SID: (100, 1)})
        sql = []
        self.b.db.set_trace_callback(sql.append)
        for _ in range(5):
            self.b.snapshot([SID])
        self.assertEqual(sql, ['PRAGMA data_version'] * 5)
        os.utime(self.dir / '.state/meta.json', (100.25, 100.25))
        self.assertLess(self.b.snapshot([SID])[SID][0], self.b.updated(SID))
        self.b.apply([[SID, 100.25, 'read', '']])
        self.a.apply([[SID, 100, 'read', '']])
        self.assertEqual(self.a.snapshot([SID])[SID], (100.25, 2))
        self.assertEqual({p.relative_to(self.dir).as_posix() for p in self.dir.rglob('*')},
                         {'session.json', '.state', '.state/meta.json'})

    def test_activity(self):
        self.a.apply([[SID, 60, 'legacy', '']])
        review = [[SID, 90, 'review', TOKEN]]
        undo = [[SID, 90, 'undo', TOKEN]]
        self.b.apply(review)
        self.assertEqual(self.a.apply(undo)[SID][0], 60)
        self.assertEqual(self.b.apply([[SID, 100, 'legacy', '']])[SID][0], 60)
        self.b.apply(review)
        self.a.apply([[SID, 100, 'read', '']])
        self.assertEqual(self.b.apply(undo)[SID][0], 100)

    def test_other_reader_supersedes_undo(self):
        self.a.apply([[SID, 100, 'review', TOKEN]])
        self.b.apply([[SID, 100, 'read', '']])
        self.assertEqual(self.a.apply([[SID, 100, 'undo', TOKEN]])[SID], (100, 2))

    def test_never_seen(self):
        self.a.apply([[SID, 100, 'review', TOKEN]])
        self.assertEqual(self.b.apply([[SID, 100, 'undo', TOKEN]])[SID], (0, 2))
        self.assertEqual(self.a.apply([[SID, 100, 'legacy', '']])[SID], (0, 2))

    def test_validation_atomic(self):
        good = [SID, 100, 'read', '']
        for bad in ([x, *good[1:]] for x in ('../'+SID, 42, SID[:-1]+'0', SID+'\n')):
            with self.assertRaises(ValueError):
                self.a.apply([good, bad])
        for at in [True, {}, '10', -1, 0, float('nan'), float('inf'), 101, 10**100]:
            with self.assertRaises(ValueError):
                self.a.apply([good, [SID, at, 'read', '']])
        for changes in (None, [], [good]*257, [[SID, 90, 'undo', '']], [[SID, 90, 'drop', '']]):
            with self.assertRaises(ValueError):
                self.a.apply(changes)
        self.assertEqual(self.a.snapshot([SID]), {})

    def test_native_hooks(self):
        from importlib.util import find_spec
        web = Path(find_spec('freehand').origin).parent / 'web'
        files = {'/'+name: ((web/name).read_bytes(), 'js') for name in ('app.js', 'workbench.js')}

        class Handler:
            path = '/api/state'

            def json(self, payload, status=200):
                return payload

            def post(self, parts, data):
                return 'native'

        server = SimpleNamespace(Handler=Handler, STATIC=files, ApiError=ValueError, make_server=lambda: None)
        with patch.dict(sys.modules, freehand=SimpleNamespace(server=server, __version__='0.1.5')):
            fast_history.install()
        with patch.object(seen_sync, 'Receipts', return_value=self.a):
            seen_sync.install(server)
            seen_sync.install(server)
        app, tasks = [files[name][0].decode() for name in ('/app.js', '/workbench.js')]
        self.assertIn('// fh-fast-history:', app)
        self.assertIn('fhRow(s);', app)
        self.assertIn('fhLocal[s.id] > s.updated', app)
        self.assertIn('!document.hidden', app.split('function fhRow(s)')[1].split('else')[0])
        self.assertNotIn('setInterval', seen_sync._JS)
        self.assertNotIn('markSeen(', app + tasks)
        self.assertIn('"undo", token, prev', tasks)
        self.assertIn('fhRows(data, items)', tasks)
        h = Handler()
        self.assertEqual(h.post(['api', 'sessions'], {}), 'native')
        with self.assertRaises(ValueError):
            h.post(['api', 'fh-seen'], {})
        history = [{}] * 200
        opened = h.json(dict(asset_ticket='x', state=dict(id=SID), history=history))
        self.assertIs(opened['history'], history)
        self.assertEqual(opened['fhUpdated'], 100)
        row = dict(id=SID, updated=100)
        overview = dict(projects_total=0, projects=[], no_project=dict(sessions=[]), pinned=[row])
        self.assertEqual(h.json(overview)['fhSeen'], {})
        h.post(['api', 'fh-seen'], dict(changes=[[SID, 100, 'read', '']]))
        self.assertEqual(h.json(overview)['fhSeen'][SID], (100, 1))
        h.path = '/api/workbench/tasks?session='
        self.assertEqual(h.json(dict(items=[row]))['fhSeen'][SID], (100, 1))


if __name__ == '__main__':
    unittest.main()
