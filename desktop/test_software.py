import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import io

import software


class SoftwareTests(unittest.TestCase):
    def test_release_matches_commit(self):
        sha = "a" * 40
        data = dict(target_commitish=sha, tag_name="build-" + sha[:12],
                    assets=[dict(name="ThinOS-linux.thinos", size=1024, id=12,
                                 digest="sha256:" + "b"*64, state="uploaded")])
        self.assertEqual(software.release(data)["version"], sha)
        data["assets"][0]["digest"] = ""
        with self.assertRaises(ValueError):
            software.release(data)

    def test_resume(self):
        data = b"x" * 512
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "test.part"
            target.write_bytes(data[:10])
            response = io.BytesIO(data[10:])
            response.status = 206
            response.headers = {"Content-Range": "bytes 10-511/512"}
            item = dict(id=12, size=len(data), digest=hashlib.sha256(data).hexdigest())
            with patch("software.urlopen", return_value=response) as fetch:
                software.download(item, target)
                self.assertEqual(fetch.call_args.args[0].get_header("Range"), "bytes=10-")
            self.assertEqual(target.read_bytes(), data)
            target.write_bytes(b"z" * 512)
            with self.assertRaises(ValueError):
                software.download(item, target)
            self.assertFalse(target.exists())
