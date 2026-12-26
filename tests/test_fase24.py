import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from constants import APP_VERSION, RELEASE_CANDIDATE
from scripts import avisos, nativos, release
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


class ComponentNoticeTests(unittest.TestCase):
    def test_vendor_texts_follow_the_packaged_files(self):
        self.assertEqual(avisos.vendor_notices(["libssl.so.3", "outro.dll"]), {})
        data = avisos.vendor_notices(
            ["PySide6/Qt/lib/libicuuc.so.73", "libicudata.so.73", "libssl-3.dll", "libcrypto-3.dll"]
        )
        self.assertEqual(len(data), 2)
        self.assertIn("UNICODE, INC. LICENSE AGREEMENT", data["ICU 73 · Qt"])
        self.assertIn("Apache License", data["OpenSSL 3 · Windows"])
        self.assertIn("libicudata.so.73", data["ICU 73 · Qt"])
        self.assertIn("libcrypto-3.dll", data["OpenSSL 3 · Windows"])

    def test_vendor_text_must_match_the_original(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = root / "scripts" / "licencas"
        folder.mkdir(parents=True)
        (folder / "ICU-73.2.txt").write_text("https://example.org", encoding="utf-8")
        with patch.object(avisos, "ROOT", root), self.assertRaisesRegex(ValueError, "licença"):
            avisos.vendor_notices(["libicuuc.so.73"])

    def test_missing_or_truncated_notice_stops_package_review(self):
        for name in ("PySide6/Qt/lib/libicuuc.so.73", "libssl-3.dll"):
            files = {name: {"sha256": hashlib.sha256(b"data").hexdigest(), "origem": "Qt"}}
            exe = SimpleNamespace(toc={name: (0, "b")}, extract=lambda _: b"data")
            docs = {nativos.INDEX: "Arquivos", "Qt": "Fornecedor"}
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "Aviso"):
                    nativos.verify(exe, files, docs)
                title, text = next(iter(avisos.vendor_notices(files).items()))
                docs[title] = text[:-100]
                with self.assertRaisesRegex(ValueError, "Aviso"):
                    nativos.verify(exe, files, docs)
                docs[title] = text.replace("\n", "\r\n")
                self.assertEqual(nativos.verify(exe, files, docs), [])

    def test_linux_licenses_are_read_once_inside_the_system_folder(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = root / "common"
        folder.mkdir()
        (folder / "LGPL-2.1").write_text("Termos", encoding="utf-8")
        (root / "outside").write_text("Fora", encoding="utf-8")
        docs = {
            "Linux · teste": "/usr/share/common-licenses/LGPL-2.1. /usr/share/common-licenses/../outside",
            "Linux · teste2": "/usr/share/common-licenses/LGPL-2.1",
        }
        self.assertEqual(avisos.system_notices(docs, folder), {"Linux · Licença LGPL-2.1": "Termos"})
