import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from extensions.m4_validation import router
from m4.validation import PersistentStore, read_view, InvalidRecord
from test_validation import record, T, NOW


class ReadOnlyTests(unittest.TestCase):
    def test_read_only_privacy_and_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.sqlite'
            store = PersistentStore(path)
            store.put(record())
            store.close()
            Path(str(path) + '.lock').unlink()
            before = path.read_bytes()
            self.assertEqual(read_view(path, T, NOW)['records'], 1)
            self.assertEqual(read_view(path, T, '2027-01-01T00:00:00Z')['records'], 0)
            app = FastAPI()
            app.include_router(router)
            with patch.dict(os.environ, M4_VALIDATION_STORE=str(path)), TestClient(app, client=('127.0.0.1', 1234), base_url='http://localhost') as client:
                self.assertEqual(client.get('/quality').status_code, 200)
                for headers in ({'Host': 'foreign.example'}, {'Origin': 'https://foreign.example'}):
                    self.assertEqual(client.get('/quality', headers=headers).status_code, 403)
                response = client.get('/quality?SEEDED_PRIVATE_MARKER')
                self.assertEqual(response.status_code, 400)
                self.assertNotIn('SEEDED_PRIVATE_MARKER', response.text)
            self.assertEqual(before, path.read_bytes())
            self.assertEqual([p.name for p in Path(directory).iterdir()], ['data.sqlite'])
            with sqlite3.connect(path) as db:
                db.execute('INSERT INTO withdrawn VALUES (1)')
            self.assertEqual(read_view(path, T, NOW)['records'], 0)
            with sqlite3.connect(path) as db:
                db.execute('UPDATE records SET id=2')
            with self.assertRaises(InvalidRecord):
                read_view(path, T, NOW)
            # A rejected constructor must release its lock so a later open does not hang.
            with self.assertRaises(InvalidRecord):
                PersistentStore(path)
            with sqlite3.connect(path) as db:
                db.execute('DELETE FROM records')
            store = PersistentStore(path)
            store.close()
            with sqlite3.connect(path) as db:
                db.execute('INSERT INTO records VALUES (?,?)', (1, json.dumps(record(site='SEEDED_PRIVATE_MARKER'))))
            with self.assertRaises(InvalidRecord) as error:
                read_view(path, T, NOW)
            self.assertNotIn('SEEDED_PRIVATE_MARKER', str(error.exception))
