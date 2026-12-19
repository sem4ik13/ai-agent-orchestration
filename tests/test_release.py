import hashlib
import json
import unittest
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools.verify_release import verify


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name) / "candidate.zip"
        self.manifest = Path(temp.name) / "approved.json"
        self.digest = hashlib.sha256(b"ok").hexdigest()
        self.manifest.write_text(json.dumps({"a": self.digest}), encoding="utf-8")

    def check(self, *entries):
        with ZipFile(self.archive, "w") as package:
            for name, data in entries:
                package.writestr(name, data)
        return verify(self.manifest, self.archive)

    def test_exact(self):
        self.assertEqual(self.check(("a", b"ok")), [])

    def test_changed(self):
        self.assertEqual(self.check(("a", b"old")), ["mismatch: 'a'"])

    def test_extra(self):
        self.assertEqual(self.check(("a", b"ok"), ("b", b"")), ["extra: 'b'"])

    def test_missing(self):
        self.assertEqual(self.check(), ["missing: 'a'"])

    def test_duplicate(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self.assertEqual(self.check(("a", b"ok"), ("a", b"ok")), ["duplicate: 'a'"])

    def test_invalid_manifest(self):
        for data in ["{}", "[]", '{"a":"x"}', json.dumps({"../a": self.digest}),
                     '{"a":"%s","a":"%s"}' % (self.digest, self.digest)]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.manifest.write_text(data, encoding="utf-8")
                self.check()
