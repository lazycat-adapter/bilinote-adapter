import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from content.startup import migrate


class TranscriberMigration(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "transcriber.json"
        self.backup = self.config.with_name("transcriber.pre-faster-whisper.json")

    def test_preserves_original_bytes_and_other_fields(self):
        initial = b'{"transcriber_type":"funasr", "whisper_model_size":"small", "other":true}\n'
        self.config.write_bytes(initial)
        migrate(self.config)
        settings = json.loads(initial)
        settings["transcriber_type"] = "fast-whisper"
        self.assertEqual(settings, json.loads(self.config.read_bytes()))
        self.assertEqual(initial, self.backup.read_bytes())
        migrate(self.config)
        self.assertEqual(initial, self.backup.read_bytes())
        self.config.write_bytes(self.backup.read_bytes())
        migrate(self.config)
        self.assertEqual(settings, json.loads(self.config.read_bytes()))

    def test_unrelated_or_absent_settings(self):
        migrate(self.config)
        self.assertFalse(self.config.exists())
        for engine in ["groq", "bcut", "fast-whisper", "kuaishou"]:
            original = json.dumps({"transcriber_type": engine}).encode()
            self.config.write_bytes(original)
            migrate(self.config)
            self.assertEqual(original, self.config.read_bytes())
            self.assertFalse(self.backup.exists())

    def test_refuses_to_overwrite_a_different_backup_or_invalid_json(self):
        self.backup.write_bytes(b"earlier owner settings")
        for original in [b'{"transcriber_type":"funasr"}', b"corrupt json"]:
            self.config.write_bytes(original)
            with self.assertRaises(ValueError):
                migrate(self.config)
            self.assertEqual(original, self.config.read_bytes())
            self.assertEqual(b"earlier owner settings", self.backup.read_bytes())
