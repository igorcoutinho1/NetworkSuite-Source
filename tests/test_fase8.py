"""Contratos do atualizador e da publicação. Os testes não enviam dados ao GitHub."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtWidgets import QApplication

from constants import APP_VERSION
from scripts import release
from utils import release_trust as trust
from workers import speedtest_worker as speed
from workers import update_worker as updates
from workers.speedtest_engine.latency import Latency

TAG = "v" + APP_VERSION
CONTENT = b"MZpackage for testing"


def package_bytes(name):
    return CONTENT if name == updates.WINDOWS_PACKAGE else b"\x1f\x8b\x08package for testing"


def metadata(name):
    return dict(
        name=name,
        state="uploaded",
        size=len(package_bytes(name)),
        digest="sha256:" + hashlib.sha256(package_bytes(name)).hexdigest(),
        browser_download_url=f"https://github.com/{updates.REPOSITORY}/releases/download/{TAG}/{name}",
    )


def published(*packages):
    return dict(tag_name=TAG, draft=False, prerelease=False, assets=[metadata(p) for p in packages])


class TestPackages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.data = published(*release.PACKAGES)

    def test_os_and_version(self):
        self.assertEqual(set(release.PACKAGES), set(updates.PACKAGES))
        self.assertEqual(release.PUBLIC, updates.REPOSITORY)
        self.assertEqual(release.LIMIT, updates.MAX_BYTES)
        for platform, machine, expected in [
            ("linux", "x86_64", updates.LINUX_PACKAGE),
            ("win32", "AMD64", updates.WINDOWS_PACKAGE),
        ]:
            self.assertEqual(updates.platform_asset(platform, machine), expected)
            self.assertEqual(updates.newer_release("0.1.0", self.data, expected).name, expected)
            for current in [TAG, "999.0.0"]:
                self.assertIsNone(updates.newer_release(current, self.data, expected))
            for flag in ("draft", "prerelease"):
                self.assertIsNone(
                    updates.newer_release("0.1.0", dict(self.data, **{flag: True}), expected)
                )
        for platform, machine in (("linux", "aarch64"), ("win32", "i386"), ("darwin", "x86_64")):
            self.assertIsNone(updates.platform_asset(platform, machine))

    def test_absent_or_duplicate_package(self):
        pkg = updates.LINUX_PACKAGE
        with self.assertRaises(updates.MissingPackage):
            updates.newer_release("0.1.0", published(updates.WINDOWS_PACKAGE), pkg)
        with self.assertRaises(ValueError):
            updates.newer_release("0.1.0", published(pkg, pkg), pkg)

    def test_invalid_metadata(self):
        name = updates.WINDOWS_PACKAGE
        url = metadata(name)["browser_download_url"]
        for key, value in [
            ("size", True),
            ("size", 0),
            ("size", updates.MAX_BYTES + 1),
            ("digest", None),
            ("digest", "sha256:" + "a" * 63),
            ("state", "open"),
            ("browser_download_url", url.replace("https:", "http:")),
            ("browser_download_url", url.replace("github.com", "github.com.invalid")),
            ("browser_download_url", url.replace(TAG, "v0.0.1")),
        ]:
            data = published(name)
            data["assets"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                updates.newer_release("0.1.0", data, name)

    def test_limits_and_closes_response(self):
        for code in (403, 429, 500):
            with patch.object(updates.requests, "get") as request:
                request.return_value.status_code = code
                w = updates.UpdateCheckerWorker("0.1.0", updates.LINUX_PACKAGE)
                errors = []
                w.error.connect(errors.append)
                w.run()
                request.return_value.close.assert_called_once()
                self.assertEqual(len(errors), 1)
                self.assertEqual("limitou" in errors[0], code != 500)

    def worker(self, name=updates.WINDOWS_PACKAGE):
        from dataclasses import replace

        key = Ed25519PrivateKey.generate()
        self.enterContext(
            patch.object(trust, "PUBLIC_KEY_HEX", key.public_key().public_bytes_raw().hex())
        )
        files = {a["name"]: (a["size"], a["digest"][7:]) for a in self.data["assets"]}
        proof = tuple(files.items()), key.sign(trust.signed_bytes(TAG, files))
        asset = updates.newer_release("0.1.0", self.data, name)
        w = updates.UpdateDownloaderWorker(replace(asset, proof=proof), self.folder)
        self.saved, self.errors, self.stopped, self.progress = [], [], [], []
        w.downloaded.connect(self.saved.append)
        w.error.connect(self.errors.append)
        w.cancelled.connect(lambda: self.stopped.append(True))
        w.progress.connect(self.progress.append)
        return w

    @staticmethod
    def response(data):
        r = MagicMock(is_redirect=False, status_code=200, headers={})
        r.__enter__.return_value = r
        r.iter_content.return_value = [data[:3], data[3:]]
        return r

    def test_mismatched_package_never_connects(self):
        with (
            patch.object(updates, "ARTIFACT", updates.LINUX_PACKAGE),
            patch.object(updates.requests, "get") as get,
        ):
            self.worker().run()
            get.assert_not_called()
            self.assertEqual(len(self.errors), 1)

    def test_forbidden_redirect_never_followed(self):
        for url in (
            "https://objects.githubusercontent.com.invalid/f",
            "http://release-assets.githubusercontent.com/f",
            "https://user@objects.githubusercontent.com/f",
            "https://localhost/f",
        ):
            redirect = Mock(is_redirect=True, headers={"Location": url})
            with (
                patch.object(updates, "ARTIFACT", updates.WINDOWS_PACKAGE),
                patch.object(updates.requests, "get", return_value=redirect) as get,
            ):
                self.worker().run()
                self.assertEqual(get.call_count, 1)
                self.assertFalse(get.call_args.kwargs["allow_redirects"])
                redirect.close.assert_called_once()
                self.assertEqual(len(self.errors), 1)
                self.assertFalse(list(self.folder.iterdir()))

    def test_download_both_packages_and_keep_prior_file(self):
        for name in release.PACKAGES:
            redirect = Mock(
                is_redirect=True,
                headers={"Location": "https://release-assets.githubusercontent.com/item?key=value"},
            )
            with (
                patch.object(updates, "ARTIFACT", name),
                patch.object(
                    updates.requests, "get", side_effect=[redirect, self.response(package_bytes(name))]
                ),
            ):
                self.worker(name).run()
                self.assertFalse(self.errors)
                self.assertEqual(Path(self.saved[0]).read_bytes(), package_bytes(name))
                self.assertTrue(
                    self.saved[0].endswith(".exe" if name == updates.WINDOWS_PACKAGE else ".tar.gz")
                )
                self.assertEqual(self.progress[-1], 100)
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    def test_purge_partial_on_size_or_digest_failure(self):
        for data in (CONTENT[:-1], CONTENT + b"x", CONTENT.upper()):
            with (
                patch.object(updates, "ARTIFACT", updates.WINDOWS_PACKAGE),
                patch.object(updates.requests, "get", return_value=self.response(data)),
            ):
                self.worker().run()
                self.assertFalse(self.saved)
                self.assertNotIn(100, self.progress)
                self.assertEqual(len(self.errors), 1)
                self.assertFalse(list(self.folder.iterdir()))

    def test_cancel_before_rename(self):
        worker = self.worker()
        with (
            patch.object(updates, "ARTIFACT", updates.WINDOWS_PACKAGE),
            patch.object(updates.requests, "get", return_value=self.response(CONTENT)),
            patch.object(worker, "isInterruptionRequested", side_effect=lambda: 99 in self.progress),
        ):
            worker.run()
            self.assertEqual(self.stopped, [True])
            self.assertFalse(self.saved or self.errors or list(self.folder.iterdir()))

    def test_private_speedtest_keeps_results_in_memory(self):
        server = SimpleNamespace(
            host="test.invalid",
            url="https://test.invalid/",
            server_id="1",
            name="Teste",
            sponsor="Local",
            distance=1,
        )
        worker = speed.SpeedtestWorker(selected=server)
        worker.save_history = False
        worker.location_service = Mock()
        worker.location_service.get_location.return_value = SimpleNamespace(isp="Local")
        worker.ping_service = Mock()
        worker.ping_service.execute_icmp_ping.return_value = (
            SimpleNamespace(packet_loss=0, avg_rtt=2),
            [2, 2, 2],
        )
        worker.transfer_service.records = {"upload": dict(bytes=100, seconds=1, attempts=1, pooled=True)}
        results, errors = [], []
        worker.result.connect(results.append)
        worker.error.connect(errors.append)
        with (
            patch.object(speed, "HistoryService") as store,
            patch.object(speed.speedtest, "Speedtest"),
            patch.object(worker, "_measure", return_value=(100, Latency(3, 2))),
        ):
            worker.run()
            store.assert_not_called()
        self.assertFalse(errors)
        self.assertEqual(results[0]["up_mbps"], 100)
        self.assertIsNone(results[0]["saved"])


class TestRelease(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name in release.PACKAGES:
            (self.folder / name).write_bytes(CONTENT)
        self.files = release.prepare(self.folder)
        key = Ed25519PrivateKey.generate()
        self.enterContext(
            patch.object(trust, "PUBLIC_KEY_HEX", key.public_key().public_bytes_raw().hex())
        )
        self.enterContext(patch.object(release, "check_channel"))
        (self.folder / trust.SIGNATURE).write_bytes(key.sign(trust.signed_bytes(TAG, self.files)))
        self.files = release.verify_local(TAG, self.folder)
        self.env = dict(
            GITHUB_REPOSITORY=release.SOURCE,
            GITHUB_EVENT_NAME="workflow_dispatch",
            GITHUB_REF="refs/tags/" + TAG,
            GH_TOKEN="test-only",
        )
        self.draft = dict(
            tag_name=TAG,
            draft=True,
            prerelease=False,
            assets=[
                dict(
                    name=name,
                    state="uploaded",
                    size=size,
                    digest="sha256:" + digest,
                    browser_download_url=f"https://github.com/{release.PUBLIC}/releases/download/{TAG}/{name}",
                )
                for name, (size, digest) in self.files.items()
            ],
        )

    def test_version_and_manifest(self):
        release.validate_tag(TAG)
        for tag in ("v0.0.1", TAG + "-beta", "branch"):
            with self.assertRaises(ValueError):
                release.validate_tag(tag)
        self.assertEqual(len((self.folder / "SHA256SUMS").read_text().splitlines()), 2)
        (self.folder / release.PACKAGES[1]).unlink()
        with self.assertRaises(ValueError):
            release.prepare(self.folder)

    def test_branch_cannot_publish(self):
        with (
            patch.dict(os.environ, dict(self.env, GITHUB_REF="refs/heads/test")),
            patch.object(release, "gh") as gh,
        ):
            with self.assertRaises(RuntimeError):
                release.publish(TAG, self.folder, self.files)
            gh.assert_not_called()

    def test_no_downgrade_or_republish(self):
        with (
            patch.dict(os.environ, self.env),
            patch.object(release, "gh", return_value=json.dumps({"tagName": TAG})) as gh,
        ):
            with self.assertRaises(RuntimeError):
                release.publish(TAG, self.folder, self.files)
            self.assertEqual(gh.call_count, 1)

    def test_verify_all_assets_before_publication(self):
        for invalid in ("missing", "digest", "size", "state", "published", None):
            draft = json.loads(json.dumps(self.draft))
            if invalid == "missing":
                draft["assets"].pop()
            elif invalid == "published":
                draft["draft"] = False
            elif invalid:
                draft["assets"][0][invalid] = "bad"
            with (
                self.subTest(invalid=invalid),
                patch.dict(os.environ, self.env),
                patch.object(
                    release,
                    "gh",
                    side_effect=[
                        '{"tagName":"v0.0.1"}',
                        "",
                        '{"databaseId":123}',
                        json.dumps(draft),
                        "",
                        json.dumps(dict(draft, draft=False)),
                    ],
                ) as gh,
            ):
                if invalid:
                    with self.assertRaises(ValueError):
                        release.publish(TAG, self.folder, self.files)
                    self.assertEqual(gh.call_count, 4)
                else:
                    release.publish(TAG, self.folder, self.files)
                    self.assertIn("PATCH", gh.call_args_list[-2].args)
                    self.assertTrue(gh.call_args.args[-1].endswith("/releases/latest"))
                self.assertIn("--draft", gh.call_args_list[1].args)
