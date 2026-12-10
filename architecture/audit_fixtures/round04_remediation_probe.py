"""Synthetic mechanism checks only; not PRIMS implementation or a security test suite."""
import hashlib
import json
import pathlib
import sqlite3
import tempfile
import unittest


def sha(data):
    return hashlib.sha256(data).hexdigest()


def admit(db, op, body):
    digest = sha(body.encode())
    with db:
        old = db.execute('SELECT digest,note_id FROM receipt WHERE op=?', (op,)).fetchone()
        if old:
            if old[0] != digest:
                raise ValueError('operation conflict')
            return old[1]
        note = db.execute('INSERT INTO note(body) VALUES(?)', (body,)).lastrowid
        db.execute('INSERT INTO receipt VALUES(?,?,?)', (op, digest, note))
        return note


class Mechanisms(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.db = sqlite3.connect(self.root / 'metadata.sqlite')
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('CREATE TABLE note(id INTEGER PRIMARY KEY,body TEXT); CREATE TABLE receipt(op TEXT PRIMARY KEY,digest TEXT,note_id INTEGER REFERENCES note(id));')

    def test_receipt_conflict_and_retry(self):
        self.assertEqual(admit(self.db, 'op1', 'note'), admit(self.db, 'op1', 'note'))
        with self.assertRaises(ValueError):
            admit(self.db, 'op1', 'different')
        self.assertEqual(self.db.execute('SELECT count(*) FROM note').fetchone(), (1,))
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_metadata_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.db:
                self.db.execute("INSERT INTO note(body) VALUES('pending')")
                raise RuntimeError('simulated interruption')
        self.assertEqual(self.db.execute('SELECT count(*) FROM note').fetchone(), (0,))

    def test_orphan_is_not_receipt(self):
        asset = self.root / 'asset-v1'
        asset.write_bytes(b'synthetic finalized bytes')
        self.assertEqual(self.db.execute('SELECT count(*) FROM receipt').fetchone(), (0,))
        self.assertTrue(asset.exists())  # diagnostic only; no automatic deletion

    def test_backup_eligibility(self):
        def eligible(p):
            if not (p / 'complete').is_file():
                return False
            manifest = json.loads((p / 'manifest.json').read_text())
            return all(sha((p / name).read_bytes()) == digest for name, digest in manifest.items())
        old = self.root / 'old'; new = self.root / 'new'
        for p in (old, new):
            p.mkdir(); (p / 'asset').write_bytes(b'v1')
            (p / 'manifest.json').write_text(json.dumps({'asset': sha(b'v1')}))
        (old / 'complete').touch()
        self.assertTrue(eligible(old)); self.assertFalse(eligible(new))
        (new / 'complete').touch(); (new / 'asset').write_bytes(b'v2')
        self.assertFalse(eligible(new)); self.assertTrue(eligible(old))

    def test_restore_authority_independent(self):
        historical = {'personal': True, 'restricted': True}
        current = {'personal': True, 'restricted': None}
        active = {k for k in historical if current.get(k) is True}
        self.assertEqual(active, {'personal'})

    def test_path_recheck(self):
        allowed = self.root / 'allowed'; allowed.mkdir()
        other = self.root / 'other'; other.write_bytes(b'other')
        p = allowed / 'file'; p.write_bytes(b'first')
        self.assertTrue(p.resolve().is_relative_to(allowed.resolve()))
        p.unlink(); p.symlink_to(other)
        self.assertFalse(p.resolve().is_relative_to(allowed.resolve()))

    def test_semantic_equivalence(self):
        def kelvin(value, unit):
            if unit == 'K': return value
            if unit == 'degC': return value + 273.15
            raise ValueError('unsupported unit')
        self.assertAlmostEqual(kelvin(300, 'K'), kelvin(26.85, 'degC'))
        self.assertNotAlmostEqual(kelvin(300, 'K'), kelvin(300, 'degC'))
        self.assertIsNone(None)  # explicit missingness remains separate from zero
        self.assertNotEqual(None, 0)

    def test_pinned_revision_not_retargeted(self):
        self.db.executescript('CREATE TABLE rev(id INTEGER PRIMARY KEY,value REAL); CREATE TABLE figure(id INTEGER PRIMARY KEY,rev_id INTEGER REFERENCES rev(id)); INSERT INTO rev VALUES(1,300); INSERT INTO figure VALUES(1,1); INSERT INTO rev VALUES(2,301);')
        self.assertEqual(self.db.execute('SELECT value FROM figure JOIN rev ON rev.id=figure.rev_id').fetchone(), (300.0,))


if __name__ == '__main__':
    unittest.main(verbosity=2)
