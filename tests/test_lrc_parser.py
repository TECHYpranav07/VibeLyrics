import tempfile
import unittest
from pathlib import Path

from lrc_parser import load_local_lrc_file


class LocalLyricsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "lyrics.lrc"

    def load(self, data):
        self.path.write_bytes(data)
        return load_local_lrc_file(str(self.path))

    def test_encodings_and_multiple_timestamps(self):
        for codec in ("utf-8", "utf-8-sig", "utf-16", "utf-16-be"):
            with self.subTest(codec=codec):
                data = "[00:04.25][00:01.123]你好".encode(codec)
                if codec == "utf-16-be":
                    data = b"\xfe\xff" + data
                lines, synced, error = self.load(data)
                self.assertEqual((synced, error), (True, ""))
                self.assertEqual([x.timestamp_ms for x in lines], [1123, 4250])
                self.assertEqual(lines[0].text, "你好")

    def test_offset_once(self):
        for offset, expected in (("+500", [1500, 3500]), ("-1500", [0, 1500])):
            lines, _, _ = self.load(f"[offset:{offset}]\n[00:01]a\n[00:03]b".encode())
            self.assertEqual([x.timestamp_ms for x in lines], expected)
            self.assertEqual(lines[0].duration_ms, expected[1] - expected[0])

    def test_malformed_and_plain(self):
        lines, synced, _ = self.load(b"[00:99]bad\n[ab:cc]junk\n[00:04]ok")
        self.assertTrue(synced)
        self.assertEqual([x.text for x in lines], ["ok"])
        lines, synced, error = self.load(b"[ar:someone]\nfirst\n\nsecond")
        self.assertEqual((synced, error), (False, ""))
        self.assertEqual([x.text for x in lines], ["first", "second"])

    def test_invalid_files(self):
        self.assertTrue(load_local_lrc_file(str(self.path))[2])
        self.assertEqual(self.load(b"   "), ([], False, "No valid lyrics found in file."))
        for data in (b"\x00bad", b"\xffbad", b"\xff\xfe\x01"):
            self.assertTrue(self.load(data)[2])
        self.assertIn("1 MB", self.load(b"a" * (1024 * 1024 + 1))[2])
