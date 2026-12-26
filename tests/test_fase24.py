import tempfile
import unittest
from pathlib import Path

from constants import APP_VERSION, RELEASE_CANDIDATE
from scripts import release
from utils import release_trust


class StableReleaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "tests").mkdir()
        self.tag = f"v{APP_VERSION}"
        for name in (
            "version.txt",
            "constants.py",
            "RELEASE_NOTES.md",
            "tests/sha256_chave_publica.txt",
        ):
            (self.root / name).write_bytes((release.ROOT / name).read_bytes())

    def test_release_metadata_and_key_agree(self):
        self.assertEqual(RELEASE_CANDIDATE, "")
        self.assertEqual(release.validate_stable(self.tag, self.root), release_trust.fingerprint())

    def test_reject_compilation_with_candidate_marker(self):
        source = self.root / "constants.py"
        text = source.read_text(encoding="utf-8").replace(
            'RELEASE_CANDIDATE = ""', 'RELEASE_CANDIDATE = "RC5"'
        )
        source.write_text(text, encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "homologação"):
            release.validate_stable(self.tag, self.root)

    def test_reject_release_notes_for_another_version(self):
        (self.root / "RELEASE_NOTES.md").write_text(
            "# Network Diagnostic Suite v1.3.0\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "notas"):
            release.validate_stable(self.tag, self.root)

    def test_reject_wrong_or_missing_key_reference(self):
        reference = self.root / "tests" / "sha256_chave_publica.txt"
        for value in ("0" * 64, "", "x" * 64):
            with self.subTest(value=value):
                reference.write_text(value, encoding="ascii")
                with self.assertRaisesRegex(ValueError, "chave"):
                    release.validate_stable(self.tag, self.root)
        reference.unlink()
        with self.assertRaises(FileNotFoundError):
            release.validate_stable(self.tag, self.root)
