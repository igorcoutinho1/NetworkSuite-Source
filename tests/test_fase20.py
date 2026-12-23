"""Valida o assistente sem chaves reais, conta do operador ou acesso externo."""

import hashlib
import io
import json
import os
import secrets
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from scripts import assinar, avisos
from scripts import chave_local as local
from ui.about_window import AboutWindow
from ui.notices import NoticesDialog, load_notices
from utils import release_trust as trust


class LocalKeyTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = root / "separada"
        self.private = self.folder / local.NAME
        self.public = self.folder / local.PUBLIC_DIR / local.PUBLIC_NAME
        self.secret = secrets.token_urlsafe(24)
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def create(self):
        with (
            patch("builtins.input", return_value="CRIAR"),
            patch.object(local, "getpass", return_value=self.secret),
        ):
            local.prepare(self.folder)
        return local.load_key(self.private, self.secret)

    def test_share_only_public_data(self):
        key = self.create()
        raw = key.public_key().public_bytes_raw()
        public = self.public.read_text(encoding="ascii")
        self.assertEqual(
            public,
            f'PUBLIC_KEY_HEX = "{raw.hex()}"\nSHA256_PUBLICA = "{hashlib.sha256(raw).hexdigest()}"\n',
        )
        self.assertEqual(list(self.public.parent.iterdir()), [self.public])
        self.assertNotIn(self.secret, self.output.getvalue())
        self.assertNotIn("BEGIN", self.output.getvalue())
        self.assertIn(b"BEGIN ENCRYPTED PRIVATE KEY", self.private.read_bytes())
        with patch.object(trust, "PUBLIC_KEY_HEX", raw.hex()):
            assinar.confirm_public(self.public)
            self.public.write_text(public.replace("SHA256_PUBLICA", "OUTRA"), encoding="ascii")
            with self.assertRaises(ValueError):
                assinar.confirm_public(self.public)

    def test_reopen_does_not_replace_key(self):
        self.create()
        original = self.private.read_bytes()
        data = self.public.read_bytes()
        self.public.unlink()
        with (
            patch.object(local, "getpass", return_value=self.secret),
            patch("builtins.input") as confirm,
        ):
            local.prepare(self.folder)
            confirm.assert_not_called()
        self.assertEqual(self.private.read_bytes(), original)
        self.assertEqual(self.public.read_bytes(), data)

    def test_wrong_password_preserves_existing_files(self):
        self.create()
        original = self.private.read_bytes(), self.public.read_bytes()
        with patch.object(local, "getpass", return_value="incorreta"), self.assertRaises(ValueError):
            local.prepare(self.folder)
        self.assertEqual(original, (self.private.read_bytes(), self.public.read_bytes()))

    def test_cancel_does_not_create_folder(self):
        with patch("builtins.input", return_value=""), patch.object(local, "getpass") as prompt:
            local.prepare(self.folder)
            prompt.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_reject_different_confirmation_or_spaces(self):
        for first, second in ((self.secret, "outra"), (" " * 24, " " * 24)):
            with (
                patch("builtins.input", return_value="CRIAR"),
                patch.object(local, "getpass", side_effect=[first, second]),
                self.assertRaises(ValueError),
            ):
                local.prepare(self.folder)
        self.assertFalse(self.private.exists())

    def test_lost_private_key_does_not_trigger_silent_rotation(self):
        self.create()
        self.private.unlink()
        with patch("builtins.input") as prompt, self.assertRaises(ValueError):
            local.prepare(self.folder)
        prompt.assert_not_called()
        self.assertFalse(self.private.exists())

    def test_different_public_file_is_preserved(self):
        self.create()
        self.public.write_text("outra", encoding="ascii")
        with patch.object(local, "getpass", return_value=self.secret), self.assertRaises(ValueError):
            local.prepare(self.folder)
        self.assertEqual(self.public.read_text(), "outra")

    def test_malformed_private_files_rejected(self):
        self.folder.mkdir()
        for data in (
            b"",
            b"A" * 16385,
            b"-----BEGIN PRIVATE KEY-----\n",
            b"-----BEGIN ENCRYPTED PRIVATE KEY-----\n",
        ):
            self.private.write_bytes(data)
            self.private.chmod(0o600)
            with self.assertRaises(ValueError):
                local.load_key(self.private, self.secret)

    def test_ci_cannot_provision(self):
        with (
            patch.dict(os.environ, CI="true"),
            patch.object(sys, "argv", ["local"]),
            patch.object(local, "prepare") as create,
        ):
            self.assertNotEqual(local.main(), 0)
            create.assert_not_called()

    def test_packaging_self_test_does_not_touch_user_storage(self):
        with (
            patch.object(local, "vault") as vault,
            patch.object(sys, "argv", ["local", "--verificar-inicio"]),
        ):
            self.assertEqual(local.main(), 0)
            vault.assert_not_called()

    def test_reject_link_to_private_path(self):
        self.folder.mkdir()
        with patch.object(local, "is_link", return_value=True), self.assertRaises(ValueError):
            local.private_path(self.private)

    def test_windows_path_requires_local_app_data(self):
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, LOCALAPPDATA=str(self.folder)),
        ):
            self.assertEqual(local.vault().parent, self.folder)
            with patch.dict(os.environ, LOCALAPPDATA=""):
                with self.assertRaises(ValueError):
                    local.vault()


class AboutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_confirmed_distribution_key_in_about(self):
        expected = (
            Path(__file__).with_name("sha256_chave_publica.txt").read_text(encoding="ascii").strip()
        )
        self.assertRegex(expected, r"^[0-9a-f]{64}$")
        raw = trust.public_key().public_bytes_raw()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), expected)
        page = AboutWindow()
        self.addCleanup(page.close)
        self.assertEqual(page.fingerprint, expected)
        self.assertFalse(page.btn_fingerprint.isHidden())
        with patch.object(QApplication, "clipboard") as clipboard:
            page.btn_fingerprint.click()
            clipboard.return_value.setText.assert_called_once_with(expected)

    def test_local_public_file_cannot_change_trust(self):
        expected = trust.fingerprint()
        path = self.folder / local.PUBLIC_NAME
        path.write_text(
            'PUBLIC_KEY_HEX = "' + "0" * 64 + '"\nSHA256_PUBLICA = "' + expected + '"\n',
            encoding="ascii",
        )
        with self.assertRaises(ValueError):
            assinar.confirm_public(path)
        self.assertEqual(trust.fingerprint(), expected)

    def test_notices_use_bundled_text_and_skip_html(self):
        p = self.folder / "avisos.json"
        avisos.write_notices(p, [("cryptography", "teste", "Apache ou BSD")])
        data = load_notices(p)
        self.assertIn("GNU LESSER GENERAL PUBLIC LICENSE", data["Qt · licenças"])
        self.assertIn("LICENSE.APACHE", data["cryptography teste"])
        self.assertNotIn(str(self.folder), p.read_text(encoding="utf-8"))
        with patch(
            "ui.notices.load_notices", return_value={"A": "<b>Termo</b> exemplo", "B": "Segundo"}
        ):
            dialog = NoticesDialog()
            self.addCleanup(dialog.close)
            self.assertIn("<b>", dialog.body.toPlainText())
            dialog.search.setText("Termo")
            dialog.find_next()
            dialog.find_next()
            self.assertEqual(dialog.body.textCursor().selectedText(), "Termo")
            dialog.selector.setCurrentIndex(1)
            self.assertFalse(dialog.search.text())
            dialog.search.setText("ausente")
            dialog.find_next()
            self.assertFalse(dialog.find_button.isEnabled())

    def test_notices_limit_and_schema(self):
        path = self.folder / "avisos.json"
        for value in ([], {}, {"Qt · licenças": 17}, {"Qt · licenças": ""}):
            path.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_notices(path)
        path.write_bytes(b" " * 4194305)
        with self.assertRaises(ValueError):
            load_notices(path)

    def test_fingerprint_and_no_public_key(self):
        with patch.object(trust, "PUBLIC_KEY_HEX", ""):
            page = AboutWindow()
            self.addCleanup(page.close)
            self.assertTrue(page.btn_fingerprint.isHidden())
            self.assertIsNone(page.fingerprint)
        with (
            patch.object(trust, "PUBLIC_KEY_HEX", secrets.token_hex(32)),
            patch.object(QApplication, "clipboard") as clipboard,
        ):
            page = AboutWindow()
            self.addCleanup(page.close)
            self.assertFalse(page.btn_fingerprint.isHidden())
            page.btn_fingerprint.click()
            clipboard.return_value.setText.assert_called_once_with(trust.fingerprint())
