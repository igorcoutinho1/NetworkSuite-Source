import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import nativos
from ui.notices import load_notices


def archive(files):
    return SimpleNamespace(toc={k: (0, "b") for k in files}, extract=files.__getitem__)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "privado.dll"
        self.source.write_bytes(b"conteudo")
        self.dest = "exemplo/qdll.dll"
        self.files = {self.dest: {"origem": "Teste", "sha256": hashlib.sha256(b"conteudo").hexdigest()}}
        self.docs = {nativos.INDEX: "Uma entrada", "Teste": "Teste"}

    def test_compares_windows_paths_and_skips_aliases(self):
        packed = archive({r"exemplo\qdll.dll": b"conteudo", "foto.png": b"teste"})
        packed.toc["alias.so.1"] = (0, "n")
        self.assertEqual(nativos.verify(packed, self.files, self.docs), [])

    def test_notice_pending(self):
        pending = nativos.verify(
            archive({self.dest: b"conteudo"}), self.files, {nativos.INDEX: "Uma entrada"}
        )
        self.assertEqual(pending, ["Teste"])

    def test_unexpected_payload_fails(self):
        for data in (
            {},
            {self.dest: b"conteudo", "liboutro.so.1.1": b"outra"},
            {self.dest: b"conteud0"},
            {self.dest: b"conteudo", r"exemplo\qdll.dll": b"conteudo"},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                nativos.verify(archive(data), self.files, self.docs)

    def test_absolute_paths_parent_and_readline_fail(self):
        for path in (
            "../x.so",
            "/home/a.pyd",
            r"C:\projeto\a.dll",
            "libreadline.so.8",
            "python/readline.cpython-311.so",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                nativos.relative(path)

    def test_no_build_paths_in_notices_or_json(self):
        with patch.object(nativos, "inventory", return_value=[]):
            nativos.prepare([(self.dest, str(self.source), "BINARY")], self.root)
        data = load_notices(self.root / "avisos.json")
        report = json.loads((self.root / "bibliotecas.json").read_bytes())
        self.assertIn(self.dest, data[nativos.INDEX])
        self.assertIn(self.dest, report)
        self.assertNotIn(self.source.name, str((data, report)))
        self.assertNotIn(str(self.root), str((data, report)))
        self.assertEqual(report[self.dest]["sha256"], self.files[self.dest]["sha256"])

    def test_schannel_removes_only_external_openssl(self):
        python = self.root / "python"
        qt = ("PySide6/plugins/tls/qschannelbackend.dll", "schannel", "BINARY")
        interpreter = ("libssl-3.dll", python / "libssl-3.dll", "BINARY")
        alternative = ("libcrypto-3-x64.dll", python / "libcrypto-3-x64.dll", "BINARY")
        items = [
            qt,
            ("PySide6/plugins/tls/qopensslbackend.dll", "plugin", "BINARY"),
            ("LIBSSL-3-X64.dll", self.root / "external.dll", "BINARY"),
            interpreter,
            alternative,
        ]
        with patch.object(nativos.sys, "base_prefix", str(python)):
            self.assertEqual(nativos.windows_binaries(items), [qt, interpreter, alternative])

    def test_empty_or_missing_index_fails(self):
        with self.assertRaises(ValueError):
            nativos.verify(archive({}), {}, self.docs)
        with self.assertRaises(ValueError):
            nativos.verify(archive({self.dest: b"conteudo"}), self.files, {})

    @unittest.skipUnless(nativos.sys.platform == "linux", "Somente Linux")
    def test_partial_dpkg_result_uses_exact_file(self):
        path = Path("/usr/lib/libsimulado.so.1")
        output = SimpleNamespace(returncode=1, stdout=f"libsimulado:amd64: {path}\n")
        with (
            patch.object(nativos.shutil, "which", return_value="dpkg-query"),
            patch.object(nativos.subprocess, "run", return_value=output),
            patch.object(nativos.subprocess, "check_output", return_value="libsimulado:amd64\t3.4\n"),
        ):
            owners = nativos.debian_owners({path, Path("/usr/lib/sem-dados.so")})
        self.assertEqual(owners, {path.resolve(): ("libsimulado", "3.4")})
