"""Atualização manual, controles da candidata e isolamento do cliente externo."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtWidgets import QApplication

from scripts import release
from ui.about_window import AboutWindow
from utils import release_trust as trust
from workers import lan_worker, native_tools
from workers import update_worker as u


def entry(name, payload):
    return dict(
        name=name,
        state="uploaded",
        size=len(payload),
        browser_download_url=f"https://github.com/{u.REPOSITORY}/releases/download/v2.0.0/{name}",
        digest="sha256:" + hashlib.sha256(payload).hexdigest(),
    )


def reply(data):
    return Mock(
        status_code=200,
        is_redirect=False,
        headers={"Content-Length": str(len(data))},
        iter_content=Mock(return_value=[data]),
    )


class ManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        packages = [entry(u.WINDOWS_PACKAGE, b"MZdata"), entry(u.LINUX_PACKAGE, b"\x1f\x8b\x08data")]
        self.sums = "".join(f"{a['digest'][7:]}  {a['name']}\n" for a in packages).encode()
        key = Ed25519PrivateKey.generate()
        self.enterContext(
            patch.object(trust, "PUBLIC_KEY_HEX", key.public_key().public_bytes_raw().hex())
        )
        files = {a["name"]: (a["size"], a["digest"][7:]) for a in packages}
        self.signature = key.sign(trust.signed_bytes("v2.0.0", files))
        self.data = dict(
            tag_name="v2.0.0",
            draft=False,
            prerelease=False,
            assets=[*packages, entry(u.SIGNATURE, self.signature), entry(u.SUMS, self.sums)],
        )

    def check(self, *, manifest=None, api=None):
        self.found, self.errors, self.cancelled = [], [], []
        worker = u.UpdateCheckerWorker("v1.21.0", u.LINUX_PACKAGE)
        worker.update_found.connect(self.found.append)
        worker.error.connect(self.errors.append)
        worker.cancelled.connect(lambda: self.cancelled.append(True))
        responses = [
            api if api is not None else reply(json.dumps(self.data).encode()),
            reply(self.sums if manifest is None else manifest),
            reply(self.signature),
        ]
        with patch.object(u.requests, "get", side_effect=responses) as get:
            worker.run()
        return get

    def test_manifest_required_and_closed(self):
        self.data["assets"].pop()
        response = reply(json.dumps(self.data).encode())
        get = self.check(api=response)
        self.assertEqual(get.call_count, 1)
        response.close.assert_called_once()
        self.assertFalse(self.found)
        self.assertIn("manifesto", self.errors[0])

    def test_manifest_digest_and_both_entries(self):
        changed = self.sums.replace(self.sums[:8], b"00000000")
        for body in (changed, self.sums.upper(), self.sums[:-1], 2 * self.sums):
            with self.subTest(body=body[:12]):
                self.data["assets"][-1] = entry(u.SUMS, body)
                self.check(manifest=body)
                self.assertFalse(self.found)
                self.assertIn("manifesto", self.errors[0])

    def test_correct_manifest_offers_platform_only(self):
        get = self.check()
        self.assertEqual(get.call_count, 3)
        self.assertFalse(self.errors)
        self.assertEqual(self.found[0].name, u.LINUX_PACKAGE)
        for call in get.call_args_list:
            self.assertIs(call.kwargs["auth"], u.anonymous)
            self.assertTrue(call.kwargs["stream"])
            self.assertFalse(call.kwargs["allow_redirects"])

    def test_manifest_digest_diverges_from_api(self):
        self.data["assets"][-1]["digest"] = "sha256:" + "0" * 64
        self.check()
        self.assertFalse(self.found)
        self.assertTrue(self.errors)

    def test_bad_release_state_and_ambiguous_files(self):
        for key in ("draft", "prerelease"):
            invalid = dict(self.data)
            invalid.pop(key)
            self.check(api=reply(json.dumps(invalid).encode()))
            self.assertFalse(self.found)
            self.assertTrue(self.errors)
        self.data["assets"].append(self.data["assets"][-1])
        self.check()
        self.assertFalse(self.found)
        self.assertTrue(self.errors)

    def test_bounded_response_without_declared_length(self):
        response = reply(b"x" * (u.MAX_METADATA + 1))
        response.headers = {}
        self.check(api=response)
        self.assertFalse(self.found)
        self.assertTrue(self.errors)
        response.close.assert_called_once()

    def test_reject_large_compressed_or_invalid_length_before_read(self):
        for headers in (
            {"Content-Length": str(u.MAX_METADATA + 1)},
            {"Content-Length": "-1"},
            {"Content-Encoding": "gzip"},
        ):
            response = reply(b"ignored")
            response.headers = headers
            self.check(api=response)
            response.iter_content.assert_not_called()
            self.assertTrue(self.errors)
            self.assertFalse(self.found)

    def test_interrupt_query_does_not_offer(self):
        with patch.object(u.UpdateCheckerWorker, "isInterruptionRequested", side_effect=[False, True]):
            self.assertEqual(self.check().call_count, 1)
        self.assertFalse(self.errors or self.found)
        self.assertEqual(len(self.cancelled), 1)

    def test_ui_retry_clears_old_package_and_handles_query_cancel(self):
        page = AboutWindow()
        self.addCleanup(page.close)
        page.on_update_checked(u.newer_release("v1.20.0", self.data))
        with patch.object(u.UpdateCheckerWorker, "start"):
            page.check_for_updates()
        self.assertTrue(page.btn_download.isHidden())
        self.assertIsNone(page.asset)
        with (
            patch.object(page.checker_worker, "isRunning", return_value=True),
            patch.object(page.checker_worker, "requestInterruption") as stop,
        ):
            page.cancel()
            stop.assert_called_once()
        page.on_cancelled()
        page._ready()
        self.assertTrue(page.btn_check_update.isEnabled())
        self.assertIn("Consulta cancelada", page.lbl_update_status.text())

    def test_wrong_platform_format_even_with_valid_hash(self):
        for name, payload in ((u.WINDOWS_PACKAGE, b"\x1f\x8b\x08data"), (u.LINUX_PACKAGE, b"MZdata")):
            with tempfile.TemporaryDirectory() as folder, patch.object(u, "ARTIFACT", name):
                package = u.asset_for({"tag_name": "v2.0.0", "assets": [entry(name, payload)]}, name)
                worker = u.UpdateDownloaderWorker(package, folder)
                errors = []
                worker.error.connect(errors.append)
                with patch.object(worker, "_open") as stream:
                    stream.return_value.__enter__.return_value = reply(payload)
                    worker.run()
                self.assertTrue(errors)
                self.assertFalse(list(Path(folder).iterdir()))


class DistributionTests(unittest.TestCase):
    def test_candidate_cannot_be_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "constants.py"
            for flag in ('RELEASE_CANDIDATE = "RC1"', "", "RELEASE_CANDIDATE = None"):
                config.write_text(flag, encoding="utf-8")
                with self.assertRaises(RuntimeError):
                    release.check_channel(root)
            config.write_text('RELEASE_CANDIDATE = ""', encoding="utf-8")
            release.check_channel(root)

    def test_changed_file_blocks_publication_before_network(self):
        from constants import APP_VERSION

        tag = "v" + APP_VERSION
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(
                os.environ,
                GITHUB_REPOSITORY=release.SOURCE,
                GITHUB_EVENT_NAME="push",
                GITHUB_REF="refs/tags/" + tag,
                GH_TOKEN="test-only",
            ),
            patch.object(release, "gh") as gh,
        ):
            folder = Path(temp)
            for file in release.PACKAGES:
                (folder / file).write_bytes(b"test")
            files = release.prepare(folder)
            (folder / release.PACKAGES[0]).write_bytes(b"edit")
            with self.assertRaises(ValueError):
                release.publish(tag, folder, files)
            gh.assert_not_called()

    def test_client_has_no_parent_credentials(self):
        with patch.dict(
            os.environ,
            dict(GH_TOKEN="test", SECRET="test", PYTHONPATH="test", TEMP="tmp", LD_PRELOAD="test"),
        ):
            env = lan_worker.client_environment()
        self.assertTrue(env["PATH"])
        self.assertEqual(env["TEMP"], "tmp")
        self.assertTrue({"GH_TOKEN", "SECRET", "PYTHONPATH", "LD_PRELOAD"}.isdisjoint(env))

    def test_system_utility_must_be_a_name(self):
        for value in ("../ping", "./ping", "ping.exe", r"dir\ping", "-ping"):
            with self.assertRaises(ValueError):
                native_tools.tool(value)


class BuildTests(unittest.TestCase):
    def test_icon_sizes_from_the_original_image(self):
        from PySide6.QtGui import QImageReader

        from scripts.icone_windows import ROOT, SIZES, create_icon

        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "suite.ico"
            create_icon(ROOT / "assets/icons/app_icon.png", target)
            reader = QImageReader(str(target))
            self.assertEqual(reader.imageCount(), len(SIZES))
            for index, size in enumerate(SIZES):
                self.assertTrue(reader.jumpToImage(index))
                icon = reader.read()
                self.assertEqual((icon.width(), icon.height()), (size, size))
                self.assertTrue(icon.hasAlphaChannel())
            del reader

    def test_inventory_does_not_accept_active_advisories_or_yanked_builds(self):
        from scripts import auditar_dependencias as audit

        for advisories, yanked, expected in [
            ([{"id": "alerta-ativo"}], False, "alerta-ativo"),
            ([{"id": "retirado", "withdrawn": "2026-01-02"}], False, ""),
            ([], True, "versão retirada"),
        ]:
            with patch.object(audit, "urlopen") as request:
                request.return_value.__enter__.return_value.read.return_value = json.dumps(
                    dict(info=dict(version="1.0.0", yanked=yanked), vulnerabilities=advisories)
                ).encode()
                self.assertEqual(audit.notices(("teste", "1.0.0", "MIT")), expected)

    def test_incomplete_audit_is_not_an_approval(self):
        from scripts import auditar_dependencias as audit

        with patch.object(audit, "urlopen", side_effect=OSError), patch.object(audit.time, "sleep"):
            self.assertEqual(audit.notices(("teste", "1.0.0", "MIT")), "consulta inconclusiva")
