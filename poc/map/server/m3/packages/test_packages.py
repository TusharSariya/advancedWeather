from datetime import datetime, timezone
import multiprocessing
from pathlib import Path
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch
from m3.packages import PackageStore, PackageError

IDENTITY = dict(provider='synthetic', run='2030-01-01T00:00:00Z', leads=[1, 2], field='cloud', level='surface', member='control', grid='fixture', revision='1')
MANIFEST = {'rights': {'retention_permitted': True}, 'synthetic': True}


def producer(root, queue):
    def factory():
        with open(Path(root) / 'calls', 'a') as stream:
            stream.write('called\n')
        return MANIFEST, {'crop.json': b'first'}
    queue.put(PackageStore(root).get_or_create(IDENTITY, factory)['id'])


class PackagesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = PackageStore(self.temp.name)

    def test_revisions_restart_and_dedup(self):
        with patch('socket.socket', side_effect=AssertionError('network denied')):
            one = self.store.put(IDENTITY, MANIFEST, {'crop.json': b'first'})
            two = self.store.put({**IDENTITY, 'revision': '2'}, MANIFEST, {'crop.json': b'second'})
            self.assertEqual(one, PackageStore(self.temp.name).get_or_create(IDENTITY, lambda: self.fail('factory called')))
            self.assertEqual(one, self.store.put(IDENTITY, MANIFEST, {'crop.json': b'first'}))
            self.assertEqual(self.store.get(two['id'])['files']['crop.json'], b'second')
            self.assertEqual(len(list(self.store.blobs.iterdir())), 2)
            self.assertTrue(self.store.delete(two['id']))
            self.assertEqual(self.store.get(one['id']), one)
            with self.assertRaises(PackageError):
                self.store.get(two['id'])

    def test_corruption_expiry_and_interruption(self):
        one = self.store.put(IDENTITY, MANIFEST, {'crop.json': b'first'})
        obj = self.store.blobs / one['objects']['crop.json']['sha256']
        obj.chmod(0o644)
        obj.write_bytes(b'bad')
        with self.assertRaises(PackageError):
            self.store.get_or_create(IDENTITY, lambda: self.fail('must fail closed'))
        with self.assertRaises(PackageError):
            self.store.put({**IDENTITY, 'revision': '2'}, {**MANIFEST, 'expires_at': '2000-01-01T00:00:00Z'}, {'a': b'a'})
        with patch('m3.packages.os.replace', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.store.put({**IDENTITY, 'revision': '3'}, MANIFEST, {'a': b'new'})
        self.assertEqual(len(self.store.catalogue()), 1)

    def test_concurrent_processes(self):
        context = multiprocessing.get_context('spawn')
        queue = context.Queue()
        workers = [context.Process(target=producer, args=(self.temp.name, queue)) for _ in range(3)]
        for worker in workers:
            worker.start()
        ids = [queue.get(timeout=20) for _ in workers]
        for worker in workers:
            worker.join(20)
            self.assertEqual(worker.exitcode, 0)
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual((Path(self.temp.name) / 'calls').read_text(), 'called\n')

    def test_scoped_collection_and_expiry(self):
        one = self.store.put(IDENTITY, MANIFEST, {'a': b'shared'})
        two = self.store.put({**IDENTITY, 'revision': '2'}, MANIFEST, {'a': b'shared'})
        blob = self.store.blobs / one['objects']['a']['sha256']
        unrelated = self.store.blobs / 'unrelated'
        unrelated.write_bytes(b'untouched')
        self.store.delete(one['id'])
        self.assertTrue(blob.exists())
        self.assertEqual(self.store.get(two['id'])['files'], {'a': b'shared'})
        self.store.delete(two['id'])
        self.assertFalse(blob.exists())
        expiring = self.store.put({**IDENTITY, 'revision': '3'},
            {**MANIFEST, 'expires_at': '2099-01-01T00:00:00Z'}, {'a': b'expired'})
        retained = self.store.put({**IDENTITY, 'revision': '4'}, MANIFEST, {'a': b'retained'})
        with patch('m3.packages.datetime') as clock:
            clock.now.return_value = datetime(2100, 1, 1, tzinfo=timezone.utc)
            clock.fromisoformat.side_effect = datetime.fromisoformat
            with self.assertRaises(PackageError):
                self.store.get(expiring['id'])
            self.assertEqual(self.store.purge_expired(), 1)
        self.assertFalse((self.store.blobs / expiring['objects']['a']['sha256']).exists())
        self.assertEqual(self.store.get(retained['id']), retained)
        self.assertEqual(unrelated.read_bytes(), b'untouched')

    def test_delete_waits_for_reader(self):
        one = self.store.put(IDENTITY, MANIFEST, {'a': b'read'})
        entered = threading.Event()
        release = threading.Event()
        original = self.store._read
        def paused(row, *args):
            entered.set()
            self.assertTrue(release.wait(5))
            return original(row, *args)
        with ThreadPoolExecutor(2) as pool, patch.object(self.store, '_read', side_effect=paused):
            reader = pool.submit(self.store.get, one['id'])
            self.assertTrue(entered.wait(5))
            remover = pool.submit(self.store.delete, one['id'])
            release.set()
            self.assertEqual(reader.result(5), one)
            self.assertTrue(remover.result(5))

    def test_valid_receipt_swap_is_rejected(self):
        one = self.store.put(IDENTITY, MANIFEST, {'a': b'one'})
        two = self.store.put({**IDENTITY, 'revision': '2'}, MANIFEST, {'a': b'two'})
        with self.store._db() as db:
            raw = db.execute('SELECT receipt FROM packages WHERE id=?', (two['id'],)).fetchone()[0]
            db.execute('UPDATE packages SET receipt=? WHERE id=?', (raw, one['id']))
        for action in (
            lambda: self.store.get(one['id']),
            lambda: self.store.get_or_create(IDENTITY, lambda: self.fail('factory called')),
            lambda: self.store.put(IDENTITY, MANIFEST, {'a': b'one'}),
        ):
            with self.assertRaises(PackageError):
                action()
        self.assertEqual(self.store.get(two['id']), two)

    def test_invalid_identity_fields(self):
        for changes in ({'leads': []}, {'leads': [-1]}, {'leads': [True]},
                        {'leads': ['1']}, {'provider': ''}, {'grid': None}):
            with self.assertRaises(PackageError):
                self.store.put({**IDENTITY, **changes}, MANIFEST, {'a': b'a'})

    def test_permission_and_immutable_identity(self):
        with self.assertRaises(PackageError):
            self.store.put(IDENTITY, {}, {'a': b'a'})
        self.store.put(IDENTITY, MANIFEST, {'a': b'a'})
        with self.assertRaises(PackageError):
            self.store.put(IDENTITY, MANIFEST, {'a': b'b'})

if __name__ == '__main__':
    unittest.main()
