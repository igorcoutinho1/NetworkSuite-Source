"""Assinatura com chaves efêmeras, sem credenciais ou acesso ao canal real."""

import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtWidgets import QApplication

from constants import APP_VERSION
from scripts import assinar, release
from ui import about_window
from utils import release_trust as trust
from workers import update_worker as u

TAG = "v" + APP_VERSION


class SignedRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(
            patch.object(trust, "PUBLIC_KEY_HEX", self.key.public_key().public_bytes_raw().hex())
        )
        for name, content in zip(release.PACKAGES, (b"MZ-test", b"\x1f\x8b\x08-test"), strict=True):
            (self.folder / name).write_bytes(content)
        self.files = release.prepare(self.folder)
        self.signature = self.key.sign(trust.signed_bytes(TAG, self.files))
        self.sig = self.folder / trust.SIGNATURE
        self.sig.write_bytes(self.signature)
        self.files = release.verify_local(TAG, self.folder)
        self.data = dict(
            tag_name=TAG,
            draft=False,
            prerelease=False,
            assets=[
                dict(
                    name=name,
                    state="uploaded",
                    size=size,
                    digest="sha256:" + digest,
                    browser_download_url=f"https://github.com/{u.REPOSITORY}/releases/download/{TAG}/{name}",
                )
                for name, (size, digest) in self.files.items()
            ],
        )

    def test_pinned_key_is_required(self):
        for key in (
            "",
            "ab",
            "q" * 64,
            Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex(),
        ):
            with self.subTest(key=key[:4]), patch.object(trust, "PUBLIC_KEY_HEX", key):
                with self.assertRaises(trust.SignatureError):
                    release.verify_local(TAG, self.folder)

    def test_signed_identity_includes_both_sizes_hashes_and_tag(self):
        with self.assertRaises(trust.SignatureError):
            trust.verify("v99.1.1", self.files, self.signature)
        self.assertIn(b"linux-x86_64", trust.signed_bytes(TAG, self.files))
        self.assertIn(b"windows-x86_64", trust.signed_bytes(TAG, self.files))
        for name in release.PACKAGES:
            size, digest = self.files[name]
            for changed in [(size + 1, digest), (size, "0" * 64)]:
                with self.assertRaises(trust.SignatureError):
                    trust.verify(TAG, {**self.files, name: changed}, self.signature)

    def test_replaced_packages_and_recomputed_sums_rejected(self):
        (self.folder / u.WINDOWS_PACKAGE).write_bytes(b"MZ-swap")
        (self.folder / trust.SUMS).unlink()
        release.prepare(self.folder)
        with self.assertRaises(trust.SignatureError):
            release.verify_local(TAG, self.folder)

    def test_no_token_access_without_signature(self):
        for payload in (b"fake", bytes(64), self.signature + b"x"):
            self.sig.write_bytes(payload)
            with patch.object(release, "gh") as github, self.assertRaises(ValueError):
                release.publish(TAG, self.folder, self.files)
            github.assert_not_called()
        self.sig.unlink()
        with self.assertRaises(ValueError):
            release.verify_local(TAG, self.folder)

    def test_workers_reject_missing_or_substituted_proof_before_download(self):
        asset = u.newer_release("v1.3.0", self.data)
        signed = replace(asset, proof=(tuple(self.files.items()), self.signature))
        signed.verify_proof()
        for item in (
            asset,
            replace(signed, digest="0" * 64),
            replace(signed, proof=(tuple(self.files.items()), bytes(64))),
        ):
            errors = []
            worker = u.UpdateDownloaderWorker(item, self.folder)
            worker.error.connect(errors.append)
            with patch.object(u.requests, "get") as request:
                worker.run()
            request.assert_not_called()
            self.assertEqual(len(errors), 1)

    def test_unsigned_offer_or_duplicate_signature_rejected(self):
        for assets in [self.data["assets"][:-1], [*self.data["assets"], self.data["assets"][-1]]]:
            with (
                patch.object(u, "verified_file", return_value=trust.manifest(self.files)),
                self.assertRaises(trust.SignatureError),
            ):
                u.verify_manifest(dict(self.data, assets=assets), lambda: None)

    def test_same_version_only_for_candidate_and_no_downgrade(self):
        self.assertIsNone(u.newer_release(TAG, self.data))
        self.assertEqual(u.newer_release(TAG, self.data, candidate=True).tag, TAG)
        self.assertIsNone(u.newer_release("v99.0.0", self.data, candidate=True))
        for flag in ("draft", "prerelease"):
            self.assertIsNone(u.newer_release(TAG, dict(self.data, **{flag: True}), candidate=True))
        for marker in ("RC2", ""):
            with (
                patch.object(about_window, "RELEASE_CANDIDATE", marker),
                patch.object(u.UpdateCheckerWorker, "start"),
            ):
                page = about_window.AboutWindow()
                page.check_for_updates()
                self.assertEqual(page.checker_worker.candidate, bool(marker))
                page.close()

    def test_published_download_origin_and_artifacts(self):
        release.verify_remote(self.data, TAG, self.files, draft=False)
        for flag in ("draft", "prerelease"):
            with self.assertRaises(ValueError):
                release.verify_remote(dict(self.data, **{flag: True}), TAG, self.files, draft=False)
        for field in ("name", "browser_download_url", "digest", "state", "size"):
            assets = list(self.data["assets"])
            assets[-1] = dict(assets[-1], **{field: "wrong"})
            with self.assertRaises(ValueError):
                release.verify_remote(dict(self.data, assets=assets), TAG, self.files, draft=False)

    def test_latest_must_point_at_the_new_release(self):
        old = json.dumps({"tag_name": "v1.3.0"})
        with patch.object(release.time, "sleep"), patch.object(release, "gh", return_value=old) as gh:
            with self.assertRaises(RuntimeError):
                release.verify_latest(TAG, self.files)
            self.assertEqual(gh.call_count, 4)
        with (
            patch.object(release.time, "sleep"),
            patch.object(release, "gh", side_effect=[old, json.dumps(self.data)]),
        ):
            release.verify_latest(TAG, self.files)

    def test_offline_keygen_and_sign_in_isolated_directory(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        key = root / "private.pem"
        password = os.urandom(24).hex()
        with (
            patch.object(assinar, "getpass", return_value=password),
            redirect_stdout(io.StringIO()) as output,
        ):
            assinar.generate(key)
            self.assertIn(b"ENCRYPTED PRIVATE KEY", key.read_bytes())
            if os.name != "nt":
                self.assertEqual(key.stat().st_mode & 0o077, 0)
            public = output.getvalue().split('"')[1]
            self.assertEqual(len(public), 64)
            with self.assertRaises(FileExistsError):
                assinar.generate(key)
            self.sig.unlink()
            with patch.object(release, "check_channel"), patch("builtins.input", return_value=TAG):
                with self.assertRaises(ValueError):
                    assinar.sign(key, TAG, self.folder)
                self.assertFalse(self.sig.exists())
                with patch.object(trust, "PUBLIC_KEY_HEX", public):
                    assinar.sign(key, TAG, self.folder)
                    self.assertEqual(
                        trust.fingerprint(), hashlib.sha256(bytes.fromhex(public)).hexdigest()
                    )
                    release.verify_local(TAG, self.folder)
                    self.assertEqual(self.sig.read_bytes().hex(), output.getvalue().splitlines()[-1])
                    with self.assertRaises(FileExistsError):
                        assinar.sign(key, TAG, self.folder)
        self.assertNotIn(password, output.getvalue())

    def test_keygen_rejects_repository_and_short_password(self):
        with self.assertRaises(ValueError):
            assinar.private_path(release.ROOT / "private.pem")
        with patch.object(assinar, "getpass", return_value="short"), self.assertRaises(ValueError):
            assinar.generate(self.folder / "bad.pem")
        self.assertFalse((self.folder / "bad.pem").exists())
